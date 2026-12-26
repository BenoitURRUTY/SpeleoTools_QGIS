# -*- coding: utf-8 -*-
"""Une feuille sur laquelle on dessine en millimètres, texte compris.

La même feuille sert au PDF et à l'image d'essai : seule la résolution change.
Les corps de texte sont en points, tout le reste en millimètres.
"""
import math
import re

import numpy as np
from qgis.PyQt import QtCore, QtGui

QPointF, QRectF, QLineF = QtCore.QPointF, QtCore.QRectF, QtCore.QLineF
Qt = QtCore.Qt
Peintre = QtGui.QPainter

ENCRE = (.13, .12, .12)
GRIS = (.36, .34, .32)
ROUGE = (.62, .17, .10)
BLEU = (.05, .33, .66)
BLANC = (1, 1, 1)
#: millimètres par point typographique
PT = 25.4 / 72

FORMATS = {"A5": (148, 210), "A4": (210, 297), "A3": (297, 420),
           "A2": (420, 594), "A1": (594, 841), "A0": (841, 1189)}
#: ceux que « Automatique » essaie, du plus petit au plus grand
COURANTS = ("A4", "A3", "A2", "A1", "A0")
#: bornes d'une feuille à ses mesures, en millimètres (un PDF s'arrête à 5080)
COTE_MIN, COTE_MAX = 140, 5000


def dimensions(nom):
    """(largeur, hauteur) d'un format : « A3 », ou « 700x500 » en millimètres.
    None s'il n'existe pas."""
    if nom in FORMATS:
        return FORMATS[nom]
    m = re.fullmatch(r"(\d{3,4})x(\d{3,4})", str(nom or ""))
    if m:
        q = int(m[1]), int(m[2])
        if COTE_MIN <= min(q) and max(q) <= COTE_MAX:
            return q
    return None


def libelle(nom):
    """« 700x500 » : « 700 × 500 mm »."""
    return nom if nom in FORMATS else nom.replace("x", " × ") + " mm"


def equivalent(nom):
    """Le côté d'un carré qui se lit comme cette feuille : une bande de
    traceur très longue ne demande pas des lettres d'affiche."""
    w, h = dimensions(nom)
    return min((w * h) ** .5, 1.6 * min(w, h))


def proche(nom):
    """Le format courant qui ressemble le plus à celui-ci."""
    return min(FORMATS, key=lambda k: abs(math.log(
        equivalent(k) / equivalent(nom))))


def couleur(c, alpha=1.0):
    return QtGui.QColor.fromRgbF(*[max(0.0, min(1.0, float(x))) for x in c[:3]],
                                 c[3] if len(c) > 3 else alpha)


def polices():
    """Les polices disponibles, sans exiger une version de Qt."""
    try:
        return set(QtGui.QFontDatabase.families())
    except TypeError:
        return set(QtGui.QFontDatabase().families())


def police_conseillee():
    la = polices()
    for nom in ("Inter", "Open Sans", "Segoe UI", "Arial", "Helvetica",
                "DejaVu Sans"):
        if nom in la:
            return nom
    return QtGui.QFont().defaultFamily()


def polygone(P):
    """Un QPolygonF depuis un tableau (n, 2), sans boucle quand c'est permis."""
    P = np.ascontiguousarray(P, dtype=np.float64)
    try:
        q = QtGui.QPolygonF(len(P))
        m = q.data()
        m.setsize(P.nbytes)
        np.frombuffer(m, dtype=np.float64)[:] = P.ravel()
        return q
    except (TypeError, AttributeError, ValueError):
        return QtGui.QPolygonF([QPointF(x, y) for x, y in P.tolist()])


