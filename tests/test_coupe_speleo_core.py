"""Tests des coupes de cavité (hors QGIS).

    python3 -m pytest -q tests/test_coupe_speleo_core.py

Les conventions vérifiées ici ne sont pas inventées : elles sont relevées dans
le code de Therion (`thdb1d.cxx` pour le déroulement, `thdb2d.cxx` pour la
projection, `thexpdb.cxx` pour l'export SQL) et dans son manuel. Les tests
servent donc autant de garde-fou que de documentation exécutable.
"""
import math
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import coupe_speleo_core as cs


def reseau_lineaire():
    """P1 — P2 — P3, deux visées de 10 m horizontales, 5 m de descente."""
    return cs.reseau_depuis_visees([
        ("P1", (1000.0, 2000.0, 100.0), "P2", (1010.0, 2000.0, 95.0)),
        ("P2", (1010.0, 2000.0, 95.0), "P3", (1020.0, 2000.0, 90.0)),
    ])


def reseau_en_y():
    """Une galerie qui se divise : branche longue à l'est, courte au nord."""
    return cs.reseau_depuis_visees([
        ("P1", (0.0, 0.0, 100.0), "P2", (10.0, 0.0, 98.0)),
        ("P2", (10.0, 0.0, 98.0), "P3", (40.0, 0.0, 95.0)),
        ("P3", (40.0, 0.0, 95.0), "P4", (70.0, 0.0, 92.0)),
        ("P2", (10.0, 0.0, 98.0), "B1", (10.0, 12.0, 97.0)),
    ])


# ── export SQL ────────────────────────────────────────────────────────
def test_lire_sql_stations_visees_et_drapeaux():
    texte = """
create table STATION (ID integer, NAME varchar(8), SURVEY_ID integer, X real, Y real, Z real);
insert into STATION values (1, 'P1', 1, 1000.00, 2000.00, 100.00);
insert into STATION values (2, 'P2', 1, 1010.00, 2000.00, 95.00);
insert into STATION_FLAG values(1, 'ent');
insert into SHOT values (1, 1, 2, 1, 11.18, 90.00, -26.57, 11.18, 90.00, -26.57, 0, 0, 0);
insert into SHOT_FLAG values(1, 'dpl');
"""
    r = cs.lire_sql(texte)
    assert set(r["noms"]) == {"P1", "P2"}
    assert r["stations"][1]["drapeaux"] == {"ent"}
    assert r["stations"][2]["z"] == 95.0
    assert len(r["visees"]) == 1
    assert r["visees"][0]["drapeaux"] == {"dpl"}
    assert r["visees"][0]["azimut"] == 90.0


def test_lire_sql_supporte_apostrophes_et_null():
    """Therion double les apostrophes et écrit NULL pour une chaîne vide.

    Un découpage naïf sur les virgules couperait au milieu d'un nom de
    station — et les noms à apostrophe sont courants en toponymie savoyarde.
    """
    texte = ("insert into STATION values (1, 'Trou d''Aval, bas', 1, "
             "10.00, 20.00, 30.00);\n"
             "insert into STATION values (2, NULL, 1, 11.00, 20.00, 30.00);\n")
    r = cs.lire_sql(texte)
    assert r["stations"][1]["nom"] == "Trou d'Aval, bas"
    assert r["stations"][2]["nom"] == ""
    assert r["stations"][1]["x"] == 10.0


def test_lire_sql_ignore_les_tables_inutiles():
    texte = ("insert into PERSON values (1, 'Jean', 'Dupont');\n"
             "insert into SCRAPS values (1, 1, 'sc1', 2, 0.01, 0.00);\n"
             "insert into STATION values (1, 'P1', 1, 0.00, 0.00, 0.00);\n")
    r = cs.lire_sql(texte)
    assert list(r["stations"]) == [1]


def test_reseau_depuis_visees_signale_les_incoherences():
    r = cs.reseau_depuis_visees([
        ("P1", (0.0, 0.0, 10.0), "P2", (10.0, 0.0, 10.0)),
        ("P2", (10.0, 0.0, 12.0), "P3", (20.0, 0.0, 10.0)),
    ])
    assert r["incoherences"] == ["P2"]
    assert r["stations"][r["noms"]["P2"]]["z"] == 10.0


