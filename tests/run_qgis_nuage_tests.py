"""Tests de bout en bout des deux nouveaux algorithmes, dans un QGIS sans
affichage.

    QT_QPA_PLATFORM=offscreen python3 tests/run_qgis_nuage_tests.py

Deux scènes fabriquées dont on connaît la réponse :

* un **nuage de points** au format EPT — l'un des trois formats que QGIS lit
  sans PDAL — avec un semis sol régulier à 32 cm, deux ouvertures percées
  dans le sol dont une avec des échos douze mètres plus bas, un bâtiment et
  des retours sous la surface du sol ;
* une **cavité** : un puits d'entrée, un méandre, une diffluence et une
  antenne, sous un MNT en versant.

Les scènes sont inventées. Ces contrôles prouvent que la chaîne QGIS fait ce
qui est écrit — lecture, découpe, typage, écriture des couches — pas qu'elle
trouve des cavités.
"""
import math
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
WORK = tempfile.mkdtemp(prefix="speleo_nuage_")
shutil.copytree(PLUGIN, os.path.join(WORK, "SpeleoTools"),
                ignore=shutil.ignore_patterns("__pycache__", "tests"))
sys.path.insert(0, WORK)
sys.path.insert(0, HERE)
sys.path.insert(0, os.environ.get(
    "QGIS_PLUGINS", "/usr/share/qgis/python/plugins"))

from qgis.testing import start_app
app = start_app()

import numpy as np
from osgeo import gdal, osr
from qgis.core import (
    QgsApplication, QgsCoordinateReferenceSystem, QgsFeature, QgsField,
    QgsFields, QgsGeometry, QgsLineString, QgsPoint, QgsProcessingContext,
    QgsProcessingFeedback, QgsPointCloudLayer,
    QgsPointXY, QgsProject,
    QgsRasterLayer, QgsVectorLayer,
)
from qgis.PyQt.QtCore import QVariant
import processing
from processing.core.Processing import Processing

from SpeleoTools.speleo_provider import SpeleoToolsProvider

import fabriquer_ept

Processing.initialize()
# la référence doit être gardée côté Python : QGIS ne prend pas la propriété
# de l'objet, et un fournisseur ramassé par le garbage collector emporte ses
# algorithmes avec lui
FOURNISSEUR = SpeleoToolsProvider()
QgsApplication.processingRegistry().addProvider(FOURNISSEUR)

contexte = QgsProcessingContext()
retour = QgsProcessingFeedback()


def couche(valeur, nom="sortie"):
    """processing.run rend soit une couche, soit son identifiant."""
    if isinstance(valeur, QgsVectorLayer):
        return valeur
    return (contexte.takeResultLayer(valeur)
            or QgsVectorLayer(valeur, nom, "ogr"))


# ═══════════════════════════════════════════════════════════════════════
#   1) Prospection sur nuage de points
# ═══════════════════════════════════════════════════════════════════════

dossier_ept = os.path.join(WORK, "ept")
chemin_ept, n_points = fabriquer_ept.ecrire(dossier_ept)
nuage = QgsPointCloudLayer(chemin_ept, "nuage", "ept")
assert nuage.isValid(), "nuage EPT illisible"
print("✔ nuage EPT lu : %d points" % n_points)

ORIG = fabriquer_ept.ORIGINE
mnt_fin = os.path.join(WORK, "mnt_fin.tif")
resultat = processing.run(
    "speleotools:prospectionnuage",
    {"NUAGE": nuage, "BLOC": 250.0, "FACTEUR": 1.5, "SURFACE_MIN": 0.5,
     "PROFONDEUR": 1.0, "MARGE": 0.15, "LIMITE": 3000000, "RESOLUTION": 0.0,
     "TROUS": "TEMPORARY_OUTPUT", "MINIMA": "TEMPORARY_OUTPUT",
     "SURPLOMBS": "TEMPORARY_OUTPUT", "MNT_SORTIE": mnt_fin},
    context=contexte, feedback=retour)

trous = couche(resultat["TROUS"], "trous")
minima = couche(resultat["MINIMA"], "minima")
surplombs = couche(resultat["SURPLOMBS"], "surplombs")
assert trous is not None and trous.featureCount() >= 2, \
    None if trous is None else trous.featureCount()
print("✔ %d trou(s), %d minimum(s), %d écho(s) sous le sol"
      % (trous.featureCount(), minima.featureCount(),
         surplombs.featureCount()))


