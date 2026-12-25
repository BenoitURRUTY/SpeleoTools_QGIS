"""Test de bout en bout de la réorientation d'un dessin, dans un QGIS sans
affichage.

    QT_QPA_PLATFORM=offscreen python3 tests/run_qgis_reorienter_tests.py

Scène minimale dont on connaît la réponse : une galerie d'azimut 45°, un point
coté, et une ligne de référence. On vérifie qu'aligner la référence couche
bien la galerie à l'horizontale sans la déformer, que le miroir retourne le
dessin sans le déplacer, que les couches tournent **ensemble**, que la flèche
de nord pointe où il faut, et que les repères de rotation voyagent avec les
entités.
"""
import math
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
WORK = tempfile.mkdtemp(prefix="speleo_reorient_")
shutil.copytree(PLUGIN, os.path.join(WORK, "SpeleoTools"),
                ignore=shutil.ignore_patterns("__pycache__", "tests"))
sys.path.insert(0, WORK)
sys.path.insert(0, os.environ.get(
    "QGIS_PLUGINS", "/usr/share/qgis/python/plugins"))

from qgis.testing import start_app
app = start_app()

from qgis.core import (
    QgsApplication, QgsFeature, QgsField, QgsGeometry, QgsPointXY,
    QgsProcessingContext, QgsProcessingFeedback, QgsVectorLayer,
)
from qgis.PyQt.QtCore import QVariant
import processing
from processing.core.Processing import Processing

from SpeleoTools.speleo_provider import SpeleoToolsProvider

Processing.initialize()
# la référence doit être gardée côté Python : QGIS ne prend pas la propriété
# de l'objet, et un fournisseur ramassé par le garbage collector emporte ses
# algorithmes avec lui
FOURNISSEUR = SpeleoToolsProvider()
QgsApplication.processingRegistry().addProvider(FOURNISSEUR)

contexte = QgsProcessingContext()
retour = QgsProcessingFeedback()

CX, CY = 905000.0, 6460000.0


def ligne(nom, points, attributs=None, champs=None):
    couche = QgsVectorLayer("LineString?crs=EPSG:2154", nom, "memory")
    if champs:
        couche.dataProvider().addAttributes(
            [QgsField(c, QVariant.String) for c in champs])
        couche.updateFields()
    f = QgsFeature(couche.fields())
    f.setGeometry(QgsGeometry.fromPolylineXY(
        [QgsPointXY(x, y) for x, y in points]))
    if attributs:
        f.setAttributes(attributs)
    couche.dataProvider().addFeatures([f])
    return couche


def points_de(couche, nom_couche):
    """Couche relue et sommets de sa première entité, recopiés.

    La recopie n'est pas de la coquetterie : `next(c.getFeatures())` rend une
    entité temporaire, et itérer `geometry().vertices()` sur elle revient à
    parcourir de la mémoire déjà libérée — PyQGIS segfaute, parfois.
    """
    c = QgsVectorLayer("%s|layername=%s" % (couche, nom_couche), "t", "ogr")
    assert c.isValid(), "couche « %s » illisible" % nom_couche
    entite = next(c.getFeatures())
    geom = QgsGeometry(entite.geometry())
    return c, [QgsPointXY(p.x(), p.y()) for p in geom.vertices()]


# galerie principale d'azimut 45°, et une amorce perpendiculaire
galerie = ligne("galerie", [(CX, CY), (CX + 100.0, CY + 100.0)],
                ["principale"], ["nom"])
amorce = ligne("amorce", [(CX, CY), (CX - 30.0, CY + 30.0)],
               ["amorce"], ["nom"])
reference = ligne("reference", [(CX, CY), (CX + 100.0, CY + 100.0)])

# ── aligner une référence sur l'horizontale ──────────────────────────
sortie = os.path.join(WORK, "reoriente.gpkg")
processing.run(
    "speleotools:reorienter",
    {"COUCHES": [galerie, amorce], "MODE": 1, "REFERENCE": reference,
     "VERS": 0, "MIROIR": 0, "NORD": True, "SORTIE": sortie},
    context=contexte, feedback=retour)
assert os.path.isfile(sortie)

