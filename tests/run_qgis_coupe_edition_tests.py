"""Coupe géologique : passer par tous les contacts, corriger à la souris,
annuler, retrouver ses corrections.

    QT_QPA_PLATFORM=offscreen python3 tests/run_qgis_coupe_edition_tests.py

Un synclinal inventé, avec une faille et un éboulis.
"""
import json
import math
import os
import shutil
import sys
import tempfile
import time

ICI = os.path.dirname(os.path.abspath(__file__))
W = tempfile.mkdtemp(prefix="speleo_coupe_ed_")
shutil.copytree(os.path.dirname(ICI), os.path.join(W, "SpeleoTools"),
                ignore=shutil.ignore_patterns("__pycache__", "tests"))
sys.path[:0] = [W, os.environ.get("QGIS_PLUGINS",
                                  "/usr/share/qgis/python/plugins"), ICI]
from qgis.testing import start_app                            # noqa: E402
app = start_app()
import numpy as np                                            # noqa: E402
from osgeo import gdal, osr                                   # noqa: E402
from qgis.core import (QgsCoordinateReferenceSystem, QgsFeature,  # noqa: E402
                       QgsGeometry, QgsPointXY, QgsProject, QgsRasterLayer,
                       QgsVectorLayer)
from qgis.PyQt import QtCore, QtGui, QtWidgets                # noqa: E402
from qgis.PyQt.QtCore import Qt                               # noqa: E402
from qgis.testing.mocked import get_iface                     # noqa: E402

gdal.UseExceptions()
QtCore.QSettings().remove("SpeleoTools")
from SpeleoTools import coupe_geol_serie as cs                # noqa: E402
from SpeleoTools import coupe_geol_tab as ct                  # noqa: E402
from SpeleoTools import speleo_tools as st                    # noqa: E402
from coupe_inventee import LIMITES, STRUCTURES                # noqa: E402

boites = []
for nom in ("information", "warning", "critical"):
    setattr(QtWidgets.QMessageBox, nom, staticmethod(
        lambda *a, **k: boites.append(a[2])))

T, sol, L, _e = STRUCTURES["synclinal"]
X0, Y0, LARGE = 920000.0, 6480000.0, 1000.0
NOMS = ["Molasse", "Grès", "Marnes", "Calcaires", "Schistes", "Granite"]
QgsProject.instance().setCrs(QgsCoordinateReferenceSystem("EPSG:2154"))


def couche(geom, champs, nom, feats):
    c = QgsVectorLayer("%s?crs=EPSG:2154&%s" % (geom, "&".join(
        "field=" + q for q in champs)), nom, "memory")
    for g, *v in feats:
        f = QgsFeature(c.fields())
        f.setGeometry(g)
        f.setAttributes(v)
        c.dataProvider().addFeatures([f])
    c.updateExtents()
    QgsProject.instance().addMapLayer(c)
    return c


def bande(a, b):
    return QgsGeometry.fromPolygonXY([[QgsPointXY(X0 + x, Y0 + y)
                                       for x, y in ((a, 0), (b, 0), (b, LARGE),
                                                    (a, LARGE))]])


# ── le terrain et la carte ──────────────────────────────────────────────
srs = osr.SpatialReference()
srs.ImportFromEPSG(2154)
mnt = os.path.join(W, "mnt.tif")
n = int(L / 10)
ds = gdal.GetDriverByName("GTiff").Create(mnt, n, 100, 1, gdal.GDT_Float32)
ds.SetGeoTransform((X0, 10, 0, Y0 + LARGE, 0, -10))
ds.SetProjection(srs.ExportToWkt())
ds.GetRasterBand(1).WriteArray(np.tile(
    sol(np.arange(n) * 10 + 5.0), (100, 1)).astype("f4"))
ds = None
dem = QgsRasterLayer(mnt, "MNT", "gdal")
QgsProject.instance().addMapLayer(dem)
X = np.arange(0, L + 1, 5.0)
F = np.clip(np.searchsorted(LIMITES, T(X, sol(X)), side="right") - 1, 0, 5)
N = [NOMS[f] for f in F]
for i in range(len(X)):                      # un éboulis cache la limite 2 / 3
    if 940 <= X[i] <= 1180:
        N[i] = "Éboulis"
