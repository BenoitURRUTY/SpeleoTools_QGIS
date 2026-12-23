"""Tests du cœur de calcul de la prospection karstique (hors QGIS).

    python3 -m pytest -q tests/test_karst_core.py

Les scènes sont fabriquées : elles prouvent que le calcul fait ce qui est
écrit, pas qu'il serve à trouver des cavités. Cette preuve-là ne peut venir
que d'un secteur réel avec des entrées connues.
"""
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import karst_core as kc


def plan_incline(lignes=40, colonnes=40, pente=0.1, z0=1000.0):
    """Versant régulier, sans aucune cuvette."""
    j = np.arange(colonnes, dtype=float)
    return np.tile(z0 - pente * j, (lignes, 1))


def creuser_cone(mnt, centre, rayon, profondeur):
    """Creuse un cône inversé : profondeur au centre, nul au bord."""
    lignes, colonnes = mnt.shape
    ii, jj = np.mgrid[0:lignes, 0:colonnes]
    d = np.hypot(ii - centre[0], jj - centre[1])
    creux = np.clip(1.0 - d / float(rayon), 0.0, 1.0) * float(profondeur)
    return mnt - creux


# ── comblement ────────────────────────────────────────────────────────
def test_comblement_ne_touche_pas_un_versant_sans_cuvette():
    mnt = plan_incline()
    rempli = kc.remplir_depressions(mnt)
    assert np.allclose(rempli, mnt, atol=1e-9)
    assert kc.profondeur(mnt, rempli).max() < 1e-9


def test_comblement_remplit_jusqu_au_deversoir():
    mnt = plan_incline()
    mnt = creuser_cone(mnt, (20, 20), 6, 5.0)
    rempli = kc.remplir_depressions(mnt)
    prof = kc.profondeur(mnt, rempli)
    # le fond remonte au niveau du déversoir, le versant reste intact
    assert prof.max() > 4.0
    assert prof[0, 0] < 1e-9
    assert np.all(rempli >= mnt - 1e-9)


def test_comblement_respecte_les_trous_de_donnees():
    mnt = plan_incline()
    mnt = creuser_cone(mnt, (20, 20), 6, 5.0)
    mnt[5:8, 5:8] = np.nan
    rempli = kc.remplir_depressions(mnt)
    assert np.all(np.isnan(rempli[5:8, 5:8]))
    assert np.isfinite(rempli[20, 20])


def test_epsilon_donne_une_pente_dans_la_cuvette_comblee():
    mnt = plan_incline()
    mnt = creuser_cone(mnt, (20, 20), 6, 5.0)
    plat = kc.remplir_depressions(mnt, epsilon=0.0)
    penche = kc.remplir_depressions(mnt, epsilon=1e-3)
    assert np.ptp(plat[18:23, 18:23]) < 1e-9
    assert np.ptp(penche[18:23, 18:23]) > 0


# ── individualisation et mesures ──────────────────────────────────────
def _scene_deux_cuvettes():
    mnt = plan_incline(60, 60, pente=0.05)
    mnt = creuser_cone(mnt, (20, 20), 6, 6.0)      # creuse et étroite
    mnt = creuser_cone(mnt, (40, 40), 14, 2.5)     # large et molle
    return mnt


def test_deux_cuvettes_separees():
    mnt = _scene_deux_cuvettes()
    prof = kc.profondeur(mnt, kc.remplir_depressions(mnt))
    labels, gardees = kc.depressions(prof, profondeur_min=1.0, taille_pixel=1.0)
    assert len(gardees) == 2, gardees
    mesures = kc.mesurer_depressions(labels, gardees, prof, mnt)
    assert len(mesures) == 2


def test_le_seuil_de_profondeur_ecarte_la_cuvette_molle():
    mnt = _scene_deux_cuvettes()
    prof = kc.profondeur(mnt, kc.remplir_depressions(mnt))
    _labels, gardees = kc.depressions(prof, profondeur_min=3.0)
    assert len(gardees) == 1


