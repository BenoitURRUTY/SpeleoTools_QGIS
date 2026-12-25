"""Tests de la coupe géologique : propagation d'une colonne, chevauchement,
charnière imposée et projection d'objets 3D. QGIS sans affichage.

    QT_QPA_PLATFORM=offscreen python3 tests/run_qgis_coupe3d_tests.py

Scène synthétique dont on connaît la réponse :
  - vallée en V d'axe est-ouest (z = 900 + 0,2·|y − y0|) ;
  - série monoclinale plongeant de 30° vers l'est, trois formations
    (A à l'ouest, la plus ancienne ; B ; C à l'est, la plus récente) séparées
    par deux contacts qui coupent l'axe de la vallée à 400 et 700 m ;
  - l'épaisseur vraie de B est donc 300·sin 30° = 150 m, ce qui permet de
    vérifier à la fois l'estimation d'épaisseur et la propagation ;
  - une cavité 3D et des points 3D placés à des écarts connus du tracé.
"""
import math
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
WORK = tempfile.mkdtemp(prefix="speleo_coupe3d_")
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
    QgsCoordinateReferenceSystem, QgsFeature, QgsGeometry, QgsPoint, QgsPointXY,
    QgsProject, QgsRasterLayer, QgsVectorLayer,
)
from qgis.PyQt import QtWidgets as _W
from qgis.PyQt.QtCore import Qt
for _m in ("information", "warning", "critical", "question"):
    setattr(_W.QMessageBox, _m, staticmethod(lambda *a, **k: _W.QMessageBox.StandardButton.Ok))

QgsProject.instance().setCrs(QgsCoordinateReferenceSystem("EPSG:2154"))

import SpeleoTools
from SpeleoTools.speleo_tools import SpeleoToolsDialog
from SpeleoTools import coupe_geol_core as cg

iface = get_iface()

X0, Y0 = 900000.0, 6450000.0
LARGEUR = 1200.0
RES = 4.0
Y_AXE = Y0 + LARGEUR / 2.0
PENDAGE, AZIMUT = 30.0, 90.0
TAN = math.tan(math.radians(PENDAGE))
X_DEPART = X0 + 50.0                     # origine des abscisses de la coupe
CONTACTS = [400.0, 700.0]                # positions sur l'axe, en x local
FORMATIONS = ["A Valanginien", "B Hauterivien", "C Urgonien"]
EPAISSEUR_B = 300.0 * math.sin(math.radians(PENDAGE))      # 150 m


def z_terrain(y):
    return 900.0 + 0.2 * abs(y - Y_AXE)


def x_trace(x_axe, y):
    """Trace cartographique, en V, d'un contact coupant l'axe en x_axe."""
    return X0 + x_axe - (z_terrain(y) - 900.0) / TAN


# ── MNT ───────────────────────────────────────────────────────────────
n = int(LARGEUR / RES)
arr = np.zeros((n, n), dtype=np.float32)
for ligne in range(n):
    y = Y0 + LARGEUR - (ligne + 0.5) * RES
    arr[ligne, :] = z_terrain(y)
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

# ── géologie : trois formations séparées par deux traces en V ─────────
ys = [Y0 + i * 10.0 for i in range(int(LARGEUR / 10.0) + 1)]
traces = [[(x_trace(xc, y), y) for y in ys] for xc in CONTACTS]

geol = QgsVectorLayer("Polygon?crs=EPSG:2154&field=NOTATION:string"
                      "&field=DESCR:string", "Géologie", "memory")
DESCRIPTIONS = {
    "A Valanginien": "Calcaires argileux gris en bancs décimétriques",
    "B Hauterivien": "Marnes bleues à ammonites, parfois gréseuses",
    "C Urgonien": "Calcaires bioclastiques massifs, karstifiés",
}
anneaux = [
    [(X0 - 500.0, Y0)] + traces[0] + [(X0 - 500.0, Y0 + LARGEUR)],
    traces[0] + list(reversed(traces[1])),
    [(X0 + LARGEUR + 500.0, Y0)] + traces[1] + [(X0 + LARGEUR + 500.0, Y0 + LARGEUR)],
]
for nom, anneau in zip(FORMATIONS, anneaux):
    f = QgsFeature(geol.fields())
    f.setGeometry(QgsGeometry.fromPolygonXY([[QgsPointXY(x, y) for x, y in anneau]]))
    f["NOTATION"] = nom
    f["DESCR"] = DESCRIPTIONS[nom]
    geol.dataProvider().addFeatures([f])
