"""Tests du cœur Therion : thconfig, projets, longueurs, journal.

Ceux marqués `avec_therion` lancent le vrai programme et sont sautés s'il est
absent. Les autres reproduisent des sorties relevées avec Therion 6.2.0.
"""
import importlib
import os
import shutil
import subprocess
import sys
import types

import pytest

PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if "SpeleoTools" not in sys.modules:
    paquet = types.ModuleType("SpeleoTools")
    paquet.__path__ = [PLUGIN]
    sys.modules["SpeleoTools"] = paquet
tc = importlib.import_module("SpeleoTools.therion_core")
opt = importlib.import_module("SpeleoTools.therion_options")

THERION = shutil.which("therion")
avec_therion = pytest.mark.skipif(THERION is None, reason="Therion absent")

CONFIG = """encoding utf-8
source cave.th   # les données
input config.thc

layout plan
   copy base
   scale 1 200 # échelle
   grid bottom
   grid off
   color map-fg [100 100 80]
   color map-bg 85
   code metapost
     def scale = 3; enddef;   % pas un réglage
   endcode
endlayout

export map -proj extended -layout plan -o Outputs/coupe.pdf  # coupe
# export model -o Outputs/cave.lox
#select plan@cave
export map -projection [elevation 45 degrees] \\
   -fmt esri -o Outputs/elev
"""


def config(texte=CONFIG):
    return tc.Thconfig(texte, "/nulle/part/cave.thconfig")


# ── lecture ───────────────────────────────────────────────────────────
def test_lecture_des_exports():
    e = config().exports()
    assert [x.actif for x in e] == [True, False, True]
    assert (e[0].projection, e[0].format, e[0].layout) == (
        "extended", "pdf", "plan")
    assert (e[1].type, e[1].format) == ("model", "loch")
    assert (e[2].format, e[2].sortie) == ("esri", "Outputs/elev")
    assert tc.angle_projection(e[2].projection) == 45.0


def test_la_derniere_ligne_d_un_layout_gagne():
    v = config().valeurs("plan")
    assert v[("grid",)].valeur == "off"
    assert v[("scale",)].valeur == "1 200"        # ni le code, ni le commentaire
    assert ("color", "map-fg") in v and ("color", "map-bg") in v


@pytest.mark.parametrize("texte, angle", [
    ("[elevation 45]", 45.0), ("elevation", 0.0),
    ("[elevation 50 grads]", 45.0), ("[elevation 370]", 10.0),
    ("extended", None), ("plan", None)])
def test_angles(texte, angle):
    assert tc.angle_projection(texte) == angle


# ── écriture : on ne touche que ce qui change ─────────────────────────
def differences(avant, apres):
    a, b = avant.split("\n"), apres.split("\n")
    assert len(a) == len(b), "le nombre de lignes a changé"
    return [(x, y) for x, y in zip(a, b) if x != y]


def test_changer_une_valeur_garde_le_commentaire():
    c = config()
    c.regler_layout("plan", "scale", "1 500")
    assert differences(CONFIG, c.texte) == [
        ("   scale 1 200 # échelle", "   scale 1 500 # échelle")]


def test_changer_grid_modifie_la_ligne_qui_compte():
    c = config()
    c.regler_layout("plan", "grid", "top")
    assert differences(CONFIG, c.texte) == [("   grid off", "   grid top")]


def test_ajouter_puis_retirer_une_option():
    c = config()
    c.regler_layout("plan", "rotate", "30")
    assert "   rotate 30\nendlayout" in c.texte
    c.retirer_reglage("plan", ("rotate",))
    assert "   # rotate 30\nendlayout" in c.texte


def test_options_d_export():
    c = config()
    c.regler_export(0, "-o", "Outputs/ma coupe.pdf")
    c.regler_export(0, "-projection", "[elevation 10]")
    ligne = c.texte.split("\n")[16]
    assert ligne == ('export map -proj [elevation 10] -layout plan '
                     '-o "Outputs/ma coupe.pdf"  # coupe')
    c.regler_export(0, "-layout", "")
    assert "-layout" not in c.texte.split("\n")[16]


