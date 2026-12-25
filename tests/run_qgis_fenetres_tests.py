# -*- coding: utf-8 -*-
"""Les fenêtres et les clics que les autres suites n'ouvrent pas.

Sert surtout au passage de Qt 5 à Qt 6 (QGIS 4) : une constante ou une fonction
disparue ne se voit qu'en exécutant la ligne. Tout est cliqué pour de vrai.
Usage : QT_QPA_PLATFORM=offscreen python3 tests/run_qgis_fenetres_tests.py
"""
import os
import shutil
import sys
import tempfile
import time

ICI = os.path.dirname(os.path.abspath(__file__))
W = tempfile.mkdtemp(prefix="speleo_fen_")
shutil.copytree(os.path.dirname(ICI), os.path.join(W, "SpeleoTools"),
                ignore=shutil.ignore_patterns("__pycache__", "tests", ".git"))
sys.path[:0] = [W, os.environ.get("QGIS_PLUGINS",
                                  "/usr/share/qgis/python/plugins"), ICI]

from qgis.testing import start_app                            # noqa: E402
app = start_app()

import numpy as np                                            # noqa: E402
import processing                                             # noqa: E402,F401
from osgeo import gdal, osr                                   # noqa: E402
from processing.core.Processing import Processing             # noqa: E402
from qgis.PyQt import QtCore, QtGui, QtWidgets                # noqa: E402
from qgis.PyQt.QtCore import Qt                               # noqa: E402
from qgis.PyQt.QtTest import QTest                            # noqa: E402
from qgis.core import (                                       # noqa: E402
    Qgis, QgsCoordinateReferenceSystem, QgsFeature, QgsGeometry, QgsPointXY,
    QgsProject, QgsRasterLayer, QgsVectorLayer)
from qgis.testing.mocked import get_iface                     # noqa: E402

Processing.initialize()
QtCore.QSettings().remove("SpeleoTools")
projet = QgsProject.instance()
projet.setCrs(QgsCoordinateReferenceSystem("EPSG:2154"))

import SpeleoTools                                            # noqa: E402
from SpeleoTools import calage_fenetre as cf                  # noqa: E402
from SpeleoTools import coupe_geol_tab as cgt                 # noqa: E402
from SpeleoTools import install_dependencies as dep           # noqa: E402
from SpeleoTools import therion_options as opt                # noqa: E402
from SpeleoTools import therion_tab as tt                     # noqa: E402
from SpeleoTools import topo_image as ti                      # noqa: E402

GAUCHE, DROITE = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton
RIEN = Qt.KeyboardModifier.NoModifier
Boite = QtWidgets.QMessageBox
dites = []
for _n in ("information", "warning", "critical"):
    setattr(Boite, _n, staticmethod(
        lambda *a, n=_n: dites.append((n, str(a[2])))))


def pomper(s=.05):
    fin = time.time() + s
    while time.time() < fin:
        app.processEvents()


def bientot(action):
    """Agit sur la fenêtre modale qui va s'ouvrir."""
    def essayer():
        f = app.activeModalWidget()
        if f is None:
            QtCore.QTimer.singleShot(30, essayer)
        else:
            action(f)
    QtCore.QTimer.singleShot(30, essayer)


# ── le plugin comme QGIS le charge ──────────────────────────────────────
iface = get_iface()
principale = QtWidgets.QMainWindow()
iface.mainWindow.side_effect = lambda: principale
plugin = SpeleoTools.classFactory(iface)
plugin.initGui()
plugin.run()
d = plugin.dialog
assert d.isVisible() and d.tabWidget.count() == 13
print("ok  chargé, menu et fenêtre, dans QGIS %s (Qt %s)" % (
    Qgis.QGIS_VERSION, QtCore.QT_VERSION_STR))

