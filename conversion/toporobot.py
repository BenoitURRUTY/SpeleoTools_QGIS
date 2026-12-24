# -*- coding: utf-8 -*-
"""Toporobot (.Text, .Tab) et GHTopo (.gtx).

Sources : manuel du Groupe Toporobot-France (B. Lismonde, 1998) et importateur
Toporobot de F. Hof pour les colonnes et les unités ; sources de GHTopo
(J.-P. Cassou) pour le .gtx et les codes de clinomètre.

Dans Toporobot, la visée de la ligne `i` va de la station i-1 à la station i
d'une série ; la station 0 et la dernière peuvent être des stations d'autres
séries, auxquelles la série se raccorde.
"""
import math
import os
import re
import xml.etree.ElementTree as ET

from .modele import (Cavite, ErreurFormat, Releve, Seance, Visee, decoder,
                     faire_date, lignes, lire_octets, nombre)

# débuts et fins (0-based) des colonnes du format Text
ENTETE = ((1, 6), (7, 12), (12, 16), (16, 20), (20, 24))
MESURES = ((25, 32), (33, 40), (41, 48), (49, 56), (57, 64), (65, 72),
           (73, 80))


class Code:
    """Unités et corrections communes à un groupe de visées."""

    def __init__(self, az=360.0, pente=360.0, facteur=1.0):
        self.az, self.pente, self.facteur = az, pente, facteur

    def longueur(self, v):
        # le dernier chiffre de l'unité d'azimut donne celle des longueurs :
        # 360 et 400 en mètres, 357-358 et 397-398 en pieds
        if int(round(self.az)) % 10 in (7, 8):
            v *= 0.3048
        return v * self.facteur

    def azimut(self, v):
        u = self.az
        if 390 < u <= 400:
            return v * 0.9
        if 380 < u <= 390:
            return v * 0.9 + 180.0
        if 340 < u <= 350:
            return v + 180.0
        return v

    def inclinaison(self, v, longueur):
        u = int(round(self.pente))
        if u == 380:
            if not longueur:
                return 0.0
            return math.degrees(math.asin(max(-1, min(1, v / longueur))))
        if u == 370:
            return math.degrees(math.atan(v / 100.0))
        if u == 401:
            return 90.0 - v * 0.9
        if u == 361:
            return 90.0 - v
        if u == 399:
            return v * 0.9 - 90.0
        if u == 359:
            return v - 90.0
        if u == 400:
            return v * 0.9
        if u == 390:
            return -v * 0.9
        if u == 350:
            return -v
        return v


class Reseau:
    """Assemble séries, codes et séances, communs aux trois formats."""

    def __init__(self, format_, source):
        self.r = Releve(format_, source)
        self.c = Cavite(os.path.splitext(os.path.basename(source))[0])
        self.r.cavites.append(self.c)
        self.codes, self.expes, self.series = {}, {}, {}
        self.entrees = {}
        self.inconnues = set()

    def serie(self, n):
        return self.series.setdefault(n, dict(
            nom="", debut=None, fin=None, stations=[], n=None))

    def finir(self, nord):
        c, alias = self.c, {}
        for n, s in self.series.items():
            idx = [q[0] for q in s["stations"]]
            if not idx:
                continue
            dernier = max(idx)
            if s["debut"] and s["debut"] != (n, 0):
                alias[(n, 0)] = s["debut"]
            if s["fin"] and s["fin"] != (n, dernier) and s["fin"][0] in \
                    self.series and s["fin"] != (0, 0):
                alias[(n, dernier)] = s["fin"]

        def nom(cle):
            vus = set()
            while cle in alias and cle not in vus:
                vus.add(cle)
                cle = alias[cle]
            return "%d.%d" % cle

        seances = {}
        for n in sorted(self.series):
            s = self.series[n]
            precedent = None
            for st, code, expe, v, dims, com, antennes in s["stations"]:
                cle = (expe, n)
                if cle not in seances:
                    e = self.expes.get(expe)
                    if e is None:
                        e = dict(date=None, equipe=[], decl=None)
                    q = seances[cle] = Seance(
                        e["date"], e["equipe"], e["decl"],
                        "série %d%s" % (n, " : " + s["nom"]
                                        if s["nom"] else ""), nord)
                    c.seances.append(q)
                q = seances[cle]
                k = self.codes.get(code) or Code()
                lg = k.longueur(v[0]) if v else 0.0
                d = [None if x is None else k.facteur * x * (
                    0.3048 if int(round(k.az)) % 10 in (7, 8) else 1.0)
                    for x in dims]
                if precedent is not None and v:
                    q.visees.append(Visee(
                        nom((n, precedent)), nom((n, st)), lg,
                        k.azimut(v[1]) % 360.0,
                        k.inclinaison(v[2], v[0]), tuple(d),
                        commentaire=com))
                elif any(d):
                    q.visees.append(Visee(nom((n, st)), nom((n, st)), 0.0,
                                          0.0, 0.0, tuple(d)))
                for l, a, p in antennes:
                    q.visees.append(Visee(
                        nom((n, st)), None, k.longueur(l),
                        k.azimut(a) % 360.0, k.inclinaison(p, l)))
                precedent = st
        for i, e in sorted(self.entrees.items()):
            if e.get("ref") is None:
                continue
            st = nom(e["ref"])
            c.entrees[st] = e.get("nom") or "entrée %d" % i
            if e.get("xyz") and any(e["xyz"][:2]):
                c.fixes.append((st,) + tuple(e["xyz"]) + (e.get("nom", ""),))
        if not any(True for _ in c.visees()):
            raise ErreurFormat("aucune visée dans ce fichier.")
        return self.r


