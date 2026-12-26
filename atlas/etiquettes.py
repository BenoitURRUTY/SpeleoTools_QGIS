# -*- coding: utf-8 -*-
"""Trier les noms d'un dessin, puis les placer sans qu'ils se chevauchent."""
import math
import re
import unicodedata

import numpy as np
from qgis.core import QgsGeometry, QgsPointXY
from qgis.PyQt import QtGui

from .papier import ENCRE, PT, ROUGE, Qt

NOM = (.10, .16, .36)
#: genre : corps, couleur, italique, gras
STYLES = {"cavite": (9.2, ENCRE, False, True), "galerie": (7.1, NOM, True, False),
          "nom": (6.8, NOM, False, False), "puits_nomme": (6.3, NOM, False, False),
          "puits": (5.6, (.25, .25, .27), False, False),
          "cote": (5.6, ROUGE, False, False),
          "note": (5.4, (.36, .34, .32), True, False)}
#: du plus important au moins important : c'est l'ordre de placement
PRIORITE = ["cavite", "nom", "galerie", "puits_nomme", "cote", "note", "puits"]
#: mots seuls qui ne nomment rien : ni sur un plan d'ensemble, ni à l'index
BANALS = {"puits", "salle", "trou", "boyau", "méandre", "faille", "amont",
          "aval", "galerie", "col", "siphon", "lac", "cheminée", "ressaut",
          "entrée", "sortie", "puits remontant", "passage bas", "fossile",
          "fossiles", "galerie fossile", "méandre actif", "éboulis", "trémie",
          "étroiture", "blocs", "argile", "sable", "pit", "chimney", "imp",
          "impénétrable", "étroit", "remontée", "bivouac", "voûte mouillante"}


def _plat(t):
    t = unicodedata.normalize("NFD", t.lower())
    return re.sub(r"[^a-z0-9 ]", "", t).strip()


BANALS = {_plat(t) for t in BANALS}

_GALERIE = re.compile(r"(?i)galerie|m[ée]andre|r[ée]seau|collecteur|rivi[èe]re"
                      r"|canyon|affluent|branche|boyau|passage|faille|gallery"
                      r"|passage|river")
_NOTE = re.compile(r"(?i)imp\.?$|[ée]tr\.|temp\.|étroit|^aval$|^amont$|tr[ée]mie"
                   r"|bouché|bouchon|obstru|désob|erreur|jonction|courant d")


def nettoyer(t):
    """Retire la mise en forme de Therion et met la typographie française."""
    t = re.sub(r"\s*<br>\s*", "\n", t)
    t = re.sub(r"<[^<>]{1,14}>", "", t)
    t = t.replace("«", "« ").replace("»", " »").replace("\\\"", "\"")
    t = re.sub(r"(^|\s)'([^'\n]+)'(?=\s|$)", r"\1« \2 »", t).replace("'", "’")
    return "\n".join(re.sub(r"\s+", " ", x).strip()
                     for x in t.split("\n")).strip()


def genre(t, brut=""):
    if "<bf>" in brut:
        return "cavite"
    s = t.replace("\n", " ")
    if re.fullmatch(r"[-~+ ]*\d{2,4}( ?m)?", s):
        return "cote"
    if re.match(r"^(PR|[PREC]) ?[\d>]", s):
        return "puits" if len(s) < 12 else "puits_nomme"
    if _NOTE.search(s) and not re.search("Lac|Siphon (Sud|de|des|du)", s):
        return "note"
    return "galerie" if _GALERIE.search(s) else "nom"


def _hauteur(v):
    """'-15 m' : P15 ; '+5' : E5 ; '3' : R3."""
    m = re.match(r"\s*([-+]?)\s*(\d+(?:[.,]\d+)?)\s*(m|ft)?\s*(\??)\s*$", v)
    if not m:
        return ""
    n = m[2].rstrip("0").rstrip(".") if "." in m[2] else m[2]
    return {"-": "P", "+": "E", "": "R"}[m[1]] + n + m[4]