def test_activer_desactiver_est_reversible():
    c = config()
    for rang in (0, 2):
        c.activer_export(rang, False)
        assert not c.exports()[rang].actif
        c.activer_export(rang, True)
        assert c.exports()[rang].actif
    assert c.exports()[2].sortie == "Outputs/elev"
    c.activer_export(1, True)
    assert "\nexport model -o Outputs/cave.lox\n" in c.texte


def test_encodage_et_fins_de_ligne_conserves(tmp_path):
    f = tmp_path / "x.thconfig"
    f.write_bytes("# é\r\nsource a.th\r\n".encode("utf-8"))
    c = tc.Thconfig.lire(str(f))
    c.regler_general("cs", "EPSG:2154")
    copie = c.enregistrer()
    assert f.read_bytes() == "cs EPSG:2154\r\n# é\r\nsource a.th\r\n".encode()
    assert open(copie, "rb").read() == "# é\r\nsource a.th\r\n".encode()


def test_preparer_pour_qgis_ne_double_rien():
    c = config("source a.th\nexport map -proj plan -fmt esri -o Out/x\n")
    assert c.preparer_pour_qgis() == ["modèle 3D", "coupe développée",
                                      "polygonale de la coupe"]
    avant = c.texte
    assert c.preparer_pour_qgis() == [] and c.texte == avant
    d = {(e["type"], e["projection"]): os.path.basename(e["dossier"])
         for e in c.exports_qgis()}
    assert d[("map", "plan")] == d[("model", "")] == "x"


def test_selection():
    c = config()
    assert [s.actif for s in c.selections()] == [False]
    c.activer_selection(0, True)
    assert "\nselect plan@cave\n" in c.texte


def test_layout_jamais_referme():
    c = config("layout a\n scale 1 100\n")
    assert c.valeurs("a")[("scale",)].valeur == "1 100"


@pytest.mark.parametrize("cs, code", [
    ("EPSG:2154", 2154), ("UTM32", 32632), ("UTM31N", 32631),
    ("UTM33S", 32733), ("long-lat", 4326), ("ETRS32", 25832),
    ("JTSK", None), ("", None)])
def test_code_epsg(cs, code):
    assert tc.code_epsg(cs) == code


# ── catalogue d'options ───────────────────────────────────────────────
#: Mots-clés relevés dans `thlayout.h` (Therion, décembre 2026).
MOTS_LAYOUT = """base-scale code color color-legend color-model color-profile
colour colour-legend colour-model colour-profile copy debug doc-author
doc-keywords doc-subject doc-title exclude-pages fonts-setup geospatial grid
grid-coords grid-origin grid-size language layers legend legend-columns
legend-width map-comment map-header map-header-bg map-image min-symbol-scale
nav-factor nav-size north opacity origin origin-label overlap own-pages
page-grid page-numbers page-setup rotate scale scale-bar size sketches
smooth-shading statistics surface surface-opacity survey-level symbol-assign
symbol-color symbol-colour symbol-hide symbol-set symbol-show title-pages
transparency units""".split()


def test_catalogue_complet():
    for mot in MOTS_LAYOUT + ["cs"]:
        assert opt.par_nom(opt.LAYOUT, mot) is not None, mot
    for mot in ("-proj", "-projection", "-fmt", "-format", "-o", "-output",
                "-layout", "-enable", "-disable", "-wall-source", "-enc",
                "-attr", "-filter", "-location", "-surveys", "-cs"):
        assert opt.par_nom(opt.EXPORT, mot) is not None, mot
    noms = [o.nom for o in opt.LAYOUT]
    assert len(noms) == len(set(noms))
    for type_, (_l, formats) in opt.EXPORTS.items():
        for f in formats:
            assert f in opt.FORMATS and f in opt.EXTENSIONS, (type_, f)


def test_niveaux_et_recherche():
    debut = opt.filtrer(opt.LAYOUT, "", opt.ESSENTIEL)
    assert 8 <= len(debut) <= 14 < len(opt.LAYOUT) / 3
    assert "nav-size" in [o.nom for o in opt.filtrer(opt.LAYOUT, "atlas",
                                                     opt.ESSENTIEL)]


def test_fiche_de_doc_a_jour():
    with open(os.path.join(PLUGIN, "docs", "Options_thconfig.md"),
              encoding="utf-8") as f:
        assert f.read() == opt.fiche_markdown()


