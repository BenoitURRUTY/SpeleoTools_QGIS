"""Tourner un scan : l'image pivote, l'original n'est jamais modifié.

Un scan sort souvent couché, à l'envers ou un peu penché. Ce module en écrit une
copie droite. Tout passe par GDAL, qui lit aussi les TIFF, les PDF et les images
trop grandes pour la mémoire.
"""
import math
import os
import uuid

from qgis.PyQt import QtCore, QtGui, QtWidgets
from qgis.PyQt.QtCore import Qt

HORIZONTALE, VERTICALE, NORD = range(3)


# ── calcul ──────────────────────────────────────────────────────────────

def normaliser(angle):
    """Angle ramené entre -180 (exclu) et 180 degrés."""
    a = math.fmod(angle, 360.0)
    if a <= -180.0:
        a += 360.0
    elif a > 180.0:
        a -= 360.0
    return a + 0.0


def angle_pour(p1, p2, but):
    """Rotation, en degrés horaires, qui range la ligne p1 → p2.

    Les points sont en pixels, y vers le bas. Une horizontale ou une verticale
    prend le plus petit angle ; le nord doit pointer vers le haut, la ligne est
    donc orientée.
    """
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    if math.hypot(dx, dy) < 1e-9:
        return None
    direction = math.degrees(math.atan2(dy, dx))        # horaire, y en bas
    if but == NORD:
        return normaliser(-90.0 - direction)
    cible = 0.0 if but == HORIZONTALE else 90.0
    a = math.fmod(cible - direction, 180.0)
    if a > 90.0:
        a -= 180.0
    elif a <= -90.0:
        a += 180.0
    return a + 0.0


def _cos_sin(angle):
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    if abs(angle / 90.0 - round(angle / 90.0)) < 1e-9:   # quarts de tour exacts
        c, s = float(round(c)), float(round(s))
    return c, s


def _en_octets(gdal, source, chemin):
    """VRT de l'image en gris ou en RVB sur 8 bits, sans coordonnées."""
    ds = gdal.Open(source)
    if ds is None:
        raise IOError("Image illisible : %s" % source)
    bande = ds.GetRasterBand(1)
    options = {"format": "VRT"}
    if bande.GetColorTable() is not None:
        options["rgbExpand"] = "rgb"
    else:
        if ds.RasterCount > 3:
            options["bandList"] = [1, 2, 3]
        elif ds.RasterCount == 2:
            options["bandList"] = [1]
        if bande.GetMetadataItem("NBITS", "IMAGE_STRUCTURE") == "1":
            options["scaleParams"] = [[0, 1, 0, 255]]
        elif bande.DataType != gdal.GDT_Byte:
            options["scaleParams"] = [[]]
            options["outputType"] = gdal.GDT_Byte
    vrt = gdal.Translate(chemin, ds, **options)
    if vrt is None:
        raise IOError("Image illisible : %s" % source)
    return vrt


def tourner_image(source, sortie, angle, miroir=False, progres=None):
    """Écrit `source` tournée de `angle` degrés horaires dans `sortie`.

    `miroir` retourne l'image gauche-droite, avant la rotation. Le fond ajouté
    dans les coins est blanc. Les quarts de tour ne touchent à aucun pixel.
    """
    from osgeo import gdal
    if os.path.abspath(source) == os.path.abspath(sortie):
        raise IOError("La copie ne peut pas remplacer l'original.")
    memoire = ["/vsimem/%s.vrt" % uuid.uuid4().hex for _ in range(2)]
    ds = tournee = None
    try:
        ds = _en_octets(gdal, source, memoire[0])
        w, h = ds.RasterXSize, ds.RasterYSize
        c, s = _cos_sin(angle)
        m = -1.0 if miroir else 1.0
        # colonne → x, ligne → y, y vers le haut pour GDAL
        x0 = c * w if miroir else 0.0
        y0 = s * w if miroir else 0.0
        ds.SetGCPs([], "")
        ds.SetProjection("")
        ds.SetGeoTransform((x0, m * c, -s, -y0, -m * s, -c))
        coins = [(c * x - s * y, -(s * x + c * y))
                 for x in (0, w) for y in (0, h)]
        droit = abs(angle / 90.0 - round(angle / 90.0)) < 1e-9
        xs, ys = [p[0] for p in coins], [p[1] for p in coins]
        larg = max(1, int(math.ceil(max(xs) - min(xs) - 1e-6)))
        haut = max(1, int(math.ceil(max(ys) - min(ys) - 1e-6)))
        tournee = gdal.Warp(
            memoire[1], ds, format="VRT",
            outputBounds=(min(xs), max(ys) - haut, min(xs) + larg, max(ys)),
            width=larg, height=haut, errorThreshold=0,
            resampleAlg="near" if droit else "cubic",
            warpOptions=["INIT_DEST=255"])
        if tournee is None:
            raise IOError("La rotation a échoué : %s" % gdal.GetLastErrorMsg())
        jpeg = sortie.lower().endswith((".jpg", ".jpeg"))

        def suivi(part, _texte, _donnees):
            if progres is not None:
                progres(part)
            return 1
        avant = gdal.GetConfigOption("GDAL_PAM_ENABLED")
        gdal.SetConfigOption("GDAL_PAM_ENABLED", "NO")   # pas de .aux.xml
        try:
            copie = gdal.GetDriverByName("JPEG" if jpeg else "PNG").CreateCopy(
                sortie, tournee, 0, ["QUALITY=95"] if jpeg else [],
                callback=suivi)
        finally:
            gdal.SetConfigOption("GDAL_PAM_ENABLED", avant)
        if copie is None:
            raise IOError("Écriture impossible : %s" % sortie)
        copie = None
        return larg, haut
    finally:
        ds = tournee = None
        for f in reversed(memoire):
            gdal.Unlink(f)


