# -*- coding: utf-8 -*-
"""Dessin des galeries : contours, parois, eau, symboles, légende.

Les symboles ont une taille fixe sur le papier, quelle que soit l'échelle. Les
scraps sont peints du plus profond au plus haut, un peu transparents : une
galerie qui passe dessous reste visible.
"""
import collections
import math

import numpy as np
from qgis.core import QgsGeometry, QgsPointXY
from qgis.PyQt import QtGui

from .papier import BLANC, BLEU, ENCRE, GRIS, ROUGE, Qt, Vue, polygone

FROID, CHAUD, AIR = (.05, .52, .85), (.88, .12, .08), (.15, .50, .45)
FORME = (.42, .40, .38)
#: teintes claires, qui laissent lire le noir et ne se confondent pas avec l'eau
TEINTES = ((1, .895, .72), (.79, .90, .79), (.89, .84, .94), (.99, .955, .70),
           (.98, .83, .81), (.76, .91, .88), (.90, .87, .80), (.88, .93, .70))
FONDS = {"water": (.45, .70, .90, .9), "sump": (.10, .35, .68, .95),
         "ice": (.78, .92, .97, .9), "snow": (.90, .95, .99, .9),
         "clay": (.80, .68, .52, .7), "mudslope": (.80, .68, .52, .7),
         "sand": (.93, .86, .66, .7), "flowstone": (.93, .78, .55, .7),
         "moonmilk": (.96, .92, .86, .8)}
#: aires qui ne se peignent pas
SANS_FOND = ("u", "bedrock", "dimensions")

#: ce que la légende sait nommer, dans l'ordre où elle le montre
LEGENDE = (
    ("mur", "paroi topographiée"), ("mur-presume", "paroi présumée"),
    ("mur-dessous", "paroi cachée, en dessous"),
    ("nu", "cheminement sans dessin"),
    ("pit", "ressaut, puits"), ("chimney", "cheminée"),
    ("overhang", "surplomb"), ("slope", "pente"),
    ("contour", "ligne de forme"), ("fault", "faille"),
    ("riviere", "rivière"), ("a:water", "eau libre"), ("a:sump", "siphon"),
    ("a:ice", "glace"), ("a:snow", "neige"), ("a:clay", "argile"),
    ("a:sand", "sable"), ("a:flowstone", "coulée stalagmitique"),
    ("entrance", "entrée"), ("continuation", "suite possible"),
    ("air-hiver", "courant d'air en hiver"),
    ("air-ete", "courant d'air en été"), ("air", "courant d'air"),
    ("plus", "départ à escalader"), ("moins", "départ à descendre"),
    ("water-flow", "écoulement"), ("spring", "arrivée d'eau"),
    ("sink", "perte d'eau"), ("gradient", "sens de la pente"),
    ("narrow-end", "étroiture"), ("low-end", "laminoir impénétrable"),
    ("breakdown-choke", "trémie, bouchon"), ("dig", "désobstruction"),
    ("blocks", "blocs"), ("debris", "éboulis"), ("pebbles", "cailloutis"),
    ("sand", "sable"), ("clay", "argile"), ("ice", "glace"),
    ("snow", "neige"), ("water", "eau"),
    ("stalactite", "stalactite"), ("stalagmite", "stalagmite"),
    ("pillar", "colonne"), ("curtain", "draperie"),
    ("flowstone", "coulée"), ("crystal", "cristaux"),
    ("anchor", "amarrage"), ("camp", "bivouac"), ("danger", "danger"),
    ("autre", "autre symbole"),
    ("cote", "cote"), ("puits", "P puits, R ressaut, E escalade"))