class Feuille:
    """Un support (`QPdfWriter` ou `QImage`), son peintre, une police."""

    def __init__(self, support, police, resolution):
        self.support = support
        self.famille = police
        self.u = resolution / 25.4
        self.p = Peintre(support)
        if not self.p.isActive():
            raise OSError("Impossible d'écrire le PDF.")
        self.p.setRenderHints(Peintre.RenderHint.Antialiasing
                              | Peintre.RenderHint.TextAntialiasing
                              | Peintre.RenderHint.SmoothPixmapTransform)
        self._polices, self._mesures = {}, {}

    @classmethod
    def pdf(cls, chemin, largeur, hauteur, police, titre="", dpi=1200):
        s = QtGui.QPdfWriter(chemin)
        s.setResolution(dpi)
        s.setTitle(titre)
        s.setCreator("SpeleoTools")
        s.setPageSize(QtGui.QPageSize(QtCore.QSizeF(largeur, hauteur),
                                      QtGui.QPageSize.Unit.Millimeter))
        s.setPageMargins(QtCore.QMarginsF(0, 0, 0, 0))
        return cls(s, police, dpi)

    @classmethod
    def image(cls, largeur, hauteur, police, dpi=150):
        u = dpi / 25.4
        s = QtGui.QImage(int(round(largeur * u)), int(round(hauteur * u)),
                         QtGui.QImage.Format.Format_RGB32)
        s.setDotsPerMeterX(int(round(dpi / .0254)))
        s.setDotsPerMeterY(int(round(dpi / .0254)))
        s.fill(Qt.GlobalColor.white)
        return cls(s, police, dpi)

    def page(self):
        self.support.newPage()

    def fin(self):
        self.p.end()

    def points(self, P):
        """Millimètres vers unités du support, au 1/50 mm près dans un PDF :
        le fichier y perd la moitié de son poids."""
        P = np.asarray(P, float) * self.u
        return np.round(P) if self.u > 40 else P

    # ── traits ──────────────────────────────────────────────────────
    def trait(self, epaisseur, c=ENCRE, tirets=None, alpha=1.0, rond=True):
        # un trait transparent, Qt l'écrit en surfaces : vingt fois plus lourd.
        # On prend donc la teinte qu'il aurait sur du blanc.
        c = [1 - alpha * (1 - x) for x in c]
        s = QtGui.QPen(couleur(c), epaisseur * self.u)
        s.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        s.setCapStyle(Qt.PenCapStyle.RoundCap if rond and not tirets else Qt.PenCapStyle.FlatCap)
        if tirets:
            s.setDashPattern([t / epaisseur for t in tirets])
        self.p.setPen(s)
        self.p.setBrush(Qt.BrushStyle.NoBrush)

    def fond(self, c, alpha=1.0, garder=False):
        if not garder:
            self.p.setPen(Qt.PenStyle.NoPen)
        self.p.setBrush(QtGui.QBrush(couleur(c, alpha)))

    def ligne(self, P):
        """Trace une suite de points donnés en millimètres."""
        self.p.drawPolyline(polygone(self.points(P)))

    def forme(self, P):
        self.p.drawPolygon(polygone(self.points(P)))

    def segments(self, A, B):
        self.p.drawLines([QLineF(*q) for q in np.hstack(
            [self.points(A), self.points(B)]).tolist()])

    def cadre(self, x, y, w, h):
        u = self.u
        self.p.drawRect(QRectF(x * u, y * u, w * u, h * u))

    def cercle(self, x, y, r):
        u = self.u
        self.p.drawEllipse(QPointF(x * u, y * u), r * u, r * u)

    def restreindre(self, x, y, w, h):
        u = self.u
        self.p.setClipRect(QRectF(x * u, y * u, w * u, h * u),
                           Qt.ClipOperation.IntersectClip)

    # ── texte ───────────────────────────────────────────────────────
    def police(self, corps, italique=False, gras=False):
        k = (round(corps, 2), italique, gras)
        if k not in self._polices:
            f = QtGui.QFont(self.famille)
            f.setPointSizeF(max(.5, k[0]))
            f.setItalic(italique)
            f.setBold(gras)
            f.setHintingPreference(QtGui.QFont.HintingPreference.PreferNoHinting)
            self._polices[k] = (f, QtGui.QFontMetricsF(f, self.support))
        return self._polices[k]

    def largeur(self, texte, corps, italique=False, gras=False):
        """Largeur d'une ligne, en millimètres."""
        k = (texte, round(corps, 2), italique, gras)
        if k not in self._mesures:
            m = self.police(corps, italique, gras)[1]
            avance = getattr(m, "horizontalAdvance", None) or m.width
            self._mesures[k] = avance(texte) / self.u
        return self._mesures[k]

    def taille(self, texte, corps, italique=False, gras=False):
        """Largeur et hauteur d'un texte de plusieurs lignes."""
        L = texte.split("\n")
        return (max(self.largeur(l, corps, italique, gras) for l in L),
                corps * PT * (.74 + 1.12 * (len(L) - 1)))

    def ecrire(self, texte, x, y, corps, c=ENCRE, italique=False, gras=False,
               cale="g", halo=0.0, angle=0.0, interligne=1.12):
        """Pose un texte ; (x, y) est au pied de la première ligne.

        `cale` : g, c ou d (gauche, centre, droite). `angle` en radians, dans
        le sens trigonométrique. `halo` : liseré blanc, en millimètres.
        """
        p, u = self.p, self.u
        f = self.police(corps, italique, gras)[0]
        p.save()
        p.translate(x * u, y * u)
        if angle:
            p.rotate(-math.degrees(angle))
        p.setFont(f)
        lignes = []
        for i, l in enumerate(texte.split("\n")):
            w = self.largeur(l, corps, italique, gras)
            dx = {"g": 0, "c": -w / 2, "d": -w}[cale]
            lignes.append((QPointF(dx * u, i * corps * PT * interligne * u), l))
        if halo:
            s = QtGui.QPen(couleur(BLANC), halo * u)
            s.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            for q, l in lignes:
                chemin = QtGui.QPainterPath()
                chemin.addText(q, f, l)
                p.strokePath(chemin, s)
        p.setPen(couleur(c))
        for q, l in lignes:
            p.drawText(q, l)
        p.restore()

    def couper(self, texte, w, corps, gras=False):
        """Coupe un paragraphe en lignes d'au plus `w` mm. "" : saut."""
        sortie = []
        for i, par in enumerate(texte.split("\n")):
            if i:
                sortie.append("")
            l = ""
            for mot in par.split(" "):
                essai = (l + " " + mot) if l else mot
                if l and self.largeur(essai, corps, False, gras) > w:
                    sortie.append(l)
                    l = mot
                else:
                    l = essai
            sortie.append(l)
        return sortie

    def hauteur_paragraphe(self, texte, w, corps):
        L = self.couper(texte, w, corps)
        return sum((.45 if not l else 1.35) for l in L) * corps * PT

    def paragraphe(self, texte, x, y, w, corps, c=GRIS):
        """Écrit un paragraphe et rend l'ordonnée de la ligne suivante."""
        for l in self.couper(texte, w, corps):
            if l:
                self.ecrire(l, x, y, corps, c)
            y += (1.35 if l else .45) * corps * PT
        return y