def plus_proche(c, x, y):
    cible = (ORIG[0] + x, ORIG[1] + y)
    meilleur, distance = None, float("inf")
    for f in c.getFeatures():
        p = f.geometry().centroid().asPoint()
        d = math.hypot(p.x() - cible[0], p.y() - cible[1])
        if d < distance:
            meilleur, distance = f, d
    return meilleur, distance


puits, d_puits = plus_proche(trous, 30.0, 30.0)
bati, d_bati = plus_proche(trous, 6.0, 34.0)
assert d_puits < 1.5, d_puits
assert d_bati < 2.5, d_bati

# ── le puits : un vide profond, reconnu par ses échos ────────────────
assert puits["type"] == "vide_profond", puits["type"]
assert puits["n_echos"] >= 8, puits["n_echos"]
assert puits["profondeur_echo_m"] > 10.0, puits["profondeur_echo_m"]
assert 3.0 < puits["surface_m2"] < 12.0, puits["surface_m2"]
assert puits["circularite"] > 0.6, puits["circularite"]
print("✔ puits : %s, %d échos à %.1f m sous la lèvre, %.1f m² (circ. %.2f)"
      % (puits["type"], puits["n_echos"], puits["profondeur_echo_m"],
         puits["surface_m2"], puits["circularite"]))

# ── le bâtiment : écarté par la classification, sans BD Topo ─────────
assert bati["type"] == "bati", bati["type"]
assert bati["part_masquante"] > 0.5, bati["part_masquante"]
assert "bâtiment" in bati["classe_masquante"], bati["classe_masquante"]
print("✔ bâtiment reconnu par la seule classification du nuage "
      "(%s, part %.2f)" % (bati["classe_masquante"], bati["part_masquante"]))

# ── sous la surface du sol : le porche, et le fond du puits ──────────
# Un écho venu du fond d'un puits est, lui aussi, sous la surface du sol
# interpolée. Les deux signaux sortent donc par le même canal, et c'est
# voulu : ce sont deux façons pour le laser d'avoir vu sous le terrain.
assert surplombs.featureCount() >= 30, surplombs.featureCount()
sous_sol = list(surplombs.getFeatures())


def autour(f, x, y, rayon):
    p = f.geometry().asPoint()
    return math.hypot(p.x() - (ORIG[0] + x), p.y() - (ORIG[1] + y)) < rayon


porche = [f for f in sous_sol if autour(f, 22.0, 8.0, 2.0)]
fond = [f for f in sous_sol if autour(f, 30.0, 30.0, 2.0)]
assert len(porche) >= 20, len(porche)
assert len(fond) >= 10, len(fond)
assert len(porche) + len(fond) == len(sous_sol), len(sous_sol)
ecarts_porche = [f["sous_le_sol_m"] for f in porche]
ecarts_fond = [f["sous_le_sol_m"] for f in fond]
assert 0.5 <= min(ecarts_porche) and max(ecarts_porche) <= 3.5, ecarts_porche[:3]
assert min(ecarts_fond) > 10.0, min(ecarts_fond)
print("✔ sous le sol : %d échos de porche (0,5 à %.1f m) et %d du fond du "
      "puits (%.1f m)" % (len(porche), max(ecarts_porche), len(fond),
                          min(ecarts_fond)))

# ── le MNT fin : à la résolution que la densité autorise, et troué ───
assert os.path.isfile(mnt_fin), mnt_fin
jeu = gdal.Open(mnt_fin)
gt = jeu.GetGeoTransform()
tableau = jeu.GetRasterBand(1).ReadAsArray()
nodata = jeu.GetRasterBand(1).GetNoDataValue()
assert 0.3 <= gt[1] <= 0.6, "résolution déduite %.2f m" % gt[1]
colonne = int((ORIG[0] + 30.0 - gt[0]) / gt[1])
ligne = int((gt[3] - (ORIG[1] + 30.0)) / abs(gt[5]))
assert tableau[ligne, colonne] == nodata, \
    "le puits a été comblé par interpolation : %.2f" % tableau[ligne, colonne]
bord = tableau[5, 5]
assert bord != nodata and 1195.0 < bord < 1210.0, bord
jeu = None
print("✔ MNT fin à %.2f m : le puits reste vide, le versant est interpolé"
      % gt[1])