def nom_libre(source):
    """`plan.tif` → `plan_tourne.png`, sans écraser un fichier existant."""
    base, ext = os.path.splitext(source)
    ext = ext if ext.lower() in (".jpg", ".jpeg") else ".png"
    chemin, k = base + "_tourne" + ext, 2
    while os.path.exists(chemin):
        chemin = "%s_tourne_%d%s" % (base, k, ext)
        k += 1
    return chemin


def apercu(source, cote=1400):
    """QImage réduite de l'image, et le nombre de pixels d'origine par pixel."""
    from osgeo import gdal
    memoire = ["/vsimem/%s.vrt" % uuid.uuid4().hex,
               "/vsimem/%s.bmp" % uuid.uuid4().hex]
    ds = petite = None
    try:
        ds = _en_octets(gdal, source, memoire[0])
        k = max(1.0, max(ds.RasterXSize, ds.RasterYSize) / float(cote))
        petite = gdal.Translate(
            memoire[1], ds, format="BMP",
            width=max(1, int(round(ds.RasterXSize / k))),
            height=max(1, int(round(ds.RasterYSize / k))),
            resampleAlg="average")
        if petite is None:
            raise IOError("Aperçu impossible : %s" % source)
        petite = None
        taille = gdal.VSIStatL(memoire[1]).size
        f = gdal.VSIFOpenL(memoire[1], "rb")
        octets = bytes(gdal.VSIFReadL(1, taille, f))
        gdal.VSIFCloseL(f)
        image = QtGui.QImage.fromData(octets, "BMP")
        if image.isNull():
            raise IOError("Aperçu impossible : %s" % source)
        return image, k
    finally:
        ds = petite = None
        for f in memoire:
            gdal.Unlink(f)


# ── fenêtre ─────────────────────────────────────────────────────────────

class _Vue(QtWidgets.QWidget):
    """L'image telle qu'elle sortira, avec un quadrillage pour juger."""

    ligne = QtCore.pyqtSignal(object, object)

    def __init__(self, image, parent=None):
        super().__init__(parent)
        self.image = image
        self.angle = 0.0
        self.miroir = False
        self.points = None              # None : on ne trace pas
        self.souris = None
        self.setMinimumSize(360, 300)
        self.setMouseTracking(True)

    def transformation(self):
        """Pixels de l'aperçu → pixels de la fenêtre."""
        w, h = self.image.width(), self.image.height()
        c, s = _cos_sin(self.angle)
        larg, haut = abs(w * c) + abs(h * s), abs(w * s) + abs(h * c)
        k = min((self.width() - 16) / larg, (self.height() - 16) / haut)
        t = QtGui.QTransform()
        t.translate(self.width() / 2.0, self.height() / 2.0)
        t.scale(k, k)
        t.rotate(self.angle)
        if self.miroir:
            t.scale(-1, 1)
        t.translate(-w / 2.0, -h / 2.0)
        return t

    def paintEvent(self, _event):
        p = QtGui.QPainter(self)
        p.setRenderHints(QtGui.QPainter.RenderHint.Antialiasing
                         | QtGui.QPainter.RenderHint.SmoothPixmapTransform)
        p.fillRect(self.rect(), QtGui.QColor("#5b666d"))
        t = self.transformation()
        cadre = t.mapRect(QtCore.QRectF(self.image.rect()))
        p.fillRect(cadre, Qt.GlobalColor.white)
        p.setTransform(t)
        p.drawImage(0, 0, self.image)
        p.resetTransform()
        p.setPen(QtGui.QPen(QtGui.QColor(20, 112, 122, 70), 1))
        for i in range(1, 8):
            x = cadre.left() + cadre.width() * i / 8.0
            y = cadre.top() + cadre.height() * i / 8.0
            p.drawLine(QtCore.QPointF(x, cadre.top()),
                       QtCore.QPointF(x, cadre.bottom()))
            p.drawLine(QtCore.QPointF(cadre.left(), y),
                       QtCore.QPointF(cadre.right(), y))
        if self.points:
            a = self.points[0]
            p.setPen(QtGui.QPen(QtGui.QColor("#c83c14"), 2))
            if self.souris is not None:
                p.drawLine(a, self.souris)
            p.setBrush(QtGui.QColor("#c83c14"))
            p.drawEllipse(a, 4, 4)

    def tracer(self, actif):
        self.points = [] if actif else None
        self.setCursor(Qt.CursorShape.CrossCursor if actif else Qt.CursorShape.ArrowCursor)
        self.update()

    def mousePressEvent(self, event):
        if self.points is None:
            return
        if event.button() != Qt.MouseButton.LeftButton:
            self.points = []
            self.update()
            return
        self.points.append(QtCore.QPointF(event.pos()))
        if len(self.points) == 2:
            a, b = self.points
            self.tracer(False)
            self.ligne.emit(a, b)
        self.update()

    def mouseMoveEvent(self, event):
        if self.points:
            self.souris = QtCore.QPointF(event.pos())
            self.update()


