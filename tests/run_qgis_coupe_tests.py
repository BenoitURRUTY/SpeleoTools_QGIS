"""Test de bout en bout de l'onglet « Coupe géologique », dans un QGIS sans
affichage.

    QT_QPA_PLATFORM=offscreen python3 tests/run_qgis_coupe_tests.py

Scène synthétique dont on connaît la réponse :
  - vallée en V d'axe est-ouest (z = 900 + 0,2·|y − y0|) ;
  - un contact plan plongeant de 30° vers l'est (azimut 90°) ;
  - la trace cartographique du contact est donc un V, ce qui permet
    d'ajuster un plan dessus — un contact rectiligne ne le permettrait pas ;
  - tracé de coupe ouest → est le long de l'axe de la vallée.
"""
import math
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
WORK = tempfile.mkdtemp(prefix="speleo_coupe_")
shutil.copytree(PLUGIN, os.path.join(WORK, "SpeleoTools"),
                ignore=shutil.ignore_patterns("__pycache__", "tests"))
sys.path.insert(0, WORK)
sys.path.insert(0, os.environ.get(
    "QGIS_PLUGINS", "/usr/share/qgis/python/plugins"))

from qgis.testing import start_app
from qgis.testing.mocked import get_iface
app = start_app()

import numpy as np
from osgeo import gdal, osr
from qgis.core import (
    QgsCoordinateReferenceSystem, QgsFeature, QgsGeometry, QgsPointXY,
    QgsProject, QgsRasterLayer, QgsVectorLayer,
)
from qgis.PyQt import QtWidgets as _W
for _m in ("information", "warning", "critical", "question"):
    setattr(_W.QMessageBox, _m, staticmethod(lambda *a, **k: _W.QMessageBox.StandardButton.Ok))

QgsProject.instance().setCrs(QgsCoordinateReferenceSystem("EPSG:2154"))

import SpeleoTools
from SpeleoTools.speleo_tools import SpeleoToolsDialog
from SpeleoTools import coupe_geol_core as cg

iface = get_iface()

X0, Y0 = 900000.0, 6450000.0          # coin bas-gauche
LARGEUR = 1200.0                      # m
RES = 2.0
Y_AXE = Y0 + LARGEUR / 2.0            # axe de la vallée
PENDAGE, AZIMUT = 30.0, 90.0          # contact plongeant vers l'est
X_CONTACT_AXE = X0 + 600.0            # où le contact coupe l'axe de la vallée


def z_terrain(x, y):
    return 900.0 + 0.2 * abs(y - Y_AXE)


def z_contact(x):
    """Altitude du plan de contact (passe par (X_CONTACT_AXE, 900))."""
    return 900.0 - math.tan(math.radians(PENDAGE)) * (x - X_CONTACT_AXE)


def x_trace_contact(y):
    """Abscisse de la trace cartographique du contact pour une ordonnée y."""
    return X_CONTACT_AXE - (z_terrain(0, y) - 900.0) / math.tan(math.radians(PENDAGE))


# ── MNT ───────────────────────────────────────────────────────────────
n = int(LARGEUR / RES)
arr = np.zeros((n, n), dtype=np.float32)
for ligne in range(n):
    y = Y0 + LARGEUR - (ligne + 0.5) * RES
    arr[ligne, :] = z_terrain(0.0, y)
dem_path = os.path.join(WORK, "mnt.tif")
ds = gdal.GetDriverByName("GTiff").Create(dem_path, n, n, 1, gdal.GDT_Float32)
ds.SetGeoTransform((X0, RES, 0, Y0 + LARGEUR, 0, -RES))
srs = osr.SpatialReference()
srs.ImportFromEPSG(2154)
ds.SetProjection(srs.ExportToWkt())
ds.GetRasterBand(1).WriteArray(arr)
ds = None
dem = QgsRasterLayer(dem_path, "MNT", "gdal")
assert dem.isValid()
QgsProject.instance().addMapLayer(dem)

# ── géologie : deux formations séparées par la trace en V ─────────────
ys = [Y0 + i * 10.0 for i in range(int(LARGEUR / 10.0) + 1)]
trace_contact = [(x_trace_contact(y), y) for y in ys]

geol = QgsVectorLayer("Polygon?crs=EPSG:2154&field=NOTATION:string", "Géologie", "memory")
ouest = ([(X0, Y0)] + trace_contact + [(X0, Y0 + LARGEUR)])
est = ([(X0 + LARGEUR, Y0)] + trace_contact + [(X0 + LARGEUR, Y0 + LARGEUR)])
for nom, anneau in (("J1 calcaires", ouest), ("J2 marnes", est)):
    f = QgsFeature(geol.fields())
    f.setGeometry(QgsGeometry.fromPolygonXY([[QgsPointXY(x, y) for x, y in anneau]]))
    f["NOTATION"] = nom
    geol.dataProvider().addFeatures([f])
