# -*- coding: utf-8 -*-
"""SpeleoTools — caler un plan scanné sur des stations ou des points connus.

On clique un point sur le scan, on dit lequel c'est : une station, ou ses
coordonnées. Dès le deuxième, le plan est calé ; s'il y a une polygonale, elle se
dessine par-dessus et l'on voit où le plan et la topo divergent.
"""
import os

import numpy as np
from qgis.PyQt import QtCore, QtGui, QtWidgets
from qgis.PyQt.QtCore import Qt
from qgis.core import QgsProject, QgsRasterLayer

from . import calage
from .controle.lecture import court
from .topo_image import apercu

ROUGE, BLEU, VERT = "#D50000", "#1A237E", "#00897B"
TOUTES = "toutes les cavités"


def _m(x):
    return ("%.1f m" % x).replace(".", ",")


class Reseau:
    """Ce qu'on connaît sur le terrain : des points nommés, et parfois les
    visées qui les relient."""

    def __init__(self, positions, epsg=None):
        self.positions, self.epsg = positions, epsg
        self.noms = sorted(positions)
        self.xy = np.array([positions[s][:2] for s in self.noms],
                           float).reshape(-1, 2)
        self.tirs, self.cavites = np.zeros((0, 4)), np.array([], str)
        self.de = np.array([""] * len(self.noms))
        self.cavite_de = lambda s: ""

    @classmethod
    def de_therion(cls, projet, modele):
        """`projet` et `modele` : voir `controle.modele`."""
        utiles = {s for v, _ in modele.paires for s in (v.de, v.vers)}
        r = cls({s: p for s, p in modele.positions.items() if s in utiles},
                projet.epsg)
        r.tirs = np.array([t.a[:2] + t.b[:2] for _v, t in modele.paires])
        r.cavites = np.array([projet.cavite(v.survey)
                              for v, _ in modele.paires])
        connues = {}
        for s in r.noms:
            connues.setdefault(s.partition("@")[2], s)
        connues = {k: projet.cavite_de(s) for k, s in connues.items()}
        r.de = np.array([connues[s.partition("@")[2]] for s in r.noms])
        r.cavite_de = projet.cavite_de
        r._chercher = projet.lu.trouver
        return r

    def _chercher(self, nom):
        q = [s for s in self.noms if court(s) == court(nom)
             and s.startswith(nom)]
        if len(q) != 1:
            raise ValueError(
                "Station « %s » introuvable." % nom if not q else
                "Plusieurs stations « %s » : %s." % (nom, ", ".join(q[:4])))
        return q[0]

    def trouver(self, nom, montrees):
        """Nom complet ; à égalité, celui qu'on montre."""
        nom = nom.strip()
        q = calage.coordonnees(nom)
        if q:
            return "%.2f %.2f" % q
        if nom not in self.positions:
            try:
                nom = self._chercher(nom)
            except ValueError:
                q = [s for s, ici in zip(self.noms, montrees)
                     if ici and court(s) == nom]
                if len(q) != 1:
                    raise
                nom = q[0]
        if nom not in self.positions:
            raise ValueError("Station « %s » : pas de position calculée."
                             % nom)
        return nom

    def position(self, nom):
        """(x, y) d'une station ou de coordonnées écrites, ou None."""
        p = self.positions.get(nom)
        return tuple(p[:2]) if p is not None else calage.coordonnees(nom)