# ── station de départ ─────────────────────────────────────────────────
def test_depart_prefere_l_entree_puis_la_plus_haute():
    r = reseau_en_y()
    cs.marquer_stations(r, {"P4": {"ent"}})
    idv, raison = cs.station_depart(r)
    assert r["stations"][idv]["nom"] == "P4"
    assert raison == "entrée"
    # deux entrées : la plus haute l'emporte, comme dans thdb1d.cxx
    cs.marquer_stations(r, {"P1": {"ent"}})
    idv, _ = cs.station_depart(r)
    assert r["stations"][idv]["nom"] == "P1"


def test_depart_sans_entree_prend_le_cul_de_sac_le_plus_haut():
    r = reseau_en_y()
    idv, raison = cs.station_depart(r)
    assert r["stations"][idv]["nom"] == "P1"       # 100 m, cul-de-sac
    assert raison == "cul-de-sac le plus haut"


def test_depart_impose_l_emporte_sur_tout():
    r = reseau_en_y()
    cs.marquer_stations(r, {"P1": {"ent"}})
    idv, raison = cs.station_depart(r, impose="B1")
    assert r["stations"][idv]["nom"] == "B1"
    assert raison == "station imposée"


# ── déroulement ───────────────────────────────────────────────────────
def test_abscisse_cumule_les_longueurs_horizontales():
    r = reseau_lineaire()
    res = cs.abscisse_developpee(r, depart="P1")
    par_nom = {i["nom"]: i["x"] for i in res["instances"]}
    assert par_nom == pytest.approx({"P1": 0.0, "P2": 10.0, "P3": 20.0})
    # les altitudes restent les vraies altitudes, jamais décalées
    assert {i["nom"]: i["z"] for i in res["instances"]} == {
        "P1": 100.0, "P2": 95.0, "P3": 90.0}


def test_un_puits_n_avance_pas_le_ruban():
    """La verticale ne déroule rien : `hypot(dx, dy)` vaut zéro."""
    r = cs.reseau_depuis_visees([
        ("T1", (0.0, 0.0, 100.0), "T2", (0.0, 0.0, 70.0)),
        ("T2", (0.0, 0.0, 70.0), "T3", (15.0, 0.0, 68.0)),
    ])
    res = cs.abscisse_developpee(r, depart="T1")
    par_nom = {i["nom"]: i["x"] for i in res["instances"]}
    assert par_nom["T1"] == pytest.approx(0.0)
    assert par_nom["T2"] == pytest.approx(0.0)
    assert par_nom["T3"] == pytest.approx(15.0)


def test_la_longueur_developpee_vaut_la_somme_des_horizontales():
    r = reseau_lineaire()
    res = cs.abscisse_developpee(r, depart="P1")
    x_min, x_max, _, _ = cs.etendue(res)
    attendu = sum(cs.longueur_horizontale(r, v) for v in r["visees"])
    assert (x_max - x_min) == pytest.approx(attendu)


def test_la_branche_la_plus_longue_continue_tout_droit():
    """À une jonction, le dessin doit garder la galerie principale d'un trait.

    Therion prend la première branche rattachée au départ, ce qui hache
    souvent la galerie principale ; ici la plus longue continue sur le même
    brin et la courte repart en brin séparé, depuis la jonction.
    """
    r = reseau_en_y()
    res = cs.abscisse_developpee(r, depart="P1")
    brin_de = {}
    for inst in res["instances"]:
        brin_de.setdefault(inst["nom"], inst["brin"])
    assert brin_de["P1"] == brin_de["P2"] == brin_de["P3"] == brin_de["P4"]
    assert brin_de["B1"] != brin_de["P1"]
    # la branche courte repart bien de l'abscisse de la jonction
    x_jonction = [i["x"] for i in res["instances"] if i["nom"] == "P2"][0]
    x_b1 = [i["x"] for i in res["instances"] if i["nom"] == "B1"][0]
    assert abs(x_b1 - x_jonction) == pytest.approx(12.0)