geol.updateExtents()
QgsProject.instance().addMapLayer(geol)

# ── tracé de coupe le long de l'axe ───────────────────────────────────
trace_coupe = QgsVectorLayer("LineString?crs=EPSG:2154", "Tracé", "memory")
f = QgsFeature()
f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(X_DEPART, Y_AXE),
                                          QgsPointXY(X0 + LARGEUR - 50.0, Y_AXE)]))
trace_coupe.dataProvider().addFeatures([f])
trace_coupe.updateExtents()
QgsProject.instance().addMapLayer(trace_coupe)
feat_trace = next(trace_coupe.getFeatures())

# ── cavité 3D : deux branches dans le couloir, un crochet qui en sort ──
#   la galerie longe l'axe à 40 m au nord, s'écarte à 300 m au milieu,
#   puis revient : deux tronçons doivent subsister avec un couloir de ±100 m
cavite = QgsVectorLayer("LineStringZ?crs=EPSG:2154&field=nom:string",
                        "Réseau test", "memory")
sommets = [(X_DEPART + 100.0, Y_AXE + 40.0, 870.0),
           (X_DEPART + 300.0, Y_AXE + 40.0, 840.0),
           (X_DEPART + 450.0, Y_AXE + 300.0, 820.0),
           (X_DEPART + 600.0, Y_AXE + 40.0, 800.0),
           (X_DEPART + 800.0, Y_AXE - 60.0, 780.0)]
f = QgsFeature(cavite.fields())
f.setGeometry(QgsGeometry.fromPolyline([QgsPoint(x, y, z) for x, y, z in sommets]))
f["nom"] = "Réseau du Test"
cavite.dataProvider().addFeatures([f])
cavite.updateExtents()
QgsProject.instance().addMapLayer(cavite)

# ── points 3D : deux dans le couloir, un hors couloir ─────────────────
points = QgsVectorLayer("PointZ?crs=EPSG:2154&field=nom:string", "Entrées", "memory")
POINTS = [("Entrée basse", X_DEPART + 250.0, Y_AXE + 50.0, 895.0),
          ("Puits du Fond", X_DEPART + 500.0, Y_AXE - 80.0, 700.0),
          ("Trop loin", X_DEPART + 700.0, Y_AXE + 400.0, 950.0)]
for nom, x, y, z in POINTS:
    f = QgsFeature(points.fields())
    f.setGeometry(QgsGeometry(QgsPoint(x, y, z)))
    f["nom"] = nom
    points.dataProvider().addFeatures([f])
points.updateExtents()
QgsProject.instance().addMapLayer(points)

# ── dialogue ──────────────────────────────────────────────────────────
dlg = SpeleoToolsDialog(None, iface=iface)
out_dir = os.path.join(WORK, "sortie")
dlg.editCgNom.setText("Coupe 3D")
dlg.editCgOutDir.setText(out_dir)
dlg.populate_layers()


def choisir(combo, layer):
    idx = combo.findData(layer.id(), Qt.ItemDataRole.UserRole)
    assert idx >= 0, (combo.objectName(), layer.name())
    combo.setCurrentIndex(idx)


choisir(dlg.comboCgDEM, dem)
choisir(dlg.comboCgGeol, geol)
choisir(dlg.comboCgCavites, cavite)
choisir(dlg.comboCgPoints3D, points)
assert dlg.comboCgChamp.currentText() == "NOTATION"
assert dlg.comboCgChampDescr.currentText() == "DESCR", dlg.comboCgChampDescr.currentText()
assert dlg.comboCgChampNomPt.currentText() == "nom", dlg.comboCgChampNomPt.currentText()
dlg._cg_trace = (trace_coupe, feat_trace)
dlg.spinCgPas.setValue(5.0)
dlg.spinCgProfondeur.setValue(600.0)
dlg.spinCgRayonContact.setValue(300.0)
dlg.spinCgLargeurProj.setValue(100.0)

