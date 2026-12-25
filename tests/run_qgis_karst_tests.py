"""Test de bout en bout de la prospection karstique, dans un QGIS sans
affichage.

    QT_QPA_PLATFORM=offscreen python3 tests/run_qgis_karst_tests.py

Scène synthétique dont on connaît la réponse : un versant régulier, un vallon
qui se termine en cuvette fermée — une perte — une petite cuvette étroite et
profonde — un gouffre — et une large cuvette molle. On vérifie que les trois
sortent, qu'elles sont typées correctement, que le bassin de la perte contient
bien son vallon, et que le classement met le gouffre et la perte devant.

Comme toujours : la scène est fabriquée. Ces contrôles prouvent que le calcul
fait ce qui est écrit, pas qu'il trouve des cavités.
"""
import math
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
WORK = tempfile.mkdtemp(prefix="speleo_karst_")
shutil.copytree(PLUGIN, os.path.join(WORK, "SpeleoTools"),
                ignore=shutil.ignore_patterns("__pycache__", "tests"))
sys.path.insert(0, WORK)
sys.path.insert(0, os.environ.get(
    "QGIS_PLUGINS", "/usr/share/qgis/python/plugins"))

from qgis.testing import start_app
app = start_app()

import numpy as np
from osgeo import gdal, osr
from qgis.core import (
    QgsApplication, QgsCoordinateReferenceSystem, QgsProcessingContext,
    QgsProcessingFeedback, QgsProject, QgsRasterLayer, QgsVectorLayer,
)
import processing
from processing.core.Processing import Processing

from SpeleoTools import karst_core as kc
from SpeleoTools.speleo_provider import SpeleoToolsProvider

X0, Y0 = 900000.0, 6450000.0
RES = 2.0
NX = NY = 300                                  # 600 × 600 m


def z_terrain(x, y):
    """Versant descendant vers l'est, avec un vallon d'axe est-ouest."""
    return 1500.0 - 0.06 * x + 0.10 * abs(y - 300.0)


def creuser(z, xc, yc, rayon, profondeur):
    ii, jj = np.mgrid[0:NY, 0:NX]
    x = (jj + 0.5) * RES
    y = (NY - ii - 0.5) * RES
    d = np.hypot(x - xc, y - yc)
    return z - np.clip(1.0 - d / float(rayon), 0.0, 1.0) * float(profondeur)


ii, jj = np.mgrid[0:NY, 0:NX]
X = (jj + 0.5) * RES
Y = (NY - ii - 0.5) * RES
mnt = z_terrain(X, Y)
mnt = creuser(mnt, 460.0, 300.0, 24.0, 9.0)     # perte au bout du vallon
mnt = creuser(mnt, 150.0, 90.0, 10.0, 11.0)     # gouffre : étroit et profond
# Une cuvette ne se ferme que si elle creuse plus vite que le terrain ne
# descend sur son rayon. Ici le versant fait 6 % et le flanc du vallon 10 % :
# il faut 14 m sur 60 m de rayon (23 %) pour qu'il reste une vraie cuvette.
mnt = creuser(mnt, 230.0, 480.0, 60.0, 14.0)    # cuvette large et molle

chemin = os.path.join(WORK, "mnt.tif")
jeu = gdal.GetDriverByName("GTiff").Create(chemin, NX, NY, 1, gdal.GDT_Float32)
jeu.SetGeoTransform((X0, RES, 0, Y0 + NY * RES, 0, -RES))
srs = osr.SpatialReference()
srs.ImportFromEPSG(2154)
jeu.SetProjection(srs.ExportToWkt())
jeu.GetRasterBand(1).WriteArray(mnt.astype(np.float32))
jeu = None

dem = QgsRasterLayer(chemin, "MNT", "gdal")
assert dem.isValid()
QgsProject.instance().addMapLayer(dem)

Processing.initialize()
# la référence doit être gardée côté Python : QGIS ne prend pas la propriété
# de l'objet, et un fournisseur ramassé par le garbage collector emporte ses
# algorithmes avec lui
FOURNISSEUR = SpeleoToolsProvider()
QgsApplication.processingRegistry().addProvider(FOURNISSEUR)

contexte = QgsProcessingContext()
retour = QgsProcessingFeedback()
resultat = processing.run(
    "speleotools:prospectionkarst",
    {"DEM": dem, "PROFONDEUR": 1.0, "SURFACE_MIN": 20.0,
     "SURFACE_MAX": 200000.0, "BASSINS": True, "SEUIL_BV": 2000.0,
     "CANDIDATS": "TEMPORARY_OUTPUT", "EMPRISES": "TEMPORARY_OUTPUT",
     "BASSINS_OUT": "TEMPORARY_OUTPUT"},
    context=contexte, feedback=retour)

def couche(valeur):
    """processing.run rend soit une couche, soit son identifiant."""
    if isinstance(valeur, QgsVectorLayer):
        return valeur
    return contexte.takeResultLayer(valeur) or QgsVectorLayer(valeur, "sortie", "ogr")


candidats = couche(resultat["CANDIDATS"])
emprises = couche(resultat["EMPRISES"])
bassins = couche(resultat["BASSINS_OUT"])
assert candidats is not None and candidats.featureCount() >= 3, \
    None if candidats is None else candidats.featureCount()
print("✔ %d candidats, %d emprises, %d bassins"
      % (candidats.featureCount(), emprises.featureCount(),
         bassins.featureCount()))

entites = {}
for f in candidats.getFeatures():
    entites[(round(f.geometry().asPoint().x()), round(f.geometry().asPoint().y()))] = f


