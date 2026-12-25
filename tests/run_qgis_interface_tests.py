"""La fenêtre : familles, navigation, choses que l'on n'a plus à faire.

    QT_QPA_PLATFORM=offscreen python3 tests/run_qgis_interface_tests.py
"""
import os
import shutil
import sys
import tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
W = tempfile.mkdtemp(prefix="speleo_ui_")
shutil.copytree(os.path.dirname(ICI), os.path.join(W, "SpeleoTools"),
                ignore=shutil.ignore_patterns("__pycache__", "tests"))
sys.path[:0] = [W, os.environ.get("QGIS_PLUGINS", "/usr/share/qgis/python/plugins")]
from qgis.testing import start_app                            # noqa: E402
app = start_app()
import processing                                             # noqa: E402
from osgeo import gdal, osr                                   # noqa: E402
from processing.core.Processing import Processing             # noqa: E402
from qgis.PyQt import QtCore, QtGui, QtWidgets                # noqa: E402
from qgis.core import (                                       # noqa: E402
    QgsApplication, QgsProject, QgsRasterLayer, QgsVectorLayer)
from qgis.testing.mocked import get_iface                     # noqa: E402

gdal.UseExceptions()
Processing.initialize()
QtCore.QSettings().remove("SpeleoTools")
from SpeleoTools import interface as ui, speleo_tools as st   # noqa: E402
from SpeleoTools.speleo_provider import SpeleoToolsProvider   # noqa: E402
FOURNISSEUR = SpeleoToolsProvider()
QgsApplication.processingRegistry().addProvider(FOURNISSEUR)
projet = QgsProject.instance()


def raster(nom, bandes=1):
    chemin = os.path.join(W, nom + ".tif")
    d = gdal.GetDriverByName("GTiff").Create(chemin, 8, 8, bandes,
                                             gdal.GDT_Float32)
    d.SetGeoTransform((900000, 1, 0, 6500008, 0, -1))
    s = osr.SpatialReference()
    s.ImportFromEPSG(2154)
    d.SetProjection(s.ExportToWkt())
    d = None
    couche = QgsRasterLayer(chemin, nom)
    assert couche.isValid()
    return projet.addMapLayer(couche)


# ── les trois familles ──────────────────────────────────────────────
dlg = st.SpeleoToolsDialog(None, iface=get_iface())
dlg.show()
familles = [dlg.menuOutils.topLevelItem(i) for i in range(3)]
contenu = {f.data(0, QtCore.Qt.ItemDataRole.UserRole + 1): [
    f.child(i).text(0) for i in range(f.childCount())] for f in familles}
assert contenu["Base"] == ["Traitement MNT", "Convertir une topo", "Import Therion",
                           "Topo ancienne"], contenu
assert contenu["Avancé"] == ["Therion dans QGIS",
                             "Contrôler un projet", "Atlas PDF",
                             "Réunir ou compléter",
                             "Coupe de cavité",
                             "Épaisseur de roche"]
assert contenu["En développement"] == [
    "Prospection sur MNT", "Prospection sur LiDAR", "Coupe géologique"]
assert [f.isExpanded() for f in familles] == [True, False, False]
assert dlg.tabWidget.count() == len(ui.PAGES) == sum(map(len, contenu.values()))
assert dlg.tabWidget.currentWidget() is dlg._ui_pages["tabProspect"]
groupes = {a.groupId() for a in FOURNISSEUR.algorithms()}
assert groupes == {"base", "avance", "dev"}, groupes
print("✔ trois familles, dans la fenêtre comme dans la boîte à outils ; seule "
      "Base est ouverte au premier lancement")

# ── navigation, et ce que l'on retrouve la fois suivante ────────────
dlg.ouvrir_page("tabCoupeGeol")
assert familles[2].isExpanded()
assert dlg.tabWidget.currentWidget() is dlg._ui_pages["tabCoupeGeol"]
dlg._ui_clic(familles[1])
dlg.resize(790, 700)               # tient dans l'écran simulé
dlg.close()
autre = st.SpeleoToolsDialog(None, iface=get_iface())
autre.show()
assert autre.tabWidget.currentWidget() is autre._ui_pages["tabCoupeGeol"]
assert autre.menuOutils.topLevelItem(1).isExpanded()
assert (autre.width(), autre.height()) == (790, 700), (
    autre.width(), autre.height(), autre.screen().availableGeometry())
autre.disconnect_project_signals()
print("✔ dernier outil, familles ouvertes et taille de fenêtre retenus")

# ── rien n'a disparu : chaque page montre son bouton et ses champs ──
dlg.show()
for page, (boutons, _barre, _journal) in dlg._PIEDS.items():
    dlg.ouvrir_page(page)
    if page == "tabTopoAncienne":
        assert not dlg.btnTaRun.isVisible()     # la question d'abord
        dlg.radiosTa["dessin"].setChecked(True)
    app.processEvents()
    assert any(getattr(dlg, b).isVisible() for b in boutons), page
    champs = dlg._ui_pages[page].findChildren(QtWidgets.QComboBox) or \
        page == "tabReunir" and dlg._ui_pages[
            page].findChildren(QtWidgets.QLineEdit)
    assert page.startswith("outil:") or champs or page == "tabTherion", page
