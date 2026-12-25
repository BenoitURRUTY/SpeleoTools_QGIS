"""Page « Atlas PDF » : du projet Therion aux deux PDF.

    QT_QPA_PLATFORM=offscreen python3 tests/run_qgis_atlas_tests.py

Le réseau vient de `cavite_atlas.py`. Therion est nécessaire.
"""
import os
import re
import shutil
import sys
import tempfile
import time

ICI = os.path.dirname(os.path.abspath(__file__))
W = tempfile.mkdtemp(prefix="speleo_atlas_")
shutil.copytree(os.path.dirname(ICI), os.path.join(W, "SpeleoTools"),
                ignore=shutil.ignore_patterns("__pycache__", "tests"))
sys.path[:0] = [W, os.environ.get("QGIS_PLUGINS", "/usr/share/qgis/python/plugins"), ICI]
from qgis.testing import start_app                            # noqa: E402
app = start_app()
import numpy as np                                            # noqa: E402
from osgeo import gdal, osr                                   # noqa: E402
from qgis.core import QgsProject, QgsRasterLayer              # noqa: E402
from qgis.PyQt import QtCore, QtWidgets                       # noqa: E402
from qgis.testing.mocked import get_iface                     # noqa: E402

gdal.UseExceptions()
QtCore.QSettings().remove("SpeleoTools")
from SpeleoTools import speleo_tools as st                    # noqa: E402
from SpeleoTools import therion_core as tc                    # noqa: E402
from SpeleoTools.atlas import etiquettes, lecture, pages      # noqa: E402
from SpeleoTools.atlas import planches, relief, rendu         # noqa: E402
import cavite_atlas as ca                                     # noqa: E402

boites = []
QtWidgets.QMessageBox.warning = staticmethod(
    lambda *a, **k: boites.append(a[2]))
if not tc.trouver_therion():
    print("Therion absent : essais sautés.")
    sys.exit(0)


def attendre(condition, delai=180):
    fin = time.time() + delai
    while not condition() and time.time() < fin:
        app.processEvents()
        time.sleep(0.01)
    assert condition()


def lire(f):
    with open(f, "rb") as h:
        return h.read()


def n_pages(f):
    return int(re.search(rb"/Count (\d+)", lire(f))[1])


projet = ca.ecrire(os.path.join(W, "Réseau essai"))
config = tc.Thconfig.lire(projet)
avant = {f: lire(os.path.join(config.dossier, f))
         for f in os.listdir(config.dossier)}

# ── lecture ─────────────────────────────────────────────────────────────
messages = []
d = lecture.exporter(config, tc.trouver_therion(), messages.append)
c = lecture.lire(d, config)
assert c.titre == "Réseau des Bestioles" and c.epsg == 2154
assert [g[1] for g in c.groupes] == ["Réseau du Haut", "Hors réseau",
                                     "Réseau du Bas"]
assert len(c.cavites) == 6 and not c.avertissements
assert abs(sum(q["longueur"] for q in c.cavites.values()) - c.longueur) < .01
assert "Alice Martin" in c.auteurs and "Chloé Durand (1998)" in c.auteurs

# tous les symboles visent l'est, que le dessin soit tourné ou non ; reste la
# déclinaison et la convergence, 3° ici
caps = {}
for i, L in c.points.items():
    for p in L:
        if p["type"] in ("entrance", "air-draught", "water-flow",
                         "narrow-end"):
            caps.setdefault(int(c.scraps[i]["nom"][-1]) % 2, []).append(
                p["cap"])
assert len(caps) == 2
for L in caps.values():
    assert all(abs(a - 93.2) < 1.5 for a in L), L

# les cotes et les puits reviennent au bon point : -12 dans le scrap 0…
for i, L in c.points.items():
    k = int(c.scraps[i]["nom"][-1])
    assert [p["valeur"] for p in L if p["type"] == "height"] == [
        "-%d m" % (12 + k)]
print("ok  lecture : réseaux, équipes, orientations, hauteurs de puits")