def test_une_boucle_duplique_la_station_et_signale_la_rupture():
    """Therion duplique la station de fermeture ; nous faisons pareil, et nous
    le disons, pour que le dessin porte un trait de liaison."""
    r = cs.reseau_depuis_visees([
        ("A", (0.0, 0.0, 100.0), "B", (10.0, 0.0, 99.0)),
        ("B", (10.0, 0.0, 99.0), "C", (10.0, 10.0, 98.0)),
        ("C", (10.0, 10.0, 98.0), "D", (0.0, 10.0, 97.0)),
        ("D", (0.0, 10.0, 97.0), "A", (0.0, 0.0, 100.0)),
    ])
    res = cs.abscisse_developpee(r, depart="A")
    noms = [i["nom"] for i in res["instances"]]
    assert noms.count("A") == 2
    assert len(res["ruptures"]) == 1
    assert res["ruptures"][0]["nom"] == "A"
    a, b = res["ruptures"][0]["instances"]
    assert res["instances"][a]["station"] == res["instances"][b]["station"]


def test_les_antennes_sont_ecartees_du_dessin():
    r = cs.reseau_depuis_visees([
        ("P1", (0.0, 0.0, 100.0), "P2", (10.0, 0.0, 100.0)),
        ("P2", (10.0, 0.0, 100.0), "ant", (13.0, 4.0, 100.0), {"spl"}),
    ])
    res = cs.abscisse_developpee(r, depart="P1")
    assert [i["nom"] for i in res["instances"]] == ["P1", "P2"]
    assert len(res["segments"]) == 1


def test_les_visees_de_surface_sont_ecartees():
    r = cs.reseau_depuis_visees([
        ("P1", (0.0, 0.0, 100.0), "P2", (10.0, 0.0, 100.0)),
        ("P1", (0.0, 0.0, 100.0), "S1", (0.0, 50.0, 120.0), {"srf"}),
    ])
    res = cs.abscisse_developpee(r, depart="P1")
    assert "S1" not in [i["nom"] for i in res["instances"]]


def test_portee_des_sens_comme_chez_therion():
    """Valeurs relevées dans Therion 6.2.0 (`extend left 3` puis `left 2 3`)."""
    r = reseau_lineaire()
    station = cs.abscisse_developpee(r, depart="P1",
                                     sens_stations={"P2": "gauche"})
    x = {i["nom"]: i["x"] for i in station["instances"]}
    assert (x["P2"], x["P3"]) == (pytest.approx(-10.0), pytest.approx(-20.0))
    visee = cs.abscisse_developpee(r, depart="P1", sens={0: "gauche"})
    x = {i["nom"]: i["x"] for i in visee["instances"]}
    assert (x["P2"], x["P3"]) == (pytest.approx(-10.0), pytest.approx(0.0))


def test_inverse_retourne_le_sens_courant():
    r = reseau_lineaire()
    res = cs.abscisse_developpee(r, depart="P1", sens={1: "inverse"})
    par_nom = {i["nom"]: i["x"] for i in res["instances"]}
    assert par_nom["P2"] == pytest.approx(10.0)
    assert par_nom["P3"] == pytest.approx(0.0)


def test_le_ratio_ne_touche_que_l_horizontale():
    r = reseau_lineaire()
    res = cs.abscisse_developpee(r, depart="P1", ratios={0: 0.5})
    par_nom = {i["nom"]: (i["x"], i["z"]) for i in res["instances"]}
    assert par_nom["P2"][0] == pytest.approx(5.0)
    assert par_nom["P2"][1] == 95.0            # altitude intacte
    # posé sur une visée, il ne vaut que pour elle ; sur une station, il reste
    assert par_nom["P3"][0] == pytest.approx(15.0)
    res = cs.abscisse_developpee(r, depart="P1", ratios_stations={"P2": 0.5})
    assert [i["x"] for i in res["instances"]] == pytest.approx([0, 5, 10])