# ── tourner un scan, à la souris ────────────────────────────────────────
scan = os.path.join(W, "scan.png")
i = QtGui.QImage(600, 400, QtGui.QImage.Format.Format_RGB32)
i.fill(Qt.GlobalColor.white)
i.save(scan)
f = ti.TournerImage(scan)
f.show()
pomper()
f.btnLigne.setChecked(True)
assert f.vue.cursor().shape() == Qt.CursorShape.CrossCursor
t = f.vue.transformation()
A, B = (t.map(QtCore.QPointF(*p)).toPoint() for p in ((100, 200), (500, 160)))
QTest.mouseClick(f.vue, GAUCHE, RIEN, A)
QTest.mouseMove(f.vue, (A + B) / 2)
pomper()
f.grab()
QTest.mouseClick(f.vue, GAUCHE, RIEN, B)
assert abs(f.spinAngle.value() - 5.71) < .4, f.spinAngle.value()
f.btnLigne.setChecked(True)
QTest.mouseClick(f.vue, GAUCHE, RIEN, A)
QTest.mouseClick(f.vue, DROITE, RIEN, A)           # recommencer
assert f.vue.points == []
f.close()
print("ok  image tournée à la souris")

# ── caler un scan : cliquer, glisser, grossir ───────────────────────────
reseau = cf.Reseau({"A": (1000., 2000., 0.), "B": (1050., 2000., 0.),
                    "C": (1000., 1970., 0.)}, 2154)
reseau.tirs = np.array([[1000., 2000., 1050., 2000.]])
reseau.cavites = np.array([""])
f = cf.CalerScan(scan, reseau, os.path.join(W, "calage"), iface)
f.resize(900, 600)
f.show()
pomper(.2)
for nom, x, y in (("A", 50, 50), ("B", 550, 50), ("C", 50, 350)):
    QTest.mouseClick(f.vue.viewport(), GAUCHE, RIEN, f.vue.mapFromScene(x, y))
    assert f.attente is not None, nom
    f.editNom.setText(nom)
    QTest.keyClick(f.editNom, Qt.Key.Key_Return)
    f.grab()
assert len(f.points) == 3 and abs(f.calage.pixels_par_metre - 10) < .2
v = f.vue.viewport()
milieu = v.rect().center()
echelle = f.vue.transform().m11()
tour = QtGui.QWheelEvent(
    QtCore.QPointF(milieu), QtCore.QPointF(v.mapToGlobal(milieu)),
    QtCore.QPoint(), QtCore.QPoint(0, 120), Qt.MouseButton.NoButton, RIEN,
    Qt.ScrollPhase.NoScrollPhase, False)
app.sendEvent(v, tour)
app.sendEvent(v, tour)
assert f.vue.transform().m11() > 1.5 * echelle
avant = f.vue.horizontalScrollBar().value()


def souris(genre, ou, tenus=GAUCHE):
    """QTest déplace la souris sans dire quel bouton est tenu."""
    app.sendEvent(v, QtGui.QMouseEvent(
        genre, QtCore.QPointF(ou), QtCore.QPointF(v.mapToGlobal(ou)),
        GAUCHE, tenus, RIEN))


E = QtCore.QEvent.Type
souris(E.MouseButtonPress, milieu)
souris(E.MouseMove, milieu + QtCore.QPoint(-20, 0))
assert v.cursor().shape() == Qt.CursorShape.ClosedHandCursor
souris(E.MouseMove, milieu + QtCore.QPoint(-60, 0))
souris(E.MouseButtonRelease, milieu + QtCore.QPoint(-60, 0),
       Qt.MouseButton.NoButton)
apres = f.vue.horizontalScrollBar().value()
assert abs(apres - avant - 60) < 2 and f.attente is None, (avant, apres)
f.table.selectRow(0)
f._montrer_point(f.table.item(0, 0))
assert f.placer() is not None and not dites, dites
f.close()
print("ok  scan calé à la souris, grossi, déplacé, posé sur la carte")