# ── relevés ───────────────────────────────────────────────────────────
RELEVE = """encoding utf-8
survey Mine_de_Brûlée -title "Mine de Brûlée"
  centerline
    cs long-lat
    # fix 0 5.75 45.05 540
    date 2026.05.25
    units length meter
    units compass clino degree
    data normal from to length compass clino
    0 . 3.77 113.5 -2.3
    extend left
    0 1 11.30 218.9 -2.4   # grille
    1 8-1 10 218.2 0.6
  endcenterline
endsurvey
"""


def test_resumer_un_releve():
    r = tc.resumer_th(RELEVE)
    assert (r["visees"], r["antennes"]) == (2, 1)
    assert r["stations"] == ["0", "1", "8-1"] and r["date"] == "2026.05.25"
    assert not r["nom_valide"] and r["titre"] == "Mine de Brûlée"
    assert r["fix_commente"] == ("0", "5.75", "45.05", "540")
    assert tc.nom_therion(r["survey"]) == "Mine_de_Brulee"


def test_decaler_par_calibrate():
    t, info = tc.decaler_longueurs(RELEVE, 0.05)
    assert "    calibrate length -0.05   # longueurs +0.05 m" in t
    assert t.index("calibrate") < t.index("data normal")
    assert (info["visees"], info["antennes"], info["blocs"]) == (2, 1, 1)
    assert "11.30" in t


def test_decaler_deux_fois_cumule():
    t, _ = tc.decaler_longueurs(RELEVE, 0.05)
    t, _ = tc.decaler_longueurs(t, 0.02)
    assert t.count("calibrate") == 1 and "calibrate length -0.07" in t
    t, _ = tc.decaler_longueurs(t, -0.07)
    assert "calibrate length 0 " in t


def test_decaler_respecte_l_unite():
    t, _ = tc.decaler_longueurs(RELEVE.replace("length meter", "length cm"),
                                0.05)
    assert "calibrate length -5 " in t


def test_decaler_les_valeurs_sans_les_antennes():
    t, info = tc.decaler_longueurs(RELEVE, 0.05, "valeurs", antennes=False)
    assert "0 . 3.77" in t and "0 1 11.35 218.9 -2.4   # grille" in t
    assert "1 8-1 10.05 218.2" in t
    with pytest.raises(ValueError):
        tc.decaler_longueurs(RELEVE, 0.05, "calibrate", antennes=False)


def test_decaler_signale_ce_qu_il_ne_peut_pas_faire():
    t = ("centreline\ndata cartesian from to easting northing altitude\n"
         "0 1 1 2 3\nendcentreline")
    nouveau, info = tc.decaler_longueurs(t, 0.1)
    assert nouveau == t and len(info["avertissements"]) == 2


# ── projets ───────────────────────────────────────────────────────────
def test_creer_projet(tmp_path):
    th = tmp_path / "Brûlée.th"
    th.write_text(RELEVE, encoding="utf-8")
    r = tc.creer_projet(str(tmp_path), "Mine de Brûlée", th=str(th),
                        cs="long-lat", fix=(5.75, 45.05, 540),
                        auteur="Moi", commentaire="Isère")
    base = os.path.join(str(tmp_path), "Mine_de_Brulee")
    presents = {os.path.relpath(os.path.join(d, f), base).replace(os.sep, "/")
                for d, _s, fs in os.walk(base) for f in fs}
    assert presents == {
        "Mine_de_Brulee.thconfig", "Mine_de_Brulee-tot.th",
        "Mine_de_Brulee-maps.th", "config.thc", "Data/Mine_de_Brulee.th",
        "Data/Mine_de_Brulee-plan.th2", "Data/Mine_de_Brulee-coupe.th2"}
    assert os.path.isdir(os.path.join(base, "Outputs"))
    assert th.read_text(encoding="utf-8") == RELEVE, "original modifié"
    for f in presents:
        assert "CAVENAME" not in open(os.path.join(base, f),
                                      encoding="utf-8").read(), f
    c = tc.Thconfig.lire(r["thconfig"])
    assert c.generale("cs") == "EPSG:2154"
    assert c.valeurs("my_layout")[("map-comment",)].valeur == \
        '"<it>Plan<ss> - Isère"'
    with pytest.raises(FileExistsError):
        tc.creer_projet(str(tmp_path), "Mine de Brûlée", th=str(th))