geol.updateExtents()
QgsProject.instance().addMapLayer(geol)

# ── tracé de coupe : ouest → est, le long de l'axe de la vallée ───────
trace = QgsVectorLayer("LineString?crs=EPSG:2154", "Tracé de coupe", "memory")
f = QgsFeature()
f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(X0 + 50.0, Y_AXE),
                                          QgsPointXY(X0 + LARGEUR - 50.0, Y_AXE)]))
trace.dataProvider().addFeatures([f])
trace.updateExtents()
QgsProject.instance().addMapLayer(trace)
feat_trace = next(trace.getFeatures())

# ── dialogue ──────────────────────────────────────────────────────────
dlg = SpeleoToolsDialog(None, iface=iface)
# ces essais portent sur la construction à épaisseurs constantes ; l'autre est
# dans run_qgis_coupe_edition_tests.py
dlg.chkCgContacts.setChecked(False)
onglets = [dlg.tabWidget.tabText(i) for i in range(dlg.tabWidget.count())]
assert "Coupe géologique" in onglets, onglets
print("Onglets :", onglets)

out_dir = os.path.join(WORK, "sortie")
dlg.editCgNom.setText("Coupe test")
dlg.editCgOutDir.setText(out_dir)
dlg.populate_layers()


def choisir(combo, layer):
    from qgis.PyQt.QtCore import Qt
    idx = combo.findData(layer.id(), Qt.ItemDataRole.UserRole)
    assert idx >= 0, (combo.objectName(), layer.name())
    combo.setCurrentIndex(idx)


choisir(dlg.comboCgDEM, dem)
choisir(dlg.comboCgGeol, geol)
assert dlg.comboCgChamp.currentText() == "NOTATION", dlg.comboCgChamp.currentText()
dlg._cg_trace = (trace, feat_trace)
dlg.spinCgPas.setValue(5.0)
dlg.spinCgProfondeur.setValue(400.0)
dlg.spinCgRayonContact.setValue(300.0)

dlg._cg_construire()
print(dlg.textLogCg.toPlainText())
modele = dlg._cg_modele
assert modele is not None

# ── profil topographique : la vallée est plate le long de son axe ─────
zs = [z for _, z in modele["topo"]]
assert max(zs) - min(zs) < 0.5, (min(zs), max(zs))
assert abs(min(zs) - 900.0) < 0.5
print("✔ profil topographique le long de l'axe : %.1f m" % modele["x_max"])

# ── contact détecté au bon endroit ────────────────────────────────────
assert len(modele["interfaces"]) == 1, [i["nom"] for i in modele["interfaces"]]
it = modele["interfaces"][0]
x_attendu = X_CONTACT_AXE - (X0 + 50.0)
assert abs(it["x"] - x_attendu) < 10.0, (it["x"], x_attendu)
print("✔ contact trouvé à %.0f m (attendu %.0f m)" % (it["x"], x_attendu))

# ── orientation estimée sur le MNT ────────────────────────────────────
assert it["source"] == "mnt", it["source"]
assert abs(it["pendage"] - PENDAGE) < 2.0, it["pendage"]
assert abs(((it["azimut"] - AZIMUT + 180) % 360) - 180) < 3.0, it["azimut"]
assert abs(it["pendage_apparent"] + PENDAGE) < 2.0, it["pendage_apparent"]
print("✔ pendage ajusté sur le MNT : %.1f° vers %.0f° (vrai : %.0f° / %.0f°)"
      % (it["pendage"], it["azimut"], PENDAGE, AZIMUT))

# ── l'interface descend bien dans la coupe ────────────────────────────
courbe = [p for m in it["courbe"] for p in m]
assert len(courbe) >= 2
pente = ((courbe[-1][1] - courbe[0][1]) / (courbe[-1][0] - courbe[0][0]))
assert abs(pente + math.tan(math.radians(PENDAGE))) < 0.1, pente
for x, z in courbe:
    assert abs(z - z_contact(X0 + 50.0 + x)) < 15.0, (x, z)
print("✔ interface tracée au bon pendage apparent (pente %.3f)" % pente)

# ── couches produites ─────────────────────────────────────────────────
noms = {n: l for n, l in modele["couches"]}
assert set(noms) == {"topographie", "formations", "interfaces", "failles"}
formations = noms["formations"]
assert formations.featureCount() == 2, formations.featureCount()
surfaces = sorted(f.geometry().area() for f in formations.getFeatures())
assert all(s > 1000 for s in surfaces), surfaces
assert sorted(str(f["formation"]) for f in formations.getFeatures()) == \
    ["J1 calcaires", "J2 marnes"]
print("✔ 2 polygones de formation refermés (%.0f et %.0f m²)" % tuple(surfaces))