# l'intensité du courant d'air, que l'export ne donne pas non plus
for i, L in c.points.items():
    k = int(c.scraps[i]["nom"][-1])
    assert [p["taille"] for p in L if p["type"] == "air-draught"] == [
        ["xs", "m", "l", "xl"][k % 4]]

# ── la coupe développée ─────────────────────────────────────────────────
assert lecture.exporter_coupe(config, tc.trouver_therion()) == "extended"
k = lecture.lire_coupe(d, config, c)
assert k.coupe and len(k.scraps) == 6 and k.longueur == c.longueur
e = k.emprise()
assert abs(e[1] - (c.zmin - 1)) < .5 and abs(e[3] - (c.zmax + 1.5)) < .5, e
r = pages.Ouvrage(k, dict(pages.DEFAUTS)).plan(os.path.join(W, "coupe.pdf"))
assert r["bandes"] == 1

# deux tiers des dessins en coupe projetée : c'est elle qu'on imprime
E = os.path.join(W, "projetée")
ca.ecrire(E)
for i, n in enumerate(sorted(f for f in os.listdir(E) if f.endswith(".th2"))):
    if i % 3:
        t = open(os.path.join(E, n), encoding="utf-8").read()
        open(os.path.join(E, n), "w", encoding="utf-8").write(t.replace(
            "-projection extended", "-projection [elevation 17]"))
g = tc.Thconfig.lire(os.path.join(E, os.path.basename(projet)))
P = dict(lecture.projections(g))
assert set(P) == {"extended", "[elevation 17]"} and \
    P["[elevation 17]"] > P["extended"], P
q = lecture.exporter(g, tc.trouver_therion())
messages.clear()
assert lecture.exporter_coupe(g, tc.trouver_therion(), messages.append) == \
    "[elevation 17]"
assert any("Laissé de côté : coupe développée" in m for m in messages)
u = lecture.lire_coupe(q, g, lecture.lire(q, g), "[elevation 17]")
assert u.coupe == "coupe projetée (17°)" and len(u.scraps) >= 2
e = u.emprise()
assert c.zmin - 2 < e[1] and e[3] < c.zmax + 2, (e, c.zmin, c.zmax)
assert lecture.exporter_coupe(g, tc.trouver_therion(),
                              voulue="extended") == "extended"
print("ok  coupe projetée : la plus dessinée, ou celle qu'on choisit")
print("ok  coupe développée, aux vraies altitudes : %s au 1/%d" % (
    r["format"], r["echelle"]))

# ── l'export n'est refait que s'il le faut ──────────────────────────────
messages.clear()
lecture.exporter(config, None, messages.append)
assert messages == ["Export de Therion déjà à jour."]
f = os.path.join(config.dossier, "Merle.th2")
os.utime(f, (time.time() + 5, time.time() + 5))
try:
    lecture.exporter(config, None, messages.append)
    raise AssertionError("un dessin modifié doit relancer Therion")
except lecture.ErreurAtlas as e:
    assert "introuvable" in str(e)
os.utime(f)
print("ok  export réutilisé tant que rien n'a changé")

# ── noms ────────────────────────────────────────────────────────────────
o = pages.Ouvrage(c, dict(pages.DEFAUTS))
noms = {e["t"]: e["genre"] for e in o.noms}
assert noms["Gouffre du Merle"] == "cavite" and noms["P12"] == "puits"
assert noms["Méandre tordu"] == "galerie" and "1500" not in noms
assert len(o.rendu.nues) == 12
F = pages.Feuille.image(200, 200, o.r["police"], 150)
v = pages.Vue(499900, 6500000, 1500, 0, 0, 200, 200)
posees, perdues = etiquettes.placer(
    F, v, o.noms, etiquettes.Couverture(o.rendu, v))
R = []
for e, x, y, corps, a, _r in posees:
    w, h = F.taille(e["t"], corps, *etiquettes.STYLES[e["genre"]][2:])
    R.append((x - w / 2, y - h / 2, x + w / 2, y + h / 2))
for i, a in enumerate(R):
    for b in R[:i]:
        assert not (a[0] < b[2] and a[2] > b[0] and a[1] < b[3]
                    and a[3] > b[1]), "deux noms se chevauchent"
