"""Un contrôle par défaut trouvé à l'audit de la 1.7, dans un vrai QGIS.

    QT_QPA_PLATFORM=offscreen python3 tests/run_qgis_corrections_tests.py
"""
import os
import shutil
import sys
import tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
W = tempfile.mkdtemp(prefix="speleo_corr_")
shutil.copytree(os.path.dirname(ICI), os.path.join(W, "SpeleoTools"),
                ignore=shutil.ignore_patterns("__pycache__", "tests"))
sys.path[:0] = [W, os.environ.get(
    "QGIS_PLUGINS", "/usr/share/qgis/python/plugins")]
from qgis.testing import start_app                            # noqa: E402
app = start_app()
import numpy as np                                            # noqa: E402
import processing                                             # noqa: E402
from osgeo import gdal, osr                                   # noqa: E402
from processing.core.Processing import Processing             # noqa: E402
from qgis.PyQt import QtCore, QtWidgets                       # noqa: E402
from qgis.core import (                                       # noqa: E402
    QgsApplication, QgsCoordinateReferenceSystem, QgsCoordinateTransform,
    QgsFeature, QgsGeometry, QgsProject, QgsRasterLayer, QgsVectorLayer)
from qgis.testing.mocked import get_iface                     # noqa: E402

gdal.UseExceptions()
Processing.initialize()
QtCore.QSettings().remove("SpeleoTools")
boites = []
for _n in ("information", "warning", "critical"):
    setattr(QtWidgets.QMessageBox, _n,
            staticmethod(lambda *a, n=_n: boites.append((n, str(a[2])))))
from SpeleoTools import speleo_tools as st, speleo_utils as su   # noqa: E402
from SpeleoTools.speleo_provider import SpeleoToolsProvider      # noqa: E402
FOURNISSEUR = SpeleoToolsProvider()
QgsApplication.processingRegistry().addProvider(FOURNISSEUR)
projet = QgsProject.instance()
srs = osr.SpatialReference()
srs.ImportFromEPSG(2154)


def mnt(nom, n=200):
    d = gdal.GetDriverByName("GTiff").Create(
        os.path.join(W, nom), n, n, 1, gdal.GDT_Float32)
    d.SetGeoTransform((900000, 1, 0, 6500000 + n, 0, -1))
    d.SetProjection(srs.ExportToWkt())
    d.GetRasterBand(1).WriteArray(
        np.tile(1000.0 + np.arange(n), (n, 1)).astype("f4"))
    d = None
    return QgsRasterLayer(os.path.join(W, nom), nom[:-4])


dem = mnt("mnt.tif")

# ── épaisseur dans un puits ─────────────────────────────────────────
puits = QgsVectorLayer("LineStringZ?crs=EPSG:2154&field=_SURFACE:integer",
                       "puits", "memory")
for wkt, surface in (("LineStringZ(900050 6500050 900, 900050 6500050 1040)", 0),
                     ("LineStringZ(900080 6500050 1080, 900090 6500050 1090)", 1)):
    f = QgsFeature(puits.fields())
    f.setGeometry(QgsGeometry.fromWkt(wkt))
    f.setAttributes([surface])
    puits.dataProvider().addFeatures([f])
assert [round(t[3], 1) for t in su.iter_thickness_points(dem, puits)] == [10.0]
print("✔ épaisseur : le toit du puits (10 m) et non son fond (150 m), "
      "visée de surface écartée")

dlg = st.SpeleoToolsDialog(None, iface=get_iface())
projet.addMapLayer(dem)

# ── listes de couches ───────────────────────────────────────────────
n = dlg.comboDEM.count()
autre = mnt("autre.tif", 20)
projet.addMapLayer(autre)
assert dlg.comboDEM.count() == n + 1
projet.removeMapLayer(autre.id())
assert dlg.comboDEM.count() == n
print("✔ une couche supprimée quitte les listes")

# ── import Therion : modèle 3D seul, altitudes gardées ──────────────
seul = os.path.join(W, "seul")
os.makedirs(seul)
source = os.path.join(ICI, "donnees_therion", "nu", "plan")
for f in os.listdir(source):
    if f.startswith(("shots3d", "stations3d")):
        shutil.copy(os.path.join(source, f), seul)
dlg.editTherionShpPath.setText(seul)
dlg.editTherionGpkgPath.setText("")
assert dlg.chkRepairGeom.isChecked()
couches = dlg.importer_therion(silencieux=True, epsg=2154)
assert set(couches) == {"Cheminements 3D", "Stations 3D"}, boites
v = couches["Cheminements 3D"]
geometries = [f.geometry() for f in v.getFeatures()]
assert len(geometries) == 15 and not any(g.isEmpty() for g in geometries)
assert max(p.z() for g in geometries for p in g.vertices()) > 1440
s = couches["Stations 3D"]
assert max(next(f.geometry().vertices()).z() for f in s.getFeatures()) > 1440
assert v.crs().authid() == "EPSG:2154"
print("✔ import d'un modèle 3D seul : puits et altitudes gardés malgré "
      "« Réparer les géométries »")

