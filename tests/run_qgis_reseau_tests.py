"""Pages « Réunir des topos », « Mettre à jour un projet », et les exports.

    QT_QPA_PLATFORM=offscreen python3 tests/run_qgis_reseau_tests.py
"""
import os
import shutil
import sys
import tempfile
import time

ICI = os.path.dirname(os.path.abspath(__file__))
W = tempfile.mkdtemp(prefix="speleo_res_")
shutil.copytree(os.path.dirname(ICI), os.path.join(W, "SpeleoTools"),
                ignore=shutil.ignore_patterns("__pycache__", "tests"))
sys.path[:0] = [W, os.environ.get("QGIS_PLUGINS", "/usr/share/qgis/python/plugins"), ICI]
from qgis.testing import start_app                            # noqa: E402
app = start_app()
from osgeo import gdal                                        # noqa: E402
from qgis.PyQt import QtCore, QtWidgets                       # noqa: E402
from qgis.testing.mocked import get_iface                     # noqa: E402

gdal.UseExceptions()
QtCore.QSettings().remove("SpeleoTools")
from SpeleoTools import conversion, speleo_tools as st        # noqa: E402
sys.modules["conversion"] = conversion
import conversion.modele                                      # noqa: E402,F401
import grotte_inventee as g                                   # noqa: E402

boites = []
QtWidgets.QMessageBox.warning = staticmethod(
    lambda *a, **k: boites.append(a[2]))


def ecrire(nom, contenu):
    p = os.path.join(W, "sources", nom)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(contenu if isinstance(contenu, bytes)
                else contenu.encode("utf-8"))
    return p


def attendre(condition, delai=60):
    fin = time.time() + delai
    while not condition() and time.time() < fin:
        app.processEvents()
        time.sleep(0.01)
    assert condition()


def suite(nom, plus):
    """La grotte inventée, avec des visées de plus."""
    o = ["survey " + nom, "centreline", "cs EPSG:32631",
         "fix %s %s %s %s" % g.FIXE, "date 2015.06.14",
         "declination 1.5 degrees",
         "data normal from to length compass clino"]
    o += ["%s %s %s %s %s" % tuple(v[:5]) for v in list(g.VISEES) + plus]
    return ecrire(nom + ".th", "\n".join(o + ["endcentreline", "endsurvey"]))


dlg = st.SpeleoToolsDialog(None, iface=get_iface())
dlg.show()
sortie = os.path.join(W, "sortie")
os.makedirs(sortie)

# ── exporter ────────────────────────────────────────────────────────
dlg.ouvrir_page("tabConversion")
tro = ecrire("essai.tro", g.tro())
dlg.cv_ouvrir([tro])
assert dlg.comboCvVers.currentData() == "therion"
assert dlg.chkCvAntennes.isHidden()
dlg.comboCvVers.setCurrentIndex(dlg.comboCvVers.findData("tous"))
assert dlg.btnRunConversion.text() == "Exporter"
assert dlg.chkCvAntennes.isVisible()
dlg.editCvDossier.setText(sortie)
dlg.btnRunConversion.click()
attendre(lambda: dlg._cv_travail is None)
assert sorted(os.listdir(os.path.join(sortie, "essai_echange"))) == [
    "essai.dat", "essai.mak", "essai.svx", "essai.tro"], boites
assert dlg.grpCvSuite.isVisible() and dlg.btnCvTherion.isHidden()
assert dlg.btnRunConversion.text() == "Exporter"
print("✔ exporté vers Survex, Compass et Visual Topo")

# un projet Therion ne se convertit pas en Therion
th = suite("recent", [("6", "7", 9.0, 200.0, 5.0)])
dlg.comboCvVers.setCurrentIndex(0)
dlg.cv_ouvrir([th])
assert dlg.comboCvVers.currentData() == "survex"
assert dlg.btnRunConversion.isEnabled()
dlg.comboCvVers.setCurrentIndex(0)
assert not dlg.btnRunConversion.isEnabled()
assert "déjà du Therion" in dlg.btnRunConversion.toolTip()
dlg.cv_ouvrir([tro])
assert dlg.btnRunConversion.isEnabled()
print("✔ un projet Therion peut partir ailleurs, pas vers lui-même")