class TournerImage(QtWidgets.QDialog):
    """Choisir de combien tourner, en voyant le résultat."""

    def __init__(self, source, angle=0.0, miroir=False, parent=None):
        super().__init__(parent)
        self.source = source
        image, _ = apercu(source)
        self.setWindowTitle("Tourner l'image : " + os.path.basename(source))
        self.resize(860, 700)
        v = QtWidgets.QVBoxLayout(self)

        ligne = QtWidgets.QHBoxLayout()
        self.boutons = {}
        for texte, pas in (("↺  90° à gauche", -90), ("↻  90° à droite", 90),
                           ("180°", 180)):
            b = self.boutons[pas] = QtWidgets.QPushButton(texte)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, a=pas: self.ajouter(a))
            ligne.addWidget(b)
        self.caseMiroir = QtWidgets.QCheckBox("Retourner gauche-droite")
        ligne.addWidget(self.caseMiroir)
        ligne.addStretch(1)
        ligne.addWidget(QtWidgets.QLabel("Angle"))
        self.spinAngle = QtWidgets.QDoubleSpinBox()
        self.spinAngle.setRange(-180.0, 180.0)
        self.spinAngle.setDecimals(2)
        self.spinAngle.setSingleStep(0.1)
        self.spinAngle.setSuffix(" °")
        self.spinAngle.setWrapping(True)
        self.spinAngle.setToolTip("Positif : dans le sens des aiguilles "
                                  "d'une montre.")
        ligne.addWidget(self.spinAngle)
        v.addLayout(ligne)

        ligne = QtWidgets.QHBoxLayout()
        ligne.addWidget(QtWidgets.QLabel("Image penchée ? Tracez une ligne qui"))
        self.comboBut = QtWidgets.QComboBox()
        self.comboBut.addItems(["doit être horizontale",
                                "doit être verticale",
                                "va vers le nord (base → pointe)"])
        ligne.addWidget(self.comboBut)
        self.btnLigne = QtWidgets.QPushButton("2 clics sur l'image")
        self.btnLigne.setCheckable(True)
        self.btnLigne.setAutoDefault(False)
        ligne.addWidget(self.btnLigne)
        ligne.addStretch(1)
        v.addLayout(ligne)

        self.vue = _Vue(image, self)
        v.addWidget(self.vue, 1)
        aide = QtWidgets.QLabel(
            "L'image d'origine n'est pas modifiée : une copie tournée est "
            "écrite à côté.")
        aide.setWordWrap(True)
        v.addWidget(aide)
        bas = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        self.btnOk = bas.addButton("Enregistrer et charger",
                                   QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole)
        bas.button(QtWidgets.QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        bas.accepted.connect(self.accept)
        bas.rejected.connect(self.reject)
        v.addWidget(bas)

        self.spinAngle.valueChanged.connect(self._montrer)
        self.caseMiroir.toggled.connect(self._montrer)
        self.btnLigne.toggled.connect(self.vue.tracer)
        self.vue.ligne.connect(self._redresser)
        self.spinAngle.setValue(normaliser(angle))
        self.caseMiroir.setChecked(miroir)
        self._montrer()

    def ajouter(self, pas):
        self.spinAngle.setValue(normaliser(self.spinAngle.value() + pas))

    def _montrer(self, *_):
        self.vue.angle = self.spinAngle.value()
        self.vue.miroir = self.caseMiroir.isChecked()
        self.vue.update()
        self.btnOk.setEnabled(abs(self.vue.angle) > 1e-9 or self.vue.miroir)

    def _redresser(self, a, b):
        self.btnLigne.setChecked(False)
        # la ligne est lue sur l'image déjà tournée : l'angle s'ajoute
        plus = angle_pour((a.x(), a.y()), (b.x(), b.y()),
                          self.comboBut.currentIndex())
        if plus is not None:
            self.ajouter(plus)