# ── couleurs : style par règles, pas par catégories ───────────────────
from qgis.core import QgsFillSymbol, QgsRuleBasedRenderer

racine = QgsRuleBasedRenderer.Rule(None)
for valeur, couleur in (("J1 calcaires", "#1F77B4"), ("J2 marnes", "#D62728")):
    regle = QgsRuleBasedRenderer.Rule(
        QgsFillSymbol.createSimple({"color": couleur}))
    regle.setFilterExpression("\"NOTATION\" = '%s'" % valeur)
    racine.appendChild(regle)
geol.setRenderer(QgsRuleBasedRenderer(racine))
dlg._cg_construire()
couleurs_bandes = {b["formation"]: b["couleur"].upper()
                   for b in dlg._cg_modele["bandes"]}
assert couleurs_bandes == {"J1 calcaires": "#1F77B4", "J2 marnes": "#D62728"}, \
    couleurs_bandes
print("✔ couleurs reprises d'un style par règles : %s" % couleurs_bandes)

# le canevas reprend le figuré lui-même, en vignette
canevas_regles = dlg._cg_canevas(dlg._cg_modele)
contenu_canevas = open(canevas_regles, encoding="utf-8").read()
assert "data:image/png;base64," in contenu_canevas
assert contenu_canevas.count("class=\"vignette\"") >= 2, contenu_canevas.count("vignette")
assert set(dlg._cg_symboles) == {"J1 calcaires", "J2 marnes"}, dlg._cg_symboles
print("✔ canevas : vignettes de symbole reprises du style de la couche")

# un restylage manuel de la couche publiée survit au recalcul
couche_formations = {n: l for n, l in dlg._cg_modele["couches"]}["formations"]
rendu = couche_formations.renderer()
nom_categorie = str(rendu.categories()[0].value())
rendu.updateCategorySymbol(0, QgsFillSymbol.createSimple({"color": "#00FF00"}))
dlg._cg_calculer(dlg._cg_modele)
dlg._cg_publier(dlg._cg_modele)
couleurs_apres = {b["formation"]: b["couleur"].upper()
                  for b in dlg._cg_modele["bandes"]}
assert couleurs_apres[nom_categorie] == "#00FF00", couleurs_apres
autre = [n for n in couleurs_apres if n != nom_categorie][0]
assert couleurs_apres[autre] == "#D62728", couleurs_apres
print("✔ restylage manuel conservé (%s → %s), les autres suivent toujours la carte"
      % (nom_categorie, couleurs_apres[nom_categorie]))
modele = dlg._cg_modele

# ── seconde fenêtre : correction d'un pendage ─────────────────────────
dlg._cg_ouvrir_editeur()
editeur = dlg._cg_dialog
assert editeur.table.rowCount() == 1
editeur.table.item(0, 3).setText("60")
editeur.table.item(0, 4).setText("270")          # bascule vers l'ouest
editeur.appliquer()
it = dlg._cg_modele["interfaces"][0]
assert it["source"] == "saisie" and abs(it["pendage"] - 60.0) < 1e-6
assert abs(it["pendage_apparent"] - 60.0) < 1e-6, it["pendage_apparent"]
courbe = [p for m in it["courbe"] for p in m]
pente = ((courbe[-1][1] - courbe[0][1]) / (courbe[-1][0] - courbe[0][0]))
assert pente > 1.0, pente                        # l'interface monte vers l'est
print("✔ correction manuelle prise en compte (pente %.2f)" % pente)

# la correction revient à la construction suivante, jusqu'à ce qu'on l'annule
dlg._cg_construire()
assert abs(dlg._cg_modele["interfaces"][0]["pendage"] - 60.0) < 1e-6
dlg._cg_dialog.onglets.setCurrentIndex(0)
dlg._cg_dialog.reinitialiser()
dlg._cg_construire()
assert dlg._cg_modele["interfaces"][0]["source"] == "mnt"
print("✔ correction reprise, puis abandonnée")

# ── faille : découpe et rejet ─────────────────────────────────────────
failles = QgsVectorLayer("LineString?crs=EPSG:2154&field=nom:string&field=pendage:double"
                         "&field=azimut:double", "Failles", "memory")
x_faille = X0 + 800.0
f = QgsFeature(failles.fields())
f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(x_faille, Y_AXE - 300.0),
                                          QgsPointXY(x_faille, Y_AXE + 300.0)]))
f["nom"] = "F1"
f["pendage"] = 80.0
f["azimut"] = 90.0
failles.dataProvider().addFeatures([f])
failles.updateExtents()
QgsProject.instance().addMapLayer(failles)
dlg.populate_layers()
choisir(dlg.comboCgFailles, failles)
dlg._cg_construire()
modele = dlg._cg_modele
assert len(modele["failles"]) == 1, modele["failles"]
fa = modele["failles"][0]
assert abs(fa["x"] - (x_faille - (X0 + 50.0))) < 10.0, fa["x"]
assert abs(fa["pendage"] - 80.0) < 1e-6 and fa["source"] == "mesure"