def test_scraps_gardent_tous_les_noms():
    """`(\\d+)` ne prenait que les noms en chiffres : `8-1` disparaissait."""
    xvi = ("set XVIgrids {1.0 m}\nset XVIstations {\n  {  1.00  2.00 8}\n"
           "  {  3.00  4.00 8-1}\n  {  3.00  4.00 8-1}\n  {  5.0 6.0 .}\n}\n"
           "set XVIshots {\n  { 1 2 3 4}\n}\n")
    s = tc.stations_xvi(xvi)
    assert s == [(1.0, 2.0, "8"), (3.0, 4.0, "8-1")]
    t, noms = tc.texte_scraps(s, "SP-x", "plan", "releve", 1)
    assert noms == ["SP-x-1", "SP-x-2"]
    assert '-station-names "" "@releve"' in t
    t, _ = tc.texte_scraps([(0, 0, "1@a.x"), (1, 1, "1@b.x")], "S", "plan",
                           "releve", racine="x")
    assert "-name 1@a\n" in t and "station-names" not in t


def test_nettoyer_th2():
    t, l, a = tc.nettoyer_th2("scrap s\nline wall\n\nendline\narea water\n"
                              "endarea\nline wall\n 1 2\nendline\nendscrap")
    assert (l, a) == (1, 1)
    assert t == "scrap s\nline wall\n 1 2\nendline\nendscrap"


# ── journal ───────────────────────────────────────────────────────────
JOURNAL = """therion 6.2.0 (2023-12-21)
average loop error: 4.98%
writing o ... done
therion: warning -- can't open a/b for output
therion: error -- m.th [4] -- invalid keyword -- Mine_de_Brûlée
######################### loop errors ##########################
REL-ERR ABS-ERR TOTAL-L STS X-ERROR Y-ERROR Z-ERROR STATIONS
  4.98%    1.6m   33.0m   3    0.0m    1.6m    0.0m [0@a.b - 2 - 1 = 7@c - 0@a.b]
##################### end of loop errors #######################
"""


def test_lire_un_journal():
    j = tc.lire_journal(JOURNAL)
    assert j["version"] == "6.2.0" and j["erreur_moyenne"] == 4.98
    assert j["erreurs"] == [dict(fichier="m.th", ligne=4, message="invalid "
                                 "keyword -- Mine_de_Brûlée")]
    assert "accent" in tc.expliquer(j["erreurs"][0]["message"])
    assert "dossier" in tc.expliquer(j["avertissements"][0]["message"])
    b = j["boucles"][0]
    assert (b["relative"], b["absolue"], b["visees"]) == (4.98, 1.6, 3)
    assert b["stations"] == ["0@a.b", "2@a.b", "1@a.b", "7@c", "0@a.b"]


# ── avec le vrai Therion ──────────────────────────────────────────────
def positions(dossier):
    """Stations de `stations3d.shp`, lues sans GDAL."""
    import struct
    brut = open(os.path.join(dossier, "stations3d.shp"), "rb").read()
    sortie, i = [], 100
    while i < len(brut):
        taille = 2 * struct.unpack(">i", brut[i + 4:i + 8])[0]
        sortie.append(struct.unpack("<3d", brut[i + 12:i + 36]))
        i += 8 + taille
    return sortie


def compiler(dossier, texte):
    f = os.path.join(str(dossier), "t.thconfig")
    with open(f, "w", encoding="utf-8") as h:
        h.write(texte)
    ok, journal = tc.compiler(f, THERION)
    assert ok, journal[-800:]
    return journal