dlg._cg_construire()
print(dlg.textLogCg.toPlainText())
modele = dlg._cg_modele
assert modele is not None

# ── deux contacts, pendages retrouvés ─────────────────────────────────
assert len(modele["interfaces"]) == 2, [i["nom"] for i in modele["interfaces"]]
for it, x_axe in zip(sorted(modele["interfaces"], key=lambda i: i["x"]), CONTACTS):
    attendu = x_axe - (X_DEPART - X0)
    assert abs(it["x"] - attendu) < 12.0, (it["nom"], it["x"], attendu)
    assert abs(it["pendage"] - PENDAGE) < 2.5, (it["nom"], it["pendage"])
print("✔ 2 contacts trouvés aux bonnes abscisses, pendage ~30°")

# ── colonne : ordre déduit du pendage, épaisseur de B mesurée ─────────
colonne = modele["colonne"]
assert [u["formation"] for u in colonne] == list(reversed(FORMATIONS)), \
    [u["formation"] for u in colonne]
b = [u for u in colonne if u["formation"] == "B Hauterivien"][0]
assert b["origine"] == "affleurement", b
assert abs(b["epaisseur"] - EPAISSEUR_B) < 8.0, (b["epaisseur"], EPAISSEUR_B)
print("✔ colonne ordonnée du plus récent au plus ancien, épaisseur de B = %.0f m "
      "(vraie : %.0f m)" % (b["epaisseur"], EPAISSEUR_B))

# ── couleurs : aucune symbologie exploitable → palette automatique ────
couleurs = {u["formation"]: u["couleur"] for u in colonne}
assert all(c and c.startswith("#") for c in couleurs.values()), couleurs
assert len(set(couleurs.values())) == 3, couleurs
assert {b["couleur"] for b in modele["bandes"]} == set(couleurs.values())
print("✔ palette automatique : %s" % ", ".join(
    "%s=%s" % (n[:1], c) for n, c in sorted(couleurs.items())))

# ── description des formations ───────────────────────────────────────
assert modele["descriptions"] == DESCRIPTIONS, modele["descriptions"]
assert all(u["description"] == DESCRIPTIONS[u["formation"]] for u in colonne)
print("✔ descriptions récupérées : %s…" % colonne[0]["description"][:40])

# ── propagation : la limite déduite tombe sur le contact observé ──────
editeur = dlg._cg_dialog
assert editeur is not None
assert editeur.table_c.rowCount() == 3
for i, u in enumerate(colonne):                    # C et A : épaisseurs données
    if u["formation"] != "B Hauterivien":
        editeur.table_c.item(i, 2).setText("200")
NOM_REF = "B Hauterivien / C Urgonien"
assert NOM_REF in [editeur.comboRef.itemText(i) for i in range(editeur.comboRef.count())], \
    [editeur.comboRef.itemText(i) for i in range(editeur.comboRef.count())]
editeur.comboRef.setCurrentText(NOM_REF)
editeur.appliquer()
modele = dlg._cg_modele
assert modele["ref_nom"] == NOM_REF, modele["ref_nom"]
limites = modele["limites"]
assert len(limites) == 4, len(limites)
tracees = [l for l in limites if l["courbes"]]
assert len(tracees) >= 3, [l["nom"] for l in tracees]

autre = [it for it in modele["interfaces"]
         if it["nom"] != modele["ref_nom"]][0]
assert autre["ecart_colonne"] is not None
assert abs(autre["ecart_colonne"]) < 20.0, autre["ecart_colonne"]
print("✔ propagation : la limite %s déduite des épaisseurs tombe à %.0f m du "
      "contact observé" % (autre["nom"], abs(autre["ecart_colonne"])))

# la série descend bien sous le plus bas des affleurements
z_bas = min(z for l in limites for c in l["courbes"] for _x, z in c)
assert z_bas < 700.0, z_bas
print("✔ la série est dessinée jusqu'à %.0f m d'altitude" % z_bas)