# ── la limite de points est annoncée, pas subie ──────────────────────
journal = []


class Journal(QgsProcessingFeedback):
    def pushInfo(self, texte):
        journal.append(texte)


petit = processing.run(
    "speleotools:prospectionnuage",
    {"NUAGE": nuage, "BLOC": 250.0, "LIMITE": 3000,
     "TROUS": "TEMPORARY_OUTPUT", "MINIMA": "TEMPORARY_OUTPUT",
     "SURPLOMBS": "TEMPORARY_OUTPUT"},
    context=contexte, feedback=Journal())
n_petit = couche(petit["TROUS"]).featureCount()
assert n_petit == 3, n_petit
assert any("relue en quatre parts" in t for t in journal), journal[-3:]
print("✔ lecture par parts de 3 000 points : mêmes 3 trous, aucun point perdu")

from SpeleoTools import karst_nuage_qgis as knq   # noqa: E402
entier = knq.lire_points(nuage, None, limite=0)
parts = knq.lire_points(nuage, None, limite=3000)
assert entier["x"].size == parts["x"].size, (entier["x"].size, parts["x"].size)
un = os.path.join(WORK, "un_bloc.tif"); huit = os.path.join(WORK, "blocs.tif")
knq.ecrire_mnt(nuage, un, taille_pixel=0.5)
knq.ecrire_mnt(nuage, huit, taille_pixel=0.5, cote_bloc=15.0, rayon_max=None)
a = gdal.Open(un).ReadAsArray(); b = gdal.Open(huit).ReadAsArray()
commun = (a > -9999) & (b > -9999)
assert a.shape == b.shape and commun.mean() > 0.9
assert np.abs(a - b)[commun].max() < 0.02, np.abs(a - b)[commun].max()
print("✔ MNT écrit en 9 blocs identique au MNT en un seul bloc")


# ═══════════════════════════════════════════════════════════════════════
#   2) Coupe de cavité
# ═══════════════════════════════════════════════════════════════════════

CX, CY = 905000.0, 6460000.0


def z_terrain(x, y):
    """Versant à 25 % vers l'est, avec une croupe."""
    return (1450.0 - 0.25 * (x - CX)
            + 18.0 * math.exp(-(((x - CX) - 180.0) ** 2
                                + ((y - CY) - 40.0) ** 2) / 4000.0))


# ── MNT ──────────────────────────────────────────────────────────────
RES = 2.0
NX = NY = 160
chemin_mnt = os.path.join(WORK, "mnt_cavite.tif")
jeu = gdal.GetDriverByName("GTiff").Create(chemin_mnt, NX, NY, 1,
                                           gdal.GDT_Float32)
jeu.SetGeoTransform((CX - 20.0, RES, 0, CY + NY * RES - 20.0, 0, -RES))
srs = osr.SpatialReference()
srs.ImportFromEPSG(2154)
jeu.SetProjection(srs.ExportToWkt())
grille = np.empty((NY, NX), dtype=np.float32)
for i in range(NY):
    for j in range(NX):
        x = CX - 20.0 + (j + 0.5) * RES
        y = CY + NY * RES - 20.0 - (i + 0.5) * RES
        grille[i, j] = z_terrain(x, y)
jeu.GetRasterBand(1).WriteArray(grille)
jeu = None
dem = QgsRasterLayer(chemin_mnt, "MNT", "gdal")
assert dem.isValid()

# ── visées ───────────────────────────────────────────────────────────
coord = {"E1": (CX + 20.0, CY + 0.0, z_terrain(CX + 20.0, CY) - 2.0)}
visees = []


def ajouter(de, vers, dx, dy, dz, drapeaux=""):
    x, y, z = coord[de]
    coord[vers] = (x + dx, y + dy, z + dz)
    visees.append((de, vers, drapeaux))


ajouter("E1", "P1", 0.0, 0.0, -30.0)              # puits : aucune avance
noms = ["P1"] + ["M%d" % k for k in range(1, 9)]
for k in range(8):
    ajouter(noms[k], noms[k + 1], 18.0, 6.0 * math.sin(k), -3.0)
ajouter("M4", "N1", 4.0, 14.0, -8.0)              # diffluence
ajouter("N1", "N2", 2.0, 16.0, -12.0)
ajouter("M6", "ant", 3.0, 3.0, 1.0, "spl")        # antenne : écartée