# ── empilement : rien ne cache le dessin ────────────────────────────
racine = projet.layerTreeRoot()
complet = os.path.join(W, "complet")
shutil.copytree(source, complet)
dlg.editTherionShpPath.setText(complet)
dlg.editGroupName.setText("Essai")
nouveau = os.path.join(W, "pas_encore_cree")
dlg.editTherionGpkgPath.setText(nouveau)
dlg.importer_therion(silencieux=True, epsg=2154)
haut = racine.children()[0]
assert haut.name() == "Essai"
assert os.path.isfile(os.path.join(nouveau, "outline2d.gpkg"))
noms = [n.name() for n in haut.findGroup("2D").findLayers()]
assert noms == ["Points 2D", "Lignes 2D", "Outline 2D"], noms
# sans .prj : le système du projet s'il est en mètres, sinon une alerte
from qgis.core import QgsCoordinateReferenceSystem as Scr
avant = projet.crs()
for code, attendu in (("EPSG:2154", "EPSG:2154"), ("EPSG:4326", "")):
    projet.setCrs(Scr(code))
    dlg.editGroupName.setText("Essai " + code)
    c = dlg.importer_therion()
    assert {l.crs().authid() for l in c.values()} == {attendu}, code
    assert attendu or not any(l.crs().isValid() for l in c.values())
    assert "⚠" in dlg.textLogTherion.toPlainText().strip().split("\n")[-1]
projet.setCrs(avant)
print("✔ export sans .prj : système du projet repris, ou alerte")
su._add_to_mnt_group(dem.source(), "relief", dem.crs())
ordre = [c.name() for c in racine.children()]
assert ordre.index("Traitement MNT") == ordre.index(dem.name()) - 1, ordre
assert ordre.index("Traitement MNT") > 0
print("✔ empilement : points et lignes sur le contour, images du MNT "
      "au-dessus du MNT et sous la cavité")

# ── VAT : un pixel vide ne vide pas l'image ─────────────────────────
import numpy as np
image = np.arange(400.0).reshape(20, 20)
plein = su._lisser(image, 5)
image[3, 4] = np.nan
lisse = su._lisser(image, 5)
assert np.isnan(lisse).sum() == 1 and np.isnan(lisse[3, 4])
loin = np.ones(image.shape, bool)
loin[:6, :7] = False
assert np.allclose(lisse[loin], plein[loin])
print("✔ VAT : un pixel vide du MNT reste un pixel vide, pas une image blanche")

# ── visualisations sans couche cachée ───────────────────────────────
n = len(projet.mapLayers())
processing.run("speleotools:visualisationsmnt",
               {"DEM": dem, "VISUS": [0, 2], "DOSSIER": os.path.join(W, "v")})
assert len(projet.mapLayers()) == n
assert len(os.listdir(os.path.join(W, "v"))) >= 2
print("✔ visualisations par Processing : fichiers écrits, aucune couche "
      "invisible ajoutée au projet")

# ── réorienter deux fois, noms en double ────────────────────────────
from SpeleoTools import dessin_reorienter as dr                 # noqa: E402
a = QgsVectorLayer("LineString?crs=EPSG:2154&field=nom:string", "Lignes",
                   "memory")
f = QgsFeature(a.fields())
f.setGeometry(QgsGeometry.fromWkt("LineString(0 0, 10 0)"))
f.setAttributes(["g"])
a.dataProvider().addFeatures([f])
un, deux = os.path.join(W, "un.gpkg"), os.path.join(W, "deux.gpkg")
assert dr.reorienter([a, a.clone()], un, 30.0, flecher_nord=False) == [
    "Lignes", "Lignes_2"]
b = QgsVectorLayer(un + "|layername=Lignes", "Lignes", "ogr")
dr.reorienter([b], deux, 10.0, flecher_nord=False)
c = QgsVectorLayer(deux + "|layername=Lignes", "x", "ogr")
f = next(c.getFeatures())
assert c.featureCount() == 1 and f["rot_deg"] == 40.0 and f["nom"] == "g"
assert dr.cumuler(10, "horizontal", 30, None) == (340.0, "horizontal")
assert dr.cumuler(0, "vertical", 0, "horizontal") == (180.0, None)
print("✔ réorienter : deux passages se cumulent, deux couches du même nom "
      "ne s'écrasent plus")

# ── découpe : ligne réduite à un point, scrap sans contour ──────────
contour = QgsVectorLayer("Polygon?crs=EPSG:2154&field=_ID:integer", "o",
                         "memory")