class _Scan(QtWidgets.QGraphicsView):
    """Le scan, qu'on déplace et qu'on grossit ; un clic désigne un point."""

    clic = QtCore.pyqtSignal(float, float)

    def __init__(self, image, k, fenetre):
        super().__init__(fenetre)
        self.f = fenetre
        scene = QtWidgets.QGraphicsScene(self)
        i = scene.addPixmap(QtGui.QPixmap.fromImage(image))
        i.setScale(k)                    # la scène est en pixels d'origine
        i.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self.cadre = QtCore.QRectF(0, 0, image.width() * k,
                                   image.height() * k)
        marge = .25 * max(self.cadre.width(), self.cadre.height())
        scene.setSceneRect(self.cadre.adjusted(-marge, -marge, marge, marge))
        self.setScene(scene)
        self.setBackgroundBrush(QtGui.QColor("#5b666d"))
        self.setTransformationAnchor(self.ViewportAnchor.AnchorUnderMouse)
        self.setViewportUpdateMode(self.ViewportUpdateMode.FullViewportUpdate)
        self.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        self.viewport().setCursor(Qt.CursorShape.CrossCursor)
        self._debut = self._pan = None

    def tout_voir(self):
        self.fitInView(self.cadre, Qt.AspectRatioMode.KeepAspectRatio)

    def wheelEvent(self, e):
        z = 1.25 if e.angleDelta().y() > 0 else .8
        n = self.transform().m11() * z
        if .5 * min(self.width() / self.cadre.width(),
                    self.height() / self.cadre.height()) < n < 20:
            self.scale(z, z)

    # glisser déplace, cliquer sans bouger désigne
    def mousePressEvent(self, e):
        self._debut, self._pan = e.pos(), e.pos()

    def mouseMoveEvent(self, e):
        if self._pan is None:
            return
        if (e.pos() - self._debut).manhattanLength() > 5 or \
                self.viewport().cursor().shape() == Qt.CursorShape.ClosedHandCursor:
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            d = e.pos() - self._pan
            self._pan = e.pos()
            for barre, pas in ((self.horizontalScrollBar(), d.x()),
                               (self.verticalScrollBar(), d.y())):
                barre.setValue(barre.value() - pas)

    def mouseReleaseEvent(self, e):
        glisse = self.viewport().cursor().shape() == Qt.CursorShape.ClosedHandCursor
        self.viewport().setCursor(Qt.CursorShape.CrossCursor)
        if self._debut is not None and not glisse and \
                e.button() == Qt.MouseButton.LeftButton:
            p = self.mapToScene(e.pos())
            if self.cadre.contains(p):
                self.clic.emit(p.x(), p.y())
        self._debut = self._pan = None

    def drawForeground(self, p, _rect):
        """Tout se dessine en pixels d'écran : traits et noms restent nets."""
        t = self.viewportTransform()
        p.save()
        p.resetTransform()
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        self.f.dessiner(p, np.array([[t.m11(), t.m22()], [t.dx(), t.dy()]]),
                        self.viewport().width(), self.viewport().height())
        p.restore()


