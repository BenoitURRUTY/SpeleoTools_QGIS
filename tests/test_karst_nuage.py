"""Tests de la lecture du nuage de points (hors QGIS).

    python3 -m pytest -q tests/test_karst_nuage.py

Même avertissement que pour le cœur raster : les scènes sont fabriquées. Elles
prouvent que le calcul fait ce qui est écrit — qu'un trou d'un mètre dans le
semis est vu, qu'un écho sous le sol est repéré, qu'une cuvette plus petite
que la maille existe encore — et rien de plus. Seul un secteur réel avec des
entrées connues peut dire si cela sert à trouver des cavités.

La scène de référence imite un levé aéroporté : lignes de vol régulières à
32 cm, soit 10 pts/m², ce que vise le LiDAR HD de l'IGN. C'est important : sur
un semis *aléatoire* de même densité, les amas et les clairières du hasard
fabriquent des trous d'un à trois mètres carrés qu'aucun critère géométrique
ne distingue d'une ouverture. La méthode suppose un semis régulier, et cette
hypothèse est rappelée dans la notice.
"""
import math
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import karst_nuage as kn

pytest.importorskip("scipy.spatial")


PAS = 0.32                      # 10 pts/m², LiDAR HD au sol découvert
COTE = 40.0                     # scène de 40 m de côté


def semis(pas=PAS, cote=COTE, gigue=0.25, pente=0.10, bruit=0.03, graine=3):
    """Semis sol régulier sur un versant, avec gigue et bruit altimétrique."""
    rng = np.random.default_rng(graine)
    gx, gy = np.meshgrid(np.arange(0.0, cote, pas), np.arange(0.0, cote, pas))
    x = (gx + rng.normal(0, gigue * pas, gx.shape)).ravel()
    y = (gy + rng.normal(0, gigue * pas, gy.shape)).ravel()
    z = 1000.0 + pente * x + rng.normal(0, bruit, x.size)
    return x, y, z


def percer(x, y, z, centre, rayon):
    """Retire les points sol d'un disque : une ouverture sans écho de sol."""
    garde = np.hypot(x - centre[0], y - centre[1]) > rayon
    return x[garde], y[garde], z[garde]


def creuser(x, y, z, centre, rayon, profondeur):
    """Creuse une cuvette conique dans le semis, sans retirer de point."""
    d = np.hypot(x - centre[0], y - centre[1])
    creux = np.clip(1.0 - d / float(rayon), 0.0, 1.0) * float(profondeur)
    return z - creux


# ── densité et résolution ─────────────────────────────────────────────
def test_densite_moyenne_retrouve_la_densite_du_semis():
    x, y, z = semis()
    assert 9.0 < kn.densite_moyenne(x, y) < 11.0


def test_densite_utile_ignore_les_cellules_de_bordure():
    """Une dalle dont la gigue déborde fabrique des cellules à trois points.

    Sans le filtre des cellules pleines, le quantile bas s'y accroche et
    annonce un semis vide là où il y a dix points au mètre carré.
    """
    x, y, z = semis()
    assert kn.densite_utile(x, y, taille_cellule=10.0) > 8.0


def test_densite_depuis_espacement_est_coherente():
    x, y, z = semis()
    tri = kn.tin(x, y)
    esp = kn.espacement_local(tri, x, y)
    d = kn.densite_depuis_espacement(esp)
    assert 7.0 < d < 13.0


def test_resolution_conseillee_suit_la_densite():
    # 10 pts/m² : on peut descendre bien sous le mètre
    assert 0.35 <= kn.resolution_conseillee(10.0) <= 0.55
    # 1 pt/m² (sous couvert dense) : le mètre est déjà optimiste
    assert kn.resolution_conseillee(1.0) >= 1.3
    # semis indigent : on bute sur la borne haute, sans prétendre mieux
    assert kn.resolution_conseillee(0.05, maxi=2.0) == 2.0
    # et la borne basse protège d'une grille plus fine que le levé
    assert kn.resolution_conseillee(1000.0, mini=0.2) == 0.2


def test_resolution_conseillee_est_decroissante():
    valeurs = [kn.resolution_conseillee(d) for d in (0.5, 1, 2, 5, 10, 20)]
    assert valeurs == sorted(valeurs, reverse=True)


