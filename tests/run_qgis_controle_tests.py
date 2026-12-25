"""Page « Contrôler un projet ».

    QT_QPA_PLATFORM=offscreen python3 tests/run_qgis_controle_tests.py

Le réseau vient de `cavite_atlas.py`. Therion est nécessaire.
"""
import os
import re
import shutil
import sys
import tempfile
import time

ICI = os.path.dirname(os.path.abspath(__file__))
W = tempfile.mkdtemp(prefix="speleo_controle_")
shutil.copytree(os.path.dirname(ICI), os.path.join(W, "SpeleoTools"),
                ignore=shutil.ignore_patterns("__pycache__", "tests"))
sys.path[:0] = [W, os.environ.get(
    "QGIS_PLUGINS", "/usr/share/qgis/python/plugins"), ICI]
from qgis.testing import start_app                            # noqa: E402
app = start_app()
import numpy as np                                            # noqa: E402
from osgeo import gdal, osr                                   # noqa: E402
from qgis.core import (QgsFeature, QgsGeometry, QgsProject,   # noqa: E402
                       QgsRasterLayer, QgsVectorLayer)
from qgis.PyQt import QtCore, QtGui, QtWidgets                # noqa: E402
from qgis.testing.mocked import get_iface                     # noqa: E402

gdal.UseExceptions()
QtCore.QSettings().remove("SpeleoTools")
from SpeleoTools import speleo_tools as st                    # noqa: E402
from SpeleoTools import therion_core as tc                    # noqa: E402
import cavite_atlas as ca                                     # noqa: E402

boites, ouverts = [], []
QtWidgets.QMessageBox.warning = staticmethod(
    lambda *a, **k: boites.append(a[2]))
QtGui.QDesktopServices.openUrl = staticmethod(
    lambda u: ouverts.append(u.toLocalFile()))
if not tc.trouver_therion():
    print("Therion absent : essais sautés.")
    sys.exit(0)


def attendre(w, delai=120):
    fin = time.time() + delai
    while w._rs_travail is not None and time.time() < fin:
        app.processEvents()
        time.sleep(0.01)
    assert w._rs_travail is None


def lignes(item=None, niveau=0):
    """Tout l'arbre, à plat : [(niveau, texte, où, item)]."""
    t = w.treeCt
    enfants = [t.topLevelItem(i) for i in range(t.topLevelItemCount())] \
        if item is None else [item.child(i) for i in range(item.childCount())]
    for e in enfants:
        yield niveau, e.text(0), e.text(1), e
        yield from lignes(e, niveau + 1)


def changer(nom, avant, apres):
    f = os.path.join(dossier, nom)
    with open(f, encoding="utf-8") as h:
        t = h.read()
    assert avant in t
    with open(f, "w", encoding="utf-8") as h:
        h.write(t.replace(avant, apres, 1))
    os.utime(f, (time.time() + 2, time.time() + 2))


projet = ca.ecrire(os.path.join(W, "Réseau essai"))
dossier = os.path.dirname(projet)
# une jonction entre Merle et Pinson, chacun ayant son entrée
changer("Haut.th", "map MP-Haut", "equate 20@Merle 18@Pinson\nmap MP-Haut")
changer("Merle.th", "endcentreline", "3 4 5 10 0\nendcentreline")

mnt = os.path.join(W, "mnt.tif")
g = gdal.GetDriverByName("GTiff").Create(mnt, 400, 300, 1, gdal.GDT_Float32)
g.SetGeoTransform((499600, 5, 0, 6501000, 0, -5))
s = osr.SpatialReference()
s.ImportFromEPSG(2154)
g.SetProjection(s.ExportToWkt())
g.GetRasterBand(1).WriteArray(np.full((300, 400), 1520., np.float32))
g = None
QgsProject.instance().addMapLayer(QgsRasterLayer(mnt, "MNT essai"))

w = st.SpeleoToolsDialog(None, iface=get_iface())
w.ouvrir_page("tabControle")
w._ct_controler()
assert boites and "thconfig" in boites.pop()
w.ct_ouvrir(projet)
w.comboCtMnt.setCurrentIndex(w.comboCtMnt.findText("MNT essai"))
assert w.comboCtMnt.currentData() and not w.btnCtComparer.isEnabled()
w._ct_controler()
attendre(w)
T = list(lignes())
assert not w.grpCtResultat.isHidden() and "Réseau des Bestioles" in \
    w.labCtBilan.text() and "1 à corriger" in w.labCtBilan.text(), \
    w.labCtBilan.text()
i = next(q for q in T if "3 → 4 :" in q[1])
assert re.match(r"Merle.th, ligne \d+$", i[2])
w.treeCt.setCurrentItem(i[3])
assert "3 4 5 10 0" in w.textCtExtrait.toPlainText()
w._ct_ouvrir(i[3])
assert ouverts.pop().endswith("Merle.th")
assert any("Entrée loin du terrain" in q[1] for q in T)
print("ok  contrôle : la visée fautive, sa ligne, son fichier")