couche_g, sommets = points_de(sortie, "galerie")
assert abs(sommets[0].y() - sommets[1].y()) < 1e-6, "galerie pas couchée"
assert sommets[1].x() > sommets[0].x(), "galerie du mauvais côté"
longueur = math.hypot(sommets[1].x() - sommets[0].x(),
                      sommets[1].y() - sommets[0].y())
assert abs(longueur - math.hypot(100.0, 100.0)) < 1e-6, longueur
print("✔ alignement sur une référence : azimut 45° couché à l'horizontale, "
      "longueur %.1f m conservée" % longueur)

# ── les couches tournent ensemble ────────────────────────────────────
_couche_a, sommets_a = points_de(sortie, "amorce")
# l'amorce faisait 90° avec la galerie : elle doit maintenant être verticale
assert abs(sommets_a[1].x() - sommets_a[0].x()) < 1e-6, "l'amorce a dérivé"
assert abs(sommets_a[0].x() - sommets[0].x()) < 1e-6, "les couches se séparent"
print("✔ les couches tournent ensemble : la perpendiculaire reste "
      "perpendiculaire, et les origines coïncident")

# ── repères inscrits dans les entités ────────────────────────────────
entite = next(couche_g.getFeatures())
assert abs(entite["rot_deg"] - 45.0) < 1e-6, entite["rot_deg"]
assert entite["nom"] == "principale", entite["nom"]
assert abs(entite["centre_x"]) > 1.0 and abs(entite["centre_y"]) > 1.0
# le dessin n'est plus géoréférencé : pas d'EPSG, et surtout pas déclaré
# géographique — sans quoi QGIS mesurerait des degrés sur un dessin en mètres
assert couche_g.crs().authid() == "", couche_g.crs().authid()
assert not couche_g.crs().isGeographic(), couche_g.crs().description()
assert "artesian" in couche_g.crs().description(), couche_g.crs().description()
print("✔ rotation %.0f°, centre et attributs d'origine conservés ; couche "
      "déclarée « %s »" % (entite["rot_deg"], couche_g.crs().description()))

# ── flèche de nord ───────────────────────────────────────────────────
couche_n, pn = points_de(sortie, "nord")
f_nord = next(couche_n.getFeatures())
assert abs(f_nord["azimut_deg"] - 45.0) < 0.01, f_nord["azimut_deg"]
dx, dy = pn[1].x() - pn[0].x(), pn[1].y() - pn[0].y()
assert abs(math.degrees(math.atan2(dx, dy)) - 45.0) < 0.01
print("✔ flèche de nord : azimut %.0f° annoncé, et la géométrie y pointe"
      % f_nord["azimut_deg"])

# ── miroir ───────────────────────────────────────────────────────────
miroir = os.path.join(WORK, "miroir.gpkg")
processing.run(
    "speleotools:reorienter",
    {"COUCHES": [galerie], "MODE": 0, "ANGLE": 0.0, "MIROIR": 1,
     "NORD": False, "SORTIE": miroir},
    context=contexte, feedback=retour)
_couche_m, sm = points_de(miroir, "galerie")
assert sm[0].x() > sm[1].x(), "le miroir n'a pas retourné la galerie"
assert abs((sm[0].x() + sm[1].x()) / 2.0 - (CX + 50.0)) < 1e-6, \
    "le dessin s'est déplacé"
print("✔ miroir horizontal : dessin retourné, centre inchangé")

# ── vers la gauche ───────────────────────────────────────────────────
gauche = os.path.join(WORK, "gauche.gpkg")
processing.run(
    "speleotools:reorienter",
    {"COUCHES": [galerie], "MODE": 1, "REFERENCE": reference, "VERS": 1,
     "MIROIR": 0, "NORD": False, "SORTIE": gauche},
    context=contexte, feedback=retour)
_couche_gd, sg = points_de(gauche, "galerie")
assert abs(sg[0].y() - sg[1].y()) < 1e-6
assert sg[1].x() < sg[0].x(), "la référence ne part pas vers la gauche"
print("✔ « vers la gauche » : même horizontale, sens inversé")

shutil.rmtree(WORK, ignore_errors=True)
print("\nTous les contrôles sont passés.")

# QGIS segfaute parfois en fermant son application depuis Python ; on sort
# sans repasser par la destruction des objets, le travail étant fini.
sys.stdout.flush()
os._exit(0)