# ── géométrie du TIN ──────────────────────────────────────────────────
def test_espacement_local_retrouve_le_pas_du_semis():
    x, y, z = semis()
    tri = kn.tin(x, y)
    esp = kn.espacement_local(tri, x, y)
    assert abs(float(np.median(esp)) - PAS) < 0.06


def test_espacement_local_ne_se_laisse_pas_gonfler_par_un_trou():
    """Le piège qui cache les trous : la lèvre voit ses voisins d'en face.

    Si l'on mesurait l'espacement par la médiane des distances aux voisins,
    les points de la lèvre afficheraient un semis deux fois plus lâche que la
    réalité ; le seuil de détection, qui est un multiple de l'espacement,
    monterait juste là où le trou se trouve, et le trou disparaîtrait.
    """
    x, y, z = semis()
    x, y, z = percer(x, y, z, (20.0, 20.0), 1.2)
    tri = kn.tin(x, y)
    esp = kn.espacement_local(tri, x, y)
    levre = np.hypot(x - 20.0, y - 20.0) < 1.6
    assert levre.sum() > 10
    assert float(np.median(esp[levre])) < 1.6 * PAS


def test_en_lambert_93_la_triangulation_tient_encore():
    """Le piège qui ne se voit pas sur une scène centrée sur zéro.

    En Lambert-93, un semis à 30 cm vit autour de 6 500 000 m : la précision
    relative tombe à 5·10⁻⁸, à la limite du double, et Qhull rend une
    triangulation dégénérée **sans rien signaler**. L'espacement local se
    fige alors à une valeur unique et plus aucun trou ne ressort. D'où le
    recentrage dans `tin()`, et ce test, qui rejoue la scène aux
    coordonnées réelles d'une dalle IGN en Savoie.
    """
    x, y, z = semis()
    x = x + 900000.0
    y = y + 6500000.0
    x, y, z = percer(x, y, z, (900030.0, 6500030.0), 1.2)
    tri = kn.tin(x, y)
    esp = kn.espacement_local(tri, x, y)
    # sans recentrage, tous les points partagent le même espacement
    assert len(np.unique(np.round(esp, 3))) > 20
    assert abs(float(np.median(esp)) - PAS) < 0.06
    res = kn.analyser_sol(x, y, z)
    assert len(res["trous"]) == 1
    t = res["trous"][0]
    assert abs(t["x"] - 900030.0) < 0.5 and abs(t["y"] - 6500030.0) < 0.5
    assert 2.0 < t["diametre_equivalent_m"] < 3.2


def test_le_mnt_depuis_tin_reste_cale_en_lambert_93():
    x, y, z = semis(cote=10.0, bruit=0.0)
    x = x + 900000.0
    y = y + 6500000.0
    tri = kn.tin(x, y)
    mnt, (x0, y0), taille = kn.mnt_depuis_tin(tri, z, 0.25)
    assert 899999.0 < x0 < 900001.0 and 6500009.0 < y0 < 6500011.0
    assert np.isfinite(mnt).mean() > 0.9
    # l'altitude interpolée doit valoir celle du plan, pas un NaN de décalage
    # z a été construit sur les coordonnées locales : 1000 + 0,1 × 5
    za = kn.altitude_tin(tri, z, np.array([900005.0]), np.array([6500005.0]))
    assert abs(float(za[0]) - 1000.5) < 0.05


def test_rayon_circonscrit_d_un_triangle_connu():
    tri = kn.tin([0.0, 1.0, 0.0, 1.0], [0.0, 0.0, 1.0, 1.0])
    r = kn.rayons_circonscrits(tri, [0.0, 1.0, 0.0, 1.0],
                               [0.0, 0.0, 1.0, 1.0])
    # un triangle rectangle isocèle de côtés 1 : rayon = hypoténuse / 2
    assert np.allclose(r, math.sqrt(2) / 2.0)


def test_obtus_reconnait_la_lame_de_couteau():
    x = [0.0, 1.0, 2.0, 1.0]
    y = [0.0, 0.02, 0.0, 1.0]
    tri = kn.tin(x, y)
    masque = kn.obtus(tri, x, y)
    rayons = kn.rayons_circonscrits(tri, x, y)
    # la lame de couteau (0,0)-(1,0.02)-(2,0) : rayon énorme, aucun vide
    lame = int(np.argmax(rayons))
    assert rayons[lame] > 5.0
    assert masque[lame]
    # un triangle franc, lui, n'est pas écarté par ce critère
    xe = [0.0, 1.0, 0.5]
    ye = [0.0, 0.0, math.sqrt(3) / 2.0]
    equilateral = kn.tin(xe, ye)
    assert not kn.obtus(equilateral, xe, ye).any()