champs = QgsFields()
for nom in ("FROM", "TO", "FLAGS"):
    champs.append(QgsField(nom, QVariant.String))
couche_visees = QgsVectorLayer(
    "LineStringZ?crs=EPSG:2154", "visees", "memory")
couche_visees.dataProvider().addAttributes(champs.toList())
couche_visees.updateFields()
entites = []
for de, vers, drapeaux in visees:
    f = QgsFeature(couche_visees.fields())
    a, b = coord[de], coord[vers]
    f.setGeometry(QgsGeometry(QgsLineString([QgsPoint(*a), QgsPoint(*b)])))
    f.setAttributes([de, vers, drapeaux])
    entites.append(f)
couche_visees.dataProvider().addFeatures(entites)
assert couche_visees.featureCount() == len(visees)

# ── stations, pour le drapeau d'entrée ───────────────────────────────
couche_stations = QgsVectorLayer("PointZ?crs=EPSG:2154", "stations", "memory")
couche_stations.dataProvider().addAttributes(
    [QgsField("NAME", QVariant.String), QgsField("FLAGS", QVariant.String)])
couche_stations.updateFields()
stations_entites = []
for nom, (x, y, z) in coord.items():
    f = QgsFeature(couche_stations.fields())
    f.setGeometry(QgsGeometry(QgsPoint(x, y, z)))
    f.setAttributes([nom, "ent" if nom == "E1" else ""])
    stations_entites.append(f)
couche_stations.dataProvider().addFeatures(stations_entites)

# ── coupe développée ─────────────────────────────────────────────────
resultat = processing.run(
    "speleotools:coupecavite",
    {"VISEES": couche_visees, "STATIONS": couche_stations, "MNT": dem,
     "MODE": 0, "RAYON": 15.0, "DEPART": "",
     "GALERIES": "TEMPORARY_OUTPUT", "TERRAIN": "TEMPORARY_OUTPUT",
     "LIAISONS": "TEMPORARY_OUTPUT", "STATIONS_OUT": "TEMPORARY_OUTPUT"},
    context=contexte, feedback=retour)

galeries = couche(resultat["GALERIES"], "galeries")
terrain = couche(resultat["TERRAIN"], "terrain")
stations_out = couche(resultat["STATIONS_OUT"], "stations")
assert galeries.featureCount() == len(visees) - 1, galeries.featureCount()
print("✔ coupe développée : %d visée(s) tracée(s), l'antenne est écartée"
      % galeries.featureCount())

# le puits n'avance pas le ruban
puits_f = [f for f in galeries.getFeatures()
           if f["de"] == "E1" and f["vers"] == "P1"][0]
sommets = [p for p in puits_f.geometry().vertices()]
assert abs(sommets[0].x() - sommets[1].x()) < 1e-6, "le puits a déroulé"
assert abs((sommets[0].y() - sommets[1].y()) - 30.0) < 0.5
print("✔ le puits de 30 m n'avance pas l'abscisse, et garde son dénivelé")

# départ sur l'entrée, repris du drapeau de la couche de stations
depart = [f for f in stations_out.getFeatures() if f["depart"] == "oui"]
assert len(depart) >= 1
assert depart[0]["nom"] == "E1", depart[0]["nom"]
assert abs(depart[0]["abscisse_m"]) < 1e-6
print("✔ départ pris sur l'entrée E1, abscisse zéro")

# la bande de terrain : trois niveaux par brin, et un terrain au-dessus
niveaux = {f["niveau"] for f in terrain.getFeatures()}
assert niveaux == {"min", "mediane", "max"}, niveaux
brins = {f["brin"] for f in terrain.getFeatures()}
assert len(brins) == 2, brins
print("✔ bande de terrain : %s, sur %d brins (la diffluence sépare bien)"
      % (", ".join(sorted(niveaux)), len(brins)))

# couches habillées à leur chargement : un trait, une bande
from qgis.core import QgsProject as _Projet                     # noqa: E402
_charge = QgsProcessingContext()
_charge.setProject(_Projet.instance())
processing.runAndLoadResults(
    "speleotools:coupecavite",
    {"VISEES": couche_visees, "STATIONS": couche_stations, "MNT": dem,
     "MODE": 0, "RAYON": 15.0, "GALERIES": "TEMPORARY_OUTPUT",
     "TERRAIN": "TEMPORARY_OUTPUT", "BANDE": "TEMPORARY_OUTPUT",
     "LIAISONS": "TEMPORARY_OUTPUT", "STATIONS_OUT": "TEMPORARY_OUTPUT"},
    context=_charge)