def test_releves_sans_date_et_erreurs_de_survex():
    j = tc.lire_journal(
        "therion 6.2.0 (2023-12-21)\n"
        "therion: warning -- year 1988 magnetic declination used for undated "
        "surveys\nundated surveys:\nmeandre.trou\naffluent.trou\n"
        "output coordinate system: EPSG:2154\n"
        "therion: warning -- cavern exit code -- 256\n"
        "####### cavern log file ########\n"
        " 3> /tmp/th1/data.svx:67: error: Station already fixed or equated to "
        "a fixed point\n"
        " 4>  *fix\t61\t903345.7\t6440300.7\t1606.0\n"
        "######## transcription ########\n"
        " 3> input:67 -- Data/entrees.th [135]\n"
        " 4> 61 : T12@entrees.massif\n")
    dates, fixe = j["avertissements"]
    aide = tc.expliquer(dates["message"])
    assert "meandre.trou, affluent.trou" in aide and "1988" in aide
    assert (fixe["fichier"], fixe["ligne"]) == ("Data/entrees.th", 135)
    assert "T12@entrees.massif est fixée deux fois" in tc.expliquer(
        fixe["message"])


def test_fichier_introuvable_mais_present_ailleurs(tmp_path):
    (tmp_path / "Data").mkdir()
    (tmp_path / "Data" / "galerie.th").write_text("")
    message = "can't open file for input -- Galerie.th"
    assert "Data/galerie.th" in tc.expliquer(message, str(tmp_path))
    assert "Il y a" not in tc.expliquer(message)


def boucle(mesures, faux=None):
    """Une boucle et ses mesures ; `faux` remplace une visée."""
    visees = {**mesures, **(faux or {})}
    somme = [sum(c) for c in zip(*(tc._vecteur(*v) for v in visees.values()))]
    noms = [de for de, _vers in mesures]
    e = sum(c * c for c in somme) ** 0.5
    return dict(absolue=e, dx=-somme[0], dy=-somme[1], dz=-somme[2],
                stations=noms + noms[:1], pas=list(mesures)), visees


CARRE = {("1", "2"): (30.0, 0.0, -40.0), ("2", "3"): (25.0, 90.0, -10.0),
         ("3", "4"): (22.98, 180.0, 0.0), ("4", "5"): (19.28, 0.0, 90.0),
         ("5", "1"): (25.0, 270.0, 10.0)}


def test_cause_visee_inversee():
    b, v = boucle(CARRE, {("1", "2"): (30.0, 0.0, 40.0)})
    faute, = tc.cause_boucle(b, v)
    assert faute["genre"] == "faute"
    # le puits de même hauteur conviendrait aussi : les deux sont proposés
    assert ("1", "2", "pente de signe contraire") in [
        (x["de"], x["vers"], x["faute"]) for x in faute["visees"]]


def test_cause_visees_sans_pente():
    plat = {("1", "2"): (22.98, 0.0, 0.0), ("2", "3"): (24.6, 90.0, 0.0),
            ("3", "4"): (22.98, 180.0, 0.0)}
    b, v = boucle(CARRE, plat)
    cause, = tc.cause_boucle(b, v)
    assert (cause["genre"], cause["nombre"]) == ("sans_pente", 3)


def test_cause_points_fixes_et_boucle_correcte():
    b, v = boucle(CARRE)
    assert b["absolue"] < 5 and not any(
        c["genre"] == "sans_pente" for c in tc.cause_boucle(b, v))
    b["stations"][-1] = "autre"
    assert tc.cause_boucle(b, v)[0]["genre"] == "points_fixes"


@avec_therion
def test_causes_avec_therion(tmp_path):
    """Chemin avec accents, espace et apostrophe ; rien n'est écrit dedans."""
    d = tmp_path / "Synthèse d'été"
    d.mkdir()
    lignes = "\n".join("%s %s %.2f %.1f %.1f" % (k + v) for k, v in CARRE.items()).replace("1 2 30.00 0.0 -40.0",
                                      "1 2 30.00 0.0 40.0")
    (d / "a.th").write_text(
        "survey a\ncentreline\ndata normal from to length compass clino\n"
        + lignes + "\nendcentreline\nendsurvey\n", encoding="utf-8")
    f = d / "t.thconfig"
    f.write_text("source a.th\nexport model -o a.lox\n", encoding="utf-8")
    ok, _j = tc.compiler(str(f), THERION)
    assert ok
    b = tc.lire_journal(tc.lire_texte(str(d / "therion.log"))[0])["boucles"]
    avant = sorted(os.listdir(str(d)))
    causes = tc.causes_des_boucles(tc.Thconfig.lire(str(f)), THERION, b)
    assert sorted(os.listdir(str(d))) == avant
    assert "1@a" in [x["de"] for x in causes[0][0]["visees"]]