def test_ratio_zero_equivaut_a_vertical():
    r = reseau_lineaire()
    a = cs.abscisse_developpee(r, depart="P1", ratios={0: 0.0})
    b = cs.abscisse_developpee(r, depart="P1", sens={0: "vertical"})
    xa = [i["x"] for i in a["instances"] if i["nom"] == "P2"][0]
    xb = [i["x"] for i in b["instances"] if i["nom"] == "P2"][0]
    assert xa == pytest.approx(xb) == 0.0


def test_un_reseau_vide_ne_plante_pas():
    r = cs.reseau_depuis_visees([])
    res = cs.abscisse_developpee(r)
    assert res["instances"] == []
    assert res["depart"] is None


# ── profil de terrain ─────────────────────────────────────────────────
def terrain_plan(z0=130.0, pente=0.0):
    """MNT synthétique : un plan incliné suivant x."""
    def altitude(x, y):
        return z0 + pente * x
    return altitude


def test_la_bande_encadre_le_terrain_et_donne_l_epaisseur():
    r = reseau_lineaire()
    res = cs.abscisse_developpee(r, depart="P1")
    brins = cs.profil_bande(res, terrain_plan(130.0), rayon=5.0, n=8)
    assert len(brins) == 1
    points = brins[0]
    assert len(points) == 3
    for x, zmin, zmed, zmax, zg in points:
        assert zmin == zmed == zmax == 130.0      # terrain plat
    ep = cs.epaisseurs(brins)[0]
    # 30 m de roche au-dessus de P1, 40 au-dessus de P3
    assert ep[0][1] == pytest.approx(30.0)
    assert ep[-1][1] == pytest.approx(40.0)


def test_la_largeur_de_bande_mesure_le_relief_autour():
    """Sur un versant, la bande s'ouvre : c'est l'indicateur de confiance."""
    r = reseau_lineaire()
    res = cs.abscisse_developpee(r, depart="P1")
    plat = cs.profil_bande(res, terrain_plan(130.0, 0.0), rayon=10.0)
    versant = cs.profil_bande(res, terrain_plan(130.0, 1.0), rayon=10.0)
    assert max(l for _, l in cs.largeur_bande(plat)[0]) == pytest.approx(0.0)
    # pente de 100 % sur un rayon de 10 m : 20 m d'amplitude
    assert max(l for _, l in cs.largeur_bande(versant)[0]) == pytest.approx(
        20.0, abs=0.1)


def test_le_profil_est_rendu_brin_par_brin():
    """Aux jonctions le sol saute : une polyligne continue serait un mensonge."""
    r = reseau_en_y()
    res = cs.abscisse_developpee(r, depart="P1")
    brins = cs.profil_bande(res, terrain_plan(130.0), rayon=0.0)
    assert len(brins) == len([b for b in res["brins"] if b]) == 2


def test_le_profil_survit_a_un_mnt_troue():
    def altitude(x, y):
        return None if x > 1015.0 else 130.0
    r = reseau_lineaire()
    res = cs.abscisse_developpee(r, depart="P1")
    brins = cs.profil_bande(res, altitude, rayon=0.0)
    assert len(brins[0]) == 2          # P3 est hors emprise, et c'est tout


def test_l_epaisseur_minimale_utilise_le_point_le_plus_bas():
    """Pour chercher où la voûte est la plus mince, c'est le minimum qui vaut,
    pas la médiane."""
    def altitude(x, y):
        return 110.0 if y > 2000.0 else 130.0
    r = reseau_lineaire()
    res = cs.abscisse_developpee(r, depart="P1")
    brins = cs.profil_bande(res, altitude, rayon=5.0, n=8)
    x, ep_med, ep_min = cs.epaisseurs(brins)[0][0]
    assert ep_min == pytest.approx(10.0)
    assert ep_med > ep_min


# ── projection ────────────────────────────────────────────────────────
def test_elevation_therion_azimut_zero_regarde_le_nord():
    """x = ΔX (est à droite), profondeur = ΔY (le nord s'éloigne)."""
    points = [(100.0, 200.0, 50.0), (110.0, 230.0, 40.0)]
    sortie = cs.elevation_therion(points, 0.0)
    assert sortie[0] == pytest.approx((0.0, 0.0, -30.0))
    assert sortie[1] == pytest.approx((10.0, -10.0, 0.0))


