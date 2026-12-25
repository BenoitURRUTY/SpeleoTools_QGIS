"""Produit une coupe de démonstration avec le plugin, sur une structure
synthétique plissée et chevauchée (QGIS sans affichage) :

    QT_QPA_PLATFORM=offscreen python3 tests/figure_exemple_coupe_pub.py

La scène est entièrement calculée : un train de plis cylindriques d'axe N-S,
six formations d'épaisseurs connues, un chevauchement à vergence ouest, un
réseau 3D et des points cotés. La figure obtenue est celle que produit le
plugin, pas un dessin : elle sert d'illustration à la documentation.
"""
import math
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
WORK = tempfile.mkdtemp(prefix="speleo_coupe_pub_")
shutil.copytree(PLUGIN, os.path.join(WORK, "SpeleoTools"),
                ignore=shutil.ignore_patterns("__pycache__", "tests"))
sys.path.insert(0, WORK)
sys.path.insert(0, os.environ.get("QGIS_PLUGINS", "/usr/share/qgis/python/plugins"))

from qgis.testing import start_app
from qgis.testing.mocked import get_iface
app = start_app()

import numpy as np
from osgeo import gdal, osr
from qgis.core import (
    QgsCategorizedSymbolRenderer, QgsCoordinateReferenceSystem, QgsFeature,
    QgsFillSymbol, QgsGeometry, QgsPoint, QgsPointXY, QgsProject,
    QgsRasterLayer, QgsRendererCategory, QgsVectorLayer,
)
from qgis.PyQt import QtWidgets as _W
from qgis.PyQt.QtCore import Qt
for _m in ("information", "warning", "critical", "question"):
    setattr(_W.QMessageBox, _m, staticmethod(lambda *a, **k: _W.QMessageBox.StandardButton.Ok))

QgsProject.instance().setCrs(QgsCoordinateReferenceSystem("EPSG:2154"))

import SpeleoTools
from SpeleoTools.speleo_tools import SpeleoToolsDialog

iface = get_iface()

X0, Y0 = 920000.0, 6480000.0
LX, LY = 6000.0, 1600.0
RES = 10.0
Y_AXE = Y0 + LY / 2.0

# ── série stratigraphique, du plus récent au plus ancien ──────────────
SERIE = [
    ("Molasse miocène",        300.0, "#F6E3A1"),
    ("Calcaires du Fontanil",  250.0, "#9BC8E8"),
    ("Marnes de Narbonne",     180.0, "#C8D6A6"),
    ("Calcaires urgoniens",    350.0, "#5FA8D3"),
    ("Marnes hauteriviennes",  400.0, "#B8C98A"),
    ("Calcaires jurassiques",    0.0, "#3B7EA1"),   # terme ouvert
]
NOMS = [s[0] for s in SERIE]
EPAISSEURS = [s[1] for s in SERIE]
COULEURS = {s[0]: s[2] for s in SERIE}
NIVEAUX = [0.0]
for e in EPAISSEURS:
    NIVEAUX.append(NIVEAUX[-1] + e)
K_REF = 3                                  # toit des calcaires urgoniens


X_CHEV = 3450.0                    # trace du chevauchement
PENDAGE_CHEV, DEPLACEMENT = 32.0, 600.0
PENTE_CHEV = -math.tan(math.radians(PENDAGE_CHEV))
# le compartiment supérieur (est) a remonté le plan de faille : son
# déplacement est porté par la trace de la faille, vers le haut
_n = math.hypot(1.0, PENTE_CHEV)
V_CHEV = (-DEPLACEMENT / _n, -DEPLACEMENT * PENTE_CHEV / _n)


def _z_plis(x):
    return 1100.0 + 450.0 * math.cos(2.0 * math.pi * x / 4500.0) - 0.12 * x


def _pente_plis(x):
    return (-450.0 * (2.0 * math.pi / 4500.0)
            * math.sin(2.0 * math.pi * x / 4500.0) - 0.12)


def z_plan_faille(x):
    return z_terrain_simple(X_CHEV) + PENTE_CHEV * (x - X_CHEV)


def dans_le_toit(x, z):
    """Compartiment supérieur du chevauchement : au-dessus du plan de faille."""
    return z > z_plan_faille(x)


def z_toit_urgonien(x, z=None):
    """Surface structurale de référence, déplacement du chevauchement compris."""
    if z is not None and dans_le_toit(x, z):
        return _z_plis(x - V_CHEV[0]) + V_CHEV[1]
    return _z_plis(x)


def pente_structurale(x, z=None):
    if z is not None and dans_le_toit(x, z):
        return _pente_plis(x - V_CHEV[0])
    return _pente_plis(x)


def z_terrain_simple(x):
    return (700.0
            + 600.0 * math.exp(-((x - 2200.0) / 1200.0) ** 2)
            + 220.0 * math.exp(-((x - 4800.0) / 700.0) ** 2)
            + 25.0 * math.sin(2.0 * math.pi * x / 850.0))