# ── polygones : chaque terme de la colonne est refermé ────────────────
noms_couches = {nom: lyr for nom, lyr in modele["couches"]}
assert "limites" in noms_couches and "cavites" in noms_couches and "points" in noms_couches
formations_dessinees = {nom for _a, _c, nom in modele["polygones"]}
assert formations_dessinees == set(FORMATIONS), formations_dessinees
print("✔ %d polygones pour %d formations" % (len(modele["polygones"]),
                                             len(formations_dessinees)))

# ── projection 3D : couloir, écarts, tronçons ────────────────────────
cavites = modele["cavites"]
assert len(cavites) == 1, len(cavites)
cav = cavites[0]
assert cav["nom"] == "Réseau du Test"
assert len(cav["morceaux"]) == 2, len(cav["morceaux"])
assert cav["ecart_max"] <= 100.0 + 1e-6, cav["ecart_max"]
# le premier sommet est à 100 m sur le tracé, 40 m au nord, à 870 m
x0, z0, e0 = cav["morceaux"][0][0]
assert abs(x0 - 100.0) < 2.0 and abs(z0 - 870.0) < 1e-6, (x0, z0)
assert abs(abs(e0) - 40.0) < 1.0, e0
print("✔ cavité projetée : 2 tronçons, écart max %.0f m, départ à x=%.0f z=%.0f"
      % (cav["ecart_max"], x0, z0))

projetes = {p["nom"]: p for p in modele["points3d"]}
assert set(projetes) == {"Entrée basse", "Puits du Fond"}, set(projetes)
assert abs(projetes["Puits du Fond"]["x"] - 500.0) < 2.0
assert abs(projetes["Puits du Fond"]["z"] - 700.0) < 1e-6
assert projetes["Puits du Fond"]["ecart"] > 0        # au sud = à droite
assert projetes["Entrée basse"]["ecart"] < 0         # au nord = à gauche
print("✔ points projetés : %s (le point à 400 m du tracé est écarté)"
      % ", ".join(sorted(projetes)))

# largeur de projection : en l'élargissant, le point lointain entre dans la coupe
dlg.spinCgLargeurProj.setValue(500.0)
dlg._cg_construire()
assert len(dlg._cg_modele["points3d"]) == 3, len(dlg._cg_modele["points3d"])
assert len(dlg._cg_modele["cavites"][0]["morceaux"]) == 1
print("✔ couloir élargi à ±500 m : 3 points, cavité continue")
dlg.spinCgLargeurProj.setValue(100.0)

# ── chevauchement : le compartiment supérieur remonte le long du plan ─
failles = QgsVectorLayer("LineString?crs=EPSG:2154&field=nom:string"
                         "&field=pendage:double&field=azimut:double",
                         "Failles", "memory")
x_faille = X0 + 900.0
f = QgsFeature(failles.fields())
f.setGeometry(QgsGeometry.fromPolylineXY([QgsPointXY(x_faille, Y_AXE - 400.0),
                                          QgsPointXY(x_faille, Y_AXE + 400.0)]))
f["nom"] = "Chevauchement du Test"
f["pendage"] = 30.0
f["azimut"] = 90.0
failles.dataProvider().addFeatures([f])
failles.updateExtents()
QgsProject.instance().addMapLayer(failles)
dlg.populate_layers()
choisir(dlg.comboCgFailles, failles)
dlg._cg_construire()
modele = dlg._cg_modele
assert len(modele["failles"]) == 1
fa = modele["failles"][0]
assert fa["mode"] == "vertical" and abs(fa.get("deplacement", 0.0)) < 1e-9

editeur = dlg._cg_dialog
for i, u in enumerate(modele["colonne"]):
    if u["formation"] != "B Hauterivien":
        editeur.table_c.item(i, 2).setText("200")