def test_interieurs_exclut_le_pourtour():
    x, y, z = semis(cote=6.0)
    tri = kn.tin(x, y)
    interieurs = kn.interieurs(tri)
    assert interieurs.any() and not interieurs.all()


# ── trous du semis ────────────────────────────────────────────────────
def test_aucun_trou_sur_un_versant_intact():
    x, y, z = semis()
    res = kn.analyser_sol(x, y, z)
    assert res["trous"] == []


def test_un_trou_de_deux_metres_est_vu_et_mesure():
    x, y, z = semis()
    x, y, z = percer(x, y, z, (30.0, 30.0), 1.2)
    res = kn.analyser_sol(x, y, z)
    assert len(res["trous"]) == 1
    t = res["trous"][0]
    assert math.hypot(t["x"] - 30.0, t["y"] - 30.0) < 0.5
    # le diamètre mesuré encadre le vrai (2,4 m), à une maille près
    assert 2.0 < t["diametre_equivalent_m"] < 3.2
    assert t["circularite"] > 0.7
    assert t["denivele_levre_m"] < 0.6          # lèvre franche sur un versant


def test_un_trou_d_un_metre_est_vu_grace_a_l_hysteresis():
    """Sans l'extension par hystérésis, l'ouverture sort en miettes.

    Les triangles du bord du trou sont à cheval sur la lèvre et passent sous
    le seuil : seuls deux ou trois triangles centraux le dépassent, et leur
    surface ne fait pas celle d'un vide.
    """
    x, y, z = semis()
    x, y, z = percer(x, y, z, (20.0, 20.0), 0.6)
    tri = kn.tin(x, y)
    esp = kn.espacement_local(tri, x, y)
    graines = kn.triangles_de_vide(tri, x, y, espacement=esp)
    etendu = kn.etendre_vide(tri, x, y, graines, espacement=esp)
    assert etendu.sum() > graines.sum()
    trous_seuls = kn.mesurer_trous(tri, x, y, z,
                                   kn.grouper_triangles(tri, graines),
                                   surface_min=0.0)
    trous_etendus = kn.mesurer_trous(tri, x, y, z,
                                     kn.grouper_triangles(tri, etendu))
    # l'ouverture vraie fait π × 0,6² ≈ 1,13 m² : les graines seules n'en
    # rendent qu'une fraction, éclatée, que le seuil de surface écarterait ;
    # l'extension rend un trou unique de la bonne taille.
    assert sum(t["surface_m2"] for t in trous_seuls) < 0.8
    assert len(trous_etendus) == 1
    assert 1.0 < trous_etendus[0]["surface_m2"] < 2.5
    assert trous_etendus[0]["circularite"] > 0.6


def test_le_plancher_de_detection_est_annonce():
    """Un trou de 80 cm à 32 cm de pas n'est pas détectable, et c'est normal.

    Trois points en travers d'une ouverture ne font pas une forme. Le test
    fige cette limite pour qu'elle ne soit pas découverte sur le terrain.
    """
    x, y, z = semis()
    x, y, z = percer(x, y, z, (20.0, 20.0), 0.4)
    res = kn.analyser_sol(x, y, z)
    assert res["trous"] == []


def test_les_trous_ne_se_melangent_pas():
    x, y, z = semis()
    for centre in ((10.0, 10.0), (20.0, 25.0), (32.0, 12.0)):
        x, y, z = percer(x, y, z, centre, 1.0)
    res = kn.analyser_sol(x, y, z)
    assert len(res["trous"]) == 3
    centres = sorted((round(t["x"]), round(t["y"])) for t in res["trous"])
    assert centres == [(10, 10), (20, 25), (32, 12)]