#: types de points ramenés à un même dessin
PAREILS = {
    "clay-choke": "breakdown-choke", "curtains": "curtain",
    "stalactites": "stalactite", "stalagmites": "stalagmite",
    "pillars": "pillar", "soda-straw": "stalactite",
    "wall-calcite": "flowstone", "rimstone-dam": "flowstone",
    "rimstone-pool": "flowstone",
    "moonmilk": "flowstone", "popcorn": "crystal", "cave-pearl": "crystal",
    "gypsum": "crystal", "gypsum-flower": "crystal", "aragonite": "crystal",
    "helictite": "crystal", "helictites": "crystal", "disk": "crystal",
    "stalactites-stalagmites": "pillar", "raft": "crystal",
    "raft-cone": "crystal", "icicle": "ice", "ice-pillar": "ice",
    "ice-stalactite": "ice", "ice-stalagmite": "ice", "mud": "clay",
    "mudslope": "clay", "mudcrack": "clay", "fixed-ladder": "anchor",
    "rope": "anchor", "rope-ladder": "anchor", "traverse": "anchor",
    "via-ferrata": "anchor", "handrail": "anchor", "steps": "anchor",
    "bridge": "anchor", "no-equipment": "anchor", "wheelchair": "autre"}
#: points qui ne se dessinent pas : du texte, ou des repères de travail
MUETS = {"station", "station-name", "label", "remark", "height", "altitude",
         "passage-height", "dimensions", "date", "section", "map-connection",
         "extra", "u"}
ORIENTES = {"entrance", "air-draught", "water-flow", "gradient", "narrow-end",
            "low-end", "spring", "sink"}


def genre_symbole(p):
    t = PAREILS.get(p["type"], p["type"])
    if t == "air-draught":
        return {"winter": "air-hiver", "summer": "air-ete"}.get(
            p["genre"], "air")
    return t if t in _CONNUS else "autre"


_CONNUS = {k for k, _ in LEGENDE}