editeur.table_f.cellWidget(0, 4).setCurrentText("chevauchement")
editeur.table_f.item(0, 6).setText("200")
editeur.appliquer()
modele = dlg._cg_modele
fa = modele["failles"][0]
assert fa["mode"] == "chevauchement" and abs(fa["deplacement"] - 200.0) < 1e-6
blocs = modele["blocs"]
assert len(blocs) == 2, len(blocs)
# le toit est à l'est (la faille plonge vers l'est) et remonte le plan :
# déplacement (−200·cos30, +200·sin30) relatif au compartiment de référence
vx, vz = blocs[1]["vecteur"]
assert abs(vx + 200.0 * math.cos(math.radians(30))) < 2.0, vx
assert abs(vz - 200.0 * math.sin(math.radians(30))) < 2.0, vz
assert abs(blocs[0]["vecteur"][0]) < 1e-6 and abs(blocs[0]["vecteur"][1]) < 1e-6
print("✔ chevauchement : compartiment est transporté de (%.0f, %+.0f) m le long "
      "du plan" % (vx, vz))

# la série du compartiment chevauchant est bien décalée vers le haut
k_ref = 1
courbes_est = [c for c in modele["limites"][k_ref]["courbes"]
               if min(x for x, _z in c) > fa["x"]]
if courbes_est:
    z_est = max(z for c in courbes_est for _x, z in c)
    print("   série du compartiment est remontée jusqu'à %.0f m" % z_est)

# ── charnière imposée : le contact cesse d'être une droite ────────────
nom_contact = modele["interfaces"][0]["nom"]
x_charniere = modele["interfaces"][0]["x"] + 250.0
modele["charnieres"].append(dict(nom=nom_contact, x=x_charniere,
                                 z=600.0, pendage_apparent=25.0, actif=True))
editeur.remplir()
assert editeur.table_h.rowCount() == 1
editeur.appliquer()
modele = dlg._cg_modele
it = [i for i in modele["interfaces"] if i["nom"] == nom_contact][0]
assert it["methode"] == "busk", it["methode"]
courbe = [p for m in it["courbe"] for p in m]
assert courbe, "interface vide après ajout d'une charnière"
z_pres = cg.z_topo(sorted(courbe), x_charniere)
assert abs(z_pres - 600.0) < 60.0, (z_pres, 600.0)
print("✔ charnière imposée : le contact passe à %.0f m au point de contrôle "
      "(demandé 600 m) et prend la méthode Busk" % z_pres)

# ── pendage d'une faille estimé sur le MNT (trace en V) ──────────────
PENDAGE_F, AZIMUT_F = 50.0, 90.0
TAN_F = math.tan(math.radians(PENDAGE_F))
X_F_AXE = X0 + 300.0


def x_trace_faille(y):
    return X_F_AXE - (z_terrain(y) - 900.0) / TAN_F


failles_mnt = QgsVectorLayer("LineString?crs=EPSG:2154&field=nom:string",
                             "Faille sans attribut", "memory")
f = QgsFeature(failles_mnt.fields())
f.setGeometry(QgsGeometry.fromPolylineXY(
    [QgsPointXY(x_trace_faille(Y0 + i * 20.0), Y0 + i * 20.0)
     for i in range(int(LARGEUR / 20.0) + 1)]))
f["nom"] = "Faille du V"
failles_mnt.dataProvider().addFeatures([f])
failles_mnt.updateExtents()
QgsProject.instance().addMapLayer(failles_mnt)
dlg.populate_layers()
choisir(dlg.comboCgFailles, failles_mnt)
dlg._cg_construire()
fa = dlg._cg_modele["failles"][0]
assert fa["source"] == "mnt", (fa["source"], fa.get("commentaire"))
assert abs(fa["pendage"] - PENDAGE_F) < 3.0, fa["pendage"]
assert abs(((fa["azimut"] - AZIMUT_F + 180) % 360) - 180) < 5.0, fa["azimut"]
print("✔ faille orientée sur le MNT : %.0f° vers %.0f° (vrai : %.0f° / %.0f°) — %s"
      % (fa["pendage"], fa["azimut"], PENDAGE_F, AZIMUT_F, fa["commentaire"]))