def test_mesures_coherentes_avec_la_scene():
    mnt = _scene_deux_cuvettes()
    prof = kc.profondeur(mnt, kc.remplir_depressions(mnt))
    labels, gardees = kc.depressions(prof, profondeur_min=1.0)
    mesures = sorted(kc.mesurer_depressions(labels, gardees, prof, mnt),
                     key=lambda m: -m["profondeur_max_m"])
    creuse, molle = mesures
    assert creuse["profondeur_max_m"] > 4.5
    assert molle["profondeur_max_m"] < 3.0
    # la creuse est plus petite mais plus profonde : rapport p/d bien plus fort
    assert kc.rapport_profondeur_diametre(creuse) > \
        3 * kc.rapport_profondeur_diametre(molle)
    # un cône est compact : circularité élevée, allongement proche de 1
    assert creuse["circularite"] > 0.6, creuse["circularite"]
    assert creuse["allongement"] < 1.3, creuse["allongement"]
    assert creuse["volume_m3"] > 0
    assert creuse["altitude_deversoir_m"] > creuse["altitude_fond_m"]


def test_allongement_detecte_une_cuvette_etiree():
    mnt = plan_incline(60, 60, pente=0.0, z0=1000.0)
    mnt[28:32, 10:50] -= 4.0                      # tranchée 4 × 40
    prof = kc.profondeur(mnt, kc.remplir_depressions(mnt))
    labels, gardees = kc.depressions(prof, profondeur_min=1.0)
    mesure = kc.mesurer_depressions(labels, gardees, prof, mnt)[0]
    assert mesure["allongement"] > 5.0, mesure["allongement"]
    assert mesure["circularite"] < 0.5
    assert 80.0 < mesure["azimut_grand_axe"] < 100.0   # est-ouest


def test_une_cuvette_ouverte_sur_le_bord_n_est_pas_une_depression():
    """Si l'eau peut sortir par le bord du MNT, ce n'est pas une cuvette
    fermée : le comblement ne la remplit pas, et rien ne la signale."""
    mnt = plan_incline(40, 40, pente=0.0)
    mnt[0:3, 20:23] -= 3.0                         # ouverte sur le bord nord
    prof = kc.profondeur(mnt, kc.remplir_depressions(mnt))
    assert prof.max() < 1e-9
    _l, gardees = kc.depressions(prof, profondeur_min=1.0, exclure_bord=False)
    assert gardees == []


def test_cuvette_voisine_d_un_trou_de_donnees_ecartee():
    """Une cuvette qui touche un trou n'est de toute façon pas comblée ;
    celle qui en est proche est comblée mais douteuse, et c'est la marge
    qui l'écarte."""
    mnt = plan_incline(40, 40, pente=0.0)
    mnt[18:22, 18:22] -= 3.0                       # vraie cuvette, loin de tout
    mnt[10:14, 10:14] -= 3.0                       # cuvette à 3 pixels du trou
    mnt[10:14, 16:19] = np.nan
    prof = kc.profondeur(mnt, kc.remplir_depressions(mnt))
    trous = np.isnan(mnt)
    _l, sans_marge = kc.depressions(prof, profondeur_min=1.0,
                                    exclure_bord=False)
    _l, avec_marge = kc.depressions(prof, profondeur_min=1.0,
                                    exclure_bord=True, trous=trous,
                                    marge_bord=3)
    assert len(sans_marge) == 2, sans_marge
    assert len(avec_marge) == 1, avec_marge


def test_surface_minimale_filtre():
    mnt = plan_incline(40, 40, pente=0.0)
    mnt[18:22, 18:22] -= 3.0
    prof = kc.profondeur(mnt, kc.remplir_depressions(mnt))
    _l, grandes = kc.depressions(prof, profondeur_min=1.0, surface_min_m2=100.0)
    assert grandes == []
    _l, petites = kc.depressions(prof, profondeur_min=1.0, surface_min_m2=4.0)
    assert len(petites) == 1