def important(e):
    """Vaut la peine d'être sur le plan d'ensemble et à l'index."""
    if e["genre"] in ("cavite", "nom", "galerie"):
        t = _plat(e["t"].replace("\n", " "))
        return t not in BANALS and len(t) > 2
    m = re.match(r"[PE] ?(\d+)", e["t"])
    return bool(m) and e["genre"] in ("puits", "puits_nomme") and \
        int(m[1]) >= 40


def lister(rendu):
    """Toutes les étiquettes de la carte, sans les doublons."""
    c, L = rendu.c, []
    bouts = np.array([p for v in c.visees for p in v[:2]])
    for i, points in c.points.items():
        for p in points:
            x, y = p["xy"]
            t = nettoyer(p["texte"])
            g = None
            if p["type"] == "label" and t:
                g = genre(t, p["texte"])
            elif p["type"] == "remark" and t:
                g = "note"
            elif p["type"] == "height":
                t, g = _hauteur(p["valeur"]), "puits"
            elif p["type"] == "passage-height" and p["valeur"]:
                t, g = "h " + p["valeur"], "note"
            elif p["type"] == "altitude" and p["valeur"]:
                m = re.match(r"(fix )?\s*([-+]?[\d.]+)", p["valeur"])
                if m:
                    z = float(m[2])
                    if not m[1] and c.coupe:
                        z += y
                    elif not m[1]:            # par rapport à la station voisine
                        z += bouts[np.hypot(bouts[:, 0] - x,
                                            bouts[:, 1] - y).argmin(), 2]
                    t, g = "%d" % round(z), "cote"
            if g and t:
                L.append(dict(x=x, y=y, t=t, genre=g, angle=0.0, scrap=i))
    for i, lignes in c.lignes.items():
        for l in lignes:
            t = nettoyer(l["texte"]) if l["type"] == "label" else ""
            if not t:
                continue
            P = l["p"]
            d = np.r_[0, np.cumsum(np.hypot(*np.diff(P, axis=0).T))]
            v = P[-1] - P[0]
            a = (math.atan2(v[1], v[0]) + math.pi / 2) % math.pi - math.pi / 2
            g = genre(t, l["texte"])
            L.append(dict(x=np.interp(d[-1] / 2, d, P[:, 0]),
                          y=np.interp(d[-1] / 2, d, P[:, 1]), t=t, angle=a,
                          genre="galerie" if g == "nom" else g, scrap=i))
    vus, sortie = set(), []
    for e in L:
        k = (e["t"].lower(), round(e["x"] / 14), round(e["y"] / 14))
        if e["t"] != "?" and k not in vus:
            vus.add(k)
            sortie.append(e)
    sortie += _cavites_sans_nom(c, sortie)
    _accrocher(rendu, sortie)
    return sortie


def _cavites_sans_nom(c, L):
    """Une cavité que personne n'a nommée sur le dessin l'est à son entrée."""
    cle = {i: c.cle(s["survey"]) for i, s in c.scraps.items()}
    for e in L:                    # le nom y est, en petit : on le met en gras
        k = cle.get(e["scrap"])
        if k in c.cavites and _plat(e["t"].replace("\n", " ")) == _plat(
                c.cavites[k]["titre"]):
            e["genre"] = "cavite"
    nommees = {cle.get(e["scrap"]) for e in L if e["genre"] == "cavite"}
    entrees = {}
    for i, points in c.points.items():
        k = cle.get(i)
        for p in points:
            if p["type"] == "entrance" and k in c.cavites and \
                    k not in nommees:
                z = c.scraps[i]["z"]
                if k not in entrees or z > entrees[k][0]:
                    entrees[k] = (z, p["xy"], i)
    return [dict(x=xy[0], y=xy[1], t=c.cavites[k]["titre"], angle=0.0,
                 genre="cavite", scrap=i)
            for k, (_z, xy, i) in entrees.items() if len(k)]