# une faille rectiligne en plan ne dit rien : elle reste verticale
choisir(dlg.comboCgFailles, failles)
dlg._cg_construire()
fa = dlg._cg_modele["failles"][0]
assert fa["source"] == "mesure" and abs(fa["pendage"] - 30.0) < 1e-6
modele = dlg._cg_modele
print("✔ faille avec champ pendage : la valeur du champ est conservée")

# ── outils de la fenêtre d'interprétation ────────────────────────────
from SpeleoTools.coupe_geol_tab import DessinFaille, ObservationDialog

editeur = dlg._cg_dialog
editeur.onglets.setCurrentIndex(0)

# réinitialisation : un pendage bricolé revient à sa valeur calculée
it0 = modele["interfaces"][0]
pendage_calcule = it0["pendage_init"]
editeur.table.item(0, 3).setText("77")
editeur.lire()
assert abs(it0["pendage"] - 77.0) < 1e-6 and it0["source"] == "saisie"
editeur.reinitialiser()
assert abs(it0["pendage"] - pendage_calcule) < 1e-6, it0["pendage"]
assert it0["source"] == it0["source_init"]
print("✔ réinitialisation : pendage revenu à %.1f°" % it0["pendage"])

# tout décocher : plus aucune interface active
editeur.cocher_tout(False)
assert all(not it["actif"] for it in modele["interfaces"])
editeur.appliquer()
assert all(not it.get("courbe") for it in modele["interfaces"])
editeur.cocher_tout(True)
editeur.appliquer()
assert any(it.get("courbe") for it in modele["interfaces"])
print("✔ tout décocher / tout cocher")

# observation ajoutée à la main, sous terre
avant = len(modele["interfaces"])
obs_dlg = ObservationDialog(modele, [u["formation"] for u in modele["colonne"]])
obs_dlg.comboGauche.setCurrentText("B Hauterivien")
obs_dlg.comboDroite.setCurrentText("C Urgonien")
obs_dlg.spinX.setValue(900.0)
obs_dlg.spinZ.setValue(700.0)
obs_dlg.spinPendage.setValue(20.0)
obs_dlg.spinAzimut.setValue(90.0)
observation = obs_dlg.observation()
assert observation["manuel"] and observation["source"] == "saisie"
assert observation["nom"] == "B Hauterivien / C Urgonien", observation["nom"]
modele["interfaces"].append(observation)
modele["interfaces"].sort(key=lambda i: i["x"])
editeur.remplir()
editeur.appliquer()
assert len(modele["interfaces"]) == avant + 1
# deux occurrences du même contact : la méthode passe en arcs de Busk
memes = [i for i in modele["interfaces"] if i["nom"] == observation["nom"]]
assert len(memes) == 2 and all(i["methode"] == "busk" for i in memes), memes
courbe = [p for m in memes[0].get("courbe", []) + memes[1].get("courbe", []) for p in m]
assert courbe, "contact vide après ajout de l'observation"
print("✔ observation saisie prise en compte (contact recoupé 2 fois → Busk)")

# les X et Z d'une observation sont saisissables dans la table
ligne = [i for i, it in enumerate(modele["interfaces"]) if it.get("manuel")][0]
assert editeur.table.item(ligne, 1).flags() & Qt.ItemFlag.ItemIsEditable
editeur.table.item(ligne, 1).setText("950")
editeur.lire()
assert abs(modele["interfaces"][ligne]["x"] - 950.0) < 1e-6
print("✔ position d'une observation modifiable dans la table")

# tracé d'une faille à la main
fenetre = DessinFaille(modele, lambda m, e: None, editeur)
faille = fenetre.faille()
fenetre.definir((0.0, 1000.0), (100.0, 900.0))      # pente −1 → 45° vers l'est
assert faille["source"] == "saisie"
assert abs(faille["pendage"] - 45.0) < 0.5, faille["pendage"]
assert abs(faille["pendage_apparent"] + 45.0) < 0.5, faille["pendage_apparent"]
fenetre.spinPendage.setValue(-62.0)          # saisie directe du pendage apparent
assert abs(faille["pendage"] - 62.0) < 0.5, faille["pendage"]
assert abs(faille["pendage_apparent"] + 62.0) < 0.5, faille["pendage_apparent"]
print("✔ faille tracée à la main : %.0f° vers %.0f°"
      % (faille["pendage"], faille["azimut"]))