def test_le_type_distingue_un_vide_profond_d_une_non_mesure():
    x, y, z = semis()
    x, y, z = percer(x, y, z, (30.0, 30.0), 1.2)
    # quelques échos au fond du puits, douze mètres sous la lèvre
    rng = np.random.default_rng(7)
    xe = 30.0 + rng.normal(0, 0.3, 12)
    ye = 30.0 + rng.normal(0, 0.3, 12)
    ze = np.full(12, 1000.0 + 0.10 * 30.0 - 12.0)
    res = kn.analyser_sol(np.r_[x], np.r_[y], np.r_[z],
                          x_tous=xe, y_tous=ye, z_tous=ze)
    t = res["trous"][0]
    assert t["n_echos"] >= 8
    assert t["profondeur_echo_m"] > 10.0
    assert t["type"] == "vide_profond"


def test_sans_echo_le_trou_reste_un_vide_net():
    x, y, z = semis()
    x, y, z = percer(x, y, z, (30.0, 30.0), 1.2)
    res = kn.analyser_sol(x, y, z, x_tous=np.array([0.5]),
                          y_tous=np.array([0.5]), z_tous=np.array([1000.0]))
    t = res["trous"][0]
    assert t["n_echos"] == 0
    assert t["type"] == "vide_net"


def test_une_levre_en_dents_de_scie_est_jugee_irreguliere():
    """Un bosquet laisse un trou de sol lui aussi, mais sa lèvre est hachée."""
    x, y, z = semis()
    rng = np.random.default_rng(11)
    pres = np.hypot(x - 15.0, y - 15.0) < 2.2
    z = z.copy()
    z[pres] += rng.normal(0, 1.5, int(pres.sum()))   # sol mal classé
    x, y, z = percer(x, y, z, (15.0, 15.0), 1.2)
    res = kn.analyser_sol(x, y, z)
    assert len(res["trous"]) == 1
    assert res["trous"][0]["type"] == "trou_irregulier"


def test_les_classes_sol_sont_ecartees_du_sondage():
    x, y, z = semis()
    x, y, z = percer(x, y, z, (30.0, 30.0), 1.2)
    tri = kn.tin(x, y)
    graines = kn.triangles_de_vide(tri, x, y)
    masque = kn.etendre_vide(tri, x, y, graines)
    mesures = kn.mesurer_trous(tri, x, y, z, kn.grouper_triangles(tri, masque))
    xe = np.array([30.0, 30.1]); ye = np.array([30.0, 30.1])
    ze = np.array([1000.0, 990.0]); cl = np.array([2, 1])
    mesures = kn.sonder_trous(tri, mesures, xe, ye, ze, classes=cl)
    # le point de classe sol est ignoré : un seul écho compte
    assert mesures[0]["n_echos"] == 1
    assert mesures[0]["z_echo_min"] == 990.0


# ── classification ────────────────────────────────────────────────────
def test_trier_classes_separe_sol_echos_et_faux():
    cl = np.array([2, 1, 5, 6, 9, 65, 66, 17])
    sol, echos, fausses = kn.trier_classes(cl)
    assert sol.tolist() == [True, False, False, False, False,
                            False, False, False]
    assert fausses.tolist() == [False, False, False, False, False,
                                True, True, False]
    # tout ce qui n'est ni sol ni inventé peut porter un écho de puits
    assert echos.tolist() == [False, True, True, True, True,
                              False, False, True]


def test_les_points_virtuels_ne_font_pas_un_fond_de_puits():
    """Classe 66 : des points **fabriqués** par l'IGN sur les plans d'eau et
    sous les ponts. S'ils comptaient comme échos, un trou de semis posé sur
    une vasque d'eau afficherait un fond inventé et sortirait en tête."""
    x, y, z = semis()
    x, y, z = percer(x, y, z, (30.0, 30.0), 1.2)
    res = kn.analyser_sol(
        x, y, z,
        x_tous=np.array([30.0, 30.1]), y_tous=np.array([30.0, 30.1]),
        z_tous=np.array([980.0, 980.0]), classes=np.array([66, 66]))
    t = res["trous"][0]
    assert t["n_echos"] == 0
    assert t["profondeur_echo_m"] == 0.0
    assert t["type"] == "vide_net"


