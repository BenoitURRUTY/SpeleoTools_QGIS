"""Tourner un scan : la copie, l'aperçu et le bouton de Topo ancienne.

    QT_QPA_PLATFORM=offscreen python3 tests/run_qgis_image_tests.py
"""
import math
import os
import shutil
import sys
import tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
W = tempfile.mkdtemp(prefix="speleo_image_")
shutil.copytree(os.path.dirname(ICI), os.path.join(W, "SpeleoTools"),
                ignore=shutil.ignore_patterns("__pycache__", "tests"))
sys.path[:0] = [W, os.environ.get(
    "QGIS_PLUGINS", "/usr/share/qgis/python/plugins")]

from qgis.testing import start_app                              # noqa: E402
from qgis.testing.mocked import get_iface                       # noqa: E402
app = start_app()
import numpy as np                                              # noqa: E402
from osgeo import gdal                                          # noqa: E402
from qgis.core import QgsCoordinateReferenceSystem, QgsProject  # noqa: E402
from qgis.PyQt import QtCore, QtWidgets                         # noqa: E402

boites = []
for nom in ("information", "warning", "critical"):
    setattr(QtWidgets.QMessageBox, nom,
            staticmethod(lambda *a, **k: boites.append(a[2])))
from SpeleoTools import speleo_tools as st, topo_image as ti    # noqa: E402


def ecrire(chemin, tableau, pilote="PNG", palette=None, options=()):
    t = tableau if tableau.ndim == 3 else tableau[None]
    m = gdal.GetDriverByName("MEM").Create("", t.shape[2], t.shape[1],
                                           t.shape[0], gdal.GDT_Byte)
    for i in range(t.shape[0]):
        m.GetRasterBand(i + 1).WriteArray(t[i])
    if palette:
        c = gdal.ColorTable()
        for i, rvb in enumerate(palette):
            c.SetColorEntry(i, rvb + (255,))
        m.GetRasterBand(1).SetColorTable(c)
    gdal.GetDriverByName(pilote).CreateCopy(chemin, m, 0, list(options))
    return chemin


def lire(chemin):
    return gdal.Open(chemin).ReadAsArray()


# ── quarts de tour et miroir : exacts, au pixel près ────────────────
alea = np.random.default_rng(1)
scan = alea.integers(0, 256, (3, 40, 70), dtype=np.uint8)
original = ecrire(os.path.join(W, "scan.png"), scan)
avant = open(original, "rb").read()
for angle, miroir, attendu in (
        (90, False, np.rot90(scan, -1, (1, 2))),
        (-90, False, np.rot90(scan, 1, (1, 2))),
        (180, False, scan[:, ::-1, ::-1]),
        (0, True, scan[:, :, ::-1]),
        (90, True, np.rot90(scan[:, :, ::-1], -1, (1, 2)))):
    sortie = ti.nom_libre(original)
    ti.tourner_image(original, sortie, angle, miroir)
    assert np.array_equal(lire(sortie), attendu), (angle, miroir)
assert open(original, "rb").read() == avant
assert sorted(os.listdir(W)).count("scan_tourne.png") == 1
assert os.path.isfile(os.path.join(W, "scan_tourne_5.png"))
assert not [f for f in os.listdir(W) if f.endswith(".aux.xml")]
print("✔ quarts de tour et miroir exacts, original intact, rien d'écrasé")

# ── image penchée : la ligne désignée devient droite ────────────────
assert ti.angle_pour((0, 0), (10, 0), ti.HORIZONTALE) == 0
assert abs(ti.angle_pour((10, 5), (0, 0), ti.HORIZONTALE)
           + math.degrees(math.atan2(5, 10))) < 1e-9
assert abs(ti.angle_pour((0, 0), (1, 10), ti.VERTICALE)
           - math.degrees(math.atan2(1, 10))) < 1e-9
assert abs(abs(ti.angle_pour((0, 0), (0, 10), ti.NORD)) - 180) < 1e-9
assert abs(ti.angle_pour((0, 0), (10, 0), ti.NORD) + 90) < 1e-9
assert ti.angle_pour((3, 3), (3, 3), ti.NORD) is None
penche = np.full((300, 400), 255, np.uint8)
a, b = (50, 100), (350, 160)
for k in np.linspace(0, 1, 2000):
    x, y = a[0] + k * (b[0] - a[0]), a[1] + k * (b[1] - a[1])
    penche[int(y) - 1:int(y) + 2, int(x) - 1:int(x) + 2] = 0
penche = ecrire(os.path.join(W, "penche.png"), penche)
droit = os.path.join(W, "droit.png")
w, h = ti.tourner_image(penche, droit, ti.angle_pour(a, b, ti.HORIZONTALE))
image = lire(droit)
image = image if image.ndim == 2 else image[0]
assert image.shape == (h, w) and w > 400 and h > 300
lignes = np.where((image < 100).any(axis=1))[0]
assert lignes.max() - lignes.min() <= 5, lignes
assert (image[0, 0], image[-1, -1], image[0, -1]) == (255, 255, 255)
print("✔ image penchée : la ligne tracée devient horizontale, coins blancs")

