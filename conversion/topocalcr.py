# -*- coding: utf-8 -*-
"""TopoCalc'R (Jean-Paul Héreil) : fichiers .cav, versions 19 à 511.

Le format n'est pas documenté. Il a été déduit de fichiers réels : versions
508 et 511 par `topocalcr2therion.py` (d'où vient aussi la conversion des
dessins, voir `topocalcr_dessin.py`), puis 19, 211, 224 et 225 en comparant
aux exports .csv de TopoCalc'R.

Tout ce qui est lu est contrôlé : longueurs contre distances entre stations,
azimuts et déclinaisons contre les coordonnées calculées par TopoCalc'R.
"""
import bisect
import collections
import datetime
import math
import os
import re
import struct

import numpy as np

from .modele import (Cavite, ErreurFormat, Releve, Seance, Visee, ecrire,
                     convergence, lire_octets)
from .visualtopo import systeme

ORIGINE = datetime.date(1899, 12, 30)


class Cav:
    """Contenu brut d'un .cav de version 200 et plus."""

    def __init__(self, chemin):
        self.b = lire_octets(chemin)
        self.nom = os.path.basename(chemin)
        m = re.search(rb"Version(\d{2,3})", self.b[:80])
        if not m:
            raise ErreurFormat("ce n'est pas un fichier TopoCalc'R.")
        self.format = int(m.group(1))
        if self.format < 200:
            raise ErreurFormat("version %d : voir lire_ancien" % self.format)
        neuf = self.format >= 500
        self.o_nom = 81 if neuf else 92         # longueur du nom de station
        self.o_nb = 74 if neuf else 89          # nombre d'antennes
        # antenne : place de l'azimut, du commentaire, et reste
        self.antenne = (5, 66, 12) if neuf else (
            (5, 81, 12) if self.format >= 224 else (8, 84, 4))
        self.t_seance = 110 if neuf else 109
        self.tp = 24 if self.format >= 511 else 20  # point de dessin
        self._entete()
        self._stations()
        self._cavites()

    def i4(self, o):
        return struct.unpack_from("<i", self.b, o)[0]

    def txt(self, o, n):
        return self.b[o:o + n].decode("cp1252", "replace")

    # ── projection et topographes ───────────────────────────────────
    def _entete(self):
        self.cs, self.projection, self.noms = None, "", []
        # chaîne précédée de sa longueur, suivie d'un numéro de fuseau
        m = None
        for q in re.finditer(rb"UTM|LT ?\d ?E?|CC\d\d|Lambert ?93|L93|RGF93",
                             self.b[:4000]):
            if self.i4(q.start() - 4) == len(q.group()):
                m = q
                break
        if not m:
            return
        o = m.end()
        t = m.group().decode()
        zone = self.i4(o)
        if t == "UTM":
            t = "UTM%d" % zone if 1 <= zone <= 60 else t
        self.projection = t
        self.cs = systeme("L93" if t in ("Lambert 93", "Lambert93", "RGF93")
                          else t)
        o += 4
        n = self.i4(o)
        if 0 < n < 500:
            o += 4
            for _ in range(n):
                k = self.i4(o)
                if not 0 <= k < 200:
                    break
                self.noms.append(" ".join(self.txt(o + 4, k).split()))
                o += 4 + k

    # ── stations ────────────────────────────────────────────────────
    def _lire_station(self, o):
        b, p = self.b, self.o_nom
        if o < 0 or o + p + 8 > len(b):
            return None
        k, _p1, lien = struct.unpack_from("<3i", b, o)
        n = self.i4(o + p)
        if not (0 <= k < 10 ** 7 and -1 <= _p1 < 10 ** 7
                and -1 <= lien < 10 ** 7 and 0 < n < 80):
            return None
        nom = b[o + p + 4:o + p + 4 + n]
        if len(nom) < n or any(c < 32 for c in nom):
            return None
        v = struct.unpack_from("<8d", b, o + 12)
        if not all(math.isfinite(q) and (q == 0 or 1e-12 < abs(q) < 1e8)
                   for q in v) or abs(v[2]) > 9000:
            return None
        e = o + p + 4 + n
        c = self.i4(e + 4) if e + 8 <= len(b) else 0
        com = ""
        if 0 <= c < 5000:
            com = self.txt(e + 8, c)
            e += 8 + c
        return dict(k=k, nom=nom.decode("cp1252", "replace").strip(),
                    lien=lien, x=v[0], y=v[1], z=v[2], d=v[3],
                    # enregistré droite, gauche, haut, bas
                    dims=(v[5], v[4], v[6], v[7]),
                    com=" ".join(com.split()), deb=o, fin=e)

    def _stations(self):
        b, S, fin = self.b, {}, 0
        avant = rb"|\x01\x00\x00\x00" if self.format < 500 else rb""
        for m in re.finditer(rb"(?=(?:\xff\xff\xff\xff|\x00\x00\x00\x00"
                             + avant + rb")[\x01-\x50]\x00\x00\x00"
                             rb"[\x20-\xff])", b):
            o = m.start() - (self.o_nom - 4)
            if o < fin:
                continue
            if S and o - fin > 200000:
                break
            s = self._lire_station(o)
            if s and s["k"] not in S:
                S[s["k"]] = s
                fin = s["fin"]
        if len(S) < 2:
            raise ErreurFormat("aucune station trouvée dans ce fichier "
                               "TopoCalc'R.")
        # numérotation continue : au-delà d'un grand trou, ce sont des leurres
        ks = sorted(S)
        bon = [ks[0]] if ks[0] <= 2 else []
        for q in ks[1:]:
            if bon and q - bon[-1] > 50:
                break
            bon.append(q)
        self.st = {k: S[k] for k in bon}
        self.fin_stations = max(s["fin"] for s in self.st.values())
        self.X = np.full((max(bon) + 1, 3), np.nan)
        for k, s in self.st.items():
            self.X[k] = s["x"], s["y"], s["z"]
        self.situe = bool(np.nanmax(np.abs(np.nanmedian(
            self.X[:, :2], axis=0))) > 1)
        for s in self.st.values():
            if s["lien"] not in self.st:
                s["lien"] = -1
        # coordonnées connues : distance à l'entrée nulle, pas de dimensions
        self.fixes = [k for k, s in self.st.items()
                      if s["d"] == 0 and not any(s["dims"])
                      and (s["x"] or s["y"])]
        self.gal = [m.start() for m in re.finditer(
            rb"Galerie", b[:self.fin_stations])]

    def galerie(self, k):
        return bisect.bisect(self.gal, self.st[k]["deb"])

    # ── séances ─────────────────────────────────────────────────────
    def _tables(self):
        """Tables de séances, précédées du nom de leur cavité."""
        b, o, T = self.b, 0, []
        while o < self.fin_stations - 100:
            n = self.i4(o)
            if not 0 < n < 1000:
                o += 1
                continue
            p, L = o + 4, []
            for _ in range(n):
                if p + 130 > len(b):
                    break
                d, _x, _f, fact, decl = struct.unpack_from("<5d", b, p)
                k = self.i4(p + 68)
                if not (d == d and 0 <= d < 60000 and 0 <= k < 40
                        and abs(decl) < 30 and (fact == 0
                                                or 1e-3 <= fact <= 100)):
                    break
                eq = [self.i4(p + 72 + 4 * q) for q in range(k)]
                c = self.i4(p + 72 + 4 * k + 16)
                if not 0 <= c < 3000 or any(
                        not -1 <= q < max(1, len(self.noms)) for q in eq):
                    break
                L.append(dict(
                    date=ORIGINE + datetime.timedelta(int(d))
                    if d > 10000 else None, decl=decl, facteur=fact,
                    equipe=[self.noms[q] for q in eq if q >= 0],
                    note=" ".join(self.txt(p + 92 + 4 * k, c).split())))
                p += self.t_seance + 4 * k + c
            if len(L) == n and (any(s["date"] for s in L) or (
                    self._nom_avant(o) and all(
                        s["facteur"] in (1.0, .01) for s in L))):
                T.append(dict(deb=o, fin=p, seances=L))
                o = p
            else:
                o += 1
        return T

    def _nom_avant(self, o):
        """Chaîne « longueur + texte » qui se termine à la position o."""
        for n in range(1, 80):
            if o - n - 4 < 0:
                break
            if self.i4(o - n - 4) == n and all(
                    c >= 32 for c in self.b[o - n:o]):
                return self.txt(o - n, n).strip()
        return None

    # ── visées ──────────────────────────────────────────────────────
    def _visee(self, o):
        b = self.b
        t = self.o_nb + 4
        if o + t > len(b):
            raise ErreurFormat
        f, v = self.i4(o), self.i4(o + 4)
        if f not in self.st or v not in self.st:
            raise ErreurFormat
        az, cl, l = struct.unpack_from("<3d", b, o + 13)
        ns = self.i4(o + self.o_nb)
        if not (-1e-6 <= az <= 400.001 and -100.001 <= cl <= 100.001
                and 0 <= l < 2000 and 0 <= ns < 5000):
            raise ErreurFormat
        q, H = o + t, []
        for _ in range(ns):
            oa, oc, reste = self.antenne
            if q + oc + 4 > len(b):
                raise ErreurFormat
            a = struct.unpack_from("<3d", b, q + oa)
            c = self.i4(q + oc)
            if not (0 <= c < 5000 and -1e-6 <= a[0] <= 400.001
                    and abs(a[1]) <= 100.001 and 0 <= a[2] < 5000):
                raise ErreurFormat
            # l'antenne part de l'arrivée de la visée, sauf si l'octet est à 1
            if self.format >= 224:
                de = f if b[q] == 1 else v
            else:
                de = self.i4(q)
                if de not in self.st:
                    raise ErreurFormat
            H.append(a + (" ".join(self.txt(q + oc + 4, c).split()), de))
            q += oc + reste + c
        # avant la version 500, deux octets disent si l'azimut et la pente
        # ont été relevés à l'envers
        inv = (0, 0) if self.format >= 500 else (b[o + 65] & 1, b[o + 66] & 1)
        return dict(f=f, t=v, az=az, cl=cl, l=l, hab=H, inv=inv,
                    seance=self.i4(o + 9)), q

    def _cavites(self):
        b, st = self.b, self.st
        o, C = self.fin_stations, []
        dernier = o
        n = len(st)
        while o < len(b) - 90:
            N = self.i4(o)
            ok = False
            if 0 < N <= n * 3 and self.i4(o + 4) in st \
                    and self.i4(o + 8) in st \
                    and self.i4(o + 4) != self.i4(o + 8):
                try:
                    p, V = o + 4, []
                    for _ in range(N):
                        v, p = self._visee(p)
                        V.append(v)
                    if self.situe:
                        bon = sum(abs(np.linalg.norm(
                            self.X[v["f"]] - self.X[v["t"]]) - v["l"])
                            < max(3, .3 * v["l"]) for v in V)
                    else:
                        bon = N
                    if bon >= .7 * N and any(v["l"] > 0 for v in V):
                        C.append(dict(vis=V, deb=o))
                        o = dernier = p
                        ok = True
                except (ErreurFormat, struct.error):
                    pass
            if not ok:
                o += 1
                if o - dernier > 400000 and C:
                    break
        if not C:
            raise ErreurFormat("aucune visée trouvée dans ce fichier "
                               "TopoCalc'R.")
        tables = self._tables()
        premier = None
        m = re.search(rb"Version\d+([\x01-\x3c])\0\0\0", b[:200])
        if m:
            premier = self.txt(m.end(), m.group(1)[0]).strip()
        for i, c in enumerate(C):
            ids = {q for v in c["vis"] for q in (v["f"], v["t"])}
            hors = [q for q in ids if q not in self.fixes] or ids
            z = min(st[q]["deb"] for q in hors)
            # la médiane : une cavité peut partir d'une station d'une autre
            mi = sorted(st[q]["deb"] for q in hors)[len(hors) // 2]
            t = [t for t in tables if t["fin"] <= mi]
            c["seances"], c["nom"] = [], None
            if t and max((v["seance"] for v in c["vis"])) < len(
                    t[-1]["seances"]):
                c["seances"] = t[-1]["seances"]
                c["nom"] = self._nom_avant(t[-1]["deb"])
            if not c["nom"]:
                c["nom"] = self._nom_ancien(z)
            if not c["nom"] and i == 0:
                c["nom"] = premier
            c["nom"] = c["nom"] or st[c["vis"][0]["f"]]["nom"]
            c["F"] = np.array([v["f"] for v in c["vis"]])
            c["T"] = np.array([v["t"] for v in c["vis"]])
            v = self.X[c["T"], :2] - self.X[c["F"], :2]
            c["A"] = np.arctan2(v[:, 1], v[:, 0])
        self.cav = C
        self.fin_visees = dernier

    def _nom_ancien(self, z):
        """Nom de cavité : chaîne précédée de l'entier 1."""
        a = max([s["fin"] for s in self.st.values() if s["fin"] <= z] or [0])
        for q in range(max(a, 4), z - 8):
            m = self.i4(q)
            if 0 < m < 60 and self.i4(q - 4) == 1 and q + 4 + m <= z:
                s = self.b[q + 4:q + 4 + m]
                if all(ch >= 32 for ch in s) and re.search(
                        rb"[A-Za-z0-9]", s) and not s.startswith(b"Galerie"):
                    return s.decode("cp1252", "replace").strip()
        return None


# ── interprétation des mesures ──────────────────────────────────────────
def _direction(az, cl):
    q, z = math.radians(az), math.radians(cl)
    return np.array([math.cos(z) * math.sin(q), math.cos(z) * math.cos(q),
                     math.sin(z)])


SENS = ((0, 1), (180, -1), (180, 1), (0, -1))


def interpreter(cav, c, conv):
    """Unités, sens de visée et déclinaison, d'après les coordonnées.

    Les unités ne sont pas lues dans le fichier : pour chaque séance on
    retient celles qui redonnent les vecteurs entre stations.
    Rend {séance: (unité azimut, unité pente, déclinaison, source,
    rotation entre azimuts mesurés et coordonnées)}.
    """
    G = collections.defaultdict(list)
    for v in c["vis"]:
        G[v["seance"]].append(v)
    R = {}
    for g, L in G.items():
        s = c["seances"][g] if 0 <= g < len(c["seances"]) else None
        decl = s["decl"] if s else None
        if not cav.situe:
            gr = any(v["az"] > 360.5 for v in L)
            R[g] = (.9 if gr else 1, .9 if any(
                abs(v["cl"]) > 90.5 for v in L) else 1, decl, "fichier", 0.0)
            continue
        essais = []
        for ua in (1, .9):
            ec = []
            for v in L:
                d = cav.X[v["t"]] - cav.X[v["f"]]
                if math.hypot(d[0], d[1]) > 1.5:
                    ec.append(((math.degrees(math.atan2(d[0], d[1]))
                                - v["az"] * ua + 90) % 180 - 90,
                               math.hypot(d[0], d[1])))
            if not ec:
                essais.append((0.0, ua, None))
                continue
            med = float(np.median([e for e, _ in ec]))
            # avec ou sans convergence, à 1° près (les boucles sont
            # compensées, les coordonnées ne tombent pas juste)
            if decl is not None:
                e, attendu = min((float(np.median(
                    [abs(e - q) for e, _ in ec])), q)
                    for q in (decl - (conv or 0.0), decl))
                if e < 1.0:
                    med = attendu
            essais.append((float(np.median(
                [abs((e - med + 90) % 180 - 90) for e, _ in ec])), ua, med))
        # degrés par défaut ; grades si c'est franchement meilleur
        ea, ua, rot = essais[0]
        if essais[1][0] < .4 * ea - .02:
            ea, ua, rot = essais[1]
        ep = []
        for up in (1, .9):
            q = [abs(abs(math.degrees(math.asin(max(-1, min(1, (
                cav.X[v["t"]][2] - cav.X[v["f"]][2]) / v["l"])))))
                - abs(v["cl"]) * up) for v in L if v["l"] > 1.5]
            ep.append((float(np.median(q)) if q else 0.0, up))
        up = .9 if ep[1][0] < .4 * ep[0][0] - .02 else 1
        source = "fichier"
        if rot is None:
            d, rot = decl, (decl or 0.0) - (conv or 0.0)
        elif decl is not None and abs(rot - (decl - (conv or 0.0))) < .02:
            d = decl
        elif conv and abs(rot - (decl or 0.0)) < .02:
            # anciennes séances : TopoCalc'R n'a pas compté la convergence
            d, source = decl or None, "sans convergence"
        else:
            d, source = rot + (conv or 0.0), "coordonnées"
        R[g] = (ua, up, d, source, rot)
    return R


def _mesure(cav, v, ua, up, rot):
    """(azimut, pente) en degrés, de f vers t, et vrai si relu à l'envers."""
    a, p = v["az"] * ua, v["cl"] * up
    if not cav.situe:
        return ((a + 180 * v["inv"][0]) % 360, -p if v["inv"][1] else p,
                any(v["inv"]))
    d, best = cav.X[v["t"]] - cav.X[v["f"]], None
    for da, sk in SENS:
        e = float(np.linalg.norm(
            d - v["l"] * _direction(a + da + rot, p * sk)))
        if best is None or e < .5 * best[0] - .03:
            best = (e, (a + da) % 360, p * sk, da != 0 or sk < 0)
    return best[1:]


def _noms_uniques(cav, c):
    """Deux points distincts ne doivent pas porter le même nom."""
    r, pris = {}, {}
    for i in sorted({q for v in c["vis"] for q in (v["f"], v["t"])}):
        n = b = cav.st[i]["nom"] or "x"
        k = 1
        while n in pris and (not cav.situe or np.linalg.norm(
                cav.X[pris[n]] - cav.X[i]) > .5):
            k += 1
            n = "%s_bis%d" % (b, k)
        pris.setdefault(n, i)
        r[i] = n
    return r


def _points_fixes(cav):
    """Points connus, plus un par morceau qui n'en contient aucun."""
    if not cav.situe:
        return set()
    pere = {k: k for k in cav.st}

    def rac(i):
        while pere[i] != i:
            pere[i] = pere[pere[i]]
            i = pere[i]
        return i
    dedans, vus = set(), {}
    for n, c in enumerate(cav.cav):
        for v in c["vis"]:
            dedans |= {v["f"], v["t"]}
            pere[rac(v["f"])] = rac(v["t"])
        for i, nom in c["st"].items():
            pere[rac(i)] = rac(vus.setdefault((n, nom), i))
    for i, s in cav.st.items():
        if s["lien"] >= 0 and i in dedans and s["lien"] in dedans:
            pere[rac(i)] = rac(s["lien"])
    fx = []
    for i in cav.fixes:
        if i in dedans and all(np.linalg.norm(cav.X[i] - cav.X[j]) > .5
                               for j in fx):
            fx.append(i)
    fx = set(fx)
    faits = {rac(i) for i in fx}
    for i in sorted(dedans):
        if rac(i) not in faits:
            faits.add(rac(i))
            fx.add(i)
    return fx


def lire(chemin, dessins=True, **_):
    m = re.search(rb"Version(\d{2,3})", lire_octets(chemin)[:80])
    if m and int(m.group(1)) < 200:
        return lire_ancien(chemin)
    cav = Cav(chemin)
    r = Releve("TopoCalc'R (.cav, version %d)" % cav.format, chemin)
    conv = None
    if cav.situe and cav.cs:
        p = np.nanmedian(cav.X[:, :2], axis=0)
        conv = convergence(cav.cs, float(p[0]), float(p[1]))
        if conv is not None and abs(conv) > 8:
            r.avertir("Les coordonnées ne sont pas dans la zone de la "
                      "projection indiquée (%s)." % cav.projection)
            conv = None
    if cav.situe and conv is None:
        r.avertir("Projection « %s » non reconnue ou convergence non "
                  "calculée : positions écrites sans système (cs), azimuts "
                  "rapportés au quadrillage." % (cav.projection or "?"))
    if not cav.situe:
        r.avertir("Ce fichier ne contient pas de coordonnées calculées : "
                  "l'interprétation des azimuts n'a pas pu être contrôlée.")
    for c in cav.cav:
        c["st"] = _noms_uniques(cav, c)
    fixes = _points_fixes(cav)
    ecarts, estimes, sans, retournees = [], [], [], 0
    for n, c in enumerate(cav.cav):
        k = Cavite(c["nom"])
        r.cavites.append(k)
        S = c["st"]
        if cav.situe:
            if conv is not None:
                k.cs = cav.cs
            for i in sorted(set(S) & fixes):
                k.fixes.append((S[i],) + tuple(
                    float(q) for q in cav.X[i]) + (cav.st[i]["com"],))
        I = interpreter(cav, c, conv)
        seances = {}
        for v in c["vis"]:
            g = v["seance"]
            ua, up, decl, source, rot = I[g]
            if g not in seances:
                s = c["seances"][g] if 0 <= g < len(c["seances"]) else None
                q = seances[g] = Seance(
                    s["date"] if s else None, s["equipe"] if s else (), decl,
                    s["note"] if s else "")
                if source == "coordonnées":
                    q.notes.append("déclinaison déduite des coordonnées "
                                   "calculées par TopoCalc'R")
                    if s and s["decl"]:
                        estimes.append((c["nom"], s["decl"], decl))
                elif source == "sans convergence":
                    sans.append("%s (%s)" % (c["nom"], s["date"].strftime(
                        "%d/%m/%Y") if s and s["date"] else "sans date"))
                    if decl is None:
                        q.notes.append("pas de déclinaison dans le fichier")
                if ua != 1 or up != 1:
                    q.notes.append("relevé en grades, converti en degrés")
                k.seances.append(q)
            q = seances[g]
            v["unites"] = ua, up, rot if cav.situe else 0.0
            a, p, inv = _mesure(cav, v, ua, up, rot)
            if inv:
                retournees += 1
            f, t = S[v["f"]], S[v["t"]]
            dims = cav.st[v["t"]]["dims"]
            if cav.situe and v["l"] > .005:
                e = float(np.linalg.norm(
                    cav.X[v["t"]] - cav.X[v["f"]]
                    - v["l"] * _direction(a + rot, p)))
                ecarts.append((e, c["nom"], f, t))
            q.visees.append(Visee(
                f, t, v["l"], a, p,
                dims if any(dims) and min(dims) >= 0 else None,
                commentaire=cav.st[v["t"]]["com"],
                brut="visée inverse dans le .cav : %s %s" % (
                    ecrire(v["az"]), ecrire(v["cl"])) if inv else ""))
            for ha, hp, hl, com, i in v["hab"]:
                if hl > .005:
                    q.visees.append(Visee(
                        S.get(i, t), None, hl, ha * ua % 360, hp * up,
                        commentaire=com))
    # raccords entre cavités
    ou = {}
    for k, c in zip(r.cavites, cav.cav):
        for i in c["st"]:
            ou.setdefault(i, (k, c["st"][i]))
    faits = set()
    for i, s in cav.st.items():
        j = s["lien"]
        if j >= 0 and i in ou and j in ou and i != j:
            cle = frozenset((i, j))
            if cle not in faits and ou[i] != ou[j]:
                faits.add(cle)
                if ou[i][0] is ou[j][0]:
                    ou[i][0].egalites.append((ou[i][1], ou[j][1]))
                else:
                    r.egalites.append((ou[i], ou[j]))
    for k, c in zip(r.cavites, cav.cav):    # même station dans deux cavités
        for i, nom in c["st"].items():
            if ou[i][0] is not k:
                r.egalites.append((ou[i], (k, nom)))
    if ecarts:
        e = np.array([q[0] for q in ecarts])
        r.informer("Contrôle sur les coordonnées de TopoCalc'R : %d visées "
                   "sur %d redonnent le vecteur entre stations à moins de "
                   "5 cm." % (int((e < .05).sum()), len(e)))
        gros = sorted((q for q in ecarts if q[0] > 1.0),
                      key=lambda q: -q[0])
        if gros:
            r.avertir("%d visée(s) à plus de 1 m de leur position dans "
                      "TopoCalc'R (boucle compensée, saisie corrigée ou "
                      "unité mal comprise) : %s…" % (len(gros), " ; ".join(
                          "%s %s→%s %.1f m" % (n, a, b, q)
                          for q, n, a, b in gros[:4])))
    if estimes:
        r.avertir("%d séance(s) où la déclinaison du fichier n'explique pas "
                  "les coordonnées ; celle des coordonnées est retenue : "
                  "%s." % (len(estimes), " ; ".join(
                      "%s %.2f° → %.2f°" % q for q in estimes[:4])))
    if sans:
        r.avertir("%d séance(s) calculées par TopoCalc'R sans la convergence "
                  "des méridiens (%.2f°) : Therion la prendra en compte, le "
                  "dessin tournera donc un peu par rapport à l'original. %s"
                  % (len(sans), conv, " ; ".join(sans[:5])))
    if retournees:
        r.informer("%d visée(s) notées à l'envers dans le .cav, remises "
                   "dans le sens départ → arrivée." % retournees)
    if dessins and cav.format >= 500:
        from . import topocalcr_dessin as td
        td.preparer(cav, r)
    elif cav.format < 500:
        r.informer("Les dessins des versions antérieures à 500 ne sont pas "
                   "convertis : réenregistrez le fichier avec TopoCalc'R "
                   "3.06 pour les récupérer.")
    return r


# ── version 19 ──────────────────────────────────────────────────────────
def lire_ancien(chemin):
    """Versions 1x : visées enregistrées à la suite, avec leurs résultats."""
    b = lire_octets(chemin)
    i4 = lambda o: struct.unpack_from("<i", b, o)[0]
    m = re.search(rb"Version(\d{2,3})", b[:80])
    r = Releve("TopoCalc'R (.cav, version %s)" % m.group(1).decode(), chemin)

    def enreg(o):
        """Visée dont l'azimut est en o ; None si ce n'en est pas une."""
        if o < 12 or o + 156 > len(b):
            return None
        if i4(o - 8) != -1 or i4(o - 4) != 0:
            return None
        az, cl, l, lh = struct.unpack_from("<4d", b, o)
        if not (0 <= az <= 400 and abs(cl) <= 100 and 0 <= l < 1000
                and any(abs(lh - l * math.cos(math.radians(cl) * u)) < 1e-6
                        for u in (1, .9))):
            return None
        x = struct.unpack_from("<3d", b, o + 48)
        n = i4(o + 148)
        if not 0 < n < 60 or any(abs(q) > 1e8 for q in x):
            return None
        c = i4(o + 152 + n)
        if not 0 <= c < 3000:
            return None
        t = lambda p, k: b[p:p + k].decode("cp1252", "replace").strip()
        return dict(prec=i4(o - 12), az=az, cl=cl, l=l, x=np.array(x),
                    nom=t(o + 152, n), com=t(o + 156 + n, c),
                    fin=o + 156 + n + c)
    V, o = [], 0
    while o < len(b) - 156:
        e = enreg(o)
        if e:
            V.append(e)
            o = e["fin"]
        else:
            o += 1
    if not V:
        raise ErreurFormat("aucune visée trouvée dans ce fichier TopoCalc'R.")
    k = Cavite(os.path.splitext(os.path.basename(chemin))[0])
    r.cavites.append(k)
    date = decl = None
    p = 0
    for q in range(max(0, b.find(b"Altitudes")), len(b) - 40):
        d = struct.unpack_from("<d", b, q)[0]
        if 25000 < d < 60000 and d == int(d):
            date = ORIGINE + datetime.timedelta(int(d))
            break
    del p
    depart = None
    m = re.search(rb"([\x01-\x28])\0\0\0([\x21-\xff][\x20-\xff]*)"
                  rb"\0{8}\x02\0\0\0", b)
    if m and len(m.group(2)) == m.group(1)[0]:
        depart = m.group(2).decode("cp1252", "replace").strip()
    depart = depart or "entree"
    noms, pris = [], collections.Counter([depart])
    for v in V:
        pris[v["nom"]] += 1
        noms.append(v["nom"] if pris[v["nom"]] == 1 else "%s_bis%d" % (
            v["nom"], pris[v["nom"]]))
    X = [v["x"] for v in V]
    # unités : celles qui redonnent les coordonnées relatives
    essais = []
    for ua in (1, .9):
        for up in (1, .9):
            e = []
            for i, v in enumerate(V):
                a = np.zeros(3) if i == 0 else X[v["prec"]] \
                    if 0 <= v["prec"] < i else None
                if a is None or not v["l"]:
                    continue
                d = X[i] - a
                e.append(min(np.linalg.norm(d - v["l"] * _direction(
                    v["az"] * ua + da, v["cl"] * up * sk))
                    for da, sk in SENS))
            essais.append((float(np.median(e)) if e else 9.0, -ua, -up))
    _, ua, up = min(essais)
    ua, up = -ua, -up
    s = Seance(date=date, declinaison=decl)
    if ua != 1 or up != 1:
        s.notes.append("azimuts en %s et pentes en %s, convertis en degrés"
                       % tuple("grades" if u != 1 else "degrés"
                               for u in (ua, up)))
    k.seances.append(s)
    ecarts = []
    for i, v in enumerate(V):
        if i and not 0 <= v["prec"] < i:
            r.avertir("Visée vers %s : station de départ inconnue, ignorée."
                      % v["nom"])
            continue
        de = depart if i == 0 else noms[v["prec"]]
        d = X[i] - (np.zeros(3) if i == 0 else X[v["prec"]])
        best = None
        for da, sk in SENS:
            a, q = (v["az"] * ua + da) % 360, v["cl"] * up * sk
            e = float(np.linalg.norm(d - v["l"] * _direction(a, q)))
            if best is None or e < .5 * best[0] - .03:
                best = (e, a, q)
        ecarts.append(best[0])
        s.visees.append(Visee(de, noms[i], v["l"], best[1], best[2],
                              commentaire=v["com"]))
    k.entrees[depart] = k.titre
    e = np.array(ecarts)
    r.informer("Contrôle sur les coordonnées de TopoCalc'R : %d visées sur "
               "%d redonnent le vecteur entre stations à moins de 5 cm."
               % (int((e < .05).sum()), len(e)))
    r.informer("Ancien format : les dimensions des galeries, la déclinaison "
               "et le dessin ne sont pas relus.")
    return r