def _champs(ligne, onglets):
    if onglets:
        t = ligne.split("\t")
        return [q.strip() for q in t[:5]], [q.strip() for q in t[5:]]
    a = [ligne[i:j].strip() for i, j in ENTETE]
    return a, [ligne[i:j].strip() for i, j in MESURES]


def lire(chemin, **_):
    b = lire_octets(chemin)
    # Toporobot est un logiciel Macintosh : l'encodage par défaut est le sien
    texte = decoder(b, "mac_roman")
    L = [l for l in lignes(texte) if l.strip()]
    onglets = sum("\t" in l for l in L) > len(L) / 2
    if not any(re.match(r"^\s*-[15]\s", l) for l in L):
        raise ErreurFormat("ce n'est pas un fichier Toporobot : pas de "
                           "lignes de code (-1) ou d'entrée (-5).")
    R = Reseau("Toporobot (.Tab)" if onglets else "Toporobot (.Text)",
               chemin)
    dernier = None
    for l in L:
        if l.startswith("("):
            if dernier is not None:
                dernier[5] = (dernier[5] + " " + l.strip("() \t")).strip()
            continue
        if l.lstrip().startswith("#"):
            continue
        a, v = _champs(l, onglets)
        try:
            serie, st = int(a[0]), int(a[1])
            code, expe = int(a[2] or 1), int(a[4] or 1)
        except (ValueError, IndexError):
            continue
        libre = (" ".join(v) if onglets else l[25:]).strip()
        mots = libre.split() if not onglets else v
        dernier = None
        if serie == -6:
            R.entrees.setdefault(st, {})["nom"] = libre
        elif serie == -5:
            n = [nombre(q) for q in (mots if onglets else l[24:].split())]
            n = [q for q in n if q is not None]
            if len(n) >= 3:
                e = R.entrees.setdefault(st, {})
                e["xyz"] = n[:3]
                e["ref"] = (int(n[3]), int(n[4])) if len(n) >= 5 else (1, 0)
        elif serie == -2:
            brut = mots[0] if mots else ""
            d = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{2,4})$", brut) or \
                re.match(r"^(\d{2})(\d{2})(\d{4}|\d{2})$", brut)
            if onglets:
                noms, fin = v[1:3], v[3:]
            else:
                noms, fin = [l[35:48], l[49:62]], l[62:].split()
            n = [nombre(q) for q in fin]
            n = [q for q in n if q is not None]
            R.expes[st] = dict(
                date=faire_date(d.group(3), d.group(2), d.group(1))
                if d else None,
                equipe=[q.strip() for q in noms if q.strip()],
                decl=n[1] if len(n) > 1 else None,
                auto=bool(n and n[0] == 1))
        elif serie == -1:
            n = [nombre(q) for q in v]
            if len(n) >= 2 and n[0] and n[1]:
                R.codes[st] = Code(n[0], n[1])
        elif serie > 0 and st == -2:
            R.serie(serie)["nom"] = libre
        elif serie > 0 and st == -1:
            n = [int(nombre(q)) for q in (
                v if onglets else l[24:].split())
                if nombre(q) is not None]
            if len(n) >= 4:
                s = R.serie(serie)
                s["debut"], s["fin"] = (n[0], n[1]), (n[2], n[3])
        elif serie > 0 and st >= 0:
            n = [nombre(q) for q in v[:7]] + [None] * 7
            if n[0] is None:
                continue
            com = " ".join(v[7:]).strip() if onglets else l[80:].strip()
            antennes = []
            q = [st, code, expe, (n[0], n[1] or 0.0, n[2] or 0.0),
                 tuple(n[3:7]), com, antennes]
            if code not in R.codes:
                R.inconnues.add(code)
            R.serie(serie)["stations"].append(q)
            dernier = q
    if R.inconnues:
        R.r.avertir("Codes de mesure absents du fichier (%s) : degrés et "
                    "mètres supposés." % ", ".join(
                        str(q) for q in sorted(R.inconnues)))
    if any(e.get("auto") for e in R.expes.values()):
        R.r.avertir("Déclinaison « automatique » de Toporobot : elle n'est "
                    "définie que pour la Suisse. Vérifiez les lignes "
                    "« declination ».")
        for e in R.expes.values():
            if e["auto"] and not e["decl"]:
                e["decl"] = None
    r = R.finir("quadrillage" if any(
        e["decl"] for e in R.expes.values()) else "magnetique")
    if any(e["decl"] for e in R.expes.values()):
        r.informer("Dans Toporobot, la déclinaison se compte depuis le nord "
                   "du quadrillage : la convergence des méridiens s'y "
                   "ajoute dès que le système de coordonnées est connu.")
    if R.c.fixes:
        r.avertir("Toporobot n'indique pas le système de coordonnées des "
                  "entrées : ajoutez la ligne « cs » qui convient au-dessus "
                  "des « fix ».")
    return r