j = next(q for q in T if q[1].startswith("Gouffre du Merle – Grotte du Pinson"
                                         ) or q[1].startswith("Grotte du Pin"))
w.treeCt.setCurrentItem(j[3])
assert {w.editCtA.text(), w.editCtB.text()} == {
    "20@Merle.Haut.reseau", "18@Pinson.Haut.reseau"}
w._ct_faute()
attendre(w)
assert "m d'écart" in w.labCtBilan.text() and not boites
w.editCtB.setText("nulle@part")
w._ct_faute()
attendre(w)
assert "introuvable" in boites.pop()
print("ok  jonction mesurée, puis recherche de faute")

sorties = os.path.join(dossier, "Outputs", "controle")
with open(os.path.join(sorties, "controle.csv"), encoding="utf-8-sig") as f:
    t = f.read()
assert "Merle.th" in t and t.startswith("gravité;problème")
assert os.path.isfile(os.path.join(sorties, "jonctions.csv"))
w._ct_chiffres()
attendre(w)
assert ouverts.pop() == sorties
assert {"tableau.csv", "directions_et_etages.png", "developpement.png"} <= set(
    os.listdir(sorties))
print("ok  tableaux et graphiques")

# ── photo, raccord forcé, comparaison ───────────────────────────────────
changer("Haut.th", "equate 20@Merle 18@Pinson\n", "")
changer("Merle.th", "3 4 5 10 0\n", "")
w._ct_photo()
attendre(w)
assert w.btnCtComparer.isEnabled(), w.textLogControle.toPlainText()
w._ct_comparer()
attendre(w)
assert "0 ont bougé" in w.labCtBilan.text(), w.labCtBilan.text()
changer("Haut.th", "map MP-Haut", "equate 20@Merle 18@Pinson\nmap MP-Haut")
w._ct_comparer()
attendre(w)
assert " 0 ont bougé" not in w.labCtBilan.text()
assert any("SP-Merle" in q[1] or "SP-Pinson" in q[1] for q in lignes())
assert not any("SP-Loutre" in q[1] for q in lignes())
print("ok  la photo montre les dessins que le raccord a tirés")

# ── un ancien plan scanné : on en fabrique un, tourné, et l'on clique ────
from SpeleoTools.controle.modele import Projet                # noqa: E402
P = Projet(projet, tc.trouver_therion())
M = P.calculer()
G, S = 8.0, {s: M.positions[s] for s in M.positions if "Merle" in s}
X0 = min(p[0] for p in S.values()) - 40
Y1 = max(p[1] for p in S.values()) + 40


def sur_scan(s):
    """10° de rotation, 8 pixels par mètre."""
    x, y = G * (S[s][0] - X0), G * (Y1 - S[s][1])
    a = np.radians(10)
    return (x * np.cos(a) - y * np.sin(a) + 400,
            x * np.sin(a) + y * np.cos(a))


image = QtGui.QImage(2600, 3000, QtGui.QImage.Format.Format_RGB32)
image.fill(QtCore.Qt.GlobalColor.white)
p = QtGui.QPainter(image)
p.setPen(QtGui.QPen(QtCore.Qt.GlobalColor.black, 6))
for v, _t in M.paires:
    if "Merle" in v.survey:
        p.drawLine(QtCore.QLineF(*sur_scan(v.de), *sur_scan(v.vers)))
p.end()
scan = os.path.join(W, "vieux plan.png")
image.save(scan)
w.show()
w.ouvrir_page("tabTopoAncienne")
assert not w.editTaProjet.isVisible() and not w.piedTopoAncienne.isVisible()
w.radiosTa["plan"].setChecked(True)
assert w.editTaProjet.isVisible() and not w.grpTaPlan.isVisible()
assert not w.btnTaRun.isVisible()
w.editTaProjet.setText(projet)
w._ta_superposer()
assert "image" in boites.pop()
w.editTaScan.setText(scan)
w._ta_superposer()
attendre(w)
d = w._ta_fenetre
assert not boites and not d.btnCarte.isEnabled()
assert d.btnCaler.isHidden()
nom = "%d@Merle"
for i in (0, 9, 20):
    d.cliquer(*sur_scan("%d@Merle.Haut.reseau" % i))
    if i == 20:                    # deux points suffisent à proposer le nom
        assert d.editNom.text() == "20@Merle.Haut.reseau"
    d.editNom.setText(nom % i)
    d.nommer()
assert len(d.points) == 3 and d.calage.moyen < .05
assert abs(d.calage.pixels_par_metre - G) < .01
assert abs(d.calage.rotation - 10) < .05, d.calage.rotation
assert d.combo.currentText() == "Gouffre du Merle"
# un nom seul, ambigu dans le projet, se lit dans la cavité montrée
x, y = sur_scan("5@Merle.Haut.reseau")
d.cliquer(x + 30 * G, y)
d.editNom.setText("5")
d.nommer()
assert d.points[-1][0] == "5@Merle.Haut.reseau" and d.faux == 3
assert "vérifiez ce clic" in d.labBilan.text()
d.cliquer(10, 10)
d.editNom.setText("introuvable")
d.nommer()
assert "introuvable" in d.labAide.text() and len(d.points) == 4
d.table.selectRow(3)
d.retirer()
assert len(d.points) == 3 and d.faux is None
print("ok  scan calé, clic faux désigné, station proposée")