def z_terrain(x):
    return z_terrain_simple(x)


def formation_au_sol(x):
    """Formation qui affleure à l'abscisse locale x."""
    zt = z_terrain(x)
    s = NIVEAUX[K_REF] + (z_toit_urgonien(x, zt) - zt)
    for i in range(len(NOMS)):
        if NIVEAUX[i] <= s < NIVEAUX[i + 1]:
            return i
    return 0 if s < 0 else len(NOMS) - 1


# ── MNT ───────────────────────────────────────────────────────────────
nx, ny = int(LX / RES), int(LY / RES)
mnt = np.zeros((ny, nx), dtype=np.float32)
colonnes = [X0 + (c + 0.5) * RES for c in range(nx)]
for c, xm in enumerate(colonnes):
    mnt[:, c] = z_terrain(xm - X0)
dem_path = os.path.join(WORK, "mnt.tif")
ds = gdal.GetDriverByName("GTiff").Create(dem_path, nx, ny, 1, gdal.GDT_Float32)
ds.SetGeoTransform((X0, RES, 0, Y0 + LY, 0, -RES))
srs = osr.SpatialReference()
srs.ImportFromEPSG(2154)
ds.SetProjection(srs.ExportToWkt())
ds.GetRasterBand(1).WriteArray(mnt)
ds = None
dem = QgsRasterLayer(dem_path, "MNT", "gdal")
assert dem.isValid()
QgsProject.instance().addMapLayer(dem)

# ── carte géologique : bandes N-S (plis cylindriques d'axe N-S) ───────
geol = QgsVectorLayer("Polygon?crs=EPSG:2154&field=NOTATION:string",
                      "Carte géologique", "memory")
bandes, debut, courante = [], 0.0, formation_au_sol(0.5)
pas = 5.0
x = pas
while x <= LX:
    f = formation_au_sol(x)
    if f != courante or x >= LX:
        bandes.append((debut, x, courante))
        debut, courante = x, f
    x += pas
feats = []
for x_a, x_b, i in bandes:
    if x_b - x_a < 20.0:
        continue
    anneau = [(X0 + x_a, Y0), (X0 + x_b, Y0),
              (X0 + x_b, Y0 + LY), (X0 + x_a, Y0 + LY)]
    f = QgsFeature(geol.fields())
    f.setGeometry(QgsGeometry.fromPolygonXY([[QgsPointXY(a, b) for a, b in anneau]]))
    f["NOTATION"] = NOMS[i]
    feats.append(f)
geol.dataProvider().addFeatures(feats)
geol.updateExtents()
cats = [QgsRendererCategory(nom, QgsFillSymbol.createSimple(
    {"color": COULEURS[nom], "outline_color": "#555555"}), nom) for nom in NOMS]
geol.setRenderer(QgsCategorizedSymbolRenderer("NOTATION", cats))
QgsProject.instance().addMapLayer(geol)
print("Carte : %d bandes de formation" % len(feats))

# ── mesures structurales tous les 150 m ───────────────────────────────
mesures = QgsVectorLayer("Point?crs=EPSG:2154&field=pendage:double"
                         "&field=azimut:double", "Mesures structurales", "memory")
feats = []
for i in range(int(LX / 150.0) + 1):
    xl = i * 150.0
    pente = pente_structurale(xl, z_terrain(xl))
    f = QgsFeature(mesures.fields())
    f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(X0 + xl, Y_AXE + 60.0)))
    f["pendage"] = abs(math.degrees(math.atan(pente)))
    f["azimut"] = 90.0 if pente < 0 else 270.0
    feats.append(f)
mesures.dataProvider().addFeatures(feats)
mesures.updateExtents()
QgsProject.instance().addMapLayer(mesures)

# ── chevauchement à vergence ouest ────────────────────────────────────
failles = QgsVectorLayer("LineString?crs=EPSG:2154&field=nom:string"
                         "&field=pendage:double&field=azimut:double",
                         "Accidents", "memory")
f = QgsFeature(failles.fields())
f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(X0 + X_CHEV, Y0),
                                          QgsPointXY(X0 + X_CHEV, Y0 + LY)]))
f["nom"] = "Chevauchement du Pas Gelé"
f["pendage"] = PENDAGE_CHEV
f["azimut"] = 90.0
failles.dataProvider().addFeatures([f])
failles.updateExtents()
QgsProject.instance().addMapLayer(failles)

# ── réseau 3D : galeries qui s'écartent du tracé ──────────────────────
cavite = QgsVectorLayer("LineStringZ?crs=EPSG:2154&field=nom:string",
                        "Réseau du Pas Gelé", "memory")


def galerie(points):
    f = QgsFeature(cavite.fields())
    f.setGeometry(QgsGeometry.fromPolyline(
        [QgsPoint(X0 + x, Y_AXE + dy, z) for x, dy, z in points]))
    f["nom"] = "Réseau du Pas Gelé"
    return f