print("✔ chaque outil garde son bouton d'action, toujours visible en bas")

# ── le MNT ──────────────────────────────────────────────────────────
assert dlg.comboDEM.currentText().startswith("—")
assert dlg.get_layer_by_combo(dlg.comboDEM) is None
raster("ortho", 3)
ombrage = raster("ombrage_mnt")
mnt = raster("zz_mnt_1m")
combos = dlg._ui_combos_mnt()
assert all(c.currentData() == mnt.id() and c.count() == 2 for c in combos)
rang = dlg.comboDEM.findData(ombrage.id())
dlg.comboDEM.setCurrentIndex(rang)
dlg.comboDEM.activated.emit(rang)
assert all(c.currentData() == ombrage.id() for c in combos)
raster("mnt_ajoute_apres")
assert all(c.currentData() == ombrage.id() for c in combos)
print("✔ MNT : deviné d'après son nom, choisi une fois pour tous les outils, "
      "jamais une photo aérienne")

# ── moins à régler ──────────────────────────────────────────────────
dlg.ouvrir_page("tabProspect")
coches = [c for c in (dlg.chkHillshade, dlg.chkMultiHillshade, dlg.chkSlope,
                      dlg.chkSVF, dlg.chkOpenness, dlg.chkSLRM, dlg.chkVAT)
          if c.isChecked()]
assert coches == [dlg.chkMultiHillshade, dlg.chkSVF, dlg.chkVAT]
assert not dlg.spinSvfRadius.isVisible()
dlg.ouvrir_page("tabTherion")
assert not dlg.grpTherionStyles.isVisible() and dlg.editStyleAreas2D.text()
dlg.ouvrir_page("tabTopoAncienne")
assert dlg.grpTaPlanNorth.isVisible()
dlg.radioTaPlanPoints.setChecked(True)
assert not dlg.grpTaPlanNorth.isVisible()
dlg.radiosTa["carnet"].setChecked(True)
assert not dlg.grpTaPlan.isVisible() and not dlg.piedTopoAncienne.isVisible()
dlg.ouvrir_page("tabReunir")
assert dlg.btnRunReunir.isVisible() and not dlg.btnRunMiseAJour.isVisible()
dlg.radioRuCompleter.setChecked(True)
assert dlg.editMjProjet.isVisible() and not dlg.tableRu.isVisible()
assert dlg.btnRunMiseAJour.isVisible() and not dlg.btnRunReunir.isVisible()
dlg.ouvrir_page("tabControle")
assert not dlg.chkCtSaisie.isVisible() and not dlg.btnCtChiffres.isVisible()
print("✔ images conseillées déjà cochées, réglages rares repliés, seule la "
      "méthode de calage choisie s'affiche")

# ── journal ─────────────────────────────────────────────────────────
dlg.ouvrir_page("tabTherion")
assert not dlg.textLogTherion.isVisible()
dlg._tlog("tout va bien")
assert not dlg.textLogTherion.isVisible()
dlg._tlog("   ❌ fichier illisible")
assert dlg.textLogTherion.isVisible()
dlg.progressTherion.setValue(30)
assert dlg.progressTherion.isVisible()
dlg.progressTherion.setValue(100)
assert not dlg.progressTherion.isVisible()
print("✔ journal replié, qui s'ouvre de lui-même sur une erreur")

# ── les traitements s'ouvrent avec les bonnes couches ───────────────
appels = []
processing.execAlgorithmDialog = lambda a, p=None: appels.append((a, p))
visees = projet.addMapLayer(QgsVectorLayer(
    "LineStringZ?crs=EPSG:2154", "Cheminements 3D", "memory"))
dlg.btnOutil_coupecavite.click()
assert appels == [("speleotools:coupecavite",
                   {"MNT": ombrage.id(), "VISEES": visees.id()})], appels
assert dlg.comboCave.currentData() == visees.id()
connus = {a.name() for a in FOURNISSEUR.algorithms()}
for page in ui.PAGES:
    if page.startswith("outil:"):
        assert page.split(":")[1] in connus, page
    fiche = ui.PAGES[page][2]
    assert os.path.isfile(os.path.join(os.path.dirname(ICI), "docs", fiche))
assert not {"dolines", "profildeveloppe"} & connus
print("✔ les outils de traitement s'ouvrent déjà remplis")

# ── thème sombre ────────────────────────────────────────────────────
sombre = QtGui.QPalette()
sombre.setColor(QtGui.QPalette.ColorRole.Window, QtGui.QColor("#2b2b2b"))
assert ui.couleurs(sombre)["sombre"] and not ui.couleurs(
    QtGui.QPalette(QtGui.QColor("#efefef")))["sombre"]
assert not dlg.annoncer("essai")
print("✔ couleurs accordées au thème clair ou sombre")
print("Tous les contrôles sont passés.")
sys.stdout.flush()
os._exit(0)