couche = d.placer()
assert couche.crs().authid() == "EPSG:2154"
px = 1 / couche.rasterUnitsPerPixelX()
assert abs(px - G) < .05
r = gdal.Open(couche.source())
g = r.GetGeoTransform()
noir = 0
for i in range(20):                # le trait tombe sur la vraie visée
    a, b = (S["%d@Merle.Haut.reseau" % k] for k in (i, i + 1))
    m = [(q + z) / 2 for q, z in zip(a, b)]
    c, l = int((m[0] - g[0]) / g[1]), int((m[1] - g[3]) / g[5])
    noir += r.ReadAsArray(c - 2, l - 2, 5, 5)[0].min() < 100
assert noir == 20, noir
assert d.placer().source() != couche.source()      # l'autre est ouverte
f = d.enregistrer()
i = QtGui.QImage(f)
assert i.width() == 2600
q = [int(round(z)) for z in sur_scan("9@Merle.Haut.reseau")]
teintes = {i.pixelColor(q[0] + a, q[1] + b).name() for a in range(-3, 4)
           for b in range(-3, 4)}
assert any(QtGui.QColor(t).red() > 180 and QtGui.QColor(t).blue() < 90
           for t in teintes), teintes
# une entrée hors du projet se donne par ses coordonnées
d.cliquer(*sur_scan("14@Merle.Haut.reseau"))
d.editNom.setText(("%.2f ; %.2f" % S["14@Merle.Haut.reseau"][:2]).replace(
    ".", ","))
d.nommer()
assert len(d.points) == 4 and d.calage.moyen < .05
d.close()
w._ta_superposer()
attendre(w)
assert len(w._ta_fenetre.points) == 4               # le calage est repris
w._ta_fenetre.close()

# le même calage pour un plan sans mesures : points des couches, coordonnées
sta = QgsVectorLayer("PointZ?crs=EPSG:2154&field=_NAME:string&field=_SURVEY:"
                     "string", "Stations 3D", "memory")
for n in ("0", "20"):
    q = QgsFeature(sta.fields())
    q.setGeometry(QgsGeometry.fromWkt("PointZ (%f %f %f)" % tuple(
        S["%s@Merle.Haut.reseau" % n])))
    q.setAttributes([n, "Merle"])
    sta.dataProvider().addFeatures([q])
QgsProject.instance().addMapLayer(sta)
QgsProject.instance().setCrs(sta.crs())
w.radiosTa["dessin"].setChecked(True)
assert w.grpTaPlan.isVisible() and w.btnTaRun.isVisible()
assert not w.grpTaCalc.isVisible()                  # replié
w.radioTaPlanPoints.setChecked(True)
assert not w.grpTaPlanNorth.isVisible()
w.editTaPlanPath.setText(scan)
w.editTaOutDir.setText(os.path.join(W, "ancienne"))
w.btnTaCalibPlan.click()
d = w._ta_fenetre
assert not boites and d.btnCarte.isHidden() and not d.btnCaler.isEnabled()
for n, texte in (("0", "0"), ("20", "20@Merle"), ("9", "%.2f %.2f" % tuple(
        S["9@Merle.Haut.reseau"][:2]))):
    d.cliquer(*sur_scan(n + "@Merle.Haut.reseau"))
    d.editNom.setText(texte)
    d.nommer()
assert len(d.points) == 3 and d.calage.moyen < .05, d.labAide.text()
d.btnCaler.click()
couche = w._ta_layer("plan")
assert couche.name().startswith("Plan calé") and not boites
g = gdal.Open(couche.source()).GetGeoTransform()
c, l = sur_scan("5@Merle.Haut.reseau")
assert abs(g[0] + c * g[1] + l * g[2] - S["5@Merle.Haut.reseau"][0]) < .1
assert abs(g[3] + c * g[4] + l * g[5] - S["5@Merle.Haut.reseau"][1]) < .1
print("ok  plan sans mesures calé sur des stations et des coordonnées")
print("ok  scan posé sur la carte au bon endroit, image, calage repris")

w.ouvrir_page("tabControle")

# ── un projet qui ne compile pas : la saisie se contrôle quand même ─────
changer("Merle.th", "endcentreline", "4 5 dix 10 0\nendcentreline")
w._ct_controler()
attendre(w)
assert "attendront" in w.labCtBilan.text(), w.labCtBilan.text()
assert any("Visée illisible" in q[1] for q in lignes())
assert not boites
assert w.btnRunControle.isEnabled()
print("ok  projet cassé : la ligne en cause est montrée")
print("\nTout est bon.")
