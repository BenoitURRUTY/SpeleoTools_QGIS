"""Coupes et onglet Therion sur de **vrais exports de Therion**.

    QT_QPA_PLATFORM=offscreen python3 tests/run_qgis_therion_tests.py

Les tests de la version 1.7 utilisaient des couches aux champs inventés : ils
passaient tous alors que l'outil était inutilisable sur un export réel. Ici
les couches viennent de Therion (voir `donnees_therion/dessins.py`), et les
abscisses attendues sont celles qu'il a écrites.
"""
import os
import shutil
import sys
import tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(ICI)
WORK = tempfile.mkdtemp(prefix="speleo_therion_")
shutil.copytree(PLUGIN, os.path.join(WORK, "SpeleoTools"),
                ignore=shutil.ignore_patterns("__pycache__", "tests"))
sys.path[:0] = [WORK, os.environ.get(
    "QGIS_PLUGINS", "/usr/share/qgis/python/plugins")]

from qgis.testing import start_app                            # noqa: E402
app = start_app()
import numpy as np                                            # noqa: E402
import processing                                             # noqa: E402
from osgeo import gdal, osr                                   # noqa: E402
from processing.core.Processing import Processing             # noqa: E402
from qgis.core import (                                       # noqa: E402
    QgsApplication, QgsCoordinateReferenceSystem, QgsProcessingContext, QgsProcessingFeedback,
    QgsRasterLayer, QgsVectorLayer)
from SpeleoTools import coupe_speleo_qgis as csq              # noqa: E402
from SpeleoTools.speleo_provider import SpeleoToolsProvider   # noqa: E402

gdal.UseExceptions()
Processing.initialize()
FOURNISSEUR = SpeleoToolsProvider()
QgsApplication.processingRegistry().addProvider(FOURNISSEUR)
DONNEES = os.path.join(ICI, "donnees_therion")
contexte = QgsProcessingContext()


def shp(*chemin):
    c = QgsVectorLayer(os.path.join(DONNEES, *chemin) + ".shp", chemin[-1],
                       "ogr")
    assert c.isValid(), chemin
    if chemin[1] == "plan" and not c.crs().isValid():
        c.setCrs(QgsCoordinateReferenceSystem("EPSG:2154"))
    return c


def couche(v):
    return v if isinstance(v, QgsVectorLayer) else contexte.takeResultLayer(v)


class Journal(QgsProcessingFeedback):
    def __init__(self):
        super().__init__()
        self.lignes = []

    def pushInfo(self, texte):
        self.lignes.append(texte)

    def pushWarning(self, texte):
        self.lignes.append("ATTENTION " + texte)


def coupe(**params):
    p = {"VISEES": shp("nu", "plan", "shots3d"),
         "STATIONS": shp("nu", "plan", "stations3d"), "MODE": 0}
    p.update({k: "TEMPORARY_OUTPUT" for k in
              ("GALERIES", "TERRAIN", "LIAISONS", "STATIONS_OUT")})
    p.update(params)
    j = Journal()
    r = processing.run("speleotools:coupecavite", p, context=contexte,
                       feedback=j)
    return ({k: couche(r[k]) for k in
             ("GALERIES", "TERRAIN", "LIAISONS", "STATIONS_OUT")}, j.lignes)


def abscisse(dessin, dx, dy, station):
    """Abscisses de Therion pour une station, retrouvée par nom et altitude."""
    nom = station["nom"].split("@")[0]
    return [x + dx for n, _s, x, y, _m in dessin
            if n == nom and abs(y + dy - station["z_m"]) < 0.03]


# ── MNT : versant à 10 % vers l'est, cote 1500 en X = 905000 ─────────
def sol(x):
    return 1500.0 - 0.10 * (x - 905000.0)


def ecrire_mnt(nom, epsg):
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(2154)
    chemin = os.path.join(WORK, nom)
    d = gdal.GetDriverByName("GTiff").Create(chemin, 400, 300, 1,
                                             gdal.GDT_Float32)
    d.SetGeoTransform((904800.0, 1.0, 0, 6460150.0, 0, -1.0))
    d.SetProjection(srs.ExportToWkt())
    x = 904800.5 + np.arange(400)
    d.GetRasterBand(1).WriteArray(np.tile(sol(x), (300, 1)).astype("f4"))
    d = None
    if epsg != 2154:
        autre = os.path.join(WORK, "r_" + nom)
        gdal.Warp(autre, chemin, dstSRS="EPSG:%d" % epsg, xRes=1, yRes=1,
                  resampleAlg="bilinear", dstNodata=-9999)
        chemin = autre
    c = QgsRasterLayer(chemin, nom)
    assert c.isValid()
    return c


mnt = ecrire_mnt("mnt.tif", 2154)

# ═════ 1) sans coupe Therion : le déroulement du plugin ═════════════
s, journal = coupe(MNT=mnt)
lignes = [(f["de"], f["vers"]) for f in s["GALERIES"].getFeatures()]
assert len(lignes) == 10, lignes
assert not any("." == n.split("@")[0] or "-" == n.split("@")[0]
               for l in lignes for n in l)
noms = {n for l in lignes for n in l}
assert "0@amont" in noms and "3@aval" in noms and "100@amont" not in noms
print("✔ 10 visées de galerie sur 15 : 4 antennes et la surface écartées, "
      "l'equate est traversé")
