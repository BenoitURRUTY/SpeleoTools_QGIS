"""Tests du cœur de calcul de la coupe géologique (hors QGIS).

    python3 -m pytest -q tests/test_coupe_geol_core.py
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import coupe_geol_core as cg


def close(a, b, tol=1e-6):
    return abs(a - b) <= tol


# ── pendage apparent ──────────────────────────────────────────────────
def test_pendage_apparent_coupe_dans_le_pendage():
    # plan plongeant de 30° vers l'est, coupe ouest → est : vrai pendage
    assert close(cg.apparent_dip(30, 90, 90), -30.0, 1e-9)
    assert close(cg.apparent_slope(30, 90, 90), -math.tan(math.radians(30)), 1e-9)


def test_pendage_apparent_coupe_inverse():
    # même plan, coupe est → ouest : l'interface monte
    assert close(cg.apparent_dip(30, 90, 270), 30.0, 1e-9)


def test_pendage_apparent_coupe_dans_la_direction():
    # coupe parallèle à la direction du plan : interface horizontale
    assert close(cg.apparent_dip(45, 90, 0), 0.0, 1e-9)
    assert close(cg.apparent_dip(45, 90, 180), 0.0, 1e-9)


def test_pendage_apparent_oblique():
    # tan(apparent) = tan(reel) * cos(beta)
    attendu = math.degrees(math.atan(math.tan(math.radians(40)) * math.cos(math.radians(60))))
    assert close(abs(cg.apparent_dip(40, 90, 30)), attendu, 1e-9)


def test_slope_to_dip_reciproque():
    pente = cg.apparent_slope(35, 90, 90)
    dip, az = cg.slope_to_dip(pente, 90)
    assert close(dip, 35.0, 1e-6) and close(az, 90.0, 1e-6)


def test_azimut():
    assert close(cg.azimuth((0, 0), (0, 1)), 0.0)
    assert close(cg.azimuth((0, 0), (1, 0)), 90.0)
    assert close(cg.azimuth((0, 0), (0, -1)), 180.0)


# ── ajustement de plan ────────────────────────────────────────────────
def _points_sur_plan(dip, az, n=40, rayon=300.0, bruit=0.0, seed=0):
    """Points répartis dans un disque, posés sur un plan de pendage donné."""
    import numpy as np
    rng = np.random.default_rng(seed)
    pente = math.tan(math.radians(dip))
    ux, uy = math.sin(math.radians(az)), math.cos(math.radians(az))
    pts = []
    for _ in range(n):
        r = rayon * math.sqrt(rng.random())
        a = 2 * math.pi * rng.random()
        x, y = r * math.cos(a), r * math.sin(a)
        z = 1000.0 - pente * (x * ux + y * uy) + rng.normal(0, bruit)
        pts.append((x, y, z))
    return pts


def test_ajustement_plan_exact():
    res = cg.fit_plane(_points_sur_plan(25, 135))
    assert close(res["dip"], 25.0, 1e-6)
    assert close(res["dip_azimuth"], 135.0, 1e-6)
    assert res["rms"] < 1e-9 and res["fiable"]


def test_ajustement_plan_avec_bruit():
    res = cg.fit_plane(_points_sur_plan(40, 20, n=200, bruit=1.0, seed=3))
    assert abs(res["dip"] - 40.0) < 1.0
    assert abs(res["dip_azimuth"] - 20.0) < 2.0
    assert 0.5 < res["rms"] < 2.0


def test_ajustement_plan_contact_rectiligne():
    # points alignés : une infinité de plans les contiennent
    pts = [(t, 2 * t, 1000 - 0.3 * t) for t in range(0, 200, 10)]
    res = cg.fit_plane(pts)
    assert not res["fiable"] and "infinité" in res["raison"]


def test_ajustement_plan_contact_horizontal():
    pts = _points_sur_plan(1.0, 90, n=60)
    res = cg.fit_plane(pts)
    assert not res["fiable"] and "horizontal" in res["raison"]


def test_ajustement_plan_trop_peu_de_points():
    assert cg.fit_plane([(0, 0, 0), (1, 1, 1)]) is None


# ── interfaces ────────────────────────────────────────────────────────
def test_interface_plane():
    pts = cg.planar_interface(100.0, 900.0, -0.5, 0.0, 400.0, 500.0)
    xs = [p[0] for p in pts]
    assert close(min(xs), 0.0, 1.0) and close(max(xs), 400.0, 1.0)
    for x, z in pts:
        assert close(z, 900.0 - 0.5 * (x - 100.0), 1e-6)


def test_interface_plane_rognee_en_bas():
    pts = cg.planar_interface(0.0, 1000.0, -2.0, 0.0, 1000.0, 900.0)
    assert all(z >= 900.0 - 1e-6 for _, z in pts)
    assert max(x for x, _ in pts) < 60.0        # coupée dès 50 m


def test_busk_restitue_un_cercle():
    # deux points d'un cercle, avec les tangentes du cercle : la courbe doit
    # rester sur ce cercle
    cx, cz, r = 500.0, 1200.0, 400.0
    pts_ctrl = []
    for ang in (math.radians(230), math.radians(310)):
        x, z = cx + r * math.cos(ang), cz + r * math.sin(ang)
        pente = -math.cos(ang) / math.sin(ang)          # tangente au cercle
        pts_ctrl.append((x, z, pente))
    courbe = cg.busk_curve(pts_ctrl, 0.0, 1000.0, 0.0)
    milieu = [p for p in courbe if pts_ctrl[0][0] < p[0] < pts_ctrl[1][0]]
    assert milieu
    for x, z in milieu:
        assert abs(math.hypot(x - cx, z - cz) - r) < 1.0


def test_busk_passe_par_les_points_de_controle():
    ctrl = [(100.0, 950.0, 0.3), (400.0, 900.0, -0.4)]
    courbe = cg.busk_curve(ctrl, 0.0, 600.0, 0.0)
    for x0, z0, _ in ctrl:
        d = min(math.hypot(x - x0, z - z0) for x, z in courbe)
        assert d < 1.0, d


def test_busk_pendages_egaux_donne_une_droite():
    ctrl = [(100.0, 900.0, -0.5), (300.0, 800.0, -0.5)]
    courbe = cg.busk_curve(ctrl, 0.0, 400.0, 0.0)
    for x, z in courbe:
        assert close(z, 900.0 - 0.5 * (x - 100.0), 1e-6)


def test_busk_un_seul_point_equivaut_au_plan():
    a = cg.busk_curve([(50.0, 900.0, -0.2)], 0.0, 200.0, 0.0)
    b = cg.planar_interface(50.0, 900.0, -0.2, 0.0, 200.0, 0.0)
    assert a[0] == b[0] and a[-1] == b[-1]


def test_busk_anticlinal_ferme_vers_le_haut():
    # pendages opposés, plongeant de part et d'autre : charnière au-dessus
    ctrl = [(100.0, 900.0, 0.5), (300.0, 900.0, -0.5)]
    courbe = cg.busk_curve(ctrl, 0.0, 400.0, 0.0)
    sommet = max(z for x, z in courbe if 100.0 <= x <= 300.0)
    assert sommet > 900.0


# ── failles ───────────────────────────────────────────────────────────
def test_faille_decoupe_et_decale():
    interface = [(x, 1000.0) for x in range(0, 401, 10)]
    faille = dict(x0=200.0, z0=1000.0, pente=-10.0, rejet=-50.0, sens="droite")
    morceaux = cg.apply_fault(interface, faille)
    assert len(morceaux) == 2
    gauche, droite = morceaux
    assert all(close(z, 1000.0) for _, z in gauche)
    assert all(close(z, 950.0) for _, z in droite)      # compartiment abaissé
    assert max(x for x, _ in gauche) <= 200.0
    assert min(x for x, _ in droite) >= 200.0


def test_faille_inverse_redouble_la_serie():
    # rejet positif sur le compartiment droit : la série y remonte
    interface = [(x, 800.0) for x in range(0, 401, 10)]
    faille = dict(x0=200.0, z0=1000.0, pente=2.0, rejet=120.0, sens="droite")
    g, d = cg.apply_fault(interface, faille)
    assert close(d[0][1], 920.0) and close(g[0][1], 800.0)


def test_faille_sans_rejet_coupe_seulement():
    interface = [(x, 1000.0 - 0.2 * x) for x in range(0, 401, 10)]
    faille = dict(x0=200.0, z0=900.0, pente=-5.0, rejet=80.0, sens="droite")
    morceaux = cg.apply_fault(interface, faille, cut_only=True)
    assert len(morceaux) == 2
    assert all(close(z, 1000.0 - 0.2 * x, 1e-9) for m in morceaux for x, z in m)


def test_trace_de_faille():
    pts = cg.fault_line(100.0, 1000.0, -1.0, 500.0, 1000.0)
    assert close(pts[0][0], 100.0) and close(pts[0][1], 1000.0)
    assert close(pts[1][0], 600.0) and close(pts[1][1], 500.0)


# ── bandes de couleur (carte raster ou WMS) ───────────────────────────
def test_bandes_de_couleur():
    echantillons = ([(float(x), (250, 240, 120)) for x in range(0, 100, 10)] +
                    [(float(x), (120, 180, 250)) for x in range(100, 200, 10)])
    bandes = cg.color_bands(echantillons)
    assert len(bandes) == 2
    assert bandes[0]["x_debut"] == 0.0 and bandes[0]["x_fin"] == 90.0
    assert bandes[1]["couleur"] == cg.color_key((120, 180, 250))


def test_bandes_tolerance_au_bruit_jpeg():
    echantillons = [(float(x), (250 - (x % 3), 240, 120 + (x % 4))) for x in range(0, 100, 10)]
    assert len(cg.color_bands(echantillons, quantize=16)) == 1


def test_bandes_courtes_fusionnees():
    # un trait de contact noir de 2 m entre deux formations
    echantillons = ([(float(x), (250, 240, 120)) for x in range(0, 100, 2)] +
                    [(100.0, (0, 0, 0)), (102.0, (0, 0, 0))] +
                    [(float(x), (120, 180, 250)) for x in range(104, 200, 2)])
    bandes = cg.color_bands(echantillons, min_length=10.0)
    assert len(bandes) == 2


# ── profil ────────────────────────────────────────────────────────────
def test_distances_le_long_du_trace():
    ligne = [(0.0, 0.0), (100.0, 0.0), (100.0, 50.0)]
    assert cg.cumulative_lengths(ligne) == [0.0, 100.0, 150.0]
    (x, y), az = cg.point_at_distance(ligne, 120.0)
    assert close(x, 100.0) and close(y, 20.0) and close(az, 0.0)
    assert close(cg.distance_of_point(ligne, (100.0, 10.0)), 110.0)
    assert cg.distance_of_point(ligne, (500.0, 500.0), tolerance=10.0) is None


def test_quantification_bornee_a_255():
    # 120 / 16 = 7,5 → arrondi au pair le plus proche (8) → 128
    assert cg.color_key((250, 240, 120), 16) == (255, 240, 128)
    assert all(0 <= c <= 255 for c in cg.color_key((255, 255, 255), 32))


# ── rognage par la topographie ────────────────────────────────────────
def test_rognage_sous_la_topographie():
    topo = [(x, 1000.0) for x in range(0, 401, 10)]
    courbe = [(x, 900.0 + x) for x in range(0, 401, 10)]      # traverse à x = 100
    morceaux = cg.clip_below_topography(courbe, topo)
    assert len(morceaux) == 1
    assert max(z for _, z in morceaux[0]) <= 1000.0 + 1e-6
    assert close(max(x for x, _ in morceaux[0]), 100.0, 0.01)


def test_rognage_deux_troncons():
    # relief en creux : l'interface ressort au milieu puis replonge
    topo = [(float(x), 1000.0 if x < 150 or x > 250 else 800.0) for x in range(0, 401, 10)]
    courbe = [(float(x), 900.0) for x in range(0, 401, 10)]
    morceaux = cg.clip_below_topography(courbe, topo)
    assert len(morceaux) == 2, len(morceaux)
    assert max(x for x, _ in morceaux[0]) <= 160.0
    assert min(x for x, _ in morceaux[1]) >= 240.0


def test_rognage_entierement_sous_terre():
    topo = [(float(x), 1000.0) for x in range(0, 401, 10)]
    courbe = [(float(x), 500.0) for x in range(0, 401, 10)]
    assert len(cg.clip_below_topography(courbe, topo)) == 1


def test_altitude_du_profil():
    topo = [(0.0, 1000.0), (100.0, 900.0)]
    assert close(cg.z_topo(topo, 50.0), 950.0)
    assert close(cg.z_topo(topo, -10.0), 1000.0)
    assert close(cg.z_topo(topo, 500.0), 900.0)


# ── projection d'objets 3D ────────────────────────────────────────────
TRACE_EO = [(0.0, 0.0), (1000.0, 0.0)]          # ouest → est


def test_projection_point_ecart_signe():
    # à gauche du sens de parcours (au nord d'un tracé vers l'est) : négatif
    s, ecart = cg.project_on_trace(TRACE_EO, (300.0, 50.0))
    assert close(s, 300.0, 1e-9) and close(ecart, -50.0, 1e-9)
    s, ecart = cg.project_on_trace(TRACE_EO, (300.0, -50.0))
    assert close(s, 300.0, 1e-9) and close(ecart, 50.0, 1e-9)


def test_projection_points_3d_couloir():
    pts = [(100.0, 0.0, 800.0),        # sur le tracé
           (400.0, 80.0, 750.0),       # dans le couloir
           (700.0, 300.0, 700.0)]      # hors du couloir
    out = cg.project_3d_points(pts, TRACE_EO, demi_largeur=100.0)
    assert [o["i"] for o in out] == [0, 1]
    assert close(out[1]["x"], 400.0, 1e-9) and close(out[1]["z"], 750.0)
    assert close(abs(out[1]["ecart"]), 80.0, 1e-9)


def test_projection_points_3d_sans_limite():
    pts = [(700.0, 3000.0, 700.0)]
    assert len(cg.project_3d_points(pts, TRACE_EO, demi_largeur=None)) == 1


def test_projection_galerie_coupee_en_troncons():
    # galerie qui s'éloigne du tracé au milieu puis revient
    galerie = [(100.0, 10.0, 800.0), (300.0, 10.0, 790.0),
               (500.0, 400.0, 780.0),
               (700.0, 10.0, 770.0), (900.0, 10.0, 760.0)]
    morceaux = cg.project_3d_polyline(galerie, TRACE_EO, demi_largeur=100.0, pas=5.0)
    assert len(morceaux) == 2, len(morceaux)
    for m in morceaux:
        assert all(abs(e) <= 100.0 + 1e-6 for _x, _z, e in m)
    assert morceaux[0][0][0] < 150.0 and morceaux[-1][-1][0] > 850.0
    # l'altitude est conservée telle quelle : c'est une projection, pas un drapage
    assert close(morceaux[0][0][1], 800.0, 1e-6)


def test_projection_galerie_entierement_dans_le_couloir():
    galerie = [(100.0, 5.0, 800.0), (900.0, -5.0, 700.0)]
    morceaux = cg.project_3d_polyline(galerie, TRACE_EO, demi_largeur=50.0, pas=10.0)
    assert len(morceaux) == 1
    assert close(morceaux[0][-1][1], 700.0, 1e-6)


def test_projection_abscisse_sur_tracé_coudé():
    # tracé en L : un point au large du coude se projette sur le coude
    trace = [(0.0, 0.0), (500.0, 0.0), (500.0, 500.0)]
    s, ecart = cg.project_on_trace(trace, (600.0, 100.0))
    assert close(s, 600.0, 1.0) or close(s, 500.0 + 100.0, 1.0)
    assert abs(ecart) > 0


# ── courbes parallèles ────────────────────────────────────────────────
def test_parallele_droite():
    droite = [(float(x), 1000.0 - 0.5 * x) for x in range(0, 1001, 10)]
    morceaux = cg.parallel_curve(droite, -200.0)
    assert len(morceaux) == 1
    courbe = morceaux[0]
    assert len(courbe) == len(droite)
    # distance perpendiculaire constante
    for (x0, z0), (x1, z1) in zip(droite, courbe):
        d = cg.thickness_between(x0, z0, x1, z1, -0.5)
        assert close(d, 200.0, 1e-6)
    # décalage négatif = vers le bas
    assert courbe[0][1] < droite[0][1]


def test_parallele_arc_sens_du_decalage():
    # arc de cercle de rayon 300, parcouru dans le sens des x croissants
    import numpy as np
    angles = np.linspace(math.radians(150), math.radians(30), 200)
    arc = [(300.0 * math.cos(a), 300.0 * math.sin(a)) for a in angles]
    dehors = cg.parallel_curve(arc, 100.0)[0]
    dedans = cg.parallel_curve(arc, -100.0)[0]
    r_dehors = [math.hypot(x, z) for x, z in dehors]
    r_dedans = [math.hypot(x, z) for x, z in dedans]
    assert all(close(r, 400.0, 1.0) for r in r_dehors)
    assert all(close(r, 200.0, 1.0) for r in r_dedans)


def test_parallele_se_referme_au_centre_de_courbure():
    import numpy as np
    angles = np.linspace(math.radians(150), math.radians(30), 200)
    arc = [(300.0 * math.cos(a), 300.0 * math.sin(a)) for a in angles]
    # décalage égal au rayon : le pli se referme, rien ne subsiste
    assert cg.parallel_curve(arc, -300.0) == []
    assert cg.parallel_curve(arc, -450.0) == []
    # de l'autre côté, aucune limite : la parallèle existe toujours
    assert len(cg.parallel_curve(arc, 900.0)[0]) > 100


def test_parallele_pli_coffre_troncons():
    # charnière serrée au milieu d'un synclinal : la parallèle profonde
    # perd la zone de charnière et se scinde
    gauche = [(float(x), 1000.0 - 0.8 * x) for x in range(0, 401, 5)]
    droite = [(float(x), 1000.0 - 0.8 * 800.0 + 0.8 * (x - 400.0))
              for x in range(405, 801, 5)]
    pli = gauche + droite
    profond = cg.parallel_curve(pli, -150.0)
    assert len(profond) == 2, len(profond)
    assert cg.parallel_curve(pli, -5.0)[0]


def test_rayons_de_courbure_signes():
    import numpy as np
    angles = np.linspace(math.radians(150), math.radians(30), 50)
    arc = [(300.0 * math.cos(a), 300.0 * math.sin(a)) for a in angles]
    rayons = [r for r in cg.curvature_radii(arc) if r is not None]
    assert all(close(abs(r), 300.0, 2.0) for r in rayons)
    assert all(r < 0 for r in rayons)       # centre sous la courbe (à droite)
    droite = [(float(x), 2.0 * x) for x in range(0, 100, 10)]
    assert all(r is None for r in cg.curvature_radii(droite))


# ── colonne stratigraphique ───────────────────────────────────────────
def test_niveaux_de_colonne():
    assert cg.column_levels([100.0, 250.0, 50.0]) == [0.0, 100.0, 350.0, 400.0]
    assert cg.column_levels([]) == [0.0]


def test_indice_de_limite():
    colonne = ["Tithonique", "Kimméridgien", "Oxfordien", "Callovien"]
    assert cg.boundary_index(colonne, "Tithonique", "Kimméridgien") == 1
    assert cg.boundary_index(colonne, "Oxfordien", "Kimméridgien") == 2
    # série incomplète : la limite est rattachée au sommet du terme le plus bas
    assert cg.boundary_index(colonne, "Tithonique", "Callovien") == 3
    assert cg.boundary_index(colonne, "Tithonique", "Molasse") is None


def test_epaisseur_entre_deux_contacts():
    # deux contacts à 30° d'un même côté, 200 m d'écart horizontal
    pente = -math.tan(math.radians(30))
    z_a, z_b = 1000.0, 1000.0
    e = cg.thickness_between(0.0, z_a, 200.0, z_b, pente)
    assert close(e, 200.0 * math.sin(math.radians(30)), 1e-6)
    # contacts strictement parallèles : épaisseur nulle
    assert close(cg.thickness_between(0.0, 1000.0, 200.0, 1000.0 + 200.0 * pente,
                                      pente), 0.0, 1e-9)


# ── chevauchements ────────────────────────────────────────────────────
def test_compartiment_superieur_selon_le_pendage():
    assert cg.hanging_wall_side(-0.5) == 1.0       # faille plongeant à l'est
    assert cg.hanging_wall_side(0.5) == -1.0       # faille plongeant à l'ouest


def test_vecteur_de_chevauchement_remonte_le_plan():
    # faille plongeant vers l'est (pente < 0) : le toit (est) part vers l'ouest
    dx, dz = cg.fault_slip_vector(-1.0, 100.0)
    assert dx < 0 and dz > 0
    assert close(math.hypot(dx, dz), 100.0, 1e-9)
    # faille plongeant vers l'ouest : le toit (ouest) part vers l'est
    dx, dz = cg.fault_slip_vector(1.0, 100.0)
    assert dx > 0 and dz > 0


def test_chevauchement_redouble_la_serie():
    # interface horizontale à 500 m, chevauchement plongeant à 30° vers l'est
    courbe = [(float(x), 500.0) for x in range(0, 1001, 10)]
    pente = -math.tan(math.radians(30))
    faille = dict(x0=500.0, z0=500.0, pente=pente, mode="chevauchement",
                  deplacement=400.0)
    morceaux = cg.apply_fault(courbe, faille)
    assert len(morceaux) == 2
    ouest, est = morceaux
    assert close(ouest[0][1], 500.0, 1e-9)              # mur : inchangé
    # le toit est remonté le long du plan : plus haut et décalé vers l'ouest
    assert est[0][1] > 500.0
    assert est[0][0] < 500.0 or est[-1][0] < 1000.0
    # recouvrement : le toit vient au-dessus du mur, la série est redoublée
    x_est = [x for x, _ in est]
    assert min(x_est) < 500.0


def test_faille_verticale_inchangee():
    courbe = [(float(x), 500.0) for x in range(0, 1001, 10)]
    faille = dict(x0=500.0, z0=500.0, pente=-10.0, rejet=-100.0, sens="droite")
    morceaux = cg.apply_fault(courbe, faille)
    assert len(morceaux) == 2
    assert close(morceaux[0][0][1], 500.0) and close(morceaux[1][0][1], 400.0)


def test_prolongement_par_les_tangentes():
    courbe = [(300.0, 900.0), (400.0, 850.0), (500.0, 800.0)]
    out = cg.extend_curve(courbe, 0.0, 1000.0)
    assert close(out[0][0], 0.0) and close(out[0][1], 1050.0, 1e-6)
    assert close(out[-1][0], 1000.0) and close(out[-1][1], 550.0, 1e-6)
    # une courbe qui touche déjà les bords n'est pas modifiée
    assert cg.extend_curve(courbe, 300.0, 500.0) == [tuple(p) for p in courbe]


# ── ordre stratigraphique par tri topologique ─────────────────────────
def test_ordre_serie_simple():
    votes = {("C", "B"): 3, ("B", "A"): 2}
    assert cg.order_formations(["A", "B", "C"], votes) == ["C", "B", "A"]


def test_ordre_pli_votes_repetes():
    # un pli : chaque contact est recoupé deux fois, les votes s'accumulent
    votes = {("C", "B"): 4, ("B", "A"): 4, ("C", "A"): 1}
    assert cg.order_formations(["B", "A", "C"], votes) == ["C", "B", "A"]


def test_ordre_vote_contradictoire_rompu():
    # un contact anormal vote à l'envers, mais moins souvent : il cède
    votes = {("C", "B"): 3, ("B", "A"): 3, ("A", "C"): 1}
    assert cg.order_formations(["A", "B", "C"], votes) == ["C", "B", "A"]


def test_ordre_sans_vote_utilise_la_cle():
    ordre = cg.order_formations(["A", "B"], {}, cle={"A": 2.0, "B": 1.0})
    assert ordre == ["B", "A"]


# ── palette de secours ────────────────────────────────────────────────
def test_palette_couleurs_distinctes():
    noms = ["Molasse", "Fontanil", "Narbonne", "Urgonien", "Hauterivien"]
    palette = cg.palette_formations(noms)
    assert set(palette) == set(noms)
    assert all(c.startswith("#") and len(c) == 7 for c in palette.values())
    assert len(set(palette.values())) == len(noms)


def test_palette_stable_et_voisins_contrastes():
    noms = ["A", "B", "C", "D"]
    assert cg.palette_formations(noms) == cg.palette_formations(noms)

    def rvb(c):
        return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))

    palette = cg.palette_formations(noms)
    for a, b in zip(noms[:-1], noms[1:]):
        ca, cb = rvb(palette[a]), rvb(palette[b])
        assert sum(abs(x - y) for x, y in zip(ca, cb)) > 60, (a, b, ca, cb)


# ── canevas SVG ───────────────────────────────────────────────────────
def _donnees_canevas():
    return dict(nom="Coupe A-A'", x_min=0.0, x_max=2000.0, z_min=500.0,
                z_max=1200.0,
                topo=[(float(x), 900.0 + 0.05 * x) for x in range(0, 2001, 50)],
                bandes=[dict(x_debut=0.0, x_fin=900.0, formation="Urgonien", z=950.0),
                        dict(x_debut=900.0, x_fin=2000.0, formation="Marnes", z=980.0)],
                contacts=[dict(nom="Marnes / Urgonien", x=900.0, z=945.0,
                               pente=-0.4, pendage_apparent=-21.8)],
                failles=[dict(nom="F1", trace=[(1400.0, 1150.0), (1500.0, 500.0)],
                              source="defaut")],
                cavites=[dict(morceaux=[[(200.0, 850.0), (500.0, 800.0)]])],
                points=[dict(nom="Entrée", x=200.0, z=850.0)],
                orientation_gauche="O", orientation_droite="E")


def test_canevas_svg_valide_et_calque():
    import xml.etree.ElementTree as ET
    svg = cg.svg_canevas(_donnees_canevas())
    racine = ET.fromstring(svg)
    ink = "{http://www.inkscape.org/namespaces/inkscape}"
    calques = [g.get(ink + "label") for g in racine
               if g.tag.endswith("}g") and g.get(ink + "groupmode") == "layer"]
    assert calques == ["cadre", "descriptions", "topographie", "formations",
                       "contacts", "failles", "projections", "habillage",
                       "legende", "interpretation"]
    # le calque d'interprétation est vide : il est là pour dessiner dedans
    vide = [g for g in racine if g.get("id") == "interpretation"][0]
    assert len(list(vide)) == 0


def test_canevas_svg_ne_contient_que_l_observe():
    svg = cg.svg_canevas(_donnees_canevas())
    assert "Marnes / Urgonien" in svg and "Entrée" in svg and "F1" in svg
    # aucune interface descendue en profondeur, aucun remplissage de formation
    assert "<polygon" not in svg
    assert "faille-incertaine" in svg          # pendage inconnu → trait tireté


def test_canevas_svg_echelle_et_dimensions():
    donnees = _donnees_canevas()
    svg = cg.svg_canevas(donnees, echelle=5000, exageration=1.0, marge_mm=10.0)
    # 2000 m au 1:5000 = 400 mm, plus deux marges
    assert 'width="420.000mm"' in svg
    assert "1:5000" in svg
    assert cg.echelle_ronde(2000.0, 400.0) == 5000
    assert cg.echelle_ronde(12000.0, 400.0) == 50000


def test_pente_entre_deux_points():
    assert close(cg.slope_between((0.0, 100.0), (100.0, 50.0)), -0.5)
    assert cg.slope_between((10.0, 0.0), (10.0, 90.0)) is None


def test_canevas_bandeau_de_description():
    donnees = _donnees_canevas()
    donnees["annotations"] = [
        dict(x=450.0, lignes=["Urgonien", "Calcaires bioclastiques",
                              "Pendage 35° vers 090° (E)", "Apparent −28°"]),
        dict(x=1450.0, lignes=["Marnes", "Marnes bleues à ammonites"]),
    ]
    svg = cg.svg_canevas(donnees)
    assert "Calcaires bioclastiques" in svg and "Apparent −28°" in svg
    assert 'class="rappel"' in svg          # trait tireté vers l'affleurement
    assert 'class="description-titre"' in svg
    # le bandeau pousse le cadre vers le bas : la page grandit d'autant
    sans = cg.svg_canevas(_donnees_canevas())

    def hauteur(texte):
        return float(texte.split('height="', 1)[1].split("mm", 1)[0])

    assert hauteur(svg) > hauteur(sans) + 10.0


def test_canevas_bandeau_empile_les_blocs_qui_se_chevauchent():
    donnees = _donnees_canevas()
    # deux blocs larges côte à côte : ils ne peuvent pas tenir sur une ligne
    donnees["annotations"] = [
        dict(x=900.0, lignes=["A", "Une description assez longue pour gêner"]),
        dict(x=950.0, lignes=["B", "Une autre description tout aussi longue"]),
    ]
    svg = cg.svg_canevas(donnees)
    ys = [float(bout.split('y="', 1)[1].split('"', 1)[0])
          for bout in svg.split('<text class="description-titre"')[1:]]
    assert len(ys) == 2 and abs(ys[0] - ys[1]) > 3.0, ys


def test_canevas_vignette_de_style():
    donnees = _donnees_canevas()
    png = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJ"
           "AAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
    donnees["annotations"] = [
        dict(x=450.0, lignes=["n4U", "Calcaires urgoniens"], vignette=png),
        dict(x=1450.0, lignes=["n3", "Marnes"], couleur="#B8C98A"),
    ]
    svg = cg.svg_canevas(donnees)
    assert "<image class=\"vignette\"" in svg and png in svg
    assert "<rect class=\"vignette\"" in svg and "#B8C98A" in svg
    # le texte est décalé pour laisser la place à la vignette
    x_titres = [float(bout.split('x="', 1)[1].split('"', 1)[0])
                for bout in svg.split('<text class="description-titre"')[1:]]
    x_traits = [float(bout.split('x1="', 1)[1].split('"', 1)[0])
                for bout in svg.split('<line class="rappel"')[1:]]
    assert all(xt > xr + 6.0 for xt, xr in zip(x_titres, x_traits)), (x_titres, x_traits)


def test_canevas_legende_en_pied_de_page():
    donnees = _donnees_canevas()
    donnees["legende"] = [
        dict(code="tK(5)", lignes=["Cargneules de la Zone briançonnaise"],
             couleur="#D9B38C"),
        dict(code="csC(4)", lignes=["Calcschistes gris, marbres impurs"],
             couleur="#9FB98A"),
    ]
    svg = cg.svg_canevas(donnees)
    assert "Cargneules de la Zone briançonnaise" in svg
    assert 'inkscape:label="legende"' in svg

    def hauteur(texte):
        return float(texte.split('height="', 1)[1].split("mm", 1)[0])

    assert hauteur(svg) > hauteur(cg.svg_canevas(_donnees_canevas())) + 5.0