def test_elevation_therion_azimut_90_met_le_sud_a_droite():
    points = [(100.0, 200.0, 50.0), (100.0, 190.0, 50.0)]
    sortie = cs.elevation_therion(points, 90.0)
    # on regarde vers l'est : l'abscisse croît vers le sud
    assert sortie[1][0] == pytest.approx(10.0)


def test_elevation_therion_met_la_station_la_plus_haute_a_zero():
    points = [(0.0, 0.0, 10.0), (1.0, 0.0, 40.0)]
    sortie = cs.elevation_therion(points, 0.0)
    assert max(p[1] for p in sortie) == 0.0
    assert min(p[1] for p in sortie) == pytest.approx(-30.0)


def test_azimut_de_droite():
    assert cs.azimut_de_droite(0.0) == 90.0
    assert cs.azimut_de_droite(90.0) == 180.0
    assert cs.azimut_de_droite(300.0) == 30.0


def test_elevation_therion_accepte_une_origine_imposee():
    points = [(100.0, 200.0, 50.0)]
    sortie = cs.elevation_therion(points, 0.0, origine=(90.0, 210.0))
    assert sortie[0][0] == pytest.approx(10.0)
    assert sortie[0][2] == pytest.approx(-10.0)


def test_elevation_therion_sur_une_liste_vide():
    assert cs.elevation_therion([], 42.0) == []


# ── réorientation d'un dessin ─────────────────────────────────────────
def test_azimut_de_ligne():
    assert cs.azimut_de_ligne([(0.0, 0.0), (0.0, 10.0)]) == pytest.approx(0.0)
    assert cs.azimut_de_ligne([(0.0, 0.0), (10.0, 0.0)]) == pytest.approx(90.0)
    assert cs.azimut_de_ligne([(0.0, 0.0), (0.0, -5.0)]) == pytest.approx(180.0)
    assert cs.azimut_de_ligne([(0.0, 0.0), (-5.0, 0.0)]) == pytest.approx(270.0)
    # c'est l'azimut de la corde : une polyligne sinueuse garde sa direction
    assert cs.azimut_de_ligne(
        [(0.0, 0.0), (3.0, 8.0), (-2.0, 5.0), (10.0, 0.0)]) == pytest.approx(90.0)
    assert cs.azimut_de_ligne([(1.0, 1.0)]) is None
    assert cs.azimut_de_ligne([(1.0, 1.0), (1.0, 1.0)]) is None


def test_angle_pour_horizontale():
    """Tourner le dessin de r dans le sens horaire augmente les azimuts de r."""
    # une galerie plein nord doit tourner de 90° pour partir vers la droite
    assert cs.angle_pour_horizontale(
        [(0.0, 0.0), (0.0, 10.0)]) == pytest.approx(90.0)
    # une galerie déjà plein est ne bouge pas
    assert cs.angle_pour_horizontale(
        [(0.0, 0.0), (10.0, 0.0)]) == pytest.approx(0.0)
    # et vers la gauche, c'est un demi-tour de plus
    assert cs.angle_pour_horizontale(
        [(0.0, 0.0), (10.0, 0.0)], vers="gauche") == pytest.approx(180.0)


def test_la_rotation_couche_vraiment_la_ligne():
    """Le test qui compte : on calcule l'angle, on l'applique, on vérifie."""
    ligne = [(100.0, 200.0), (140.0, 260.0)]            # azimut ~33,7°
    angle = cs.angle_pour_horizontale(ligne)
    tourne = cs.transformer(ligne, angle, cs.centre_des_points(ligne))
    assert tourne[1][1] == pytest.approx(tourne[0][1], abs=1e-9)   # horizontale
    assert tourne[1][0] > tourne[0][0]                             # vers la droite
    # la longueur est conservée : une rotation n'est pas une déformation
    def longueur(p):
        return math.hypot(p[1][0] - p[0][0], p[1][1] - p[0][1])
    assert longueur(tourne) == pytest.approx(longueur(ligne))


