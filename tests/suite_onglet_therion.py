# Suite de run_qgis_therion_tests.py : l'onglet Therion, avec le vrai Therion.
# Sans Therion installé, cette partie est sautée et le dit.
import time                                                   # noqa: E402
from qgis.PyQt import QtCore, QtWidgets                       # noqa: E402
from qgis.core import QgsProject                              # noqa: E402
from qgis.testing.mocked import get_iface                     # noqa: E402
from SpeleoTools import therion_core as tc                    # noqa: E402
from SpeleoTools import therion_options as opt                # noqa: E402
from SpeleoTools import therion_tab as tt                     # noqa: E402
from SpeleoTools import speleo_tools as st                    # noqa: E402

QtCore.QSettings().remove("SpeleoTools")
boites = []
for _n in ("information", "warning", "critical"):
    setattr(QtWidgets.QMessageBox, _n,
            staticmethod(lambda *a, n=_n: boites.append((n, str(a[2])))))


def pomper(s=0.05):
    fin = time.time() + s
    while time.time() < fin:
        app.processEvents()


if tc.trouver_therion() is None:
    print("— Therion absent : onglet Therion non testé")
else:
    dlg = st.SpeleoToolsDialog(None, iface=get_iface())
    dlg.show()
    dlg.ouvrir_page("pageTherion")
    assert dlg.pageTherion.isVisible()

    # ── nouveau projet depuis un .th au survey accentué ─────────────
    releve = os.path.join(WORK, "releve.th")
    with open(releve, "w", encoding="utf-8") as f:
        f.write('encoding utf-8\nsurvey Trou_d_Été -title "Trou d\'Été"\n'
                "centreline\n  date 2024.08.15\n  # fix 0 905020 6460000 1443\n"
                "  units length metres\n  units compass clino degrees\n"
                "  data normal from to length compass clino\n"
                "  0 1 30 0 -90\n  1 2 20 80 -10\n  1 . 4 170 0\n"
                "  extend left\n  2 3 20 200 -5\n  3 0 41 300 45\n"
                "  extend right\n  2 A-1 15 100 -20\n"
                "endcentreline\nendsurvey\n")
    d = tt.NouveauProjet(dlg)
    d.th.setText(releve)
    d.lire_th()
    assert d.nom.text() == "Trou_d_Ete", d.nom.text()
    assert "accent" in d.info.text() and d.geo.isChecked()
    assert d.x.text() == "905020" and d.cs.currentText() == "EPSG:2154"
    d.parent_.setText(WORK)
    d.auteur.setText("Moi")
    d.decalage.setValue(0.05)
    d.creer()
    assert d.resultat, boites
    dlg._th_projet_cree(d.resultat)
    dossier = d.resultat["dossier"]
    assert "Été" in open(releve, encoding="utf-8").read(), "original touché"
    print("✔ projet créé depuis un .th : survey renommé dans la copie, "
          "coordonnées reprises, original intact")

    # ── niveaux ─────────────────────────────────────────────────────
    visibles = []
    for i in range(3):
        dlg.comboThNiveau.setCurrentIndex(i)
        pomper()
        visibles.append(sum(dlg.tabThPages.isTabVisible(k) for k in range(4)))
    assert visibles == [2, 3, 4], visibles
    print("✔ options essentielles, courantes, toutes : 2, 3 puis 4 pages")

    # ── modification par les tableaux, texte synchronisé ────────────
    c = dlg._th_config
    avant = c.texte.split("\n")
    i = next(k for k, e in enumerate(c.exports()) if e.format == "kml")
    dlg.tableThExports.cellWidget(i, 0).setChecked(False)
    pomper()
    assert not c.exports()[i].actif
    apres = c.texte.split("\n")
    assert len(avant) == len(apres)
    assert sum(a != b for a, b in zip(avant, apres)) == 1
    assert dlg.textTh.toPlainText() == c.texte
    dlg.comboThLayout.setCurrentText("my_layout")
    dlg._th_remplir_layout()
    for k in range(dlg.tableThLayout.rowCount()):
        if dlg.tableThLayout.item(k, 0).text() == "scale":
            w = dlg.tableThLayout.cellWidget(k, 1)
            w.setCurrentText("1 500")
            w.lineEdit().editingFinished.emit()
            break
    pomper()
    assert c.valeurs("my_layout")[("scale",)].valeur == "1 500"
    print("✔ un clic ne change qu'une ligne du fichier, tableaux et texte "
          "restent d'accord")

    # ── compilation par le bouton ───────────────────────────────────
    def compiler():
        dlg._th_compiler()
        fin = time.time() + 90
        while dlg._th_process is not None and time.time() < fin:
            app.processEvents()
        return [dlg.treeThResultat.topLevelItem(k).text(0)
                for k in range(dlg.treeThResultat.topLevelItemCount())]

    lignes = compiler()
    assert any("réussie" in t for t in lignes), lignes
    assert any("1 boucle" in t for t in lignes), lignes
    assert os.path.isfile(c.chemin + ".bak")
    print("✔ compilation depuis QGIS : %s" % lignes[0])

    dlg._th_charger()
    noms = [l.name() for l in QgsProject.instance().mapLayers().values()]
    assert "Cheminements 3D" in noms and any("Coupe" in n for n in noms), noms
    v = QgsProject.instance().mapLayer(dlg._th_couches["visees"])
    assert v.crs().authid() == "EPSG:2154", v.crs().authid()
    assert abs(v.extent().center().x() - 905020) < 100
    lg = QgsProject.instance().mapLayer(dlg._th_couches["coupe_lines2d"])
    assert 1380 < lg.extent().yMinimum() < lg.extent().yMaximum() < 1450
    print("✔ plan, 3D et coupe chargés, en Lambert-93 et en altitudes réelles")
    dlg._th_montrer_boucles(0)
    b = QgsProject.instance().mapLayer(dlg._th_couches["boucles"])
    assert b.featureCount() == 1
    print("✔ boucle montrée sur la carte, erreur %.1f m"
          % next(b.getFeatures())["erreur_m"])

    # la coupe du plugin reprend la gauche et la droite de Therion
    s, journal = coupe(VISEES=v, MNT=mnt, STATIONS=QgsProject.instance()
                       .mapLayer(dlg._th_couches["stations"]),
                       COUPE_LIGNES=lg, COUPE_POINTS=QgsProject.instance()
                       .mapLayer(dlg._th_couches["coupe_points2d"]))
    assert s["GALERIES"].featureCount() == 5, journal
    x = {f["nom"]: f["abscisse_m"] for f in s["STATIONS_OUT"].getFeatures()}
    assert x["3"] < x["2"] < x["A-1"], x
    print("✔ coupe + terrain : les « extend left / right » sont respectés")

    # ── scraps, puis rechargement ───────────────────────────────────
    dlg._th_scraps()
    texte = open(os.path.join(dossier, "Data", "Trou_d_Ete-plan.th2"),
                 encoding="utf-8").read()
    assert "station -name A-1" in texte, texte
    lignes = compiler()
    assert any("réussie" in t for t in lignes), lignes
    n = len(QgsProject.instance().mapLayers())
    dlg._th_charger()
    assert len(QgsProject.instance().mapLayers()) == n
    lg = QgsProject.instance().mapLayer(dlg._th_couches["coupe_lines2d"])
    assert 1380 < lg.extent().yMinimum() < lg.extent().yMaximum() < 1450
    print("✔ scraps créés (station A-1 comprise), rechargement sans doublon")

    # ── une erreur est expliquée ────────────────────────────────────
    c.regler_general("cs", "EPSG:999999")
    dlg._th_modifie = True
    lignes = compiler()
    assert any("échoué" in t for t in lignes), lignes
    print("✔ erreur : « %s »" % lignes[1])
    c.regler_general("cs", "EPSG:2154")
    dlg._th_enregistrer()
    dlg._th_modifie = False