def test_un_toit_est_reconnu_sans_la_bd_topo():
    """Un bâtiment laisse un trou de sol très convaincant : rond, lèvre
    franche. La classification du nuage suffit à l'écarter, sans couche
    extérieure ni millésime à tenir à jour."""
    x, y, z = semis()
    x, y, z = percer(x, y, z, (30.0, 30.0), 1.5)
    rng = np.random.default_rng(13)
    xt = 30.0 + rng.uniform(-1.2, 1.2, 40)
    yt = 30.0 + rng.uniform(-1.2, 1.2, 40)
    zt = 1000.0 + 0.10 * xt + 4.0          # un toit, quatre mètres plus haut
    res = kn.analyser_sol(x, y, z, x_tous=xt, y_tous=yt, z_tous=zt,
                          classes=np.full(40, 6))
    t = res["trous"][0]
    assert t["classe_masquante"] == 6
    assert t["part_masquante"] > 0.9
    assert t["type"] == "bati"


def test_un_plan_d_eau_est_reconnu_comme_tel():
    x, y, z = semis()
    x, y, z = percer(x, y, z, (15.0, 15.0), 2.5)
    rng = np.random.default_rng(17)
    xe = 15.0 + rng.uniform(-2.2, 2.2, 60)
    ye = 15.0 + rng.uniform(-2.2, 2.2, 60)
    ze = np.full(60, 1000.0 + 0.10 * 15.0 - 0.2)
    res = kn.analyser_sol(x, y, z, x_tous=xe, y_tous=ye, z_tous=ze,
                          classes=np.full(60, 9))
    assert res["trous"][0]["type"] == "eau"


def test_la_vegetation_n_explique_pas_un_trou():
    """Des échos de végétation dans un trou ne l'expliquent pas : sous un
    arbre, le laser atteint quand même le fond d'un puits."""
    x, y, z = semis()
    x, y, z = percer(x, y, z, (30.0, 30.0), 1.2)
    rng = np.random.default_rng(19)
    xv = 30.0 + rng.uniform(-1.0, 1.0, 30)
    yv = 30.0 + rng.uniform(-1.0, 1.0, 30)
    zv = 1000.0 + 0.10 * xv + rng.uniform(1.0, 8.0, 30)
    res = kn.analyser_sol(x, y, z, x_tous=xv, y_tous=yv, z_tous=zv,
                          classes=np.full(30, 5))
    t = res["trous"][0]
    assert t["part_masquante"] == 0.0
    assert t["type"] != "bati"


def test_un_rocher_classe_67_ne_devient_pas_un_batiment():
    """La spécification range « rochers et zones de ruptures de pente » en 67
    « divers - bâtis ». En faire une classe masquante reviendrait à effacer un
    lapiaz au motif qu'il ressemble à une cabane : le trou devient douteux,
    pas bâti."""
    x, y, z = semis()
    x, y, z = percer(x, y, z, (30.0, 30.0), 1.5)
    rng = np.random.default_rng(23)
    xr = 30.0 + rng.uniform(-1.2, 1.2, 30)
    yr = 30.0 + rng.uniform(-1.2, 1.2, 30)
    zr = 1000.0 + 0.10 * xr + rng.uniform(0.5, 2.0, 30)
    res = kn.analyser_sol(x, y, z, x_tous=xr, y_tous=yr, z_tous=zr,
                          classes=np.full(30, 67))
    t = res["trous"][0]
    assert t["part_masquante"] == 0.0
    assert t["part_douteuse"] > 0.9
    assert t["type"] == "trou_irregulier"


def test_points_fabriques_reconnait_un_point_virtuel_mal_classe():
    """Écho, intensité et temps GPS tous à zéro : aucune mesure réelle n'a ces
    trois valeurs à la fois, c'est la signature d'un point fabriqué."""
    classes = np.array([2, 2, 66, 2])
    intensite = np.array([120, 0, 0, 44])
    temps = np.array([1.0e5, 0.0, 0.0, 2.0e5])
    echos = np.array([1, 0, 0, 2])
    faux = kn.points_fabriques(classes, intensite, temps, echos)
    # le point 2 est déclaré virtuel, le point 1 est trahi par ses attributs
    assert faux.tolist() == [False, True, True, False]


def test_libelle_connait_les_classes_ign():
    assert kn.libelle(2) == "sol"
    assert kn.libelle(64) == "sursol pérenne"
    assert kn.libelle(66) == "points virtuels"
    assert kn.libelle(123) == "classe 123"