def test_taille_pixel_prise_en_compte():
    mnt = plan_incline(40, 40, pente=0.0)
    mnt[18:22, 18:22] -= 3.0
    prof = kc.profondeur(mnt, kc.remplir_depressions(mnt))
    labels, gardees = kc.depressions(prof, profondeur_min=1.0, taille_pixel=5.0)
    mesure = kc.mesurer_depressions(labels, gardees, prof, mnt, taille_pixel=5.0)[0]
    assert abs(mesure["surface_m2"] - 16 * 25.0) < 1e-6
    assert mesure["volume_m3"] > 16 * 25.0         # 3 m de creux sur 400 m²


# ── écoulement ────────────────────────────────────────────────────────
def test_d8_suit_la_pente():
    mnt = plan_incline(10, 10, pente=1.0)          # descend vers l'est
    receveurs = kc.directions_d8(mnt)
    i, j = 5, 5
    cible = receveurs[i * 10 + j]
    assert cible >= 0
    assert cible % 10 == j + 1                     # voisin est


def test_accumulation_croit_vers_l_aval():
    mnt = plan_incline(20, 20, pente=1.0)
    receveurs = kc.directions_d8(mnt)
    acc = kc.accumulation(receveurs, mnt.shape)
    assert acc[10, 15] > acc[10, 5]
    assert acc.min() >= 1.0


def _scene_perte():
    """Un vallon qui descend vers une cuvette fermée : une perte."""
    mnt = np.zeros((40, 40), dtype=float)
    ii, jj = np.mgrid[0:40, 0:40]
    mnt = 1000.0 - 0.5 * jj + 0.3 * np.abs(ii - 20)   # vallon d'axe est-ouest
    mnt = creuser_cone(mnt, (20, 30), 5, 8.0)         # cuvette au bout
    return mnt


def test_bassin_versant_d_une_perte():
    mnt = _scene_perte()
    rempli = kc.remplir_depressions(mnt, epsilon=1e-4)
    prof = kc.profondeur(mnt, kc.remplir_depressions(mnt))
    labels, gardees = kc.depressions(prof, profondeur_min=1.0)
    assert gardees
    receveurs = kc.directions_d8(rempli)
    debuts, indices = kc.donneurs(receveurs, mnt.size)
    graines = np.where((labels == gardees[0]).ravel())[0]
    bassin = kc.bassin_versant(debuts, indices, graines)
    # tout l'amont du vallon draine vers la cuvette
    assert len(bassin) > 200, len(bassin)
    amont = 20 * 40 + 5                            # point du vallon, à l'ouest
    assert amont in bassin


def test_bassin_effectif_plus_petit_que_topographique():
    """Une cuvette amont prélève sa part : le bassin effectif de la perte
    aval est plus petit que son bassin topographique."""
    mnt = _scene_perte()
    mnt = creuser_cone(mnt, (20, 12), 4, 5.0)      # cuvette intermédiaire
    rempli = kc.remplir_depressions(mnt, epsilon=1e-4)
    prof = kc.profondeur(mnt, kc.remplir_depressions(mnt))
    labels, gardees = kc.depressions(prof, profondeur_min=1.0)
    assert len(gardees) == 2
    mesures = kc.mesurer_depressions(labels, gardees, prof, mnt)
    aval = max(mesures, key=lambda m: m["colonne_centre"])
    amont = min(mesures, key=lambda m: m["colonne_centre"])

    receveurs = kc.directions_d8(rempli)
    debuts, indices = kc.donneurs(receveurs, mnt.size)
    graines = np.where((labels == aval["etiquette"]).ravel())[0]
    bloquees = np.where((labels == amont["etiquette"]).ravel())[0]
    topographique = kc.bassin_versant(debuts, indices, graines)
    effectif = kc.bassin_versant(debuts, indices, graines, bloquees=bloquees)
    assert len(effectif) < len(topographique)
    assert len(topographique) - len(effectif) > 20


