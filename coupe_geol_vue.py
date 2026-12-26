# -*- coding: utf-8 -*-
"""SpeleoTools — la coupe géologique que l'on corrige à la souris.

Tout ce qui se saisit se tire : le trait de pendage d'un contact tourne autour
de son affleurement, une faille autour du sien, une limite passe par où on la
tire. La fenêtre qui contient la vue recalcule la coupe pendant le geste.
"""
import math

from qgis.PyQt import QtCore, QtGui, QtWidgets
from qgis.PyQt.QtCore import QPointF, QRectF, Qt

from . import coupe_geol_core as cg
from . import coupe_geol_etat as ce

NOIR = QtGui.QColor("#1C2326")
ROUGE = QtGui.QColor("#C62828")
VIOLET = QtGui.QColor("#6A1B9A")
BLEU = QtGui.QColor("#0D47A1")
VIF = QtGui.QColor("#FF6F00")
GRIS = QtGui.QColor("#7A8488")
#: demi-longueur du trait de pendage, rayon d'une poignée, prise de la souris
DEMI, POIGNEE, PRISE = 27.0, 4.5, 9.0
SOURCES = {"mesure": "mesure structurale", "mnt": "estimé sur le MNT",
           "saisie": "saisi à la main", "defaut": "inconnu"}