# ── minima locaux ─────────────────────────────────────────────────────
def test_un_minimum_sous_la_maille_est_trouve():
    """Une cuvette de 80 cm de large et 60 cm de creux.

    Aucun MNT à 1 m ne peut la montrer : elle tient dans une cellule. Le semis
    la porte pourtant, avec une dizaine de points.
    """
    x, y, z = semis()
    z = creuser(x, y, z, (25.0, 25.0), 0.4, 0.6)
    tri = kn.tin(x, y)
    idx, prof = kn.minima_locaux(tri, z, marge=0.15)
    assert idx.size >= 1
    d = np.hypot(x[idx] - 25.0, y[idx] - 25.0)
    assert d.min() < 0.5
    assert prof[int(np.argmin(d))] > 0.15


def test_le_bruit_seul_ne_fabrique_pas_de_minima():
    x, y, z = semis(bruit=0.03)
    tri = kn.tin(x, y)
    idx, _ = kn.minima_locaux(tri, z, marge=0.15)
    assert idx.size == 0


def test_la_marge_fixe_la_sensibilite():
    x, y, z = semis(bruit=0.05)
    tri = kn.tin(x, y)
    laches = kn.minima_locaux(tri, z, marge=0.05)[0].size
    serres = kn.minima_locaux(tri, z, marge=0.30)[0].size
    assert laches > serres


# ── surplombs ─────────────────────────────────────────────────────────
def test_altitude_tin_interpole_le_plan():
    x, y, z = semis(cote=10.0, bruit=0.0)
    tri = kn.tin(x, y)
    za = kn.altitude_tin(tri, z, np.array([5.0]), np.array([5.0]))
    assert abs(float(za[0]) - (1000.0 + 0.10 * 5.0)) < 0.05


def test_altitude_tin_rend_nan_hors_du_maillage():
    x, y, z = semis(cote=10.0)
    tri = kn.tin(x, y)
    za = kn.altitude_tin(tri, z, np.array([50.0]), np.array([50.0]))
    assert np.isnan(za[0])


def test_un_echo_sous_le_sol_est_repere():
    """Sous un porche, le dernier retour passe sous la ligne de sol.

    C'est la seule trace, dans un nuage aéroporté, d'un vide qu'un MNT ne peut
    pas représenter — un MNT étant une fonction de (x, y).
    """
    x, y, z = semis()
    tri = kn.tin(x, y)
    xa = np.array([12.0, 12.2, 12.4, 1.0])
    ya = np.array([20.0, 20.1, 20.2, 1.0])
    sol = 1000.0 + 0.10 * xa
    za = np.array([sol[0] - 2.0, sol[1] - 2.5, sol[2] - 1.2, sol[3] + 3.0])
    idx, ecarts = kn.echos_sous_le_sol(tri, z, xa, ya, za, ecart_min=0.5)
    assert sorted(idx.tolist()) == [0, 1, 2]
    assert ecarts.min() > 1.0
    assert ecarts.max() < 3.0


# ── MNT depuis le TIN ─────────────────────────────────────────────────
def test_mnt_depuis_tin_respecte_la_resolution_demandee():
    x, y, z = semis(cote=10.0)
    tri = kn.tin(x, y)
    mnt, (x0, y0), taille = kn.mnt_depuis_tin(tri, z, 0.25)
    assert taille == 0.25
    assert mnt.shape[0] >= 38 and mnt.shape[1] >= 38
    assert np.isfinite(mnt).mean() > 0.9


def test_mnt_depuis_tin_laisse_le_puits_vide():
    """Interpoler par-dessus un puits avant de chercher des puits n'a pas
    de sens : les triangles trop grands ne sont pas échantillonnés."""
    x, y, z = semis()
    x, y, z = percer(x, y, z, (20.0, 20.0), 1.2)
    tri = kn.tin(x, y)
    mnt, (x0, y0), taille = kn.mnt_depuis_tin(tri, z, 0.25, rayon_max=0.8,
                                              x=x, y=y)
    col = int((20.0 - x0) / taille)
    lig = int((y0 - 20.0) / taille)
    assert np.isnan(mnt[lig, col])
    assert np.isfinite(mnt[5, 5])