def test_accumulation_bloquante_absorbe():
    mnt = plan_incline(20, 20, pente=1.0)
    receveurs = kc.directions_d8(mnt)
    bloquantes = np.zeros(mnt.shape, dtype=bool)
    bloquantes[:, 10] = True                       # un barrage absorbant
    libre = kc.accumulation(receveurs, mnt.shape)
    acc = kc.accumulation(receveurs, mnt.shape, bloquantes=bloquantes)
    # sans barrage, la cellule reçoit tout son amont ; avec, seulement ce qui
    # naît entre le barrage et elle
    assert libre[10, 15] == 16.0
    assert acc[10, 15] == 5.0


# ── profils, typage, note ─────────────────────────────────────────────
def test_profil_defaut_valide_et_relu(tmp_path):
    profil = kc.profil_defaut()
    chemin = str(tmp_path / "profil.json")
    kc.ecrire_profil(profil, chemin)
    relu = kc.lire_profil(chemin)
    assert relu["nom"] == profil["nom"]
    assert kc.valider_profil(relu)


def test_profil_invalide_dit_ce_qui_manque():
    import pytest
    with pytest.raises(ValueError) as erreur:
        kc.valider_profil({"nom": "x", "cible": "y", "detection": {}})
    assert "criteres" in str(erreur.value)
    with pytest.raises(ValueError) as erreur:
        kc.valider_profil({"nom": "x", "cible": "y", "detection": {},
                           "criteres": [{"variable": "a", "forme": "zigzag",
                                         "poids": 1}]})
    assert "zigzag" in str(erreur.value)


def test_domaine_de_validite_avertit():
    profil = kc.profil_defaut()
    assert kc.domaine_respecte(profil, 1.0) == []
    avertissements = kc.domaine_respecte(profil, 5.0)
    assert avertissements and "5.0 m" in avertissements[0]


def test_limite_de_detection():
    limite = kc.limite_detection(5.0, erreur_verticale=0.5)
    assert abs(limite["diametre_min_m"] - 15.0) < 1e-9
    assert abs(limite["profondeur_min_m"] - 1.5) < 1e-9
    assert "5.0 m de pixel" in limite["texte"]


def test_typage_gouffre_doline_uvala():
    profil = kc.profil_defaut()
    gouffre = dict(surface_m2=50.0, diametre_equiv_m=8.0, profondeur_max_m=6.0,
                   circularite=0.8, pente_interne_deg=60.0)
    doline = dict(surface_m2=2000.0, diametre_equiv_m=50.0, profondeur_max_m=4.0,
                  circularite=0.6, pente_interne_deg=15.0)
    uvala = dict(surface_m2=50000.0, diametre_equiv_m=250.0, profondeur_max_m=10.0,
                 circularite=0.5, pente_interne_deg=12.0)
    assert kc.typer(gouffre, profil) == "gouffre"
    assert kc.typer(doline, profil) == "doline"
    assert kc.typer(uvala, profil) == "uvala"


def test_note_entre_0_et_1_et_detail_explique():
    profil = kc.profil_defaut()
    mesure = dict(profondeur_max_m=8.0, diametre_equiv_m=10.0, surface_m2=80.0,
                  circularite=0.7, pente_interne_deg=45.0)
    resultat = kc.noter(mesure, profil, variables={"bassin_effectif_m2": 50000.0})
    assert 0.0 <= resultat["note"] <= 1.0
    assert resultat["note"] > 0.5
    noms = {d["variable"] for d in resultat["detail"]}
    assert "profondeur_max_m" in noms and "bassin_effectif_m2" in noms
    assert kc.raisons_courtes(resultat)