def _accrocher(rendu, L):
    """Un nom posé là où deux galeries se superposent : le relier à la sienne.

    `ancre` est alors le point le plus proche où cette galerie est seule.
    """
    Z = rendu.zones
    ids = list(Z)
    if not ids:
        return
    B = np.array([rendu.c.scraps[i]["boite"] for i in ids])
    for e in L:
        if e["genre"] not in ("galerie", "nom") or e["scrap"] not in Z:
            continue
        x, y = e["x"], e["y"]
        q = QgsGeometry.fromPointXY(QgsPointXY(x, y))
        s = Z[e["scrap"]]
        if s.distance(q) > 12:
            continue
        pres = np.nonzero((B[:, 0] < x + 45) & (B[:, 2] > x - 45)
                          & (B[:, 1] < y + 45) & (B[:, 3] > y - 45))[0]
        autres = [Z[ids[j]] for j in pres if ids[j] != e["scrap"]]
        w = s.nearestPoint(q)
        if not any(a.distance(q) <= 3 or a.distance(w) <= 1.5 for a in autres):
            continue
        libre = s.intersection(q.buffer(45, 8)).difference(
            QgsGeometry.unaryUnion(autres).buffer(.6, 2)).buffer(-.9, 2)
        if not libre.isNull() and libre.area() > 1.5:
            p = libre.nearestPoint(q).asPoint()
            e["ancre"] = (p.x(), p.y())


class Couverture:
    """Part de galerie sous un rectangle de la feuille, en temps constant."""

    def __init__(self, rendu, v, finesse=3.0):
        # une feuille de traceur ne doit pas remplir la mémoire
        finesse = min(finesse, (2e7 / (v.w * v.h)) ** .5)
        w, h = int(v.w * finesse) + 1, int(v.h * finesse) + 1
        image = QtGui.QImage(w, h, QtGui.QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.black)
        p = QtGui.QPainter(image)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QBrush(Qt.GlobalColor.white))
        faux = type("F", (), {"points": staticmethod(
            lambda P: np.asarray(P, float) * finesse)})
        p.translate(-v.ox * finesse, -v.oy * finesse)
        for i in rendu.zones:
            if v.touche(rendu.c.scraps[i]["boite"]):
                p.drawPath(rendu._chemin(faux, v, rendu.c.scraps[i]["anneaux"],
                                         .3))
        p.end()
        m = image.constBits()
        m.setsize(image.bytesPerLine() * h)
        A = np.frombuffer(m, np.uint8).reshape(h, -1)[:, :4 * w:4] > 127
        self.s = np.zeros((h + 1, w + 1))
        self.s[1:, 1:] = A.cumsum(0).cumsum(1)
        self.v, self.f = v, finesse

    def __call__(self, R):
        """`R` : rectangles (n, 4) en millimètres sur la feuille."""
        f, s = self.f, self.s
        x0, x1 = ((np.clip((R[:, k] - self.v.ox) * f, 0, s.shape[1] - 1))
                  .astype(int) for k in (0, 2))
        y0, y1 = ((np.clip((R[:, k] - self.v.oy) * f, 0, s.shape[0] - 1))
                  .astype(int) for k in (1, 3))
        aire = np.maximum(1, (x1 - x0) * (y1 - y0))
        return (s[y1, x1] - s[y0, x1] - s[y1, x0] + s[y0, x0]) / aire


#: directions d'essai autour du point : est, ouest, nord, sud, puis diagonales
_DIR = np.radians([0, 180, 90, 270, 45, 135, 225, 315])
_COTE = np.array([1, -1, 0, 0, 1, -1, -1, 1])