# ── GHTopo ──────────────────────────────────────────────────────────────
def lire_gtx(chemin, **_):
    try:
        racine = ET.fromstring(lire_octets(chemin))
    except ET.ParseError as e:
        raise ErreurFormat("fichier .gtx illisible : %s" % e)
    series = list(racine.iter("Serie"))
    if not series:
        raise ErreurFormat("ce n'est pas un fichier GHTopo : aucune série.")
    R = Reseau("GHTopo (.gtx)", chemin)
    g = next(racine.iter("Cavite"), None)
    if g is not None:
        if g.get("FolderName"):
            R.c.nom = R.c.titre = g.get("FolderName")
        epsg = nombre(g.get("CoordsSystemEPSG"))
        if epsg:
            R.c.cs = "EPSG:%d" % epsg

    def ent(e, k, defaut=0):
        v = nombre(e.get(k))
        return defaut if v is None else int(v)

    for e in racine.iter("Entrance"):
        R.entrees[ent(e, "Numero")] = dict(
            nom=e.get("Name", ""), ref=(ent(e, "RefSerie", 1),
                                        ent(e, "RefPoint")),
            xyz=[nombre(e.get(k)) or 0.0 for k in "XYZ"])
    for e in racine.iter("Code"):
        if e.get("CompassUnit"):
            R.codes[ent(e, "Numero")] = Code(
                nombre(e.get("CompassUnit")) or 360.0,
                nombre(e.get("ClinoUnit")) or 360.0,
                nombre(e.get("FactLong")) or 1.0)
    for e in racine.iter("Trip"):
        if e.get("Numero") is None:
            continue
        d = re.findall(r"\d+", e.get("Date", ""))
        date = None
        if len(d) >= 3:
            date = faire_date(*d[:3]) if len(d[0]) == 4 else faire_date(
                d[2], d[1], d[0])
        R.expes[ent(e, "Numero")] = dict(
            date=date, equipe=[e.get("Surveyor1", ""),
                               e.get("Surveyor2", "")],
            decl=nombre(e.get("Declination")))
    for e in series:
        n = ent(e, "Numero")
        if n <= 0:
            continue
        s = R.serie(n)
        s["nom"] = e.get("Name", "")
        s["debut"] = (ent(e, "SerDep"), ent(e, "PtDep"))
        s["fin"] = (ent(e, "SerArr"), ent(e, "PtArr"))
        tirs = list(e.iter("Shot"))
        # la première ligne est la station 0 quand sa longueur est nulle
        nulle = tirs and not (nombre(tirs[0].get("Length")) or 0) > 0.005
        if not nulle:
            s["stations"].append([0, 1, 1, (0.0, 0.0, 0.0), (None,) * 4, "",
                                  []])
        for i, t in enumerate(tirs, 0 if nulle else 1):
            s["stations"].append([
                i, ent(t, "Code", 1), ent(t, "Trip", 1),
                tuple(nombre(t.get(k)) or 0.0
                      for k in ("Length", "Az", "Incl")),
                tuple(nombre(t.get(k))
                      for k in ("Left", "Right", "Up", "Down")),
                t.get("Comments", ""), []])
    for a in racine.iter("AntennaShot"):
        s = R.series.get(ent(a, "SerDep"))
        for q in (s["stations"] if s else []):
            if q[0] == ent(a, "PtDep"):
                q[6].append(tuple(nombre(a.get(k)) or 0.0
                                  for k in ("Length", "Az", "Incl")))
                break
    r = R.finir("magnetique")
    r.avertir("Lecture du .gtx écrite d'après les sources de GHTopo, jamais "
              "contrôlée sur un vrai fichier : comparez le développement et "
              "la profondeur avec ceux de GHTopo.")
    return r