def test_une_cuvette_molle_note_moins_qu_un_gouffre():
    profil = kc.profil_defaut()
    gouffre = dict(profondeur_max_m=9.0, diametre_equiv_m=9.0, surface_m2=64.0,
                   circularite=0.75, pente_interne_deg=55.0)
    molle = dict(profondeur_max_m=1.2, diametre_equiv_m=60.0, surface_m2=2800.0,
                 circularite=0.4, pente_interne_deg=8.0)
    assert kc.noter(gouffre, profil)["note"] > kc.noter(molle, profil)["note"]


def test_variables_manquantes_signalees_et_non_penalisantes():
    profil = kc.profil_defaut()
    mesure = dict(profondeur_max_m=8.0, diametre_equiv_m=10.0, surface_m2=80.0,
                  circularite=0.7, pente_interne_deg=45.0)
    sans_bv = kc.noter(mesure, profil)
    avec_bv = kc.noter(mesure, profil, variables={"bassin_effectif_m2": 0.0})
    assert "bassin_effectif_m2" in sans_bv["manquantes"]
    # un bassin absent n'est pas un bassin nul : la note ne doit pas s'effondrer
    assert sans_bv["note"] > avec_bv["note"]


def test_formes_de_critere():
    rampe = {"variable": "v", "forme": "rampe", "x0": 0.0, "x1": 10.0, "poids": 1}
    assert kc._note_critere(-5, rampe) == 0.0
    assert kc._note_critere(5, rampe) == 0.5
    assert kc._note_critere(50, rampe) == 1.0
    inverse = dict(rampe, forme="rampe_inverse")
    assert kc._note_critere(0, inverse) == 1.0
    assert kc._note_critere(50, inverse) == 0.0
    fenetre = {"variable": "v", "forme": "fenetre", "x0": 0.0, "x1": 10.0,
               "x2": 20.0, "x3": 30.0, "poids": 1}
    assert kc._note_critere(15, fenetre) == 1.0
    assert kc._note_critere(5, fenetre) == 0.5
    assert kc._note_critere(35, fenetre) == 0.0


def test_etiquetage_des_bassins_en_une_passe():
    """Deux cuvettes sur le même vallon : l'amont prélève, l'aval reçoit le
    reste. Chaque cellule appartient à une seule cuvette."""
    mnt = _scene_perte()
    mnt = creuser_cone(mnt, (20, 12), 4, 5.0)
    rempli = kc.remplir_depressions(mnt, epsilon=1e-4)
    prof = kc.profondeur(mnt, kc.remplir_depressions(mnt))
    labels, gardees = kc.depressions(prof, profondeur_min=1.0)
    assert len(gardees) == 2

    absorbantes = np.where(np.isin(labels, gardees), labels, 0)
    receveurs = kc.directions_d8(rempli)
    bassins = kc.etiqueter_bassins(receveurs, absorbantes, mnt.shape)

    mesures = kc.mesurer_depressions(labels, gardees, prof, mnt)
    amont = min(mesures, key=lambda m: m["colonne_centre"])["etiquette"]
    aval = max(mesures, key=lambda m: m["colonne_centre"])["etiquette"]
    assert (bassins == amont).sum() > 0 and (bassins == aval).sum() > 0
    # une cellule du vallon à l'ouest de la cuvette amont lui revient
    assert bassins[20, 5] == amont
    # et une cellule entre les deux cuvettes revient à l'aval
    assert bassins[20, 20] == aval
    # les deux bassins ne se recouvrent pas
    assert not np.any((bassins == amont) & (bassins == aval))


def test_bassin_effectif_coherent_avec_le_parcours_amont():
    mnt = _scene_perte()
    rempli = kc.remplir_depressions(mnt, epsilon=1e-4)
    prof = kc.profondeur(mnt, kc.remplir_depressions(mnt))
    labels, gardees = kc.depressions(prof, profondeur_min=1.0)
    receveurs = kc.directions_d8(rempli)
    absorbantes = np.where(np.isin(labels, gardees), labels, 0)
    bassins = kc.etiqueter_bassins(receveurs, absorbantes, mnt.shape)
    debuts, indices = kc.donneurs(receveurs, mnt.size)
    graines = np.where((labels == gardees[0]).ravel())[0]
    par_parcours = kc.bassin_versant(debuts, indices, graines)
    # les deux méthodes doivent donner le même bassin, à la cuvette près
    par_etiquette = set(np.where((bassins == gardees[0]).ravel())[0])
    assert par_etiquette.issubset(par_parcours)
    assert len(par_parcours) - len(par_etiquette) < 5