class VueCoupe(QtWidgets.QWidget):
    """Dessine un modèle de coupe et rend les gestes de la souris.

    Une prise est `(genre, objet)` : « contact », « pendage », « charniere »,
    « faille » (des dictionnaires du modèle), ou « limite » (une limite).
    """

    choisi = QtCore.pyqtSignal()              # une autre prise
    commence = QtCore.pyqtSignal()            # avant de changer quoi que ce soit
    bouge = QtCore.pyqtSignal()               # pendant le geste
    fini = QtCore.pyqtSignal()                # le geste est terminé
    menu = QtCore.pyqtSignal(object, object)  # (point à l'écran, (x, z))
    ajoute = QtCore.pyqtSignal(float, float)  # double-clic dans le vide

    def __init__(self, parent=None):
        super().__init__(parent)
        self.modele = None
        self.sel, self.survol = None, None
        self.k, self.exag = 1.0, 1.0          # pixels par mètre, en x
        self.cx = self.cz = 0.0
        self._geste = None
        self._libre = True                    # la vue suit la taille
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(420, 240)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding,
                           QtWidgets.QSizePolicy.Policy.Expanding)

    # ── repères ─────────────────────────────────────────────────────
    def P(self, x, z):
        return QPointF(self.width() / 2 + (x - self.cx) * self.k,
                       self.height() / 2 - (z - self.cz) * self.k * self.exag)

    def T(self, p):
        return (self.cx + (p.x() - self.width() / 2) / self.k,
                self.cz - (p.y() - self.height() / 2) / (self.k * self.exag))

    def dessiner(self, modele):
        neuf = modele is not self.modele
        self.modele = modele
        if neuf:
            self.sel = self.survol = None
            self.tout_voir()
        for nom in ("sel", "survol"):           # les limites sont refaites
            prise = getattr(self, nom)
            if prise and prise[0] == "limite":
                setattr(self, nom, next(
                    (("limite", q) for q in modele.get("limites") or []
                     if q["k"] == prise[1]["k"]), None))
        self.update()

    def tout_voir(self):
        m = self.modele
        if not m:
            return
        self._libre = True
        L = max(m["x_max"] - m["x_min"], 1.0)
        H = max(m["z_max"] - m["z_min"], 1.0)
        self.k = min((self.width() - 70) / L,
                     (self.height() - 30) / (H * self.exag))
        self.k = max(self.k, 1e-6)
        self.cx = (m["x_min"] + m["x_max"]) / 2 - 18 / self.k
        self.cz = (m["z_min"] + m["z_max"]) / 2 - 6 / (self.k * self.exag)
        self.update()

    def exagerer(self, e):
        self.exag = float(e)
        if self._libre:
            self.tout_voir()
        self.update()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if self._libre:
            self.tout_voir()

    # ── ce qui se saisit ────────────────────────────────────────────
    def objets(self):
        """[(genre, objet)] dans l'ordre où la souris les cherche."""
        m = self.modele or {}
        L = [("charniere", q) for q in m.get("charnieres") or []]
        L += [("pendage", q) for q in m.get("pendages") or []
              if q.get("manuel")]
        L += [("contact", q) for q in m.get("interfaces") or []
              if not q.get("depot")]
        L += [("pendage", q) for q in m.get("pendages") or []
              if not q.get("manuel")]
        return L

    def _bouts(self, q, demi=DEMI):
        """Le centre du trait de pendage et ses deux bouts, en pixels."""
        c = self.P(q["x"], q["z"])
        a = math.atan(ce.pente(q) * self.exag)
        d = QPointF(demi * math.cos(a), -demi * math.sin(a))
        return c, c - d, c + d

    def chercher(self, p):
        """`(prise, partie)` sous la souris : partie « bout », « centre » ou
        « trait »."""
        def loin(q):
            return math.hypot(q.x() - p.x(), q.y() - p.y())
        essais = self.objets()
        if self.sel and self.sel[0] not in ("limite", "faille"):
            essais.insert(0, self.sel)
        for genre, q in essais:
            demi = DEMI if genre != "pendage" or q.get("manuel") else DEMI * .6
            c, a, b = self._bouts(q, demi)
            if min(loin(a), loin(b)) < PRISE:
                return (genre, q), "bout"
            if loin(c) < PRISE:
                return (genre, q), "centre"
        m = self.modele or {}
        for q in m.get("failles") or []:
            if self._pres(p, q.get("trace")):
                return ("faille", q), "trait"
        for q in m.get("limites") or []:
            if any(self._pres(p, c, 6) for c in q["courbes"]):
                return ("limite", q), "trait"
        return None, ""

    def _pres(self, p, courbe, prise=PRISE):
        if not courbe or len(courbe) < 2:
            return False
        Q = [self.P(*q[:2]) for q in courbe]
        for a, b in zip(Q, Q[1:]):
            dx, dy = b.x() - a.x(), b.y() - a.y()
            n = dx * dx + dy * dy
            t = max(0.0, min(1.0, ((p.x() - a.x()) * dx
                                   + (p.y() - a.y()) * dy) / n)) if n else 0
            if math.hypot(a.x() + t * dx - p.x(),
                          a.y() + t * dy - p.y()) < prise:
                return True
        return False

    @staticmethod
    def _meme(a, b):
        return a is b or bool(a and b and a[1] is b[1])

    @staticmethod
    def deplacable(prise):
        """Un contact de la carte est observé : il reste où il est."""
        return prise[0] == "charniere" or bool(prise[1].get("manuel"))

    def choisir(self, prise):
        self.sel = prise
        self.update()
        self.choisi.emit()

    # ── la souris ───────────────────────────────────────────────────
    @staticmethod
    def _ou(ev):
        return ev.position() if hasattr(ev, "position") else \
            QPointF(ev.pos())

    def mousePressEvent(self, ev):
        self.setFocus()
        p = self._ou(ev)
        if self.modele is None:
            return
        prise, partie = self.chercher(p)
        if ev.button() == Qt.MouseButton.RightButton:
            if prise:
                self.choisir(prise)
            self.menu.emit(ev.globalPosition().toPoint() if hasattr(
                ev, "globalPosition") else ev.globalPos(), self.T(p))
            return
        if ev.button() == Qt.MouseButton.MiddleButton:
            prise = None
        elif ev.button() != Qt.MouseButton.LeftButton:
            return
        self._geste = dict(depart=p, dernier=p, prise=prise, partie=partie,
                           lance=False)
        if not self._meme(prise, self.sel) and ev.button() == Qt.MouseButton.LeftButton:
            self.choisir(prise)

    def mouseMoveEvent(self, ev):
        p, g = self._ou(ev), self._geste
        if self.modele is None:
            return
        if g is None:
            prise, partie = self.chercher(p)
            if not self._meme(prise, self.survol):
                self.survol = prise
                self.update()
            C = Qt.CursorShape
            self.setCursor(
                C.ArrowCursor if not prise else
                C.SizeAllCursor if partie == "centre" and self.deplacable(prise)
                else C.PointingHandCursor if partie == "centre"
                else C.OpenHandCursor)
            QtWidgets.QToolTip.showText(
                ev.globalPosition().toPoint() if hasattr(ev, "globalPosition")
                else ev.globalPos(), self.dire(prise) if prise else self.terme(p), self)
            return
        d = p - g["depart"]
        if not g["lance"]:
            if math.hypot(d.x(), d.y()) < 4:
                return
            g["lance"] = True
            if g["prise"] and (g["partie"] != "centre"
                               or self.deplacable(g["prise"])):
                self.commence.emit()
                if g["prise"][0] == "limite":
                    self._tirer(g)
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
            else:
                g["prise"] = None
        if g["prise"] is None:                               # on promène la vue
            self._libre = False
            e = p - g["dernier"]
            self.cx -= e.x() / self.k
            self.cz += e.y() / (self.k * self.exag)
            g["dernier"] = p
            self.update()
            return
        genre, q = g["prise"]
        if g["partie"] == "centre":
            self._placer(q, *self.T(p))
        else:
            self._tourner(q, p, bool(
                ev.modifiers() & Qt.KeyboardModifier.ShiftModifier))
        self.update()
        self.bouge.emit()

    def mouseReleaseEvent(self, _ev):
        g, self._geste = self._geste, None
        self.setCursor(Qt.CursorShape.ArrowCursor)
        if g and g["lance"] and g["prise"]:
            self.fini.emit()

    def mouseDoubleClickEvent(self, ev):
        p = self._ou(ev)
        if self.modele is not None and self.chercher(p)[0] is None \
                and ev.button() == Qt.MouseButton.LeftButton:
            self._geste = None
            self.ajoute.emit(*self.T(p))

    def wheelEvent(self, ev):
        p = self._ou(ev)
        x, z = self.T(p)
        self.k *= 1.2 ** (ev.angleDelta().y() / 120.0)
        m = self.modele
        if m:
            large = max(m["x_max"] - m["x_min"], 1.0)
            self.k = min(max(self.k, .2 * self.width() / large),
                         300 * self.width() / large)
        self._libre = False
        a, b = self.T(p)
        self.cx += x - a
        self.cz += z - b
        self.update()

    def leaveEvent(self, _ev):
        if self.survol and self._geste is None:
            self.survol = None
            self.update()

    # ── les gestes ──────────────────────────────────────────────────
    def _tourner(self, q, p, rond):
        """Le bout du trait, ou la faille, suit la souris."""
        x, z = self.T(p)
        dx, dz = x - q["x"], z - q["z"]
        if math.hypot(dx * self.k, dz * self.k * self.exag) < 3:
            return
        a = math.degrees(math.atan2(dz, dx))
        a = (a + 90) % 180 - 90                               # une droite
        if rond:
            a = 5 * round(a / 5)
        a = max(-89.5, min(89.5, a))
        ce.incliner(q, math.tan(math.radians(a)))

    def _placer(self, q, x, z):
        m = self.modele
        x = min(max(x, m["x_min"]), m["x_max"])
        sol = cg.z_topo(m["topo"], x)
        # près du sol, l'objet s'y pose : c'est un affleurement
        pose = abs(z - sol) * self.k * self.exag < 7 and "au_sol" in q
        q["x"], q["z"] = x, sol if pose else min(max(z, m["z_min"]), sol)
        if "au_sol" in q:
            q["au_sol"] = pose
            q["pente_sol"] = cg.ground_slope(m["topo"], x, 50.0)
        if "azimut_coupe" in q:
            q["azimut_coupe"] = cg.point_at_distance(m["trace"], x)[1]

    def _tirer(self, g):
        """Une limite que l'on tire devient un point de passage."""
        lim = g["prise"][1]
        x, z = self.T(g["depart"])
        q = point_de_passage(self.modele, lim["k"], x, z)
        if q is None:
            g["prise"] = None
            return
        self.modele.setdefault("charnieres", []).append(q)
        g["prise"], g["partie"] = ("charniere", q), "centre"
        self.choisir(g["prise"])

    # ── ce qui s'écrit à côté de la souris ──────────────────────────
    def terme(self, p):
        """La formation sous la souris."""
        for contour, _couleur, nom in reversed(
                self.modele.get("polygones") or []):
            if self._poly(contour).containsPoint(
                    p, Qt.FillRule.OddEvenFill):
                return nom
        return ""

    def dire(self, prise):
        genre, q = prise
        if genre == "limite":
            a, b = formations_de_la_limite(self.modele, q["k"])
            return "Limite %s / %s\nTirez-la pour la faire passer ailleurs." \
                % (a, b) if a else ""
        if genre == "charniere":
            return "Point de passage : %s\n%s" % (
                q.get("nom", ""), "pendage libre" if q.get("libre") else
                "pendage apparent %+.0f°" % q.get("pendage_apparent", 0))
        L = [q.get("nom") or ("Pendage posé à la main" if q.get("manuel")
                              else "Mesure structurale")]
        L.append(self.angles(q))
        L.append(SOURCES.get(q.get("source"), "") + (
            " · " + q["commentaire"] if q.get("commentaire") else ""))
        if q.get("renverse"):
            L.append("⚠ série renversée, ou pendage à corriger")
        if not q.get("actif", True):
            L.append("non utilisé")
        return "\n".join(x for x in L if x)

    @staticmethod
    def angles(q):
        if "pendage" not in q:
            return "libre" if q.get("libre") else \
                "apparent %+.0f°" % q.get("pendage_apparent", 0)
        if q.get("source") == "defaut" and "mode" not in q:
            return "pendage inconnu"
        app = math.degrees(math.atan(ce.pente(q)))
        return "%.0f° vers %03d° · apparent %+.0f°" % (
            q["pendage"], round(q["azimut"]) % 360, app)

    # ── le dessin ───────────────────────────────────────────────────
    def paintEvent(self, _ev):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QtGui.QColor("#F6F8F8"))
        m = self.modele
        if m is None:
            return
        cadre = QRectF(self.P(m["x_min"], m["z_max"]),
                       self.P(m["x_max"], m["z_min"]))
        p.fillRect(cadre, Qt.GlobalColor.white)
        p.save()
        p.setClipRect(cadre)
        for contour, couleur, _nom in m.get("polygones") or []:
            c = QtGui.QColor(couleur or "#CCCCCC")
            p.setBrush(c)
            p.setPen(QtGui.QPen(c, .6))                  # sans joint blanc
            p.drawPolygon(self._poly(contour))
        p.setBrush(Qt.BrushStyle.NoBrush)
        self._graduer(p, cadre)
        for lim in m.get("limites") or []:
            vif = self._vif("limite", lim)
            p.setPen(QtGui.QPen(VIF if vif else QtGui.QColor("#4A4F52"),
                                2.4 if vif else .9))
            for c in lim["courbes"]:
                p.drawPolyline(self._poly(c))
        if not m.get("limites"):
            p.setPen(QtGui.QPen(QtGui.QColor("#333333"), 1.0))
            for it in m["interfaces"]:
                for c in it.get("courbe") or []:
                    p.drawPolyline(self._poly(c))
        p.setPen(QtGui.QPen(BLEU, 2.0))
        for cav in m.get("cavites") or []:
            for c in cav.get("morceaux", []):
                p.drawPolyline(self._poly(c))
        p.restore()
        p.setPen(QtGui.QPen(NOIR, 1.8))
        p.drawPolyline(self._poly(m["topo"]))
        p.save()
        p.setClipRect(cadre.adjusted(-40, -40, 40, 0))
        for fa in m["failles"]:
            if len(fa.get("trace") or []) < 2:
                continue
            vif, actif = self._vif("faille", fa), fa.get("actif", True)
            s = QtGui.QPen(VIF if vif else ROUGE if actif else GRIS,
                           3.2 if vif else 2.0)
            if not actif or fa.get("source") == "defaut":
                s.setStyle(Qt.PenStyle.DashLine)
            p.setPen(s)
            p.drawPolyline(self._poly(fa["trace"]))
        p.setPen(QtGui.QPen(Qt.GlobalColor.white, .8))
        p.setBrush(BLEU)
        for q in m.get("points3d") or []:
            p.drawEllipse(self.P(q["x"], q["z"]), 3, 3)
        for genre, q in reversed(self.objets()):
            self._trait(p, genre, q)
        for prise in (self.survol, self.sel):
            if prise and prise[0] not in ("limite", "faille"):
                self._trait(p, *prise, vif=True)
        p.restore()
        if self._geste and self._geste["lance"] and self._geste["prise"]:
            self._etiquette(p, self._geste["prise"][1])

    def _vif(self, genre, q):
        return any(s and s[0] == genre and s[1] is q
                   for s in (self.sel, self.survol))

    def _poly(self, pts):
        return QtGui.QPolygonF([self.P(q[0], q[1]) for q in pts])

    def _trait(self, p, genre, q, vif=False):
        actif = q.get("actif", True)
        petit = genre == "pendage" and not q.get("manuel")
        c, a, b = self._bouts(q, DEMI * .6 if petit else DEMI)
        teinte = VIF if vif else GRIS if not actif or petit else \
            VIOLET if genre in ("charniere", "pendage") else \
            ROUGE if q.get("renverse") else NOIR
        inconnu = genre == "contact" and q.get("source") == "defaut" \
            or genre == "charniere" and q.get("libre")
        p.setPen(QtGui.QPen(Qt.GlobalColor.white, 5 if vif else 4))
        if not inconnu:
            p.drawLine(a, b)
        s = QtGui.QPen(teinte, 2.6 if vif else 1.4 if petit else 2.2)
        if inconnu or not actif:
            s.setStyle(Qt.PenStyle.DotLine)
        p.setPen(s)
        if not inconnu or vif:
            p.drawLine(a, b)
        p.setPen(QtGui.QPen(Qt.GlobalColor.white, 1.2))
        p.setBrush(teinte)
        if genre == "charniere":
            r = 5.5
            p.drawPolygon(QtGui.QPolygonF([
                c + QPointF(0, -r), c + QPointF(r, 0), c + QPointF(0, r),
                c + QPointF(-r, 0)]))
        elif not petit:
            p.drawEllipse(c, 3.6, 3.6)
        if vif:
            p.setPen(QtGui.QPen(VIF, 1.4))
            p.setBrush(Qt.GlobalColor.white)
            p.drawEllipse(a, POIGNEE, POIGNEE)
            p.drawEllipse(b, POIGNEE, POIGNEE)
        p.setBrush(Qt.BrushStyle.NoBrush)

    def _etiquette(self, p, q):
        """L'angle, en gros, pendant qu'on tourne."""
        t = self.angles(q)
        if "pendage" not in q or q.get("manuel"):
            t += "  ·  %.0f m, alt. %.0f m" % (q["x"], q["z"])
        f = QtGui.QFont(self.font())
        f.setBold(True)
        p.setFont(f)
        r = QRectF(QtGui.QFontMetricsF(f).boundingRect(t)).adjusted(
            -8, -5, 8, 5)
        c = self.P(q["x"], q["z"])
        r.moveCenter(c + QPointF(0, -DEMI - 20))
        r.moveLeft(min(max(r.left(), 4), self.width() - r.width() - 4))
        r.moveTop(max(r.top(), 4))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QColor(28, 35, 38, 225))
        p.drawRoundedRect(r, 5, 5)
        p.setPen(Qt.GlobalColor.white)
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, t)

    def _graduer(self, p, cadre):
        """Altitudes à gauche, distances en bas."""
        f = QtGui.QFont(self.font())
        f.setPointSizeF(max(6.5, f.pointSizeF() * .82))
        p.setFont(f)
        p.setClipping(False)
        m = self.modele
        for sens, k, a, b in (("z", self.k * self.exag, m["z_min"], m["z_max"]),
                              ("x", self.k, m["x_min"], m["x_max"])):
            vise = (46 if sens == "z" else 90) / k
            d = 10 ** math.floor(math.log10(vise))
            pas = next(q * d for q in (1, 2, 5, 10) if q * d >= vise)
            v = math.ceil(a / pas) * pas
            while v <= b:
                c = self.P(m["x_min"], v) if sens == "z" else \
                    self.P(v, m["z_min"])
                if 0 <= (c.y() if sens == "z" else c.x()) <= (
                        self.height() if sens == "z" else self.width()):
                    p.setPen(QtGui.QPen(QtGui.QColor(0, 0, 0, 26), 1))
                    if sens == "z":
                        p.drawLine(c, QPointF(cadre.right(), c.y()))
                    p.setPen(GRIS)
                    x = max(c.x(), 40.0)
                    y = min(c.y(), self.height() - 16.0)
                    if sens == "z":
                        p.drawText(QRectF(x - 62, c.y() - 8, 58, 16),
                                   Qt.AlignmentFlag.AlignRight
                                   | Qt.AlignmentFlag.AlignVCenter, "%g" % v)
                    else:
                        p.drawText(QRectF(c.x() - 40, y + 2, 80, 14),
                                   Qt.AlignmentFlag.AlignCenter, "%g" % v)
                v += pas
        p.setClipping(True)


def formations_de_la_limite(modele, k):
    """Les deux formations que sépare la limite de rang k."""
    from .coupe_geol_serie import serie
    U = serie(modele)
    return (U[k - 1]["formation"], U[k]["formation"]) \
        if 0 < k < len(U) else (None, None)


def point_de_passage(modele, k, x, z):
    """Une limite passera par là. Son pendage reste libre."""
    a, b = formations_de_la_limite(modele, k)
    if a is None:
        return None
    pente = 0.0
    for lim in modele.get("limites") or []:
        if lim["k"] == k:
            S = [(min(abs(p[0] - x), abs(q[0] - x)), cg.slope_between(p, q))
                 for c in lim["courbes"] for p, q in zip(c, c[1:])]
            pente = min(S, key=lambda s: s[0])[1] or 0.0 if S else 0.0
    return dict(nom=" / ".join(sorted([a, b])), formations=[a, b], x=x, z=z,
                pendage_apparent=math.degrees(math.atan(pente)), libre=True,
                actif=True)