B, debut = [], 0
for i in range(1, len(X)):
    if N[i] != N[i - 1] or i == len(X) - 1:
        B.append((bande(X[debut], X[i]), N[i - 1]))
        debut = i
geol = couche("Polygon", ["NOTATION:string"], "Carte", B)
P = []
for x in np.arange(100, L, 400.0):
    z = sol(x)
    p = -(T(x + 1, z) - T(x - 1, z)) / (T(x, z + 1) - T(x, z - 1))
    P.append((QgsGeometry.fromPointXY(QgsPointXY(X0 + x, Y0 + 520)),
              float(abs(math.degrees(math.atan(p)))), 90.0 if p < 0 else 270.0))
mesures = couche("Point", ["pendage:double", "azimut:double"], "Mesures", P)
failles = couche("LineString", ["nom:string", "strike:double", "dip:double"],
                 "Failles", [(QgsGeometry.fromPolylineXY([
                     QgsPointXY(X0 + 4300, Y0), QgsPointXY(X0 + 4300, Y0 + LARGE)]),
                     "Faille du Lac", 0.0, 60.0)])
trace = couche("LineString", ["id:integer"], "Tracé", [(
    QgsGeometry.fromPolylineXY([QgsPointXY(X0 + 50, Y0 + 500),
                                QgsPointXY(X0 + L - 50, Y0 + 500)]), 1)])

w = st.SpeleoToolsDialog(None, iface=get_iface())
w.populate_layers()
for combo, c in ((w.comboCgDEM, dem), (w.comboCgGeol, geol),
                 (w.comboCgMesures, mesures), (w.comboCgFailles, failles)):
    combo.setCurrentIndex(combo.findData(c.id(), Qt.ItemDataRole.UserRole))
w._cg_trace = (trace, next(trace.getFeatures()))
w.editCgNom.setText("Coupe du Lac")
w.editCgOutDir.setText(os.path.join(W, "sortie"))
w.spinCgPas.setValue(10)
w.spinCgProfondeur.setValue(900)
w.spinCgRayonMesure.setValue(150)
w._cg_construire()
m, e = w._cg_modele, w._cg_dialog
assert not boites, boites

# ── la construction ─────────────────────────────────────────────────────
assert [u["formation"] for u in m["colonne"]] == ["Éboulis"] + NOMS
assert m["colonne"][0]["superficiel"] and not m["colonne"][1]["superficiel"]
assert m["accord"] > 99, m["accord"]
for it in m["interfaces"]:
    assert it["anormal"] or abs(it["ecart_colonne"]) < 3, it["nom"]
fa = m["failles"][0]
assert fa["azimut"] == 90 and "direction du plan" in w.textLogCg.toPlainText()
assert {n for _p, _c, n in m["polygones"]} == {"Éboulis", *NOMS}
aire = sum(abs(ct._aire(p)) for p, _c, n in m["polygones"] if n != "Éboulis")
assert abs(aire / w._cg_domaine(m).area() - 1) < 1e-6      # ni trou, ni double
bons = total = 0
for x in range(100, 5500, 60):
    for z in range(300, 1300, 40):
        if x + 50 < 4100 and z < sol(x + 50) - 30:
            champ = cs.champ_en(m, x, z)
            k = [i for i, (p, _c, _n) in enumerate(m["polygones"])
                 if QgsGeometry.fromPolygonXY([[QgsPointXY(*q) for q in p]])
                 .contains(QgsPointXY(x, z)) and _n != "Éboulis"]
            vrai = NOMS[int(np.clip(np.searchsorted(
                LIMITES, T(x + 50., float(z)), side="right") - 1, 0, 5))]
            bons += m["polygones"][k[-1]][2] == vrai
            total += 1
assert bons / total > .95, bons / total
print("ok  la coupe suit la carte à %.0f %%, et la structure à %.0f %%" % (
    m["accord"], 100 * bons / total))