class Vue:
    """Un cadre de la feuille, posé sur le terrain.

    (x0, y0) : coin bas-gauche sur le terrain ; `den` : dénominateur de
    l'échelle ; (ox, oy, w, h) : cadre sur la feuille, coin haut-gauche.
    """

    def __init__(self, x0, y0, den, ox, oy, w, h):
        self.x0, self.y0, self.den = x0, y0, den
        self.ox, self.oy, self.w, self.h = ox, oy, w, h
        self.k = 1000.0 / den
        self.b = (x0, y0, x0 + w / self.k, y0 + h / self.k)

    def P(self, xy):
        """Terrain vers feuille, un point ou un tableau (n, 2)."""
        q = np.asarray(xy, float)[..., :2]
        return np.stack([self.ox + (q[..., 0] - self.x0) * self.k,
                         self.oy + self.h - (q[..., 1] - self.y0) * self.k],
                        axis=-1)

    def dedans(self, xy, marge=0.0):
        b = self.b
        return (b[0] - marge <= xy[0] <= b[2] + marge
                and b[1] - marge <= xy[1] <= b[3] + marge)

    def touche(self, boite, marge=0.0):
        b = self.b
        return (boite[0] <= b[2] + marge and boite[2] >= b[0] - marge
                and boite[1] <= b[3] + marge and boite[3] >= b[1] - marge)

    def alleger(self, pts, pas=.06):
        """Terrain vers feuille, sans les points trop serrés pour se voir.

        Hors du cadre, on ne garde qu'un tracé grossier : il ne se voit pas,
        mais il faut que les contours restent fermés du bon côté.
        """
        q = self.P(pts)
        if len(q) < 4:
            return q
        loin = ((q[:, 0] < self.ox - 3) | (q[:, 0] > self.ox + self.w + 3)
                | (q[:, 1] < self.oy - 3) | (q[:, 1] > self.oy + self.h + 3))
        g = np.where(loin[:, None], np.round(q / (12 * pas)) * 12 + .5,
                     np.round(q / pas))
        garde = np.ones(len(q), bool)
        garde[1:] = (g[1:] != g[:-1]).any(axis=1)
        garde[-1] = True
        return q[garde]