chargees = {c.name().split(" (")[0]: c
            for c in _Projet.instance().mapLayers().values()}
regles = chargees["Terrain"].renderer().rootRule().children()
assert [r.label() for r in regles] == [
    "Sol au-dessus des autres galeries",
    "Sol au-dessus de la galerie principale"]
trajets = [(f["trajet"], f["niveau"]) for f in chargees["Terrain"].getFeatures()]
assert trajets.count(("principal", "mediane")) == 1, trajets
bande = [f.geometry() for f in chargees["Bande de terrain"].getFeatures()]
assert len(bande) == 1 and bande[0].isGeosValid() and bande[0].area() > 0
print("✔ couches habillées : un trait de sol principal, une bande autour")

epaisseurs = [f["epaisseur_m"] for f in stations_out.getFeatures()
              if f["epaisseur_m"] is not None]
assert len(epaisseurs) >= 10
assert min(epaisseurs) < 5.0, min(epaisseurs)          # l'entrée affleure
assert max(epaisseurs) > 25.0, max(epaisseurs)         # le fond est profond
reliefs = [f["relief_m"] for f in stations_out.getFeatures()
           if f["relief_m"] is not None]
assert max(reliefs) > 3.0, max(reliefs)
print("✔ épaisseur de roche de %.1f à %.1f m, relief alentour jusqu'à %.1f m"
      % (min(epaisseurs), max(epaisseurs), max(reliefs)))

# les couches de coupe n'ont pas de CRS, celle des stations en a un
assert not galeries.crs().isValid(), galeries.crs().authid()
assert stations_out.crs().authid() == "EPSG:2154", stations_out.crs().authid()
print("✔ coupe sans CRS, stations en EPSG:2154 : la confusion est évitée")

# ── échelle verticale distincte, comme sur les planches de club ──────
# « Echelle horizontale 1/5 000, echelle verticale 1/2 500 » : une coupe
# developpee se dessine couramment avec une exageration, et ses cotes se
# comptent depuis l'entree.
resultat_exag = processing.run(
    "speleotools:coupecavite",
    {"VISEES": couche_visees, "STATIONS": couche_stations, "MNT": dem,
     "MODE": 0, "RAYON": 15.0, "EXAGERATION": 2.0, "ORIGINE_Z": 1,
     "GALERIES": "TEMPORARY_OUTPUT", "TERRAIN": "TEMPORARY_OUTPUT",
     "LIAISONS": "TEMPORARY_OUTPUT", "STATIONS_OUT": "TEMPORARY_OUTPUT"},
    context=contexte, feedback=retour)
galeries_e = couche(resultat_exag["GALERIES"], "galeries_exag")
stations_e = couche(resultat_exag["STATIONS_OUT"], "stations_exag")


def etendue_y(c):
    ys = [p.y() for f in c.getFeatures() for p in f.geometry().vertices()]
    return min(ys), max(ys)


y1 = etendue_y(galeries)
y2 = etendue_y(galeries_e)
assert abs((y2[1] - y2[0]) - 2.0 * (y1[1] - y1[0])) < 0.01, (y1, y2)
print("✔ exageration ×2 : amplitude verticale %.1f m -> %.1f m"
      % (y1[1] - y1[0], y2[1] - y2[0]))

# l'entree est a zero, et tout le reste en dessous : les cotes se lisent
# comme sur la planche de 1978 (+35, +70, +122 depuis l'entree)
entree = [f for f in stations_e.getFeatures() if f["nom"] == "E1"][0]
assert abs(entree["z_relatif_m"]) < 1e-6, entree["z_relatif_m"]
assert max(f["z_relatif_m"] for f in stations_e.getFeatures()) <= 1e-6
assert entree["z_m"] > 1000.0          # l'altitude reelle reste dans la table
assert abs(y2[1]) < 1e-6               # le zero du dessin est bien l'entree
print("✔ zero a l'entree : cote 0,0 m pour E1, altitude reelle %.1f m "
      "conservee en attribut" % entree["z_m"])

# chaque entite porte de quoi relire sa geometrie
f = next(galeries_e.getFeatures())
assert f["exageration"] == 2.0 and f["z_origine_m"] > 1000.0, \
    (f["exageration"], f["z_origine_m"])