# ── la souris ───────────────────────────────────────────────────────────
v = e.apercu
G, RIEN = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
Q = QtCore.QEvent.Type


def pomper():
    for _ in range(4):
        app.processEvents()
        time.sleep(.01)


def evenement(genre, p, bouton=G, tenu=G, mod=RIEN):
    p = QtCore.QPointF(p)
    QtWidgets.QApplication.sendEvent(v, QtGui.QMouseEvent(
        genre, p, QtCore.QPointF(v.mapToGlobal(p.toPoint())), bouton, tenu,
        mod))


def tirer(a, b, mod=RIEN):
    evenement(Q.MouseButtonPress, a, mod=mod)
    for k in range(1, 7):
        evenement(Q.MouseMove, a + (b - a) * (k / 6.0), mod=mod)
        pomper()
    evenement(Q.MouseButtonRelease, b, tenu=Qt.MouseButton.NoButton, mod=mod)
    pomper()


e.resize(1200, 780)
e.show()
pomper()
v.tout_voir()
assert v.T(v.P(1234.0, 567.0)) == (1234.0, 567.0) or \
    abs(v.T(v.P(1234.0, 567.0))[0] - 1234) < 1e-6
it = next(q for q in m["interfaces"] if not q["anormal"])
avant, source = it["pendage"], it["source"]
_c, a, b = v._bouts(it)
tirer(b, b + QtCore.QPointF(0, 16))
assert it["source"] == "saisie" and abs(it["pendage"] - avant) > 5
assert m["accord"] > 99 and e._a_reporter
assert abs(w._cg_modele["interfaces"][m["interfaces"].index(it)][
    "ecart_colonne"]) < 3                       # le contact n'a pas bougé
champ = cs.champ_en(m, it["x"], it["z"] - 1)
assert abs(math.degrees(math.atan(champ.pente(it["x"], it["z"])))
           - it["pendage_apparent"]) < 1
_c, a, b = v._bouts(it)
tirer(b, b + QtCore.QPointF(3, 9), Qt.KeyboardModifier.ShiftModifier)
assert abs(it["pendage_apparent"] / 5 - round(it["pendage_apparent"] / 5)) \
    < 1e-6                                      # Maj : de 5 en 5 degrés