@avec_therion
def test_sd_libere_les_visees_sans_pente(tmp_path):
    """Le conseil donné : avec `sd clino`, le reste du relevé ne bouge plus."""
    altitudes = []
    for sd in ("", "sd clino 60 degrees\n"):
        (tmp_path / "a.th").write_text(
            "survey a\ncentreline\ndata normal from to length compass clino\n"
            "1 2 30 0 -40\n4 5 19.28 0 90\n5 1 25 270 10\nendcentreline\n"
            "centreline\n" + sd + "data normal from to length compass clino\n"
            "2 2a 12 90 0\n2a 3 12.6 90 0\n3 4 22.98 180 0\nendcentreline\n"
            "endsurvey\n", encoding="utf-8")
        compiler(tmp_path, "source a.th\nexport model -fmt esri -o o\n")
        p = positions(str(tmp_path / "o"))
        altitudes.append(p[1][2] - p[0][2])
    mesure = -19.28
    assert abs(altitudes[0] - mesure) > 0.8
    assert altitudes[1] == pytest.approx(mesure, abs=0.2)


@avec_therion
def test_therion_applique_le_decalage(tmp_path):
    source = RELEVE.replace("Brûlée\"", "x\"").replace("Brûlée", "x").replace(
        "    cs long-lat\n", "")
    longueurs = []
    for decalage, methode in ((0, "calibrate"), (0.05, "calibrate"),
                              (0.05, "valeurs")):
        t = source if not decalage else tc.decaler_longueurs(
            source, decalage, methode)[0]
        (tmp_path / "a.th").write_text(t, encoding="utf-8")
        compiler(tmp_path, "source a.th\nexport model -fmt esri -o o\n")
        p = positions(str(tmp_path / "o"))
        longueurs.append(sum((u - v) ** 2 for u, v in zip(p[0], p[2])) ** .5)
    assert longueurs[1] - longueurs[0] == pytest.approx(0.05, abs=0.011)
    assert longueurs[2] == pytest.approx(longueurs[1], abs=0.011)


@avec_therion
def test_topo_ancienne_garde_son_orientation(tmp_path):
    ta = importlib.import_module("SpeleoTools.topo_ancienne_core")
    b = [[dict(nom="E", x=905000, y=6460000, z=1400),
          dict(nom="1", x=905100, y=6460000, z=1390)]]
    for style in ("cartesian", "normal"):
        for date in ("1972.08.15", None):
            (tmp_path / "a.th").write_text(ta.therion_centreline(
                "g", b, "EPSG:2154", style=style, convergence=1.92,
                date=date), encoding="utf-8")
            compiler(tmp_path, "source a.th\nexport model -fmt esri -o o\n")
            p = positions(str(tmp_path / "o"))
            assert p[1][0] - p[0][0] == pytest.approx(100, abs=0.1)
            assert p[1][1] - p[0][1] == pytest.approx(0, abs=0.1), style


@avec_therion
def test_projet_complet_compile_et_se_dessine(tmp_path):
    th = tmp_path / "m.th"
    th.write_text(RELEVE, encoding="utf-8")
    r = tc.creer_projet(str(tmp_path), "Brûlée", th=str(th), cs="long-lat",
                        fix=(5.75, 45.05, 540))
    ok, journal = tc.compiler(r["thconfig"], THERION)
    assert ok, journal[-800:]
    d = next(e["dossier"] for e in tc.Thconfig.lire(
        r["thconfig"]).exports_qgis() if e["type"] == "model")
    x, y, z = positions(d)[0]
    assert (x, y, z) == (pytest.approx(916461.12, abs=2),
                         pytest.approx(6442741.88, abs=2), 540.0)
    ajoutes, messages = tc.ajouter_scraps(r["dossier"], "Brulee")
    assert set(ajoutes) == {"MP", "MC"}, messages
    ok, journal = tc.compiler(r["thconfig"], THERION)
    assert ok and not tc.lire_journal(journal)["erreurs"], journal[-800:]
    assert os.path.getsize(os.path.join(r["dossier"], "Outputs",
                                        "Brulee-plan.pdf")) > 1000