f = QgsFeature(contour.fields())
f.setGeometry(QgsGeometry.fromWkt("Polygon((0 0, 10 0, 10 10, 0 10, 0 0))"))
f.setAttributes([1])
contour.dataProvider().addFeatures([f])
lignes = QgsVectorLayer("LineString?crs=EPSG:2154&field=_SCRAP_ID:integer"
                        "&field=_TYPE:string", "l", "memory")
for scrap, type_, wkt in (
        (1, "pit", "LineString(5 5, 15 5)"), (1, "pit", "LineString(3 3, 3 3)"),
        (2, "pit", "LineString(50 50, 60 50)")):
    f = QgsFeature(lignes.fields())
    f.setGeometry(QgsGeometry.fromWkt(wkt))
    f.setAttributes([scrap, type_])
    lignes.dataProvider().addFeatures([f])
r = dlg._therion_clip_on_outline(lignes, contour, "lignes")
longueurs = sorted(round(f.geometry().length(), 1) for f in r.getFeatures()
                   if f.geometry().length() > 0)
assert longueurs == [5.0, 10.0], longueurs
assert "'water-flow'" in dlg._therion_expr_out(lignes)
print("✔ découpe : une ligne réduite à un point n'arrête plus tout, un scrap "
      "sans contour garde ses dessins")

# ── 1.1 et 1.10, que Therion exporte sous le même nom ───────────────
from SpeleoTools import coupe_speleo_qgis as csq               # noqa: E402
vis = QgsVectorLayer("LineStringZ?crs=EPSG:2154", "v", "memory")
sta = QgsVectorLayer("PointZ?crs=EPSG:2154&field=_NAME:string", "s", "memory")
P = [("1", 0, 100.0), ("1.100000", 5, 98.0), ("1.100000", 9, 95.0)]
for (_n, xa, za), (_m, xb, zb) in zip(P, P[1:]):
    f = QgsFeature()
    f.setGeometry(QgsGeometry.fromWkt(
        "LineStringZ(%s 0 %s, %s 0 %s)" % (xa, za, xb, zb)))
    vis.dataProvider().addFeatures([f])
for n, x, z in P:
    f = QgsFeature(sta.fields())
    f.setGeometry(QgsGeometry.fromWkt("PointZ(%s 0 %s)" % (x, z)))
    f.setAttributes([n])
    sta.dataProvider().addFeatures([f])
xvi = os.path.join(W, "c.xvi")
with open(xvi, "w") as h:
    h.write("set XVIgrids {1.0 m}\nset XVIstations {\n"
            "  { 0 1000 1.0@a}\n  { 50 980 1.1@a}\n  { 90 950 1.10@a}\n}\n"
            "set XVIshots {\n  { 0 1000 50 980}\n  { 50 980 90 950}\n}\n"
            "set XVIgrid {0 0 10 0 0 10 20 20}\n")
reseau, _infos = csq.lire_visees(vis, stations=sta)
r = csq.lire_coupe_xvi(reseau, xvi)
assert (r["rapprochees"], r["attendues"]) == (2, 2)
assert {i["nom"] for i in r["instances"]} == {"1", "1.1", "1.10"}
print("✔ stations 1.1 et 1.10 : distinguées grâce au fond XVI")

# ── MNT dont le système est valide mais n'a pas de code EPSG ────────
from SpeleoTools.speleo_compat import nom_crs                  # noqa: E402
maison = QgsCoordinateReferenceSystem.fromProj(
    "+proj=lcc +lat_0=46.5 +lon_0=3 +lat_1=49 +lat_2=44.1 +x_0=700000 "
    "+y_0=6600000 +ellps=GRS80 +units=m +no_defs")
assert maison.isValid() and not maison.authid() and nom_crs(maison)
dem.setCrs(maison)
puits.setCrs(maison)
for couche in (su.create_profile_from_line(dem, puits, spacing=10,
                                           add_to_project=False),
               dlg._therion_add_alt_fields(puits)):
    couche = couche[0] if isinstance(couche, tuple) else couche
    assert couche.crs().isValid(), couche.name()
print("✔ MNT sans code EPSG : les couches de sortie gardent leur système")

# ── un point fixe souterrain n'est pas une entrée mal placée ────────
messages = []
csq._controler_entrees(
    {"stations": {i: dict(nom=n, x=0, y=0, z=z, drapeaux=d) for i, (n, z, d) in
                  enumerate((("fond", 800., {"fix"}), ("doute", 990., {"fix"}),
                             ("porche", 900., {"ent"}), ("bon", 1000., {"ent"})
                             ))}}, lambda x, y: 1000.0, 10.0, messages.append)
assert [m.split()[1] for m in messages] == ["doute", "porche"], messages
print("✔ contrôle des entrées : un point fixe souterrain n'alerte pas")
print("Tous les contrôles sont passés.")
sys.stdout.flush()
os._exit(0)
