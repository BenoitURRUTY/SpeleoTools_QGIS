# -*- coding: utf-8 -*-
"""Survex : fichiers source .svx.

La structure de surveys est conservée. Source : manuel de Survex, « Survex
data files ». Contrôlé en comparant les coordonnées à celles de `cavern`.
"""
import math
import os
import re

from .modele import (Cavite, ErreurFormat, Releve, Seance, Visee,
                     convergence, decoder, faire_date, lire_octets, nombre)

UNITES = {"metres": 1.0, "meters": 1.0, "metric": 1.0, "feet": 0.3048,
          "yards": 0.9144, "degs": 1.0, "degrees": 1.0, "grads": 0.9,
          "mils": 0.05625, "minutes": 1 / 60.0}
GRANDEURS = {"tape": "tape", "length": "tape", "compass": "compass",
             "bearing": "compass", "clino": "clino", "gradient": "clino",
             "backtape": "backtape", "backlength": "backtape",
             "backcompass": "backcompass", "backbearing": "backcompass",
             "backclino": "backclino", "backgradient": "backclino",
             "counter": "counter", "count": "counter", "depth": "depth",
             "declination": "declination", "left": "left", "right": "right",
             "up": "up", "ceiling": "up", "down": "down", "floor": "down",
             "dx": "dx", "easting": "dx", "dy": "dy", "northing": "dy",
             "dz": "dz", "altitude": "dz"}
LONGUEURS = {"tape", "backtape", "counter", "depth", "left", "right", "up",
             "down", "dx", "dy", "dz"}
LECTURES = dict(GRANDEURS, fromcount="fromcount", tocount="tocount",
                fromdepth="fromdepth", todepth="todepth",
                depthchange="depthchange", station="station",
                direction="direction", ignore="ignore",
                ignoreall="ignoreall", newline="newline")
LECTURES.update({"from": "from", "to": "to"})


class Etat:
    """Réglages valables dans un bloc *begin … *end."""

    def __init__(self, autre=None):
        a = autre
        self.unites = dict(a.unites) if a else {}
        self.calib = dict(a.calib) if a else {}
        self.style = a.style if a else "normal"
        self.ordre = a.ordre if a else ["from", "to", "tape", "compass",
                                        "clino"]
        self.casse = a.casse if a else "tolower"
        self.drapeaux = set(a.drapeaux) if a else set()
        self.date = a.date if a else None
        self.equipe = list(a.equipe) if a else []
        self.decl = a.decl if a else None
        self.cs = a.cs if a else None
        self.anonymes = dict(a.anonymes) if a else {}
        self.seance = None