# une limite que l'on tire passe par où on la lâche
lim = next(q for q in m["limites"] if q["k"] == 4)
c = max(lim["courbes"], key=len)
p = v.P(*c[len(c) // 2])
assert v.chercher(p)[0][0] == "limite"
tirer(p, p + QtCore.QPointF(0, 24))
q = m["charnieres"][0]
assert q["libre"] and q["formations"] == ["Calcaires", "Schistes"]
pres = min(math.hypot(x - q["x"], z - q["z"]) for lim in m["limites"]
           if lim["k"] == 4 for c in lim["courbes"] for x, z in c)
assert pres < 25, pres
# une faille pivote autour de son affleurement
fa = m["failles"][0]
x, z = fa["x"], fa["z"]
p = v.P(*fa["trace"][len(fa["trace"]) // 2])
tirer(p, p + QtCore.QPointF(0, 30))
assert fa["source"] == "saisie" and (fa["x"], fa["z"]) == (x, z)
assert fa["pendage"] > 61
# un pendage posé d'un double-clic
evenement(Q.MouseButtonDblClick, v.P(2000.0, 100.0))
q = m["pendages"][-1]
assert q["manuel"] and v.sel[1] is q and e.btnSupprimer.isVisibleTo(e)
# rien d'autre qu'une promenade
cx = v.cx
tirer(v.P(3000.0, 350.0), v.P(3000.0, 350.0) + QtCore.QPointF(40, 0))
assert v.cx < cx and len(e.pile) == 5
v.tout_voir()
v.grab()
print("ok  pendage, limite, faille et pendage ajouté, à la souris")

# ── le panneau, les tableaux, l'ordre ───────────────────────────────────
v.choisir(("contact", it))
e._cases["pendage"][1].setValue(33.0)
assert it["pendage"] == 33.0 and len(e.pile) == 6
e._cases["pendage"][1].setValue(35.0)
assert it["pendage"] == 35.0 and len(e.pile) == 6      # un seul retour
e.reprendre()
assert it["pendage"] == it["pendage_init"] and it["source"] == source
v.choisir(("faille", m["failles"][0]))
e._saisi("rejet", -80.0)
assert m["failles"][0]["rejet"] == -80
e.table.item(1, 3).setText("12")
pomper()
assert m["interfaces"][1]["pendage"] == 12.0 and \
    m["interfaces"][1]["source"] == "saisie"
U = [u["formation"] for u in m["colonne"]]
e.listeSerie.insertItem(1, e.listeSerie.takeItem(2))
e._serie_glissee()
assert [u["formation"] for u in m["colonne"]][:3] == ["Éboulis", U[2], U[1]]
assert "⚠" in e.labEtat.text()                 # la carte dit autre chose
e.annuler()
assert [u["formation"] for u in m["colonne"]] == U
print("ok  panneau, tableaux, ordre de la série")

# ── annuler, rétablir, enregistrer ──────────────────────────────────────
while e.pile:
    e.annuler()
assert not m["charnieres"] and all(
    q["source"] != "saisie" for q in m["interfaces"] + m["failles"])
assert not any(q.get("manuel") for q in m["pendages"])
while e.refaits:
    e.retablir()
assert m["charnieres"] and m["failles"][0]["rejet"] == -80
assert len(m["limites"]) and m["interfaces"][1]["pendage"] == 12.0
f = os.path.join(W, "sortie", "Coupe_du_Lac_interpretation.json")
assert json.load(open(f, encoding="utf-8"))["failles"][0]["rejet"] == -80
e.close()                                      # les couches sont à jour
assert not e._a_reporter
assert [q for q in dict(m["couches"])["interfaces"].getFeatures()]
# une autre fenêtre, sans le fichier : le projet QGIS s'en souvient
os.remove(f)
w._cg_construire()
m = w._cg_modele
assert m["failles"][0]["rejet"] == -80 and len(m["charnieres"]) == 1
assert m["interfaces"][1]["pendage"] == 12.0
assert "Corrections reprises" in w.textLogCg.toPlainText()
# tout reprendre comme calculé : il ne reste rien à garder
e = w._cg_dialog
for i in range(4):
    e.onglets.setCurrentIndex(i)
    e.reinitialiser()
m["pendages"] = [q for q in m["pendages"] if not q.get("manuel")]
e._change()
assert not os.path.exists(f)
print("ok  annuler, rétablir, corrections retrouvées")
assert not boites, boites

# ── un contact vu sous terre ────────────────────────────────────────────
class Dialogue(ct.ObservationDialog):
    def exec(self):
        self.comboGauche.setCurrentText("Marnes")
        self.comboDroite.setCurrentText("Calcaires")
        return QtWidgets.QDialog.DialogCode.Accepted


vrai, ct.ObservationDialog = ct.ObservationDialog, Dialogue
e.ajouter_observation(2100.0, 700.0)
ct.ObservationDialog = vrai
q = [q for q in m["interfaces"] if q.get("manuel")][0]
pres = min(math.hypot(x - 2100, z - 700) for lim in m["limites"]
           if lim["k"] == 3 for c in lim["courbes"] for x, z in c)
assert pres < 25, pres                     # le sommet le plus proche
v = e.apercu
v.choisir(("contact", q))
e.supprimer()
assert not any(q.get("manuel") for q in m["interfaces"])
# sans propagation, puis à épaisseurs constantes : la vue tient aussi
w.chkCgContacts.setChecked(False)
e._change()
assert m["accord"] is None and m["limites"] and not m["champs"]
w.chkCgPropager.setChecked(False)
e._change()
assert not m["limites"] and m["polygones"]
v.grab()
print("ok  observation, et les autres façons de construire")
print("\nTout est bon.")
sys.stdout.flush()
os._exit(0)