# ── scans de toutes sortes ──────────────────────────────────────────
trait = np.zeros((30, 50), np.uint8)
trait[5:8, 10:40] = 1
for nom, pilote, palette, options, fond, encre in (
        ("noir_blanc.tif", "GTiff", None, ("NBITS=1",), 0, 255),
        ("palette.tif", "GTiff", [(255, 255, 255), (200, 30, 10)], (), 255,
         200)):
    f = ecrire(os.path.join(W, nom), trait, pilote, palette, options)
    s = ti.nom_libre(f)
    assert s.endswith("_tourne.png")
    ti.tourner_image(f, s, 90)
    r = lire(s)
    r = r if r.ndim == 2 else r[0]
    assert r.shape == (50, 30) and r[0, 0] == fond and r[20, 23] == encre, nom
    assert not ti.apercu(f)[0].isNull()
assert ti.nom_libre("a/plan.JPG").endswith("plan_tourne.JPG")
print("✔ TIFF noir et blanc et TIFF à palette : lus et tournés")

# ── l'aperçu montre ce qui sera écrit ───────────────────────────────
repere = np.full((3, 200, 300), 255, np.uint8)
repere[1:, 30:50, 40:60] = 0                                    # carré rouge
f = ecrire(os.path.join(W, "repere.png"), repere)
for angle, miroir in ((0, False), (90, False), (25, False), (-130, True)):
    fen = ti.TournerImage(f, angle, miroir)
    fen.vue.resize(700, 500)
    ecran = fen.vue.grab().toImage()
    t = fen.vue.transformation()
    cadre = t.mapRect(QtCore.QRectF(fen.vue.image.rect()))
    s = os.path.join(W, "r.png")
    if angle or miroir:
        w, h = ti.tourner_image(f, s, angle, miroir)
        r = lire(s)
    else:
        r = repere
        h, w = r.shape[1:]
    ys, xs = np.where((r[0] > 200) & (r[1] < 60))
    fx, fy = xs.mean() / w, ys.mean() / h
    pixel = ecran.pixelColor(int(cadre.left() + fx * cadre.width()),
                             int(cadre.top() + fy * cadre.height()))
    assert pixel.red() > 150 and pixel.green() < 120, (angle, miroir)
fen = ti.TournerImage(f, 10.0)
fen.comboBut.setCurrentIndex(ti.HORIZONTALE)
fen._redresser(QtCore.QPointF(0, 0), QtCore.QPointF(100, 10))
assert abs(fen.spinAngle.value() - (10 - math.degrees(math.atan2(1, 10)))) < .01
fen.spinAngle.setValue(100)
fen.boutons[90].click()
assert abs(fen.spinAngle.value() + 170) < 1e-6
fen.spinAngle.setValue(0)
assert not fen.btnOk.isEnabled()
print("✔ l'aperçu et l'image écrite concordent, la ligne s'ajoute à l'angle")

# ── depuis Topo ancienne ────────────────────────────────────────────
projet = QgsProject.instance()
projet.setCrs(QgsCoordinateReferenceSystem("EPSG:2154"))
dlg = st.SpeleoToolsDialog(None, iface=get_iface())
dlg.editTaOutDir.setText(os.path.join(W, "sortie"))
dlg.radioTaPlanNorth.setChecked(True)
dlg.editTaPlanPath.setText(f)
dlg._ta_load_raw("plan")
dlg._ta_picks["entry"] = [(1, 1)]
dlg.lblTaEntryPx.setText("(1, 1)")
demandes = []


def accepter(self):
    demandes.append((os.path.basename(self.source), self.spinAngle.value()))
    self.boutons[90].click()
    return 1


ti.TournerImage.exec = accepter
for tour, taille in ((1, (200, 300)), (2, (300, 200))):
    dlg.btnTaTournerPlan.click()
    c = dlg._ta_layer("plan")
    assert (c.width(), c.height()) == taille, (c.width(), c.height())
bruts = [l.name() for l in projet.mapLayers().values() if "brut" in l.name()]
assert len(bruts) == 1, bruts
assert demandes == [("repere.png", 0.0), ("repere.png", 90.0)], demandes
assert "entry" not in dlg._ta_picks and "non cliqué" in dlg.lblTaEntryPx.text()
dlg.editTaCoupePath.setText(f)
dlg.btnTaTournerCoupe.click()
assert dlg._ta_layer("coupe").width() == 200
assert not boites, boites
dlg.radioTaPlanGeoref.setChecked(True)
dlg.btnTaTournerPlan.click()
assert len(boites) == 1 and len(demandes) == 3
print("✔ bouton Tourner… : copie chargée, clics oubliés, on repart de "
      "l'original")
dlg.close()
projet.clear()
print("Tous les contrôles sont passés.")