class Lecteur:
    def __init__(self, chemin):
        self.r = Releve("Survex (.svx)", chemin)
        self.racine = Cavite(os.path.splitext(os.path.basename(chemin))[0])
        self.pile = [(self.racine, None, Etat())]
        self.ignorees = {}
        self.compteur = 0
        self.tampon = None
        self.fichiers = 0

    @property
    def cavite(self):
        return self.pile[-1][0]

    @property
    def etat(self):
        return self.pile[-1][2]

    # ── noms ────────────────────────────────────────────────────────
    def casse(self, t):
        c = self.etat.casse
        return t.lower() if c == "tolower" else (
            t.upper() if c == "toupper" else t)

    def station(self, t):
        """« a.b.1 » → « 1@b.a », la notation de Therion."""
        t = self.casse(t).lstrip("\\")
        *chemin, st = t.split(".")
        return st + ("@" + ".".join(reversed(chemin)) if chemin else "")

    def anonyme(self, t):
        a = self.etat.anonymes.get(t, t)
        return a in (".", "..", "...", "-") or set(a) == {"."}

    # ── valeurs ─────────────────────────────────────────────────────
    def valeur(self, quoi, texte):
        v = nombre(texte.strip("()"))
        if v is None:
            return None
        e = self.etat
        v *= e.unites.get(quoi, 1.0)
        zero, echelle = e.calib.get(quoi, (0.0, 1.0))
        return (v - zero) * echelle

    def pente(self, quoi, texte):
        t = texte.upper().strip("()")
        if t in ("UP", "U", "+V"):
            return 90.0
        if t in ("DOWN", "D", "-V"):
            return -90.0
        if t in ("LEVEL", "H"):
            return 0.0
        if self.etat.unites.get(quoi) == "percent":
            v = nombre(texte.strip("()"))
            return None if v is None else math.degrees(math.atan(v / 100.0))
        return self.valeur(quoi, texte)

    # ── lecture ─────────────────────────────────────────────────────
    def fichier(self, chemin, profondeur=0):
        if profondeur > 30:
            raise ErreurFormat("*include trop imbriqués.")
        self.fichiers += 1
        for n, l in enumerate(decoder(lire_octets(chemin)).split("\n"), 1):
            l = l.split(";", 1)[0].strip()
            if not l:
                self.tampon = None
                continue
            if l.startswith("*"):
                self.commande(l[1:].strip(), chemin, profondeur)
            else:
                self.donnees(l, chemin, n)

    def commande(self, l, chemin, profondeur):
        mots = [a or b for a, b in re.findall(r'"([^"]*)"|(\S+)', l)]
        if not mots:
            return
        c, a, e = mots[0].lower(), mots[1:], self.etat
        if c == "begin":
            nom = self.casse(a[0]) if a else None
            cav = self.cavite
            if nom:
                for q in nom.lstrip("\\").split("."):
                    s = next((x for x in cav.sous if x.nom == q), None)
                    if s is None:
                        s = Cavite(q)
                        cav.sous.append(s)
                    cav = s
            self.pile.append((cav, nom, Etat(e)))
        elif c == "end":
            if len(self.pile) > 1:
                self.pile.pop()
        elif c == "include":
            p = self.trouver(os.path.dirname(chemin), " ".join(a))
            if p is None:
                self.r.avertir("*include « %s » introuvable." % " ".join(a))
                return
            etat = Etat(e)
            self.pile.append((self.cavite, None, etat))
            self.fichier(p, profondeur + 1)
            self.pile.pop()
        elif c == "data":
            self.data(a)
        elif c in ("units", "calibrate"):
            self.reglage(c, a)
        elif c == "flags":
            non = False
            for q in a:
                q = q.lower()
                if q == "not":
                    non = True
                    continue
                (e.drapeaux.discard if non else e.drapeaux.add)(q)
                non = False
        elif c == "date":
            m = [q for q in a if re.match(r"^\d{4}", q)]
            d = re.findall(r"\d+", m[0].split("-")[0]) if m else []
            e.date = faire_date(*(d + ["1", "1"])[:3]) if d else None
            if d and len(d) < 3:
                self.r.informer("Dates incomplètes (année seule ou mois) : "
                                "ramenées au premier jour.")
            e.seance = None
        elif c == "team":
            e.equipe.append(a[0] if a else "")
            e.seance = None
        elif c == "declination":
            if a and a[0].lower() == "auto":
                e.decl = None
                self.r.informer("*declination auto : laissée à Therion, qui "
                                "la calcule d'après la date.")
            elif a:
                u = UNITES.get(a[1].lower(), 1.0) if len(a) > 1 else 1.0
                e.decl = (nombre(a[0]) or 0.0) * u
            e.seance = None
        elif c == "cs":
            if a and a[0].lower() != "out":
                e.cs = self.systeme(" ".join(a))
        elif c == "fix":
            if a and a[1:2] and a[1].lower() == "reference":
                a.pop(1)
            v = [nombre(q) for q in a[1:4]]
            if not a:
                return
            if len(v) < 3 or None in v:
                v = [0.0, 0.0, 0.0]
            k = self.cavite
            if k.cs is None:
                k.cs = e.cs
            elif k.cs != e.cs and e.cs:
                self.r.avertir("Plusieurs *cs dans « %s » : un seul est "
                               "gardé." % k.nom)
            k.fixes.append((self.station(a[0]),) + tuple(v) + ("",))
        elif c == "equate":
            s = [self.station(q) for q in a]
            self.cavite.egalites += [(s[0], q) for q in s[1:]]
        elif c == "entrance" and a:
            self.cavite.entrees[self.station(a[0])] = ""
        elif c == "title" and a:
            if self.cavite.titre == self.cavite.nom:
                self.cavite.titre = " ".join(a)
        elif c == "case" and a:
            e.casse = a[0].lower()
        elif c == "alias" and len(a) >= 3 and a[0].lower() == "station":
            e.anonymes[a[1]] = a[2]
        elif c not in ("export", "sd", "copyright", "instrument", "infer",
                       "ref", "require", "solve", "set", "truncate",
                       "prefix"):
            self.ignorees[c] = self.ignorees.get(c, 0) + 1
        elif c in ("set", "prefix"):
            self.r.avertir("Commande *%s non prise en compte : contrôlez les "
                           "noms de stations." % c)

    @staticmethod
    def trouver(dossier, nom):
        nom = nom.replace("\\", "/")
        for n in (nom, nom + ".svx"):
            p = os.path.join(dossier, n)
            if os.path.isfile(p):
                return p
            d = os.path.dirname(p) or "."
            if os.path.isdir(d):
                for f in os.listdir(d):
                    if f.lower() == os.path.basename(p).lower():
                        return os.path.join(d, f)
        return None

    def systeme(self, t):
        t = t.strip().strip('"')
        m = re.match(r"^(EPSG|ESRI):\d+$", t, re.I)
        if m:
            return t.upper()
        m = re.match(r"^UTM(\d+)([NS]?)$", t, re.I)
        if m:
            return "UTM%s%s" % (m.group(1), m.group(2).upper())
        if t.lower() == "long-lat":
            return "long-lat"
        if t.lower() == "lat-long":
            return "lat-long"
        self.r.avertir("*cs « %s » non repris." % t)
        return None

    def reglage(self, c, a):
        e = self.etat
        if a and a[0].lower() == "default":
            (e.unites if c == "units" else e.calib).clear()
            if c == "calibrate":
                e.decl = 0.0        # `cavern` y compris la déclinaison
            e.seance = None
            return
        quoi = []
        while a and a[0].lower() in GRANDEURS:
            quoi.append(GRANDEURS[a.pop(0).lower()])
        if c == "units":
            f, u = 1.0, a[-1].lower() if a else ""
            if len(a) > 1:
                f = nombre(a[0]) or 1.0
            f = "percent" if u == "percent" else f * UNITES.get(u, 1.0)
            for q in quoi:
                e.unites[q] = f
        else:
            z = nombre(a[0]) or 0.0 if a else 0.0
            u = None
            k = 1
            if len(a) > 1 and a[1].lower() in UNITES:
                u, k = UNITES[a[1].lower()], 2
            s = nombre(a[k]) if len(a) > k else 1.0
            for q in quoi:
                if q == "declination":
                    e.decl = -z * (1.0 if u is None else u)
                    e.seance = None
                else:
                    # sans unité, le zéro est dans celle des lectures
                    k = e.unites.get(q, 1.0) if u is None else u
                    e.calib[q] = (z * (1.0 if k == "percent" else k),
                                  s or 1.0)

    def data(self, a):
        e = self.etat
        self.tampon = None
        if not a or a[0].lower() == "ignore":
            e.style = "ignore"
            return
        s = a[0].lower()
        if s == "default":
            e.style, e.ordre = "normal", ["from", "to", "tape", "compass",
                                          "clino"]
            return
        e.style = s
        ordre = []
        for q in a[1:]:
            k = LECTURES.get(q.lower())
            if k is None:
                self.r.avertir("Lecture « %s » inconnue dans *data %s."
                               % (q, s))
                k = "ignore"
            ordre.append(k)
        e.ordre = ordre

    def seance(self):
        e = self.etat
        if e.seance is None:
            e.seance = Seance(e.date, e.equipe, e.decl,
                              nord="quadrillage" if e.style == "cartesian"
                              else "magnetique")
            e.seance.cartesien = e.style == "cartesian"
            self.cavite.seances.append(e.seance)
        elif e.seance.cartesien != (e.style == "cartesian"):
            e.seance = None
            return self.seance()
        return e.seance

    def donnees(self, l, chemin, n):
        e = self.etat
        if e.style == "ignore":
            return
        t = l.split()
        ordre = e.ordre
        if "newline" in ordre:      # données entrelacées
            i = ordre.index("newline")
            if self.tampon is None or self.tampon[0] == "mesures":
                v = dict(zip(ordre[:i], t))
                if self.tampon is not None:
                    prec, mes = self.tampon[1:]
                    d = dict(mes)
                    d["from"], d["to"] = prec["station"], v.get("station")
                    for k in ("depth", "counter"):
                        if k in prec and k in v:
                            d["from" + k.replace("er", "")] = prec[k]
                            d["to" + k.replace("er", "")] = v[k]
                    self.visee(d, chemin, n)
                self.tampon = ("station", v)
            else:
                self.tampon = ("mesures", self.tampon[1],
                               dict(zip(ordre[i + 1:], t)))
            return
        d = dict(zip([k for k in ordre if k != "ignoreall"], t))
        if e.style == "passage":
            if "station" in d:
                dims = [self.valeur(k, d[k]) if k in d else None
                        for k in ("left", "right", "up", "down")]
                st = self.station(d["station"])
                self.seance().visees.append(
                    Visee(st, st, 0.0, 0.0, 0.0, tuple(dims)))
            return
        self.visee(d, chemin, n)

    def visee(self, d, chemin, n):
        e = self.etat
        de, vers = d.get("from"), d.get("to")
        if de is None or vers is None:
            self.r.avertir("%s ligne %d non comprise."
                           % (os.path.basename(chemin), n))
            return
        inverse = self.anonyme(de)
        if inverse:
            de, vers = vers, None
        elif self.anonyme(vers):
            vers = None
        de = self.station(de)
        vers = None if vers is None else self.station(vers)
        s = self.seance()
        opt = dict(surface="surface" in e.drapeaux,
                   double="duplicate" in e.drapeaux)
        if "splay" in e.drapeaux and vers is not None:
            vers = None
        if e.style == "nosurvey":
            self.r.avertir("Liaisons sans mesure (*data nosurvey) non "
                           "reprises.")
            return
        if e.style == "cartesian":
            v = [self.valeur(k, d.get(k, "0")) or 0.0
                 for k in ("dx", "dy", "dz")]
            h = math.hypot(v[0], v[1])
            lg = math.hypot(h, v[2])
            az, cl = math.degrees(math.atan2(v[0], v[1])), math.degrees(
                math.atan2(v[2], h))
        else:
            lg = None
            if "tape" in d or "backtape" in d:
                lg = self.valeur("tape", d.get("tape", "-"))
                b = self.valeur("backtape", d.get("backtape", "-"))
                if b is not None:
                    lg = b if lg is None else (lg + b) / 2
            elif "fromcount" in d and "tocount" in d:
                lg = abs((nombre(d["tocount"]) or 0)
                         - (nombre(d["fromcount"]) or 0))
                z, k = e.calib.get("counter", (0.0, 1.0))
                lg = lg * e.unites.get("counter", 1.0) * k
            if lg is None:
                self.r.avertir("%s ligne %d : longueur illisible."
                               % (os.path.basename(chemin), n))
                return
            cl = self.pente("clino", d.get("clino", "-"))
            bc = self.pente("backclino", d.get("backclino", "-"))
            cl = [q for q in (cl, None if bc is None else -bc)
                  if q is not None]
            cl = sum(cl) / len(cl) if cl else None
            if e.style in ("diving", "cylpolar"):
                fd, td = (self.valeur("depth", d.get(k, "-"))
                          for k in ("fromdepth", "todepth"))
                dz = self.valeur("depth", d.get("depthchange", "-"))
                if fd is not None and td is not None:
                    dz = td - fd        # comme `cavern`
                dz = dz or 0.0
                if e.style == "cylpolar":
                    cl = math.degrees(math.atan2(dz, lg))
                    lg = math.hypot(lg, dz)
                else:
                    cl = math.degrees(math.asin(
                        max(-1, min(1, dz / lg)))) if lg else 0.0
            az = self.valeur("compass", d.get("compass", "-"))
            ba = self.valeur("backcompass", d.get("backcompass", "-"))
            if ba is not None:
                ba += 180.0
                az = ba if az is None else az + (
                    (ba - az + 180.0) % 360.0 - 180.0) / 2.0
            if d.get("direction", "F").upper().startswith("B"):
                az = None if az is None else az + 180.0
                cl = None if cl is None else -cl
            if az is None:
                az = 0.0
                if cl is None or abs(cl) < 89.9:
                    self.r.avertir("%s ligne %d : azimut absent, mis à 0."
                                   % (os.path.basename(chemin), n))
        cl = cl or 0.0
        if inverse:
            az, cl = az + 180.0, -cl
        s.visees.append(Visee(de, vers, lg, az % 360.0, cl, ligne=n, **opt))