# ── MNT, cavité : épaisseur et images ───────────────────────────────────
mnt = os.path.join(W, "mnt.tif")
y, x = np.mgrid[0:80, 0:80]
z = 1500 + 10 * np.sin(x / 9.) + 8 * np.cos(y / 7.)
r = gdal.GetDriverByName("GTiff").Create(mnt, 80, 80, 1, gdal.GDT_Float32)
r.SetGeoTransform((900000, 1, 0, 6500080, 0, -1))
s = osr.SpatialReference()
s.ImportFromEPSG(2154)
r.SetProjection(s.ExportToWkt())
r.GetRasterBand(1).WriteArray(z)
r = None
raster = projet.addMapLayer(QgsRasterLayer(mnt, "mnt_essai"))
cave = QgsVectorLayer("LineStringZ?crs=EPSG:2154&field=nom:string",
                      "Cheminements 3D", "memory")
q = QgsFeature(cave.fields())
q.setGeometry(QgsGeometry.fromWkt(
    "LineStringZ (900010 6500010 1450, 900060 6500060 1430)"))
q.setAttributes(["a"])
cave.dataProvider().addFeatures([q])
projet.addMapLayer(cave)
for combo, c in ((d.comboDEM, raster), (d.comboCave, cave),
                 (d.comboProspectDEM, raster)):
    combo.setCurrentIndex(combo.findData(c.id()))
for sortie in ("", os.path.join(W, "epaisseur.gpkg")):
    n = len(projet.mapLayers())
    d.lineOutput.setText(sortie)
    d.LayerName.setText("epaisseur")
    d.btnRunThickness.click()
    assert not dites and len(projet.mapLayers()) == n + 1, dites
c = [c for c in projet.mapLayers().values() if c.name().endswith("_saved")][0]
e = [g["thickness"] for g in c.getFeatures()]
assert len(e) == 2 and 30 < min(e) < max(e) < 100, e
d.btnRunThickness.click()                       # le fichier existe : remplacé
assert not dites, dites
d.lineOutput.setText(os.path.join(W, "absent", "x.gpkg"))
d.btnRunThickness.click()                       # un échec se dit
assert dites.pop()[0] == "critical" and not dites
print("ok  épaisseur de roche, en mémoire et en GeoPackage")

d.editOutputDir.setText(os.path.join(W, "images"))
for case in (d.chkHillshade, d.chkMultiHillshade, d.chkSlope, d.chkSVF,
             d.chkOpenness, d.chkSLRM, d.chkVAT):
    case.setChecked(case in (d.chkHillshade, d.chkSlope))
d.editAzimuths.setText("90, 270")
d.btnRunProspect.click()
assert not dites, dites
assert len(os.listdir(os.path.join(W, "images"))) >= 4
print("ok  images du MNT")

# ── choisir un tracé sur la carte ───────────────────────────────────────
carte = iface.mapCanvas()
carte.setDestinationCrs(projet.crs())
carte.resize(400, 400)
carte.setExtent(raster.extent())
carte.refresh()
pris = []
outil = cgt.LinePickerTool(carte, lambda c, q: pris.append((c, q.id())))
carte.setMapTool(outil)
outil._on_click(QgsPointXY(900035.5, 6500035), GAUCHE)
assert pris == [(cave, 1)]
outil._on_click(QgsPointXY(900035, 6500035), DROITE)
outil.deactivate()
print("ok  tracé choisi sur la carte")

# ── les fenêtres de l'onglet Therion ────────────────────────────────────
f = tt.AjouterOption(opt.LAYOUT, opt.COURANT, (), "Essai", d)
f.recherche.setText("couleur")
f.tout.setChecked(True)
f.show()
pomper()
f.grab()
assert f.option() is not None and f.aide.text()
f.close()
releve = os.path.join(W, "a.th")
with open(releve, "w", encoding="utf-8") as h:
    h.write("survey a\ncentreline\n  data normal from to length compass clino"
            "\n  0 1 10 0 0\n  1 2 12 90 -5\nendcentreline\nendsurvey\n")
