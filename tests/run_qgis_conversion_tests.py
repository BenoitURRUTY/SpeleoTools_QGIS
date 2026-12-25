"""La page « Convertir une topo », jusqu'aux couches dans QGIS.

    QT_QPA_PLATFORM=offscreen python3 tests/run_qgis_conversion_tests.py
"""
import os
import shutil
import sys
import tempfile
import time

ICI = os.path.dirname(os.path.abspath(__file__))
W = tempfile.mkdtemp(prefix="speleo_conv_")
shutil.copytree(os.path.dirname(ICI), os.path.join(W, "SpeleoTools"),
                ignore=shutil.ignore_patterns("__pycache__", "tests"))
sys.path[:0] = [W, os.environ.get("QGIS_PLUGINS", "/usr/share/qgis/python/plugins"), ICI]
from qgis.testing import start_app                            # noqa: E402
app = start_app()
from osgeo import gdal                                        # noqa: E402
from qgis.PyQt import QtCore, QtWidgets                       # noqa: E402
from qgis.core import QgsProject                              # noqa: E402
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


def convertir():
    dlg.btnRunConversion.click()
    attendre(lambda: dlg._cv_travail is None)


dlg = st.SpeleoToolsDialog(None, iface=get_iface())
dlg.show()
dlg.ouvrir_page("tabConversion")
sortie = os.path.join(W, "sortie")
os.makedirs(sortie)
assert not dlg.btnRunConversion.isEnabled()

# ── un fichier ──────────────────────────────────────────────────────
dlg.cv_ouvrir([ecrire("essai.tro", g.tro())])
t = dlg.labCvApercu.text()
assert "Visual Topo 5.12" in t and "6 visées" in t and "14/06/2015" in t, t
assert dlg.editCvNom.text() == "essai"
assert dlg.ligneCvDeg.isHidden() and dlg.grpCvColonnes.isHidden()
assert dlg.chkCvDessins.isHidden() and dlg.grpCvSuite.isHidden()
dlg.editCvDossier.setText(sortie)
convertir()
assert dlg.grpCvSuite.isVisible() and dlg.btnCvRapport.isVisible(), boites
b = dlg._cv_dernier
assert os.path.isfile(b["thconfig"]) and os.path.isfile(b["rapport"])
print("✔ un .tro : reconnu, résumé, converti")

# le même nom une seconde fois : refus expliqué, rien d'écrasé
convertir()
assert boites and "existe déjà" in boites[-1]
print("✔ rien n'est écrasé")

# ── l'unité « Deg » ─────────────────────────────────────────────────
dlg.cv_ouvrir([ecrire("deg.tro", (
    "Version 5.02\n\nTrou X,0,0,0,\nEntree 0\nParam Deca Deg Clino Deg "
    "0.0000 Dir,Dir,Dir Std\n0 1 5.00 12.30 0.00 * * * * N I\n"))])
assert dlg.ligneCvDeg.isVisible()
azimut = lambda: next(dlg._cv_releve.cavites[0].visees()).azimut
assert azimut() == 12.5
dlg.comboCvDeg.setCurrentIndex(2)
assert azimut() == 12.3
print("✔ degrés-minutes ou décimaux : au choix de l'utilisateur")

# ── un tableur dont on ne devine pas les colonnes ───────────────────
dlg.cv_ouvrir([ecrire("vieux.txt", "1 0 100 300 80 45\n2 1 300 700 100 90\n"
                      "3 2 700 900 100 0\n")])
assert dlg.grpCvColonnes.isVisible()
assert not dlg.btnRunConversion.isEnabled()
for j, role in enumerate(("vers", "de", "debut", "fin", "pente", "azimut")):
    c = dlg.tableCv.cellWidget(0, j)
    c.setCurrentIndex(c.findData(role))
c = dlg._cv_unites["unite_pente"]
c.setCurrentIndex(c.findData("zenith_gr"))
v = list(dlg._cv_releve.cavites[0].visees())
assert len(v) == 3 and v[0].pente == 18.0 and v[0].longueur == 2.0
assert dlg.btnRunConversion.isEnabled()
dlg.cv_ouvrir([ecrire("feuille.csv", g.tableur())])
assert dlg.spinCvPremiere.value() == 4, dlg.spinCvPremiere.value()
assert dlg._cv_unites["unite_pente"].currentData() == "zenith_gr"
assert "6 visées" in dlg.labCvApercu.text(), dlg.labCvApercu.text()
print("✔ tableur : colonnes devinées, ou désignées dans l'aperçu")

# ── refus ───────────────────────────────────────────────────────────
dlg.cv_ouvrir([ecrire("x.xtb", "x")])
assert ".gtx" in dlg.labCvApercu.text()
assert not dlg.btnRunConversion.isEnabled()
print("✔ format non lu : dit quoi faire à la place")

# ── un lot ──────────────────────────────────────────────────────────
g.topodroid_zip(os.path.join(W, "sources", "td.zip"))
dlg.cv_ouvrir([ecrire("a.dat", g.compass_dat()), ecrire("b.cav", g.cav(508)),
               ecrire("c.cav", g.cav(211)), ecrire("casse.tro", "rien"),
               os.path.join(W, "sources", "td.zip")])
assert not dlg.editCvNom.isEnabled() and dlg.chkCvDessins.isVisible()
convertir()
assert "4 fichiers convertis sur 5" in dlg.labCvSuite.text()
assert "❌ casse.tro" in dlg.textLogConversion.toPlainText()
assert not dlg.btnCvRapport.isVisible()
print("✔ un lot : un fichier abîmé n'arrête pas les autres")

# ── jusqu'aux couches dans QGIS ─────────────────────────────────────
if shutil.which("therion"):
    dlg.cv_ouvrir([ecrire("complet.tro", g.tro())])
    convertir()
    dlg.btnCvTherion.click()
    assert dlg.tabWidget.currentWidget() is dlg._ui_pages["pageTherion"]
    dlg.btnThCompiler.click()
    attendre(lambda: dlg._th_process is None, 120)
    assert dlg.btnThCharger.isEnabled()
    dlg.btnThCharger.click()
    app.processEvents()
    C = [c for c in QgsProject.instance().mapLayers().values()]
    e = [c for c in C if c.featureCount() == 8]     # 6 visées, 2 antennes
    assert e, [(c.name(), c.featureCount()) for c in C]
    x = e[0].extent()
    assert 699990 < x.xMinimum() < 700030 or x.xMinimum() > 800000, \
        x.toString()
    print("✔ converti, compilé par Therion, chargé dans QGIS")
print("Tous les contrôles sont passés.")
sys.stdout.flush()
os._exit(0)