branche_1 = [(2150.0, 10.0, 1255.0), (2300.0, -40.0, 1150.0),
             (2450.0, -90.0, 1080.0), (2700.0, -60.0, 1010.0),
             (2950.0, 40.0, 980.0), (3200.0, 120.0, 940.0),
             (3400.0, 60.0, 900.0)]
branche_2 = [(2700.0, -60.0, 1010.0), (2800.0, 200.0, 960.0),
             (2900.0, 420.0, 930.0)]
cavite.dataProvider().addFeatures([galerie(branche_1), galerie(branche_2)])
cavite.updateExtents()
QgsProject.instance().addMapLayer(cavite)

# ── points cotés ──────────────────────────────────────────────────────
points = QgsVectorLayer("PointZ?crs=EPSG:2154&field=nom:string",
                        "Points remarquables", "memory")
for nom, xl, dy in (("Sommet du Pas Gelé", 2200.0, 0.0),
                    ("Entrée E1", 2150.0, 10.0),
                    ("Col de la Grande Vache", 3700.0, -30.0),
                    ("Crêt de l'Ours", 4800.0, 20.0)):
    f = QgsFeature(points.fields())
    f.setGeometry(QgsGeometry(QgsPoint(X0 + xl, Y_AXE + dy, z_terrain(xl))))
    f["nom"] = nom
    points.dataProvider().addFeatures([f])
points.updateExtents()
QgsProject.instance().addMapLayer(points)

# ── tracé de coupe ouest → est ────────────────────────────────────────
trace = QgsVectorLayer("LineString?crs=EPSG:2154", "Tracé A-A'", "memory")
f = QgsFeature()
f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(X0 + 100.0, Y_AXE),
                                          QgsPointXY(X0 + LX - 100.0, Y_AXE)]))
trace.dataProvider().addFeatures([f])
trace.updateExtents()
QgsProject.instance().addMapLayer(trace)
feat_trace = next(trace.getFeatures())

# ── construction ──────────────────────────────────────────────────────
dlg = SpeleoToolsDialog(None, iface=iface)
out_dir = os.path.join(WORK, "sortie")
dlg.editCgNom.setText("Coupe A-A' du Pas Gelé")
dlg.editCgOutDir.setText(out_dir)
dlg.populate_layers()


def choisir(combo, layer):
    idx = combo.findData(layer.id(), Qt.ItemDataRole.UserRole)
    assert idx >= 0, combo.objectName()
    combo.setCurrentIndex(idx)


choisir(dlg.comboCgDEM, dem)
choisir(dlg.comboCgGeol, geol)
choisir(dlg.comboCgMesures, mesures)
choisir(dlg.comboCgFailles, failles)
choisir(dlg.comboCgCavites, cavite)
choisir(dlg.comboCgPoints3D, points)
dlg._cg_trace = (trace, feat_trace)
dlg.spinCgPas.setValue(10.0)
dlg.spinCgProfondeur.setValue(1800.0)
dlg.spinCgRayonMesure.setValue(200.0)
dlg.spinCgLargeurProj.setValue(150.0)
dlg.spinCgExag.setValue(1.0)
dlg._cg_construire()
modele = dlg._cg_modele

# colonne : épaisseurs vraies, comme les saisirait l'utilisateur
modele["colonne"] = [dict(formation=nom, epaisseur=e, origine="saisie",
                          ordre=i + 1, couleur=COULEURS[nom])
                     for i, (nom, e) in enumerate(zip(NOMS, EPAISSEURS))]
# référence : un contact du toit de l'Urgonien, orienté par une mesure
candidats = [it for it in modele["interfaces"]
             if it["source"] == "mesure"
             and {it["formation_gauche"], it["formation_droite"]} ==
             {NOMS[K_REF - 1], NOMS[K_REF]}]
assert candidats, [it["nom"] for it in modele["interfaces"]]
modele["ref_nom"] = candidats[0]["nom"]
# chevauchement : 600 m de déplacement le long du plan
for fa in modele["failles"]:
    fa["mode"] = "chevauchement"
    fa["deplacement"] = DEPLACEMENT

dlg._cg_calculer(modele)
dlg._cg_publier(modele, exporter=True)
print(dlg.textLogCg.toPlainText())

png = os.path.join(out_dir, "Coupe_A-A_du_Pas_Gele_coupe.png")
assert os.path.isfile(png), os.listdir(out_dir)
cible_dir = os.path.join(PLUGIN, "docs", "images")
os.makedirs(cible_dir, exist_ok=True)
cible = os.path.join(cible_dir, "coupe_publiable.png")
shutil.copyfile(png, cible)
canevas = os.path.join(out_dir, "Coupe_A-A_du_Pas_Gele_canevas.svg")
if os.path.isfile(canevas):
    shutil.copyfile(canevas, os.path.join(cible_dir, "coupe_canevas.svg"))
    print("Canevas écrit : %s" % os.path.join(cible_dir, "coupe_canevas.svg"))
print("Figure écrite : %s" % cible)
sys.stdout.flush()
os._exit(0)