f = tt.DecalerLongueurs(d, releve)
f.show()
assert not f.ok.isEnabled()
f.valeur.setValue(.1)
f.reecrire.setChecked(True)
assert f.ok.isEnabled() and "2 visées" in f.apercu.text()
f.ok.click()
assert "10.1" in open(releve, encoding="utf-8").read() and f.message
f = tt.NouveauProjet(d)
f.show()
f.th.setText(releve)
f._cliquer()
f.outil._on_click(QgsPointXY(900020, 6500020), GAUCHE)
assert f.x.text() == "900020.00" and f.z.text().startswith("14") or \
    f.z.text().startswith("15"), (f.x.text(), f.z.text())
f.close()
config = os.path.join(W, "a.thconfig")
with open(config, "w", encoding="utf-8") as h:
    h.write("source a.th\nlayout l\n  scale 1 200\nendlayout\n"
            "export map -layout l -o a.pdf\n")
assert d._th_ouvrir(config)

# des vraies boîtes, dont on presse les vrais boutons
S = Boite.StandardButton
for bouton, attendu in ((S.Cancel, False), (S.Discard, True), (S.Save, True)):
    d._th_modifie = True
    bientot(lambda f, b=bouton: f.button(b).click())
    assert d._th_abandonner() is attendu, bouton
d._th_date -= 10
for bouton, attendu in ((S.No, False), (S.Yes, True)):
    bientot(lambda f, b=bouton: f.button(b).click())
    assert d._th_enregistrer() is attendu


def ajouter(f):
    f.recherche.setText("legend")
    f.valeur.setCurrentText("off")
    f.boutons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).click()


d.comboThLayout.setCurrentText("l")
bientot(ajouter)
d._th_ajouter_reglage()
assert "legend" in d._th_config.texte
bientot(lambda f: (f.setTextValue("deux"), f.accept()))
d._th_nouveau_layout()
assert "deux" in d._th_config.layouts()
bientot(lambda f: f.reject())
d._th_ajouter_commande()
d.tableThExports.selectRow(0)
bientot(lambda f: f.reject())
d._th_options_export()
bientot(lambda f: f.reject())
d._th_decaler()
d._th_remplir_donnees()
assert d.treeThDonnees.topLevelItemCount() == 4
d._th_modifie = False
print("ok  fenêtres de l'onglet Therion, boutons pressés")

# ── dépendances : proposer, refuser ─────────────────────────────────────
manque = dep.Dep(import_name="paquet_absent", pip_name="paquet-absent",
                 min_version=None, required=False, description="essai") \
    if hasattr(dep, "Dep") else None
garde = list(dep.DEPENDENCIES)
dep.DEPENDENCIES[:] = [manque]
bientot(lambda f: f.buttons()[-1].click() if f.buttonRole(f.buttons()[-1])
        == Boite.ButtonRole.RejectRole else [
            b for b in f.buttons()
            if f.buttonRole(b) == Boite.ButtonRole.RejectRole][0].click())
assert dep.check_and_install(None, silent_if_ok=False) is True
installer = dep._pip_install
for reussi in (True, False):
    dep._pip_install = lambda noms, r=reussi: (r, "journal de pip")

    def accepter(f):
        b = [b for b in f.buttons()
             if f.buttonRole(b) == Boite.ButtonRole.AcceptRole][0]
        bientot(lambda g: g.accept())
        b.click()
    bientot(accepter)
    assert dep.check_and_install(None, silent_if_ok=False) is True
dep._pip_install, dep.DEPENDENCIES[:] = installer, garde
print("ok  dépendances : refus, réussite et échec")

# ── fermeture ───────────────────────────────────────────────────────────
assert not dites, dites
plugin.unload()
pomper()
print("\nTout est bon.")
sys.stdout.flush()
os._exit(0)