# ── canevas SVG : la surface et les failles, rien d'autre ────────────
import xml.etree.ElementTree as ET

canevas = dlg._cg_canevas(modele)
assert os.path.isfile(canevas)
arbre = ET.parse(canevas).getroot()
INK = "{http://www.inkscape.org/namespaces/inkscape}"
calques = [g.get(INK + "label") for g in arbre
           if g.tag.endswith("}g") and g.get(INK + "groupmode") == "layer"]
assert calques == ["cadre", "descriptions", "topographie", "formations",
                   "contacts", "failles", "projections", "habillage",
                   "legende", "interpretation"], calques
texte_svg = open(canevas, encoding="utf-8").read()
assert "class=\"topo\"" in texte_svg and "class=\"faille" in texte_svg
assert "polygon" not in texte_svg.lower()
assert "B Hauterivien" in texte_svg
# sans style exploitable, la vignette est l'aplat de la palette
assert "data:image/png;base64," not in texte_svg
assert 'class="vignette"' in texte_svg
couleurs_colonne = {u["couleur"] for u in modele["colonne"]}
assert any(c in texte_svg for c in couleurs_colonne), couleurs_colonne
print("✔ canevas SVG : calques %s" % ", ".join(calques))

# ── option « que les interfaces de couche » ──────────────────────────
mesures = QgsVectorLayer("Point?crs=EPSG:2154&field=pendage:double"
                         "&field=azimut:double", "Mesures", "memory")
f = QgsFeature(mesures.fields())
f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(X0 + CONTACTS[0], Y_AXE + 20.0)))
f["pendage"] = 70.0
f["azimut"] = 270.0
mesures.dataProvider().addFeatures([f])
mesures.updateExtents()
QgsProject.instance().addMapLayer(mesures)
dlg.populate_layers()
choisir(dlg.comboCgMesures, mesures)
dlg.spinCgRayonMesure.setValue(200.0)
dlg.chkCgSansMesures.setChecked(False)
dlg._cg_construire()
premier = sorted(dlg._cg_modele["interfaces"], key=lambda i: i["x"])[0]
assert premier["source"] == "mesure" and abs(premier["pendage"] - 70.0) < 1e-6
dlg.chkCgSansMesures.setChecked(True)
dlg._cg_construire()
premier = sorted(dlg._cg_modele["interfaces"], key=lambda i: i["x"])[0]
assert premier["source"] == "mnt", premier["source"]
assert abs(premier["pendage"] - PENDAGE) < 2.5, premier["pendage"]
print("✔ option « que les interfaces de couche » : pendage repris du MNT "
      "(%.1f°) au lieu de la mesure (70°)" % premier["pendage"])
modele = dlg._cg_modele

# ── export complet ────────────────────────────────────────────────────
dlg._cg_publier(modele, exporter=True)
base = os.path.join(out_dir, "Coupe_3D")
gpkg = base + "_coupe.gpkg"
assert os.path.isfile(gpkg)
for couche in ("topographie", "formations", "interfaces", "failles", "limites",
               "cavites", "points"):
    lyr = QgsVectorLayer("%s|layername=%s" % (gpkg, couche), couche, "ogr")
    assert lyr.isValid() and lyr.featureCount() >= 1, couche
with open(base + "_colonne.csv", encoding="utf-8-sig") as fh:
    colonne_csv = fh.read()
assert "epaisseur_m" in colonne_csv and "B Hauterivien" in colonne_csv
with open(base + "_projections.csv", encoding="utf-8-sig") as fh:
    proj_csv = fh.read()
assert "Puits du Fond" in proj_csv and "Réseau du Test" in proj_csv
assert os.path.isfile(base + "_coupe.png") and os.path.isfile(base + "_coupe.svg")
print("✔ export : GPKG (7 couches), CSV colonne et projections, figure PNG/SVG")

dlg.close()
del dlg, modele
QgsProject.instance().clear()
print("✔ tous les contrôles sont passés")
sys.stdout.flush()
os._exit(0)