# ── réunir ──────────────────────────────────────────────────────────
dlg.ouvrir_page("tabReunir")
assert not dlg.btnRunReunir.isEnabled()
dlg.ru_ouvrir([tro])
assert not dlg.btnRunReunir.isEnabled()
dlg.ru_ouvrir([th, tro, ecrire("x.xtb", "x")])
assert dlg.tableRu.rowCount() == 2 and "x.xtb" in dlg.labRuBilan.text()
dlg.tableRu.selectRow(1)
dlg.btnRuMonter.click()
assert dlg.tableRu.item(0, 0).text() == "recent.th"
dlg.btnRuDescendre.click()
assert dlg.tableRu.item(0, 0).text() == "essai.tro"
dlg.btnRuComparer.click()
assert not dlg.btnRunReunir.isEnabled()         # pendant le calcul
attendre(lambda: dlg._rs_travail is None)
assert [dlg.tableRu.item(1, j).text() for j in range(2, 6)] == [
    "7", "1", "6", "0"], boites
assert "7 visées" in dlg.labRuBilan.text(), dlg.labRuBilan.text()
assert dlg.grpRuSuite.isHidden()
print("✔ comparé : 6 visées communes, 1 nouvelle, rien d'écrit")
dlg.editRuDossier.setText(sortie)
dlg.editRuNom.setText("Reseau")
dlg.btnRunReunir.click()
attendre(lambda: dlg._rs_travail is None)
assert dlg.grpRuSuite.isVisible(), boites
b = dlg._ru_resultat
assert os.path.isfile(os.path.join(b["dossier"], "PROVENANCE.csv"))
dlg.btnRunReunir.click()
attendre(lambda: dlg._rs_travail is None)
assert "existe déjà" in boites[-1]
assert dlg.btnRunReunir.isEnabled()
print("✔ réuni, avec la provenance ; rien n'est écrasé")

# ── mettre à jour ───────────────────────────────────────────────────
dlg.ouvrir_page("tabReunir")
dlg.radioRuCompleter.setChecked(True)
assert not dlg.btnMjComparer.isEnabled()
dlg.editMjProjet.setText(b["thconfig"])
nouveau = suite("plus_recent", [("6", "7", 9.0, 200.0, 5.0),
                                ("7", "8", 4.0, 100.0, -30.0)])
dlg.editMjFichier.setText(nouveau)
assert dlg.btnMjComparer.isEnabled() and not dlg.btnRunMiseAJour.isEnabled()
dlg.btnMjComparer.click()
attendre(lambda: dlg._rs_travail is None)
assert "1 visée nouvelle" in dlg.labMjBilan.text(), dlg.labMjBilan.text()
assert dlg.btnRunMiseAJour.isEnabled()
dlg.btnRunMiseAJour.click()
attendre(lambda: dlg._rs_travail is None)
assert dlg.grpMjSuite.isVisible() and "1 visée ajoutée" in \
    dlg.labMjSuite.text(), (boites, dlg.labMjSuite.text())
assert not dlg.btnRunMiseAJour.isEnabled()
dlg.btnMjComparer.click()
attendre(lambda: dlg._rs_travail is None)
assert "Rien à ajouter" in dlg.labMjBilan.text()
assert not dlg.btnRunMiseAJour.isEnabled()
print("✔ mis à jour ; une seconde comparaison ne trouve plus rien")

dlg.editMjProjet.setText(tro)
dlg.btnMjComparer.click()
attendre(lambda: dlg._rs_travail is None)
assert "thconfig" in boites[-1]
print("✔ un projet qui n'est pas du Therion est refusé")

# ── jusqu'à la compilation ──────────────────────────────────────────
if shutil.which("therion"):
    dlg.editMjProjet.setText(b["thconfig"])
    dlg.btnMjTherion.click()
    assert dlg.tabWidget.currentWidget() is dlg._ui_pages["pageTherion"]
    dlg.btnThCompiler.click()
    attendre(lambda: dlg._th_process is None, 120)
    assert dlg.btnThCharger.isEnabled()
    print("✔ projet mis à jour compilé par Therion")

print("Tous les contrôles sont passés.")
sys.stdout.flush()
shutil.rmtree(W, ignore_errors=True)
os._exit(0)