def placer(F, v, L, couverture, facteur=1.0, portee=18.0, obstacles=(),
           penalite=.10, recouvrement=.9):
    """Place les étiquettes d'une vue. Rend `(posées, perdues)`.

    Pour chacune : des positions autour du point, de plus en plus loin ; on
    garde la moins coûteuse, somme de la distance et de la surface de galerie
    cachée, parmi celles qui ne touchent ni un texte ni un symbole.
    """
    pris = np.empty((256 + len(obstacles) + 40 * len(L), 4))
    n = len(obstacles)
    if n:
        pris[:n] = obstacles
    posees, perdues = [], []
    pas = np.arange(0, portee + .01, .9)
    D = np.repeat(pas[1:], 8)
    cx = np.r_[0, D * np.tile(np.cos(_DIR), len(pas) - 1)]
    cy = np.r_[0, -D * np.tile(np.sin(_DIR), len(pas) - 1)]
    cote = np.r_[0, np.tile(_COTE, len(pas) - 1)]
    D = np.r_[0, D]
    cadre = (v.ox, v.oy, v.ox + v.w, v.oy + v.h)
    J = .28                                        # blanc autour d'un texte
    detail = facteur < 1.2

    def libres(R):
        if not n:
            return np.ones(len(R), bool)
        q = pris[:n]
        return ~((R[:, None, 0] < q[:, 2]) & (R[:, None, 2] > q[:, 0])
                 & (R[:, None, 1] < q[:, 3]) & (R[:, None, 3] > q[:, 1])
                 ).any(axis=1)

    def dans_cadre(R):
        return ((R[:, 0] >= cadre[0]) & (R[:, 1] >= cadre[1])
                & (R[:, 2] <= cadre[2]) & (R[:, 3] <= cadre[3]))
    L = sorted((e for e in L if v.dedans((e["x"], e["y"]))),
               key=lambda e: (PRIORITE.index(e["genre"]), -len(e["t"])))
    for e in L:
        corps, _c, it, gras = STYLES[e["genre"]]
        corps *= facteur
        w, h = F.taille(e["t"], corps, it, gras)
        X, Y = v.P((e["x"], e["y"]))
        ancre = e.get("ancre") if detail else None
        a = e["angle"]
        if a and abs(a) > .12 and not ancre:
            m = max(1, int(w / h / 1.3))           # des boîtes le long du texte
            s = (np.arange(m) + .5) / m * w - w / 2
            bx, by = X + s * math.cos(a), Y - s * math.sin(a)
            R = np.column_stack([bx - .55 * h, by - .55 * h,
                                 bx + .55 * h, by + .55 * h])
            if libres(R).all() and dans_cadre(R).all():
                pris[n:n + m] = R
                n += m
                posees.append((e, X, Y, corps, a, None))
                continue
        if ancre:
            X, Y = v.P(ancre)
            pris[n] = (X - .7, Y - .7, X + .7, Y + .7)
            n += 1
        ex = cote * w / 2
        x, y = X + ex + cx, Y + cy
        R = np.column_stack([x - w / 2 - J, y - h / 2 - J,
                             x + w / 2 + J, y + h / 2 + J])
        bon = dans_cadre(R)
        bon[bon] = libres(R[bon])
        if not bon.any():
            perdues.append(e)
            continue
        cout = np.full(len(R), np.inf)
        cout[bon] = (D[bon] * penalite + abs(ex[bon]) * penalite * .35
                     + np.minimum(1, couverture(R[bon])) * recouvrement)
        k = int(cout.argmin())
        pris[n] = R[k]
        n += 1
        loin = math.hypot(x[k] - X, y[k] - Y) - w / 2
        posees.append((e, x[k], y[k], corps, 0.0,
                       (X, Y) if loin > 3.2 or ancre else None))
    return posees, perdues


def ecrire(F, posees, halo=.62):
    """Dessine les traits de rappel, puis les textes."""
    F.trait(.1, (.45, .45, .45))
    R = [(q[5], q[1:3]) for q in posees if q[5]]
    if R:
        F.segments([a for a, _ in R], [b for _, b in R])
    F.fond(NOM)
    for q in posees:
        if q[5] and q[0].get("ancre"):
            F.cercle(*q[5], .42)
    for e, x, y, corps, a, _r in posees:
        _t, c, it, gras = STYLES[e["genre"]]
        k = corps * PT
        w, h = F.taille(e["t"], corps, it, gras)
        if a:
            d = k * .36 - e["t"].count("\n") * k * 1.12 / 2
            x, y = x + d * math.sin(a), y + d * math.cos(a)
        else:
            y += k * .74 - h / 2
        F.ecrire(e["t"], x, y, corps, c, it, gras, "c", halo, a)