class Rendu:
    """La carte prête à dessiner : couleurs, zones, inventaire des symboles."""

    exemple_cote = "1452"

    def __init__(self, carte, couleurs="reseau"):
        self.c = carte
        self.zones = {}
        for i, s in carte.scraps.items():
            if s["anneaux"]:
                g = QgsGeometry.fromPolygonXY([[
                    QgsPointXY(*q) for q in a.tolist()] for a in s["anneaux"]])
                # un contour croisé donnerait des surfaces fausses
                self.zones[i] = g if g.isGeosValid() else g.buffer(0, 4)
        self.ordre = sorted(carte.scraps, key=lambda i: carte.scraps[i]["z"])
        self._teintes(couleurs)
        self._sans_dessin()
        self.presents = self._inventaire()

    # ── couleurs ────────────────────────────────────────────────────
    def _teintes(self, mode):
        c = self.c
        self.mode = mode
        self.teinte = {}                       # clé de groupe ou de cavité
        cles = [g[0] for g in c.groupes] or sorted(
            c.cavites, key=lambda k: -c.cavites[k]["longueur"])
        for n, k in enumerate(cles):
            self.teinte[k] = TEINTES[n % len(TEINTES)] if mode == "reseau" \
                else TEINTES[0]
        self.fond = {}
        for i, s in c.scraps.items():
            if mode == "altitude":
                self.fond[i] = self.par_altitude(s["z"])
            else:
                k = c.groupe(s["survey"]) if c.groupes else c.cle(s["survey"])
                self.fond[i] = self.teinte.get(k, TEINTES[0])

    def par_altitude(self, z):
        """Du bleu-vert en bas à l'orangé en haut."""
        c = self.c
        t = (z - c.zmin) / max(1.0, c.zmax - c.zmin)
        A = np.array([(.72, .86, .86), (.82, .91, .76), (.98, .95, .70),
                      (.99, .84, .64), (.95, .74, .66)])
        x = min(max(t, 0.0), 1.0) * (len(A) - 1)
        i = min(int(x), len(A) - 2)
        return tuple(A[i] + (A[i + 1] - A[i]) * (x - i))

    # ── ce qui n'est pas dessiné ────────────────────────────────────
    def _sans_dessin(self):
        """Visées dont le milieu est à plus de 4 m de tout contour."""
        ids = list(self.zones)
        self.nues = []
        if ids:
            B = np.array([self.c.scraps[i]["boite"] for i in ids])
        for a, b, s, _double in self.c.visees:
            x, y = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
            if ids:
                pres = np.nonzero((B[:, 0] < x + 4) & (B[:, 2] > x - 4)
                                  & (B[:, 1] < y + 4) & (B[:, 3] > y - 4))[0]
                q = QgsGeometry.fromPointXY(QgsPointXY(x, y))
                if any(self.zones[ids[j]].distance(q) <= 4 for j in pres):
                    continue
            if math.hypot(a[0] - b[0], a[1] - b[1]) > .3:
                self.nues.append((a, b, s))

    def _inventaire(self):
        c, n = self.c, collections.Counter()
        for L in c.lignes.values():
            for l in L:
                t, g = l["type"], l["genre"]
                if g == "invisible":
                    continue
                if t == "wall":
                    n["mur-presume" if g in ("unsurveyed", "presumed")
                      else "mur-dessous" if g == "underlying" else "mur"] += 1
                elif t == "water-flow":
                    n["riviere"] += 1
                elif t in ("pit", "floor-step"):
                    n["moins" if self.petit(l) and t == "pit" else "pit"] += 1
                elif t in ("chimney", "pit-chimney"):
                    n["plus" if self.petit(l) and t == "chimney"
                      else "chimney"] += 1
                elif t in ("overhang", "slope", "contour", "fault"):
                    n[t] += 1
        for L in c.aires.values():
            for a in L:
                n["a:" + a["type"]] += 1
        self.non_dessines = collections.Counter()
        for L in c.points.values():
            for p in L:
                if p["type"] not in MUETS:
                    g = genre_symbole(p)
                    n[g] += 1
                    if g == "autre":
                        self.non_dessines[p["type"]] += 1
        if self.nues:
            n["nu"] = len(self.nues)
        return n

    @staticmethod
    def petit(l):
        """Un puits ou une cheminée fermés, trop petits pour leurs barbules."""
        P = l["p"]
        return (len(P) > 6 and np.ptp(P, axis=0).max() < 2.9
                and np.hypot(*(P[0] - P[-1])) < .05)

    # ── dessin ──────────────────────────────────────────────────────
    def dessiner(self, F, v, detail=True):
        """Les galeries d'une vue ; `detail` : avec les symboles."""
        c, p = self.c, F.p
        p.save()
        F.restreindre(v.ox, v.oy, v.w, v.h)
        gros = .30 if detail else .17
        seul = not c.scraps
        nues = [(a, b) for a, b, _ in self.nues if v.touche(
            (min(a[0], b[0]), min(a[1], b[1]),
             max(a[0], b[0]), max(a[1], b[1])))]
        if nues:
            F.trait(.3 if seul else .2, ENCRE if seul else (.45, .45, .45),
                    None if seul else (1.2, .8))
            A = v.P(np.array(nues)[:, :, :2])
            F.segments(A[:, 0], A[:, 1])
        vus = [i for i in self.ordre if self._visible(i, v)]
        for i in vus:
            self._scrap(F, v, i, detail, gros)
        p.restore()
        return len(vus)

    def _visible(self, i, v):
        s = self.c.scraps[i]
        if s["anneaux"]:
            return v.touche(s["boite"], 2)
        return any(v.dedans(l["p"][0]) for l in self.c.lignes.get(i, ()))

    def _chemin(self, F, v, anneaux, pas=.06):
        q = QtGui.QPainterPath()
        q.setFillRule(Qt.OddEvenFill)
        for a in anneaux:
            q.addPolygon(polygone(F.points(v.alleger(a, pas))))
            q.closeSubpath()
        return q

    def _scrap(self, F, v, i, detail, gros):
        c, p, s = self.c, F.p, self.c.scraps[i]
        if s["anneaux"]:
            contour = self._chemin(F, v, s["anneaux"])
            F.fond(self.fond[i], .90 if detail else 1.0)
            p.drawPath(contour)
            aires = [a for a in c.aires.get(i, ())
                     if a["type"] not in SANS_FOND]
            if aires:
                p.save()
                p.setClipPath(contour, Qt.IntersectClip)
                for a in aires:
                    F.fond(FONDS.get(a["type"], (.80, .78, .72, .55)))
                    p.drawPath(self._chemin(F, v, a["anneaux"]))
                p.restore()
        signes = []
        for l in c.lignes.get(i, ()):
            P = l["p"]
            if l["genre"] == "invisible" or l["type"] in ("label", "u") or \
                    not v.touche((*P.min(0), *P.max(0))):
                continue
            if detail and l["type"] in ("pit", "chimney") and self.petit(l):
                signes.append(l)
            self._ligne(F, v, l, detail, gros)
        if detail:
            for l in signes:
                self.signe(F, *v.P(l["p"].mean(0)), l["type"] == "chimney")
            for q in c.points.get(i, ()):
                if q["type"] not in MUETS and v.dedans(q["xy"]):
                    self.symbole(F, *v.P(q["xy"]), genre_symbole(q), q["cap"],
                                 q["xy"])

    def _ligne(self, F, v, l, detail, gros):
        t, g = l["type"], l["genre"]
        Q = v.alleger(l["p"])
        if t == "wall":
            F.trait(gros, ENCRE, (.9, .7) if g in ("unsurveyed", "presumed")
                    else (.4, .6) if g == "underlying" else None)
            F.ligne(Q)
            if g == "pit" and detail:
                F.trait(.15)
                self.barbules(F, Q, .9, .8)
        elif t == "water-flow":
            F.trait(.28 if detail else .25, BLEU,
                    (.8, .6) if g in ("conjectural", "intermittent") else None)
            F.ligne(Q)
            if detail and np.hypot(*(Q[-1] - Q[0])) > 5:
                self.fleche_bout(F, Q, 1.6, BLEU)
        elif not detail:
            return
        elif t == "overhang":
            F.trait(.17)
            F.ligne(Q)
            self.barbules(F, Q, 1.7, .8, True)
        elif t in ("pit", "floor-step"):
            F.trait(.17)
            F.ligne(Q)
            self.barbules(F, Q, 1.1 if t == "floor-step" else .75, .62)
        elif t in ("chimney", "pit-chimney", "ceiling-step"):
            F.trait(.18, ENCRE, (.7, .5))
            F.ligne(Q)
            F.trait(.12)
            self.barbules(F, Q, 1.4, .5)
        elif t == "slope":
            F.trait(.11, (.38, .36, .34))
            self.barbules(F, Q, .8, 2.1)
        elif t == "fault":
            F.trait(.3, ROUGE, (2, .8))
            F.ligne(Q)
        elif t in ("contour", "gradient", "arrow"):
            F.trait(.12, FORME)
            F.ligne(Q)
            if t != "contour":
                self.fleche_bout(F, Q, 1.4, FORME, .12)
        else:
            F.trait(.14, ENCRE, (.5, .45) if t in (
                "floor-meander", "ceiling-meander", "border") else None)
            F.ligne(Q)

    @staticmethod
    def barbules(F, Q, pas, longueur, triangles=False):
        """Petits traits du côté gauche d'une ligne, dans son sens."""
        d = np.r_[0, np.cumsum(np.hypot(*np.diff(Q, axis=0).T))]
        if len(Q) < 2 or d[-1] <= 0:
            return
        garde = np.r_[True, np.diff(d) > 0]
        Q, d = Q[garde], d[garde]
        n = max(1, int(d[-1] / pas))
        s = (np.arange(n) + .5) / n * d[-1]
        j = np.clip(np.searchsorted(d, s, "right") - 1, 0, len(Q) - 2)
        t = (Q[j + 1] - Q[j]) / (d[j + 1] - d[j])[:, None]
        A = Q[j] + t * (s - d[j])[:, None]
        # la feuille a ses ordonnées vers le bas : la gauche est (ty, -tx)
        B = A + longueur * np.column_stack([t[:, 1], -t[:, 0]])
        if triangles:
            t = t * .4 * pas
            F.segments(np.vstack([A - t, B]), np.vstack([B, A + t]))
        else:
            F.segments(A, B)

    @staticmethod
    def fleche(F, x, y, cap, longueur, c, epais=.22, ondule=False):
        p, u, L = F.p, F.u, longueur
        p.save()
        p.translate(x * u, y * u)
        p.rotate(cap - 90)
        F.trait(epais, c)
        if ondule:
            q = QtGui.QPainterPath()
            q.moveTo(-L / 2 * u, 0)
            q.cubicTo(-L / 4 * u, -L / 3.2 * u, 0, L / 3.2 * u, L / 3 * u, 0)
            p.drawPath(q)
        else:
            F.segments([(-L / 2, 0)], [(L / 3, 0)])
        F.fond(c)
        F.forme([(L / 2, 0), (L / 2 - 1.1, -.42), (L / 2 - 1.1, .42)])
        p.restore()

    def fleche_bout(self, F, Q, longueur, c, epais=.22):
        d = Q[-1] - Q[max(0, len(Q) - 4)]
        if np.hypot(*d) > 0:
            self.fleche(F, *Q[-1], math.degrees(math.atan2(d[0], -d[1])),
                        longueur, c, epais)

    @staticmethod
    def signe(F, x, y, plus):
        """+ : départ à escalader ; - : départ à descendre."""
        F.trait(.2)
        F.fond(BLANC, garder=True)
        F.cercle(x, y, 1.25)
        F.trait(.26)
        F.segments([(x - .7, y)], [(x + .7, y)])
        if plus:
            F.segments([(x, y - .7)], [(x, y + .7)])

    @staticmethod
    def _cailloux(F, x, y, r, n, graine):
        h = np.random.RandomState(graine)
        for _ in range(n):
            cx, cy = x + h.uniform(-1.6, 1.6) * r, y + h.uniform(-1.3, 1.3) * r
            q, m, a0 = h.uniform(.45, .9) * r, h.randint(4, 6), h.uniform(0, 6)
            a = a0 + np.arange(m) * 2 * math.pi / m
            F.forme(np.column_stack([cx + q * np.cos(a),
                                     cy + .8 * q * np.sin(a)]))

    def symbole(self, F, x, y, g, cap=0.0, xy=(0, 0)):
        """Un symbole ponctuel, centré en (x, y) millimètres."""
        graine = int(abs(xy[0] * 10 + xy[1] * 7)) % 99991
        F.trait(.16)
        S = lambda *q: F.segments([(x + a, y + b) for a, b, _, _ in q],
                                  [(x + a, y + b) for _, _, a, b in q])
        if g == "entrance":
            a = math.radians(cap)
            T = np.array([(0, -1.6), (1.15, 1.2), (-1.15, 1.2)])
            R = np.array([(math.cos(a), math.sin(a)),
                          (-math.sin(a), math.cos(a))])
            F.trait(.2, BLANC)
            F.fond(ROUGE, garder=True)
            F.forme(T @ R + (x, y))
        elif g in ("air", "air-hiver", "air-ete"):
            self.fleche(F, x, y, cap, 4.2, {"air": AIR, "air-hiver": FROID,
                                           "air-ete": CHAUD}[g], .26, True)
        elif g == "water-flow":
            self.fleche(F, x, y, cap, 3, BLEU, .25)
        elif g in ("spring", "sink"):
            self.fleche(F, x, y, cap, 3, BLEU, .25)
            F.trait(.25, BLEU)
            F.cercle(x, y, .8)
        elif g == "gradient":
            self.fleche(F, x, y, cap, 2.6, FORME, .14)
        elif g == "continuation":
            F.ecrire("?", x, y + 1, 8.5, ROUGE, gras=True, cale="c", halo=.5)
        elif g in ("blocks", "debris"):
            self._cailloux(F, x, y, .95 if g == "blocks" else .55, 4, graine)
        elif g in ("pebbles", "sand"):
            h = np.random.RandomState(graine)
            if g == "sand":
                F.fond(ENCRE)
            for _ in range(7):
                F.cercle(x + h.uniform(-1.3, 1.3), y + h.uniform(-1, 1),
                         .22 if g == "pebbles" else .08)
        elif g in ("narrow-end", "low-end"):
            a = math.radians(cap)
            ca, sa = math.cos(a), math.sin(a)
            F.trait(.24)
            q = [(d * ca - e * sa, d * sa + e * ca)
                 for d in (-.45, .45) for e in (-1, 1)]
            S((*q[0], *q[1]), (*q[2], *q[3]))
        elif g == "breakdown-choke":
            F.trait(.16, ROUGE)
            self._cailloux(F, x, y, .9, 6, graine)
        elif g == "dig":
            F.trait(.24, ROUGE)
            S((-.9, .9, .7, -.7))
            t = np.linspace(-2.6, 1.0, 14)
            F.ligne(np.column_stack([x + .35 + .9 * np.cos(t),
                                     y - .35 + .9 * np.sin(t)]))
        elif g == "camp":
            F.forme([(x, y - 1.2), (x + 1.3, y + .9), (x - 1.3, y + .9)])
        elif g == "danger":
            F.trait(.2, ROUGE)
            F.forme([(x, y - 1.3), (x + 1.3, y + 1), (x - 1.3, y + 1)])
            S((0, -.5, 0, .3), (0, .6, 0, .7))
        elif g == "stalactite":
            S((-.7, -1, 0, -.2), (.7, -1, 0, -.2), (0, -.2, 0, 1))
        elif g == "stalagmite":
            S((-.7, 1, 0, .2), (.7, 1, 0, .2), (0, .2, 0, -1))
        elif g == "pillar":
            S((-.6, -1, 0, -.4), (.6, -1, 0, -.4), (0, -.4, 0, .4),
              (0, .4, -.6, 1), (0, .4, .6, 1))
        elif g == "curtain":
            t = np.linspace(-1.2, 1.2, 25)
            F.ligne(np.column_stack([x + t, y + .45 * np.sin(4 * t)]))
        elif g in ("flowstone", "clay"):
            F.trait(.16, (.60, .42, .22))
            S(*[(-1.1 + .5 * (k % 2), d, .4 + .5 * (k % 2), d)
                for k, d in enumerate((-.7, 0, .7))])
        elif g in ("crystal", "ice", "snow"):
            F.trait(.16, FROID if g != "crystal" else ENCRE)
            S(*[(-math.cos(a), -math.sin(a), math.cos(a), math.sin(a))
                for a in (0, math.pi / 3, 2 * math.pi / 3)])
        elif g == "water":
            F.trait(.2, BLEU)
            t = np.linspace(-1.2, 1.2, 17)
            for d in (-.4, .4):
                F.ligne(np.column_stack([x + t, y + d + .2 * np.sin(5 * t)]))
        elif g == "anchor":
            F.cercle(x, y, .45)
            S((0, .45, 0, 1.4))
        else:
            F.trait(.16, GRIS)
            F.forme([(x, y - .8), (x + .8, y), (x, y + .8), (x - .8, y)])

    # ── légende ─────────────────────────────────────────────────────
    def legende(self, genres=()):
        """Ce qu'il faut expliquer, rien d'autre. `genres` : étiquettes."""
        return [(k, t) for k, t in LEGENDE
                if self.presents.get(k) or k in genres]

    def dessiner_legende(self, F, entrees, x, y, largeur, colonnes, pas,
                         corps):
        """Dessine la légende ; `largeur` est celle d'une colonne."""
        n = math.ceil(len(entrees) / colonnes)
        for i, (k, texte) in enumerate(entrees):
            X, Y = x + (i // n) * largeur, y + (i % n) * pas
            self._echantillon(F, k, X, Y, corps)
            F.ecrire(texte.replace("'", "’"), X + 12.5, Y + corps * PT_PIED,
                     corps)
        return n * pas

    def _echantillon(self, F, k, x, y, corps):
        Q = np.array([(x, y), (x + 10, y)], float)
        if k.startswith("a:"):
            F.fond(FONDS.get(k[2:], (.80, .78, .72, .55)))
            F.cadre(x + 1, y - 1.6, 8, 3.2)
        elif k == "nu":
            F.trait(.2, (.45, .45, .45), (1.2, .8))
            F.ligne(Q)
        elif k in ("mur", "mur-presume", "mur-dessous", "riviere", "pit",
                   "chimney", "overhang", "slope", "contour", "fault"):
            t, g = {"mur": ("wall", ""), "mur-presume": ("wall", "presumed"),
                    "mur-dessous": ("wall", "underlying"),
                    "riviere": ("water-flow", "")}.get(k, (k, ""))
            v = Vue(0, 0, 1000, x, y - 5, 10, 10)
            self._ligne(F, v, dict(type=t, genre=g, p=np.array(
                [(0., 5.), (10., 5.)]) - ((0, 1) if k == "slope" else 0)),
                True, .30)
        elif k in ("plus", "moins"):
            self.signe(F, x + 5, y, k == "plus")
        elif k == "cote":
            F.ecrire(self.exemple_cote, x + 5, y + .9, corps, ROUGE, cale="c")
        elif k == "puits":
            F.ecrire("P20", x + 5, y + .9, corps, (.25, .25, .27), cale="c")
        else:
            self.symbole(F, x + 5, y, k, 0 if k == "entrance" else 90)


#: du milieu d'une ligne de texte à son pied, en mm par point
PT_PIED = .34 * 25.4 / 72


# ── habillage commun ────────────────────────────────────────────────────

def nord(F, x, y, s=1.0):
    F.trait(.2)
    F.forme([(x, y - 9 * s), (x - 2.4 * s, y), (x, y - 1.8 * s)])
    F.fond(ENCRE)
    F.forme([(x, y - 9 * s), (x + 2.4 * s, y), (x, y - 1.8 * s)])
    F.ecrire("N", x, y + 4 * s, 10 * s, gras=True, cale="c")


def longueur_barre(den, mm):
    """Une longueur ronde, la plus proche de `mm` à cette échelle."""
    vise = mm * den / 1000.0
    n = 10 ** math.floor(math.log10(vise))
    return max((k * n for k in (1, 2, 4, 5, 10) if k * n <= vise * 1.15))


def barre(F, x, y, den, metres, corps=7):
    k = 1000.0 / den
    n = 5 if ("%d" % metres)[0] in "15" else 4
    for i in range(n):
        F.trait(.2)
        F.fond(ENCRE if i % 2 == 0 else BLANC, garder=True)
        F.cadre(x + i * metres / n * k, y, metres / n * k, 1.3)
    for i in range(n + 1):
        F.ecrire("%g" % (i * metres / n) + (" m" if i == n else ""),
                 x + i * metres / n * k, y + 1.3 + corps * .37, corps,
                 cale="c")


def quadrillage(F, v, pas):
    X = np.arange(math.ceil(v.b[0] / pas) * pas, v.b[2], pas)
    Y = np.arange(math.ceil(v.b[1] / pas) * pas, v.b[3], pas)
    if not len(X) or not len(Y):
        return
    q = v.P(np.array([(x, y) for x in X for y in Y]))
    F.trait(.12, (.4, .4, .4), alpha=.55)
    F.segments(q - (1.3, 0), q + (1.3, 0))
    F.segments(q - (0, 1.3), q + (0, 1.3))