def test_rotation_horaire_de_90_degres():
    # un point plein nord du centre part plein est
    tourne = cs.transformer([(0.0, 10.0)], 90.0, (0.0, 0.0))
    assert tourne[0] == pytest.approx((10.0, 0.0), abs=1e-9)


def test_le_miroir_horizontal_retourne_sans_deplacer():
    points = [(0.0, 0.0), (10.0, 5.0)]
    centre = cs.centre_des_points(points)
    assert centre == pytest.approx((5.0, 2.5))
    tourne = cs.transformer(points, 0.0, centre, miroir="horizontal")
    assert tourne[0] == pytest.approx((10.0, 0.0))
    assert tourne[1] == pytest.approx((0.0, 5.0))
    # le centre de l'emprise ne bouge pas : le dessin reste où il est
    assert cs.centre_des_points(tourne) == pytest.approx(centre)


def test_le_miroir_vertical_retourne_l_autre_sens():
    points = [(0.0, 0.0), (10.0, 5.0)]
    tourne = cs.transformer(points, 0.0, cs.centre_des_points(points),
                            miroir="vertical")
    assert tourne[0] == pytest.approx((0.0, 5.0))
    assert tourne[1] == pytest.approx((10.0, 0.0))


def test_le_miroir_precede_la_rotation():
    """L'ordre compte, et il est fixé : miroir d'abord, rotation ensuite."""
    points = [(2.0, 0.0)]
    a = cs.transformer(points, 90.0, (0.0, 0.0), miroir="horizontal")
    assert a[0] == pytest.approx((0.0, 2.0), abs=1e-9)


def test_nord_apres_rotation():
    assert cs.nord_apres_rotation(0.0) == 0.0
    assert cs.nord_apres_rotation(90.0) == 90.0
    assert cs.nord_apres_rotation(-30.0) == 330.0
    assert cs.nord_apres_rotation(370.0) == 10.0


def test_noms_convertis_par_therion():
    """Relevé dans un stations3d.dbf de Therion 6.2.0."""
    for nom, ecrit in (("01", "1"), ("1.10", "1.100000"), ("1.1", "1.100000"),
                       ("1.123456789", "1.123457"), ("1e3", "1000"),
                       ("007.50", "7.500000"), ("-5", "-5"), ("12_3", "12_3"),
                       ("2.0", "2"), ("inf", "inf"), ("5.", "5"),
                       ("1.0d", "1.0d"), ("A12", "A12")):
        assert cs.nom_exporte(nom) == ecrit
        assert cs.nom_exporte(ecrit) == ecrit
    assert cs.nom_abime("1.100000@gouffre") and not cs.nom_abime("1.10")


def test_trajets_principal_et_autres():
    """Le principal suit une seule galerie, jusqu'au plus loin en abscisse."""
    res = dict(depart="E", ruptures=[], instances=[
        dict(rang=k, station=n, x=x, z=z) for k, (n, x, z) in enumerate((
            ("E", 0, 100), ("A", 10, 95), ("B", 20, 90), ("C", 30, 60),
            ("D", 50, 55), ("F", 15, 80), ("G", 5, 70), ("X", 80, 40),
            ("Y", 95, 38)))])
    aretes = [(0, 1), (1, 2), (2, 3), (3, 4), (1, 5), (5, 6), (7, 8)]
    res["segments"] = [{"de": a, "vers": b} for a, b in aretes]
    res["brins"] = [[0, 1, 5, 6], [1, 2, 3, 4], [7, 8]]
    principal, autres = cs.trajets(res)
    # le morceau isolé, dessiné à côté, prolonge le principal
    assert principal == [[0, 1, 2, 3, 4], [7, 8]]
    assert autres == [[1, 5, 6]]
    # posé par-dessus, il passe avec les autres
    res["instances"][7]["x"], res["instances"][8]["x"] = 20, 35
    principal, autres = cs.trajets(res)
    assert principal == [[0, 1, 2, 3, 4]]
    assert autres == [[1, 5, 6], [7, 8]]
    assert cs.trajets(dict(depart=None, instances=[], segments=[],
                           brins=[], ruptures=[])) == ([], [])