def plus_proche(x, y):
    cible = (X0 + x, Y0 + y)
    return min(entites.values(),
               key=lambda f: math.hypot(f.geometry().asPoint().x() - cible[0],
                                        f.geometry().asPoint().y() - cible[1]))


perte = plus_proche(460.0, 300.0)
gouffre = plus_proche(150.0, 90.0)
molle = plus_proche(230.0, 480.0)
assert perte.id() != gouffre.id() != molle.id()

# ── profondeurs retrouvées ───────────────────────────────────────────
# La profondeur mesurée est celle du déversoir, toujours inférieure au creux
# dessiné : un cône posé sur un versant déborde par l'aval avant d'être plein.
assert 5.0 < perte["profondeur_max_m"] <= 9.5, perte["profondeur_max_m"]
assert 6.0 < gouffre["profondeur_max_m"] <= 11.5, gouffre["profondeur_max_m"]
assert molle["surface_m2"] > 3 * gouffre["surface_m2"], \
    (molle["surface_m2"], gouffre["surface_m2"])
print("✔ profondeurs au déversoir : perte %.1f m, gouffre %.1f m, "
      "cuvette molle %.1f m sur %.0f m²"
      % (perte["profondeur_max_m"], gouffre["profondeur_max_m"],
         molle["profondeur_max_m"], molle["surface_m2"]))

# ── typage ───────────────────────────────────────────────────────────
assert gouffre["type"] == "gouffre", gouffre["type"]
assert molle["type"] in ("doline", "uvala", "indetermine"), molle["type"]
assert gouffre["rapport_pd"] > 0.35 and molle["rapport_pd"] < 0.2, \
    (gouffre["rapport_pd"], molle["rapport_pd"])
assert gouffre["rapport_pd"] > molle["rapport_pd"] * 3
print("✔ typage : gouffre (p/d = %.2f) distingué de la cuvette molle (%.2f)"
      % (gouffre["rapport_pd"], molle["rapport_pd"]))

# ── bassin d'alimentation de la perte ────────────────────────────────
assert perte["bv_effectif_m2"] > 10000.0, perte["bv_effectif_m2"]
assert molle["bv_effectif_m2"] < perte["bv_effectif_m2"]
assert perte["bv_topo_m2"] >= perte["bv_effectif_m2"] - 1e-6
print("✔ bassins : perte %.0f m² (topographique %.0f m²), cuvette molle %.0f m²"
      % (perte["bv_effectif_m2"], perte["bv_topo_m2"] or 0.0,
         molle["bv_effectif_m2"]))

# le polygone du bassin contient bien un point du vallon, en amont
from qgis.core import QgsGeometry, QgsPointXY

polygone = None
for f in bassins.getFeatures():
    if int(f["id"]) == int(perte["id"]):
        polygone = f.geometry()
assert polygone is not None, "bassin de la perte absent"
amont = QgsGeometry.fromPointXY(QgsPointXY(X0 + 250.0, Y0 + 300.0))
assert polygone.contains(amont), "le vallon amont n'est pas dans le bassin"
assert perte["perte"] == "oui", perte["perte"]
assert gouffre["perte"] == "non" or gouffre["bv_effectif_m2"] >= 2000.0
print("✔ le bassin de la perte contient le vallon amont, et elle est "
      "marquée comme perte (%s) sans que son type morphologique change (%s)"
      % (perte["perte"], perte["type"]))

# ── classement ───────────────────────────────────────────────────────
notes = sorted(((f["note"], f["type"]) for f in candidats.getFeatures()),
               reverse=True)
assert perte["note"] > molle["note"] and gouffre["note"] > molle["note"]
print("✔ classement : %s" % ", ".join("%s %.2f" % (t, n) for n, t in notes[:4]))

# ── le profil est tracé dans les attributs ───────────────────────────
assert perte["profil"] and perte["profil_version"]
assert perte["raisons"]
print("✔ provenance : profil « %s » version %s, raisons « %s »"
      % (perte["profil"], perte["profil_version"], perte["raisons"][:60]))

# ── garde-fou : un MNT en degrés est refusé ──────────────────────────
chemin_geo = os.path.join(WORK, "mnt_geo.tif")
jeu = gdal.GetDriverByName("GTiff").Create(chemin_geo, NX, NY, 1, gdal.GDT_Float32)
jeu.SetGeoTransform((6.0, 2e-5, 0, 45.0, 0, -2e-5))
srs_geo = osr.SpatialReference()
srs_geo.ImportFromEPSG(4326)
jeu.SetProjection(srs_geo.ExportToWkt())
jeu.GetRasterBand(1).WriteArray(mnt.astype(np.float32))
jeu = None
dem_geo = QgsRasterLayer(chemin_geo, "MNT degrés", "gdal")
assert dem_geo.isValid()
refuse = False
try:
    processing.run("speleotools:prospectionkarst",
                   {"DEM": dem_geo, "CANDIDATS": "TEMPORARY_OUTPUT",
                    "EMPRISES": "TEMPORARY_OUTPUT"},
                   context=QgsProcessingContext(), feedback=QgsProcessingFeedback())
except Exception as e:
    refuse = "géographiques" in str(e)
assert refuse, "un MNT en degrés aurait dû être refusé"
print("✔ un MNT en coordonnées géographiques est refusé, avec le motif")

QgsProject.instance().clear()
print("✔ tous les contrôles sont passés")
sys.stdout.flush()
os._exit(0)