def par_file_de_priorite(mnt, epsilon):
    """Montée des eaux de Barnes et al. (2014), lente mais sans détour : elle
    sert de juge au comblement par balayages."""
    import heapq
    z = np.array(mnt, dtype=float)
    n, m = z.shape
    trous = np.isnan(z)
    rempli, vu, tas = z.copy(), trous.copy(), []
    for i in range(n):
        for j in range(m):
            bord = i in (0, n - 1) or j in (0, m - 1) or \
                trous[max(0, i - 1):i + 2, max(0, j - 1):j + 2].any()
            if bord and not vu[i, j]:
                vu[i, j] = True
                heapq.heappush(tas, (z[i, j], i, j))
    while tas:
        zc, i, j = heapq.heappop(tas)
        for di, dj in kc.VOISINS_8:
            a, b = i + di, j + dj
            if 0 <= a < n and 0 <= b < m and not vu[a, b]:
                vu[a, b] = True
                rempli[a, b] = max(z[a, b], zc + epsilon)
                heapq.heappush(tas, (rempli[a, b], a, b))
    return rempli


def test_comblement_identique_a_la_file_de_priorite():
    hasard = np.random.default_rng(3)
    bruit = hasard.random((70, 90)) * 10
    troue = bruit.copy()
    troue[20:26, 30:50] = np.nan
    canal = np.full((41, 41), 100.0)            # un serpentin, le pire cas
    for i in range(1, 40, 2):
        canal[i, 1:40] = 50 - i * 0.1
        canal[i + 1, 39 if (i // 2) % 2 else 1] = 50 - i * 0.1
    for mnt in (bruit, troue, canal):
        for epsilon in (0.0, 1e-3):
            np.testing.assert_array_equal(
                kc.remplir_depressions(mnt, epsilon=epsilon),
                par_file_de_priorite(mnt, epsilon))


def test_bassins_identiques_au_suivi_pas_a_pas():
    mnt = np.random.default_rng(5).random((40, 50)) + \
        np.arange(50)[None, :] * 0.05
    receveurs = kc.directions_d8(kc.remplir_depressions(mnt, epsilon=1e-4))
    absorbantes = np.zeros(mnt.size, dtype=int)
    absorbantes[[333, 1200, 1201]] = [1, 2, 2]
    attendu = []
    for i in range(mnt.size):
        while not absorbantes[i] and receveurs[i] >= 0:
            i = receveurs[i]
        attendu.append(absorbantes[i])
    obtenu = kc.etiqueter_bassins(receveurs, absorbantes, mnt.shape)
    assert obtenu.ravel().tolist() == attendu


def test_marche_de_falaise_et_puits():
    """Le même creux de 4 m² et 20 m, dans un pré puis dans une paroi."""
    profil = kc.profil_defaut()
    types = []
    for pente in (0.3, 4.0):
        mnt = plan_incline(60, 60, pente=pente, z0=2000.0)
        mnt[30:32, 30:32] = mnt[28:34, 28:34].min() - 20.0
        prof = kc.profondeur(mnt, kc.remplir_depressions(mnt))
        labels, gardees = kc.depressions(prof, profondeur_min=0.5,
                                         surface_min_m2=4.0)
        mesure, = kc.mesurer_depressions(labels, gardees, prof, mnt)
        assert mesure["surface_m2"] == 4.0
        assert abs(mesure["inclinaison_deg"]
                   - math.degrees(math.atan(pente))) < 3.0
        types.append(kc.typer(mesure, profil))
    assert types == ["gouffre", "falaise"]