depart = [f for f in s["STATIONS_OUT"].getFeatures() if f["depart"] == "oui"]
assert depart[0]["nom"] == "0@amont" and depart[0]["abscisse_m"] == 0.0
assert "ent" in depart[0]["drapeaux"]
print("✔ départ pris à l'entrée, nommée 0@amont et non par son numéro interne")

s, _ = coupe(ORIGINE_Z=1)
f = next(f for f in s["STATIONS_OUT"].getFeatures() if f["nom"] == "0@amont")
assert f["z_relatif_m"] == 0.0
print("✔ zéro à l'entrée : 0@amont est à 0,0 m")

# ═════ 2) avec la coupe développée de Therion, sans puis avec dessins ═
for jeu in ("nu", "scraps"):
    s, journal = coupe(COUPE_LIGNES=shp(jeu, "coupe", "lines2d"),
                       COUPE_POINTS=shp(jeu, "coupe", "points2d"), MNT=mnt)
    assert s["GALERIES"].featureCount() == 10, (jeu, journal)
    assert any("10 visée(s) sur 10" in t for t in journal), journal
    dessin = csq.stations_du_dessin(shp(jeu, "coupe", "points2d"))
    dy = csq.recalage_dessin(shp(jeu, "coupe", "points2d"))[1]
    vues = 0
    for f in s["STATIONS_OUT"].getFeatures():
        x = abscisse(dessin, 0.0, dy, f)
        assert x and min(abs(v - f["abscisse_m"]) for v in x) < 0.02, (
            jeu, f["nom"])
        g = f.geometry().asPoint()
        assert abs(f["z_terrain_m"] - sol(g.x())) < 0.1
        vues += 1
    assert vues >= 11
    niveaux = {f["niveau"] for f in s["TERRAIN"].getFeatures()}
    assert niveaux == {"min", "mediane", "max"}
    print("✔ coupe de Therion (%s) : %d stations à son abscisse exacte, "
          "ordonnées recalées de %.2f m, terrain au-dessus"
          % (jeu, vues, dy))
assert abs(dy) > 1e6, "le jeu avec dessins doit exercer le recalage"

# ═════ 2 bis) dessin commencé : le fond XVI complète la coupe ════════
partiel = dict(COUPE_LIGNES=shp("partiel", "coupe", "lines2d"),
               COUPE_POINTS=shp("partiel", "coupe", "points2d"))
s, journal = coupe(**partiel)
n = s["GALERIES"].featureCount()
assert n < 10 and any("fond XVI" in t for t in journal), (n, journal)
s, journal = coupe(COUPE_XVI=os.path.join(DONNEES, "partiel", "coupe.xvi"),
                   MNT=mnt, **partiel)
assert s["GALERIES"].featureCount() == 10, journal
nu = csq.stations_du_dessin(shp("nu", "coupe", "points2d"))
for f in s["STATIONS_OUT"].getFeatures():
    assert min(abs(v - f["abscisse_m"])
               for v in abscisse(nu, 0.0, 0.0, f)) < 0.03, f["nom"]
# l'entrée est à 1443 m, le terrain fabriqué à 1498 : c'est à signaler
assert any("0@amont est à 1443.0 m" in t and "vérifiez" in t
           for t in journal), journal
print("✔ coupe dessinée à moitié : %d visées sans le fond XVI, 10 sur 10 avec"
      % n)

# ═════ 3) projection [elevation 60] ═════════════════════════════════
for jeu in ("nu", "scraps"):
    s, _ = coupe(MODE=2, AZIMUT=60.0, MNT=mnt)
    points = shp(jeu, "elevation", "points2d")
    dx, dy = csq.recalage_dessin(points, "[elevation 60]",
                                 shp("nu", "plan", "stations3d"))
    dessin = csq.stations_du_dessin(points)
    ecart = max(min(abs(v - f["abscisse_m"])
                    for v in abscisse(dessin, dx, dy, f))
                for f in s["STATIONS_OUT"].getFeatures())
    assert ecart < 0.02, (jeu, ecart)
    print("✔ projection à 60° (%s) : écart max à Therion %.3f m" % (jeu, ecart))
assert s["TERRAIN"].featureCount() == 3

# ═════ 4) MNT dans un autre système ═════════════════════════════════
s1, _ = coupe(MNT=mnt)
s2, journal = coupe(MNT=ecrire_mnt("mnt_utm.tif", 32632))
z1 = {f["nom"]: f["z_terrain_m"] for f in s1["STATIONS_OUT"].getFeatures()}
z2 = {f["nom"]: f["z_terrain_m"] for f in s2["STATIONS_OUT"].getFeatures()}
assert max(abs(z1[n] - z2[n]) for n in z1) < 0.2, (z1, z2)
print("✔ MNT en UTM 32 : reprojeté, mêmes altitudes à 0,2 m près")

exec(open(os.path.join(ICI, "suite_onglet_therion.py"),
          encoding="utf-8").read()) if os.path.isfile(
              os.path.join(ICI, "suite_onglet_therion.py")) else None
print("Tous les contrôles sont passés.")
sys.stdout.flush()
os._exit(0)