F.fin()
print("ok  %d noms placés sans se toucher, %d sans place" % (
    len(posees), len(perdues)))

# ── relief : ombrage et courbes ─────────────────────────────────────────
mnt = os.path.join(W, "mnt.tif")
g = gdal.GetDriverByName("GTiff").Create(mnt, 400, 300, 1, gdal.GDT_Float32)
g.SetGeoTransform((499600, 5, 0, 6501000, 0, -5))
s = osr.SpatialReference()
s.ImportFromEPSG(2154)
g.SetProjection(s.ExportToWkt())
X, Y = np.meshgrid(np.arange(400) * 5., np.arange(300) * 5.)
g.GetRasterBand(1).WriteArray((1700 - .2 * X + .1 * Y).astype(np.float32))
g = None
r = relief.Relief(mnt, c.emprise(), 2154, 50)
assert r.part == 1.0
z = r.courbes(10)
p = z[0][1][len(z[0][1]) // 2]
assert abs(1700 - .2 * (p[0] - 499602.5) + .1 * (6500997.5 - p[1])
           - z[0][0]) < .5
print("ok  courbes à la bonne altitude")

# ── la page ─────────────────────────────────────────────────────────────
QgsProject.instance().addMapLayer(QgsRasterLayer(mnt, "MNT essai"))
w = st.SpeleoToolsDialog(None, iface=get_iface())
w.ouvrir_page("tabAtlas")
assert w.comboAtMnt.count() == 2 and not w.comboAtMnt.currentData()
w.at_ouvrir(projet)
assert w.editAtTitre.text() == "" and w.chkAtGarder.isHidden()
w._at_lire()
attendre(lambda: w._at_travail is None)
assert w.editAtTitre.text() == "Réseau des Bestioles", w.labAtBilan.text()
assert "6 cavités" in w.labAtBilan.text()
assert w.comboAtMnt.currentText() == "MNT essai"      # il couvre la cavité
w.editAtTitre.setText("Réseau d'essai")
w.editAtLieu.setText("Nulle part")
w.comboAtAtlasEchelle.setCurrentIndex(w.comboAtAtlasEchelle.findData(500))
w.chkAtCoupe.setChecked(True)
w.editAtNote.setText("Une note.")
w.editAtEcarts.setPlainText("20@Merle ; 18@Pinson ; écart à revoir\n")
w._at_creer()
assert w.btnRunAtlas.text() == "Arrêter"
attendre(lambda: w._at_travail is None)
assert not boites, boites
R = w._at_resultat
assert os.path.basename(R["atlas"]["fichier"]) == "Reseau_d_essai_atlas_A4.pdf"
assert n_pages(R["plan"]["fichier"]) == 1
assert n_pages(R["atlas"]["fichier"]) == R["atlas"]["pages"]
assert os.path.isfile(R["coupe"]["fichier"])
assert not w.btnAtVoirCoupe.isHidden()
assert not w.grpAtSuite.isHidden() and not w.chkAtGarder.isHidden()
print("ok  plan %s au 1/%d, atlas de %d pages" % (
    R["plan"]["format"], R["plan"]["echelle"], R["atlas"]["pages"]))

# rien d'autre qu'Outputs n'a bougé dans le projet
for nom, brut in avant.items():
    assert lire(os.path.join(config.dossier, nom)) == brut
assert set(os.listdir(config.dossier)) == set(avant) | {"Outputs"}
print("ok  projet Therion intact")

# ── une galerie de plus : les pages gardent leur numéro ─────────────────
coins = pages.lire_reglages(R["dossier"])["planches"]["coins"]
with open(os.path.join(config.dossier, "Loutre.th"), encoding="utf-8") as h:
    t = h.read()
with open(os.path.join(config.dossier, "Loutre.th"), "w",
          encoding="utf-8") as h:
    h.write(t.replace("endcentreline", "x2 x3 60 80 0\nx3 x4 60 80 0\n"
                      "endcentreline"))
w2 = st.SpeleoToolsDialog(None, iface=get_iface())
w2.at_ouvrir(projet)
assert w2.editAtTitre.text() == "Réseau d’essai"          # réglages repris
assert w2.comboAtAtlasEchelle.currentData() == 500
assert w2.editAtEcarts.toPlainText().startswith("20@Merle")
w2.chkAtPlan.setChecked(False)
w2.chkAtCoupe.setChecked(False)
w2._at_creer()
attendre(lambda: w2._at_travail is None)
neufs = pages.lire_reglages(R["dossier"])["planches"]["coins"]
assert neufs[:len(coins)] == coins and len(neufs) > len(coins)
assert w2._at_resultat["atlas"]["ajoutees"] == len(neufs) - len(coins)
assert "plan" not in w2._at_resultat
print("ok  %d planche(s) ajoutée(s), les autres gardent leur page" % (
    len(neufs) - len(coins)))

# ── tout le dessin est couvert ──────────────────────────────────────────
o = pages.Ouvrage(lecture.lire(d, config), dict(
    pages.DEFAUTS, atlas_echelle=250, couleurs="altitude"))
o.preparer_atlas()
Q, _r, _c = planches.echantillonner(o.rendu, 1.0)
vu = np.zeros(len(Q), bool)
for t in o.T:
    vu |= planches.dans(t, Q, o.tw, o.th, 0)
for i in range(len(o.petites)):
    b = o._vue_petite(i).b
    vu |= ((Q[:, 0] >= b[0]) & (Q[:, 0] <= b[2]) & (Q[:, 1] >= b[1])
           & (Q[:, 1] <= b[3]))
assert vu.all()
image = o.apercu(3)
assert not image.isNull()
print("ok  %d planches au 1/250 couvrent tout le dessin" % len(o.T))

# ── ce qui ne va pas se dit ─────────────────────────────────────────────
for reglages, mot in ((dict(plan_format="A4", plan_echelle=200), "tient"),):
    try:
        pages.Ouvrage(c, dict(pages.DEFAUTS, **reglages)).plan(
            os.path.join(W, "x.pdf"))
        raise AssertionError("échelle impossible acceptée")
    except lecture.ErreurAtlas as e:
        assert mot in str(e)
assert not os.path.exists(os.path.join(W, "x.pdf.tmp"))
with open(os.path.join(config.dossier, "Merle.th"), "a") as h:
    h.write("nimporte quoi\n")
w2._at_creer()
attendre(lambda: w2._at_travail is None)
assert len(boites) == 1 and "Therion" in boites[0]
w2.editAtEcarts.setPlainText("999@Merle ; 18@Pinson")
assert w2.btnRunAtlas.text() == "Créer les PDF" and w2.btnRunAtlas.isEnabled()
print("ok  erreurs expliquées")

# ── une cavité sans aucun dessin ────────────────────────────────────────
nu = os.path.join(W, "nu")
os.makedirs(nu)
with open(os.path.join(nu, "a.th"), "w") as h:
    h.write("survey a -title \"Trou nu\"\ncentreline\nfix 0 500000 6500000 "
            "900\ncs EPSG:2154\ndata normal from to length compass clino\n"
            "0 1 12 40 -5\n1 2 15 80 -20\nendcentreline\nendsurvey\n"
            .replace("fix 0 500000 6500000 900\ncs EPSG:2154\n",
                     "cs EPSG:2154\nfix 0 500000 6500000 900\n"))
with open(os.path.join(nu, "a.thconfig"), "w") as h:
    h.write("source a.th\n")
q = tc.Thconfig.lire(os.path.join(nu, "a.thconfig"))
c = lecture.lire(lecture.exporter(q, tc.trouver_therion()), q)
o = pages.Ouvrage(c, dict(pages.DEFAUTS))
assert o.plan(os.path.join(W, "nu.pdf"))["format"] == "A4"
assert o.atlas(os.path.join(W, "nu_atlas.pdf"))["planches"] == 1
print("ok  cheminement seul")
assert len(rendu.LEGENDE) == len({k for k, _ in rendu.LEGENDE})
print("\nTout est bon.")