fa["rejet"] = -120.0                              # compartiment est abaissé
fa["sens"] = "droite"
dlg._cg_calculer(modele)
it = modele["interfaces"][0]
morceaux = it["courbe"]
assert len(morceaux) == 2, len(morceaux)
gauche, droite = morceaux
z_g = gauche[-1][1]
z_d = droite[0][1]
assert z_d < z_g, (z_g, z_d)
print("✔ faille : interface coupée en 2 et abaissée de %.0f m à l'est" % (z_g - z_d))

# ── export GPKG + CSV + figure ────────────────────────────────────────
dlg._cg_publier(modele, exporter=True)
base = os.path.join(out_dir, "Coupe_test")
gpkg = base + "_coupe.gpkg"
assert os.path.isfile(gpkg)
for couche in ("topographie", "formations", "interfaces", "failles"):
    lyr = QgsVectorLayer("%s|layername=%s" % (gpkg, couche), couche, "ogr")
    assert lyr.isValid() and lyr.featureCount() >= 1, couche
csv_path = base + "_interfaces.csv"
contenu = open(csv_path, encoding="utf-8-sig").read()
assert "pendage_apparent_deg" in contenu and "J1 calcaires" in contenu
assert os.path.isfile(base + "_coupe.png") and os.path.isfile(base + "_coupe.svg")
print("✔ export : GPKG (4 couches), CSV et figure PNG/SVG")

# ── mode image : carte géologique raster, lecture des couleurs ────────
carte_path = os.path.join(WORK, "carte_geol.tif")
rgb = np.zeros((3, n, n), dtype=np.uint8)
for ligne in range(n):
    y = Y0 + LARGEUR - (ligne + 0.5) * RES
    x_lim = x_trace_contact(y)
    for col in range(n):
        x = X0 + (col + 0.5) * RES
        couleur = (250, 240, 120) if x < x_lim else (120, 180, 250)
        rgb[0, ligne, col], rgb[1, ligne, col], rgb[2, ligne, col] = couleur
ds = gdal.GetDriverByName("GTiff").Create(carte_path, n, n, 3, gdal.GDT_Byte)
ds.SetGeoTransform((X0, RES, 0, Y0 + LARGEUR, 0, -RES))
ds.SetProjection(srs.ExportToWkt())
for b in range(3):
    ds.GetRasterBand(b + 1).WriteArray(rgb[b])
ds = None
carte = QgsRasterLayer(carte_path, "Carte géologique", "gdal")
assert carte.isValid()
QgsProject.instance().addMapLayer(carte)
dlg.populate_layers()
choisir(dlg.comboCgRaster, carte)
dlg.radioCgRaster.setChecked(True)
dlg.editCgNom.setText("Coupe image")
dlg.spinCgPasCouleur.setValue(5.0)
dlg._cg_construire()
modele = dlg._cg_modele
assert len(modele["bandes"]) == 2, [b["couleur"] for b in modele["bandes"]]
assert len(modele["interfaces"]) == 1
x_image = modele["interfaces"][0]["x"]
assert abs(x_image - x_attendu) < 15.0, (x_image, x_attendu)
table = os.path.join(out_dir, "Coupe_image_couleurs.csv")
assert os.path.isfile(table)
lignes = open(table, encoding="utf-8-sig").read().strip().split("\n")
assert lignes[0].startswith("couleur") and len(lignes) == 3, lignes
print("✔ carte image : 2 bandes de couleur, contact à %.0f m, table %s"
      % (x_image, os.path.basename(table)))

# la table remplie à la main doit nommer les formations
couleurs_bandes = [b["couleur"] for b in modele["bandes"]]
assert all(len(c) == 7 and c.startswith("#") for c in couleurs_bandes), couleurs_bandes
noms_attendus = {couleurs_bandes[0]: "Calcaires", couleurs_bandes[1]: "Marnes"}
with open(table, "w", encoding="utf-8-sig") as fh:
    fh.write("couleur;formation\n")
    for couleur, nom in noms_attendus.items():
        fh.write("%s;%s\n" % (couleur, nom))
dlg._cg_construire()
noms_formations = {b["formation"] for b in dlg._cg_modele["bandes"]}
assert noms_formations == {"Calcaires", "Marnes"}, noms_formations
print("✔ table de couleurs relue : formations nommées %s" % sorted(noms_formations))

dlg.close()
del dlg, modele
QgsProject.instance().clear()
print("✔ tous les contrôles sont passés")
sys.stdout.flush()
os._exit(0)