def test_le_mnt_fin_montre_ce_que_le_metre_efface():
    """La démonstration du module, en un test.

    Même scène, deux grilles. À 1 m, la cuvette de 80 cm de creux et d'un
    mètre de large tient dans une ou deux cellules : sa valeur survit — un
    MNT échantillonné depuis un TIN ne moyenne pas, il pique — mais sa
    *forme* a disparu, et `karst_core.limite_detection` demande trois pixels
    en travers du fond pour qu'une cuvette existe. À 25 cm, elle en occupe une
    dizaine et devient une dépression mesurable.

    C'est exactement là que se joue la détection des petites entrées : non pas
    « le mètre ne voit rien », mais « le mètre voit un pixel bas, qu'aucun
    critère de forme ne peut confirmer ni écarter ».
    """
    # terrain plat : seule la cuvette fait du relief, la comparaison entre
    # les deux grilles ne mesure donc qu'elle.
    x, y, z = semis(pente=0.0)
    z = creuser(x, y, z, (25.0, 25.0), 0.5, 0.8)
    tri = kn.tin(x, y)
    fin, (xf, yf), tf = kn.mnt_depuis_tin(tri, z, 0.25)
    gros, (xg, yg), tg = kn.mnt_depuis_tin(tri, z, 1.00)

    def cellules_creuses(mnt, x0, y0, taille, seuil=0.20, rayon_m=3.0):
        col = int((25.0 - x0) / taille)
        lig = int((y0 - 25.0) / taille)
        k = max(1, int(rayon_m / taille))
        fen = mnt[lig - k:lig + k + 1, col - k:col + k + 1]
        bord = np.r_[fen[0, :], fen[-1, :], fen[:, 0], fen[:, -1]]
        reference = float(np.nanmedian(bord))
        return int(np.count_nonzero(reference - fen > seuil))

    assert cellules_creuses(fin, xf, yf, tf) >= 5
    assert cellules_creuses(gros, xg, yg, tg) <= 2


# ── synthèse ──────────────────────────────────────────────────────────
def test_analyser_sol_rend_tout_d_un_coup():
    x, y, z = semis()
    z = creuser(x, y, z, (25.0, 25.0), 0.5, 0.8)
    x, y, z = percer(x, y, z, (30.0, 30.0), 1.2)
    res = kn.analyser_sol(x, y, z, marge_minima=0.15)
    assert res["espacement_median"] == pytest.approx(PAS, abs=0.06)
    assert res["resolution_conseillee"] < 0.8
    assert len(res["trous"]) == 1
    assert res["minima"].size >= 1
    assert res["tin"].simplices.shape[1] == 3


# ── version 1.8 : défauts relevés par l'audit ─────────────────────────
def test_un_gps_vide_ne_condamne_pas_le_nuage():
    """Beaucoup de fichiers n'ont ni temps GPS ni intensité."""
    zeros = np.zeros(4)
    assert not kn.points_fabriques(np.full(4, 2), None, zeros, None).any()
    assert not kn.points_fabriques(np.full(4, 2), zeros, zeros, zeros).any()
    vrais = kn.points_fabriques(np.full(4, 2), zeros, zeros,
                                np.array([1, 1, 0, 2]))
    assert vrais.tolist() == [False, False, True, False]


def test_un_puits_sous_un_arbre_reste_un_candidat():
    x, y, z = semis()
    x, y, z = percer(x, y, z, (30.0, 30.0), 1.2)
    rng = np.random.default_rng(5)
    xe, ye = 30.0 + rng.normal(0, 0.4, 20), 30.0 + rng.normal(0, 0.4, 20)
    res = kn.analyser_sol(x, y, z, x_tous=xe, y_tous=ye,
                          z_tous=np.full(20, 1012.0), classes=np.full(20, 5))
    t = res["trous"][0]
    assert t["n_echos"] > 0 and t["n_echos_bas"] == 0
    assert t["type"] == "vide_sous_couvert"


def test_trouver_triangles_rend_la_meme_chose_que_scipy():
    x, y, _z = semis()
    tri = kn.tin(x + 905000.0, y + 6460000.0)
    rng = np.random.default_rng(1)
    qx, qy = rng.uniform(-2, 42, 5000) + 905000, rng.uniform(-2, 42, 5000) + 6460000
    direct = tri.find_simplex(np.column_stack(kn._recentrer(tri, qx, qy)))
    trouve = kn.trouver_triangles(tri, qx, qy)
    assert ((direct < 0) == (trouve < 0)).all()
    assert (direct == trouve).mean() > 0.999