class CalerScan(QtWidgets.QDialog):
    """`caler(calage, points)`, s'il est donné, reçoit le résultat ; sinon la
    fenêtre place elle-même le scan sur la carte."""

    def __init__(self, source, reseau, dossier, iface=None, parent=None,
                 caler=None):
        super().__init__(parent)
        self.source, self.reseau = source, reseau
        self.dossier, self.iface, self.caler = dossier, iface, caler
        self.points = []                 # [(station, x, y)]
        self.attente, self.calage, self.faux = None, None, None
        nom = os.path.splitext(os.path.basename(source))[0]
        self.base = os.path.join(dossier, "scan_" + nom)
        image, k = apercu(source, 5000)
        self._construire(image, k)
        self.points = [p for p in calage.lire(self.base + ".csv")
                       if reseau.position(p[0])]
        self._calculer()

    # ── fenêtre ─────────────────────────────────────────────────────
    def _construire(self, image, k):
        self.setWindowTitle("Caler : " + os.path.basename(self.source))
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowMaximizeButtonHint)
        self.resize(1150, 760)
        h = QtWidgets.QHBoxLayout(self)
        self.vue = _Scan(image, k, self)
        self.vue.clic.connect(self.cliquer)
        h.addWidget(self.vue, 1)
        cote = QtWidgets.QWidget()
        cote.setFixedWidth(330)
        v = QtWidgets.QVBoxLayout(cote)
        v.setContentsMargins(8, 0, 0, 0)
        h.addWidget(cote)
        self.labAide = QtWidgets.QLabel()
        self.labAide.setWordWrap(True)
        v.addWidget(self.labAide)
        ligne = QtWidgets.QHBoxLayout()
        self.editNom = QtWidgets.QLineEdit()
        self.editNom.setPlaceholderText("station, ou coordonnées X Y")
        self.editNom.setToolTip("12, 12@survey, ou 700123,4 6500456,7 dans le "
                                "système du projet")
        self.editNom.returnPressed.connect(self.nommer)
        c = QtWidgets.QCompleter(self.reseau.noms, self)
        c.setFilterMode(Qt.MatchFlag.MatchStartsWith)
        c.setMaxVisibleItems(12)
        self.editNom.setCompleter(c)
        ligne.addWidget(self.editNom, 1)
        self.btnNommer = self._bouton("Valider", self.nommer)
        ligne.addWidget(self.btnNommer)
        v.addLayout(ligne)
        self.table = t = QtWidgets.QTableWidget(0, 2)
        t.setHorizontalHeaderLabels(["Station", "Écart"])
        t.horizontalHeader().setSectionResizeMode(
            0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        t.verticalHeader().hide()
        t.setEditTriggers(t.EditTrigger.NoEditTriggers)
        t.setSelectionBehavior(t.SelectionBehavior.SelectRows)
        t.itemSelectionChanged.connect(self.vue.viewport().update)
        t.itemDoubleClicked.connect(self._montrer_point)
        v.addWidget(t, 1)
        self.btnRetirer = self._bouton("Retirer ce point", self.retirer)
        v.addWidget(self.btnRetirer)
        self.labBilan = QtWidgets.QLabel()
        self.labBilan.setWordWrap(True)
        self.labBilan.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(self.labBilan)
        f = QtWidgets.QFormLayout()
        self.combo = QtWidgets.QComboBox()
        self.combo.addItems([TOUTES] + sorted(set(
            self.reseau.cavites.tolist())))
        self.combo.activated.connect(self._choisir_cavite)
        self._cavite_choisie = False
        self.combo.currentIndexChanged.connect(
            lambda *_: self.vue.viewport().update())
        f.addRow("Montrer :", self.combo)
        self.chkNoms = QtWidgets.QCheckBox("Noms des stations")
        self.chkNoms.setChecked(True)
        self.chkNoms.toggled.connect(
            lambda *_: self.vue.viewport().update())
        f.addRow("", self.chkNoms)
        v.addLayout(f)
        # une seule cavité, ou aucune : rien à choisir
        for w in (self.combo, f.labelForField(self.combo)):
            w.setVisible(self.combo.count() > 2)
        self.chkNoms.setVisible(bool(self.reseau.noms))
        self.btnCaler = self._bouton("Caler le plan avec ces points",
                                     self._valider)
        v.addWidget(self.btnCaler)
        self.btnCaler.setVisible(self.caler is not None)
        self.btnCarte = self._bouton("Placer le scan sur la carte",
                                     self.placer)
        self.btnImage = self._bouton("Enregistrer l'image", self.enregistrer)
        for b in (self.btnCarte, self.btnImage):
            v.addWidget(b)
            b.setVisible(self.caler is None)
        v.addWidget(self._bouton("Fermer", self.accept))

    @staticmethod
    def _bouton(texte, action):
        b = QtWidgets.QPushButton(texte)
        b.setAutoDefault(False)
        b.clicked.connect(lambda *_: action())
        return b

    def showEvent(self, e):
        super().showEvent(e)
        self.vue.tout_voir()

    def _choisir_cavite(self, *_):
        self._cavite_choisie = True

    # ── points ──────────────────────────────────────────────────────
    def cliquer(self, x, y):
        """Un point du scan ; reste à le nommer. Dès que le calage existe, la
        station la plus proche est proposée."""
        self.attente = (x, y)
        self.editNom.clear()
        if self.calage is not None:
            m = self._visibles(self.reseau.de)
            d = np.hypot(*(self.reseau.xy[m] - self.calage.vers_terrain(
                [(x, y)])[0]).T)
            # une polygonale serrée propose ; quelques points épars, non
            if len(d) and (len(self.reseau.tirs) or d.min()
                           * self.calage.pixels_par_metre < 40):
                self.editNom.setText(np.array(
                    self.reseau.noms)[m][d.argmin()])
                self.editNom.selectAll()
        self.editNom.setFocus()
        self._dire()
        self.vue.viewport().update()

    def nommer(self):
        if self.attente is None or not self.editNom.text().strip():
            return
        try:
            s = self.reseau.trouver(self.editNom.text(),
                                    self._visibles(self.reseau.de))
        except ValueError as e:
            self._dire("<span style='color:%s'>%s</span>" % (ROUGE, e))
            return
        self.points = [p for p in self.points if p[0] != s] + [
            (s,) + tuple(self.attente)]
        self.attente = None
        self.editNom.clear()
        if not self._cavite_choisie:
            if s in self.reseau.positions:
                self.combo.setCurrentIndex(max(0, self.combo.findText(
                    self.reseau.cavite_de(s))))
        self._calculer()
        self._garder()

    def retirer(self):
        for i in sorted({q.row() for q in self.table.selectedIndexes()},
                        reverse=True):
            del self.points[i]
        self._calculer()
        self._garder()

    def _garder(self):
        try:
            calage.ecrire(self.base + ".csv", self.points)
        except OSError as e:
            self._dire("⚠ Le calage n'est pas enregistré : %s" % e)

    def _montrer_point(self, item):
        _s, x, y = self.points[item.row()]
        self.vue.centerOn(x, y)

    # ── calcul ──────────────────────────────────────────────────────
    def _calculer(self):
        P = [self.reseau.position(s) + (x, y)
             for s, x, y in self.points]
        self.calage = self.faux = None
        message = ""
        if len(P) > 1:
            try:
                miroir = calage.retourne(P)
                self.calage = calage.Calage(P, miroir)
                self.faux = None if miroir else calage.suspect(P)
                if miroir:
                    message = ("⚠ Ce plan est vu à l'envers, comme par "
                               "transparence.<br>") + (
                        "Retournez-le d'abord avec « Tourner… ».<br>"
                        if self.caler else "")
            except ValueError as e:
                message = "⚠ %s" % e
        c = self.calage
        if c is not None:
            message += "<b>%s pixels par mètre</b>, nord tourné de %s°." % (
                ("%.2f" % c.pixels_par_metre).replace(".", ","),
                ("%.1f" % c.rotation).replace(".", ","))
            if len(P) > 2:
                message += "<br>Écart moyen : <b>%s</b>." % _m(c.moyen)
            else:
                message += ("<br>Deux points ne se contrôlent pas : ajoutez-en "
                            "un troisième, loin des autres.")
            if self.faux is not None:
                message += ("<br><span style='color:%s'>Sans %s, les autres "
                            "s'accordent : vérifiez ce clic ou ce nom. S'il est "
                            "bon, le plan et la topo divergent là.</span>" % (
                                ROUGE, court(self.points[self.faux][0])))
        self.labBilan.setText(message)
        t = self.table
        t.setRowCount(len(P))
        for i, (s, _x, _y) in enumerate(self.points):
            e = _m(c.ecarts[i]) if c is not None and len(P) > 2 else ""
            for j, texte in enumerate((court(s), e)):
                q = QtWidgets.QTableWidgetItem(texte)
                q.setToolTip(s)
                if i == self.faux:
                    q.setForeground(QtGui.QBrush(QtGui.QColor(ROUGE)))
                t.setItem(i, j, q)
        for b in (self.btnCarte, self.btnImage):
            b.setEnabled(c is not None)
        self.btnCaler.setEnabled(c is not None and not c.miroir)
        self.btnRetirer.setEnabled(bool(P))
        self._dire()
        self.vue.viewport().update()

    def _dire(self, erreur=""):
        self.editNom.setEnabled(self.attente is not None)
        self.btnNommer.setEnabled(self.attente is not None)
        if erreur:
            t = erreur
        elif self.attente is not None:
            t = ("Quel point est-ce ? Tapez le nom de la station, ou ses "
                 "coordonnées, puis Entrée.")
        elif len(self.points) < 2:
            t = ("Cliquez sur le scan un point que vous reconnaissez : une "
                 "station, une entrée. Il en faut deux, mieux trois ou plus, "
                 "bien écartés.")
        else:
            t = ("Cliquez d'autres stations pour contrôler. La roulette "
                 "grossit, glisser déplace.")
        self.labAide.setText(t)

    def _visibles(self, cavites):
        c = self.combo.currentText()
        return np.ones(len(cavites), bool) if c == TOUTES else cavites == c

    # ── dessin ──────────────────────────────────────────────────────
    def dessiner(self, p, t, w, h, e=1.0):
        """Polygonale, noms et points. `t` : échelle puis décalage, des pixels
        du scan vers ceux du support ; `e` : grossissement des traits."""
        police = QtGui.QFont(self.font())
        police.setPixelSize(max(8, int(round(12 * e))))
        p.setFont(police)
        c = self.calage
        if c is not None:
            m = self._visibles(self.reseau.cavites)
            A = np.hstack([c.vers_image(self.reseau.tirs[m][:, i:i + 2]) * t[0] + t[1]
                           for i in (0, 2)])
            A = A[(A[:, ::2].max(1) > 0) & (A[:, ::2].min(1) < w)
                  & (A[:, 1::2].max(1) > 0) & (A[:, 1::2].min(1) < h)]
            p.setPen(QtGui.QPen(QtGui.QColor(ROUGE), 1.6 * e))
            p.drawLines([QtCore.QLineF(*q) for q in A.tolist()])
            if self.chkNoms.isChecked() and self.reseau.noms:
                self._noms(p, t, w, h, e)
            # le trait qui va du clic à la place calculée
            p.setPen(QtGui.QPen(QtGui.QColor(VERT), 2 * e, Qt.PenStyle.DotLine))
            for s, x, y in self.points:
                a = np.array((x, y)) * t[0] + t[1]
                b = c.vers_image([self.reseau.position(s)])[0] * t[0] \
                    + t[1]
                p.drawLine(QtCore.QLineF(*a, *b))
        choisis = {q.row() for q in self.table.selectedIndexes()}
        p.setBrush(Qt.BrushStyle.NoBrush)
        for i, (s, x, y) in enumerate(self.points):
            a = QtCore.QPointF(*(np.array((x, y)) * t[0] + t[1]))
            p.setPen(QtGui.QPen(QtGui.QColor(ROUGE if i == self.faux
                                             else VERT),
                                (4 if i in choisis else 2.4) * e))
            p.drawEllipse(a, 7 * e, 7 * e)
            if c is None:
                p.drawText(a + QtCore.QPointF(10 * e, -6 * e), court(s))
        if self.attente is not None:
            a = np.array(self.attente) * t[0] + t[1]
            p.setPen(QtGui.QPen(QtGui.QColor("#FF6F00"), 2.4 * e))
            for d in ((9, 0), (0, 9)):
                d = np.array(d) * e
                p.drawLine(QtCore.QLineF(*(a - d), *(a + d)))

    def _noms(self, p, t, w, h, e):
        """Les noms qui tiennent : un par case d'écran."""
        m = self._visibles(self.reseau.de)
        Q = self.calage.vers_image(self.reseau.xy[m]) * t[0] + t[1]
        dedans = (Q[:, 0] > 0) & (Q[:, 0] < w) & (Q[:, 1] > 0) & (Q[:, 1] < h)
        noms, prises = np.array(self.reseau.noms)[m][dedans], set()
        for s, (x, y) in zip(noms.tolist(), Q[dedans].tolist()):
            i, j = int(x // (58 * e)), int(y // (20 * e))
            if any((i + a, j + b) in prises for a in (-1, 0, 1)
                   for b in (-1, 0, 1)):
                continue
            prises.add((i, j))
            ici = QtCore.QPointF(x + 5 * e, y - 4 * e)
            chemin = QtGui.QPainterPath()
            chemin.addText(ici, p.font(), court(s))
            p.strokePath(chemin, QtGui.QPen(QtGui.QColor(255, 255, 255, 210),
                                            3 * e))
            p.fillPath(chemin, QtGui.QBrush(QtGui.QColor(BLEU)))

    def _valider(self):
        self.caler(self.calage, self.points)
        self.accept()

    # ── sorties ─────────────────────────────────────────────────────
    def placer(self):
        """Le scan devient une couche, sous la cavité."""
        sortie, n = self.base + ".tif", 2
        projet = QgsProject.instance()
        # une couche déjà chargée tient son fichier : on en écrit un autre
        prises = {os.path.normcase(os.path.normpath(c.source()))
                  for c in projet.mapLayers().values()}
        while os.path.normcase(os.path.normpath(sortie)) in prises:
            sortie = "%s_%d.tif" % (self.base, n)
            n += 1
        QtWidgets.QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            calage.placer(self.source, sortie, self.calage, self.reseau.epsg)
        except (OSError, RuntimeError) as e:
            QtWidgets.QMessageBox.warning(self, "Placer le scan", str(e))
            return None
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        couche = QgsRasterLayer(sortie, "Scan " + os.path.splitext(
            os.path.basename(self.source))[0])
        if not couche.isValid():
            QtWidgets.QMessageBox.warning(self, "Placer le scan",
                                          "QGIS ne lit pas %s." % sortie)
            return None
        projet.addMapLayer(couche, False)
        projet.layerTreeRoot().addLayer(couche)      # tout en bas
        if self.iface is not None:
            try:
                self.iface.setActiveLayer(couche)
                self.iface.zoomToActiveLayer()
            except Exception:                         # pragma: no cover
                pass
        self.labAide.setText("Le scan est sur la carte, sous les autres "
                             "couches : %s." % os.path.basename(sortie))
        return couche

    def enregistrer(self):
        """Le scan avec la polygonale par-dessus, en PNG."""
        image, k = apercu(self.source, 8000)
        image = image.convertToFormat(QtGui.QImage.Format.Format_RGB32)
        p = QtGui.QPainter(image)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        self.dessiner(p, np.array([[1 / k, 1 / k], [0, 0]]), image.width(),
                      image.height(), max(1.0, max(
                          image.width(), image.height()) / 1800.0))
        p.end()
        sortie = self.base + "_superposition.png"
        if not image.save(sortie):
            QtWidgets.QMessageBox.warning(
                self, "Enregistrer l'image", "Impossible d'écrire %s." % sortie)
            return None
        self.labAide.setText("Enregistré : %s." % sortie)
        return sortie