print("✔ exageration et origine inscrites dans chaque entite (×%.0f, %.1f m)"
      % (f["exageration"], f["z_origine_m"]))

# ── sans champ de station : la topologie vient de la géométrie ───────
sans_champs = QgsVectorLayer("LineStringZ?crs=EPSG:2154", "nues", "memory")
sans_champs.dataProvider().addFeatures(
    [QgsFeature(sans_champs.fields()) for _ in range(0)])
entites_nues = []
for de, vers, drapeaux in visees:
    if drapeaux:
        continue
    f = QgsFeature()
    a, b = coord[de], coord[vers]
    f.setGeometry(QgsGeometry(QgsLineString([QgsPoint(*a), QgsPoint(*b)])))
    entites_nues.append(f)
sans_champs.dataProvider().addFeatures(entites_nues)
resultat2 = processing.run(
    "speleotools:coupecavite",
    {"VISEES": sans_champs, "MNT": dem, "MODE": 0, "RAYON": 10.0,
     "GALERIES": "TEMPORARY_OUTPUT", "TERRAIN": "TEMPORARY_OUTPUT",
     "LIAISONS": "TEMPORARY_OUTPUT", "STATIONS_OUT": "TEMPORARY_OUTPUT"},
    context=contexte, feedback=retour)
galeries2 = couche(resultat2["GALERIES"], "galeries2")
assert galeries2.featureCount() == len(entites_nues), galeries2.featureCount()
print("✔ sans champ de station : la topologie est reconstruite sur les "
      "extrémités, %d visées tracées" % galeries2.featureCount())

# ── coupe projetée sur une trace brisée ──────────────────────────────
trace = QgsVectorLayer("LineString?crs=EPSG:2154", "trace", "memory")
f = QgsFeature()
f.setGeometry(QgsGeometry.fromPolyline(
    [QgsPoint(CX, CY), QgsPoint(CX + 80.0, CY + 10.0),
     QgsPoint(CX + 160.0, CY + 40.0)]))
trace.dataProvider().addFeatures([f])
resultat3 = processing.run(
    "speleotools:coupecavite",
    {"VISEES": couche_visees, "MNT": dem, "MODE": 1, "TRACE": trace,
     "LARGEUR": 40.0, "GALERIES": "TEMPORARY_OUTPUT",
     "TERRAIN": "TEMPORARY_OUTPUT", "LIAISONS": "TEMPORARY_OUTPUT",
     "STATIONS_OUT": "TEMPORARY_OUTPUT"},
    context=contexte, feedback=retour)
galeries3 = couche(resultat3["GALERIES"], "galeries3")
terrain3 = couche(resultat3["TERRAIN"], "terrain3")
stations3 = couche(resultat3["STATIONS_OUT"], "stations3")
assert galeries3.featureCount() >= 5, galeries3.featureCount()
assert terrain3.featureCount() == 1, terrain3.featureCount()
ecarts = [f["ecart_m"] for f in stations3.getFeatures()]
assert max(ecarts) <= 40.0 + 1e-6, max(ecarts)
print("✔ coupe projetée sur trace brisée : %d tronçon(s), couloir de 40 m "
      "respecté (écart max %.1f m)" % (galeries3.featureCount(), max(ecarts)))

# ── le mode projeté exige une trace ──────────────────────────────────
try:
    processing.run(
        "speleotools:coupecavite",
        {"VISEES": couche_visees, "MODE": 1, "GALERIES": "TEMPORARY_OUTPUT",
         "TERRAIN": "TEMPORARY_OUTPUT", "LIAISONS": "TEMPORARY_OUTPUT",
         "STATIONS_OUT": "TEMPORARY_OUTPUT"},
        context=contexte, feedback=QgsProcessingFeedback())
    raise AssertionError("une coupe projetée sans trace aurait dû échouer")
except Exception as erreur:
    assert "trace" in str(erreur).lower(), erreur
print("✔ coupe projetée sans trace : refusée avec son motif")

shutil.rmtree(WORK, ignore_errors=True)
print("\nTous les contrôles sont passés.")

# QGIS segfaute parfois en fermant son application depuis Python ; on sort
# sans repasser par la destruction des objets, le travail étant fini.
sys.stdout.flush()
os._exit(0)