def _convergence(r):
    """Survex n'applique la convergence des méridiens qu'avec « auto ».

    Une déclinaison écrite en clair y est donc rapportée au quadrillage. Le
    modèle (et Therion) la veulent rapportée au nord géographique.
    """
    cs = next(((k.cs,) + k.fixes[0][1:3] for k in r.toutes()
               if k.cs and k.fixes), None)
    conv = convergence(*cs) if cs else None
    if not conv:
        return
    n = 0
    for k in r.toutes():
        for s in k.seances:
            if s.declinaison is not None and s.nord == "magnetique":
                s.declinaison += conv
                n += 1
    if n:
        r.informer("Survex rapporte une déclinaison écrite en clair au "
                   "quadrillage : la convergence (%.2f°) y est ajoutée, "
                   "Therion la retranche." % conv)


def lire(chemin, **_):
    L = Lecteur(chemin)
    L.fichier(chemin)
    r = L.r
    # un fichier qui ne contient qu'un *begin : c'est lui, la cavité
    c = L.racine
    while len(c.sous) == 1 and not (c.seances or c.egalites or c.fixes):
        c.sous[0].cs = c.sous[0].cs or c.cs
        c = c.sous[0]
    r.cavites.append(c)
    if not any(True for k in r.toutes() for _ in k.visees()):
        raise ErreurFormat("aucune visée dans ce fichier Survex.")
    for k, n in sorted(L.ignorees.items()):
        r.avertir("Commande *%s non prise en compte (%d fois)." % (k, n))
    _convergence(r)
    if L.fichiers > 1:
        r.informer("%d fichiers lus par *include." % L.fichiers)
    return r
