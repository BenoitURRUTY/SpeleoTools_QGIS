# -*- coding: utf-8 -*-
"""Coupe géologique : la série qui passe par tous les contacts, l'ordre des
couches, et les corrections gardées. Sans QGIS."""
import json
import math
import os
import sys

import numpy as np
import pytest

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(ICI), ICI]
import coupe_geol_champ as ch
import coupe_geol_core as cg
import coupe_geol_etat as ce
from coupe_inventee import EPAISSEURS, LIMITES, STRUCTURES

def lever(T, sol, L):
    """Ce que montrerait la carte : contacts, pendages, bandes."""
    def formation(x, z):
        return np.clip(np.searchsorted(LIMITES, T(x, z), side="right") - 1,
                       0, 5)
    X = np.arange(50, L, 5.0)
    F = formation(X, sol(X))
    contacts, pentes, bandes, debut = [], [], [], 0
    for i in range(1, len(X)):
        if F[i] != F[i - 1]:
            x = (X[i] + X[i - 1]) / 2
            z = sol(x)
            g = np.array([T(x + 1, z) - T(x - 1, z), T(x, z + 1) - T(x, z - 1)])
            contacts.append((x, z, int(max(F[i], F[i - 1]))))
            pentes.append((x, z, *(g / np.hypot(*g)), ch.SOUPLESSE["mesure"]))
            bandes.append((int(F[i - 1]), [(a, sol(a)) for a in X[debut:i:4]]))
            debut = i
    bandes.append((int(F[-1]), [(a, sol(a)) for a in X[debut::4]]))
    return contacts, pentes, bandes, formation


def lire(champ, N, x, z):
    K = sorted(N)
    j = np.searchsorted([N[k] for k in K], champ(x, z), side="right")
    return np.clip(np.array([K[0] - 1] + K)[j], 0, 5)


@pytest.mark.parametrize("nom", sorted(STRUCTURES))
def test_la_coupe_retrouve_la_structure(nom):
    T, sol, L, erreur = STRUCTURES[nom]
    contacts, pentes, bandes, formation = lever(T, sol, L)
    champ, N = ch.ajuster(contacts, pentes, EPAISSEURS, bandes)
    assert not ch.desordres(N)
    X = np.arange(50, L, 10.0)
    # en surface, la carte et rien d'autre
    assert np.mean(lire(champ, N, X, sol(X)) != formation(X, sol(X))) < .005
    # chaque contact, et son pendage
    for (x, z, k), p in zip(contacts, pentes):
        assert abs(champ.ecart(x, z, N[k])) < 2.0
        assert abs(math.degrees(math.atan(champ.pente(x, z))
                                - math.atan(-p[2] / p[3]))) < 1.0
    XX, ZZ = np.meshgrid(X[::4], np.arange(-600, 1700, 25.0))
    la = (ZZ < sol(XX) - 5) & (ZZ > sol(XX) - 500)
    faux = lire(champ, N, XX, ZZ) != formation(XX, ZZ)
    assert faux[la].mean() < erreur


def test_epaisseurs_imposees_et_inconnues():
    T, sol, L, _e = STRUCTURES["monoclinal"]
    contacts, pentes, bandes, _f = lever(T, sol, L)
    _c, N = ch.ajuster(contacts, pentes, [0] * 6, bandes)
    # rien ne les donne, sauf les contacts eux-mêmes
    assert set(N) == {k for _x, _z, k in contacts}
    assert abs(N[3] - N[2] - 180) < 6
    _c, N = ch.ajuster(contacts, pentes, EPAISSEURS, bandes)
    assert abs(N[5] - N[4] - 400) < 1e-6           # sous les affleurements
    _c, N = ch.ajuster(contacts, pentes, [300, 250, 200, 350, 400, 0], bandes,
                       saisies=[2])
    assert abs(N[3] - N[2] - 200) < 1e-6


def test_un_contact_un_pendage_donne_un_plan():
    c, N = ch.ajuster([(100., 50., 1)], [(100., 50., *ch.gradient(-.5), 2e-4)],
                      [0, 0], [])
    assert abs(c(300., -50.) - N[1]) < 1e-6 and abs(c.pente(0., 0.) + .5) < 1e-6
    assert ch.ajuster([], [], [0, 0], []) == (None, {})


def test_contact_sans_pendage_et_points_confondus():
    c, N = ch.ajuster([(0., 0., 1), (1000., 100., 1), (1000., 100., 1)], [],
                      [0, 0], [])
    assert abs(c(1000., 100.) - N[1]) < 1.0


def test_serie_renversee():
    # la plus ancienne à droite d'un versant qui monte à droite : elle est
    # au-dessus, si le pendage est faible
    assert ch.sens_de_la_serie(0.0, .5, 1, 0) == 1.0
    assert ch.sens_de_la_serie(0.0, .5, 0, 1) == -1.0
    # couche parallèle au sol : on ne peut rien dire
    assert ch.sens_de_la_serie(.5, .5, 0, 1) == 1.0


# ── ordre des couches ───────────────────────────────────────────────────

def test_au_dessus_se_juge_par_rapport_au_terrain():
    # couches horizontales, versant qui monte à droite : la droite est dessus
    assert cg.upper_side(0.0, .58)[0] == 1.0
    assert cg.upper_side(0.0, -.58)[0] == -1.0
    # terrain plat : c'est le côté vers lequel la couche plonge
    assert cg.upper_side(-.5, 0.0)[0] == 1.0
    # couche plus raide que le versant, vers l'amont
    assert cg.upper_side(1.2, .58)[0] == -1.0
    assert cg.upper_side(.3, .3)[1] < 1e-9


# ── raccords, failles, pendages ─────────────────────────────────────────

@pytest.mark.parametrize("a, b", [
    ((0, 0, -.36), (1000, 0, .36)), ((0, 0, -.36), (1000, 100, .36)),
    ((0, 0, -.36), (1000, 0, 1.0)), ((0, 0, -.36), (1000, -200, 1.0)),
    ((0, 0, .2), (1000, 300, .2)), ((0, 0, .5), (800, -100, -.9))])
def test_busk_respecte_les_deux_pendages(a, b):
    P = cg._busk_segment(a, b, 1.0)
    assert np.allclose(P[0], a[:2]) and np.allclose(P[-1], b[:2])

    def angle(p, q):
        return math.degrees(math.atan2(q[1] - p[1], q[0] - p[0]))
    assert abs(angle(P[0], P[1]) - math.degrees(math.atan(a[2]))) < .5
    assert abs(angle(P[-2], P[-1]) - math.degrees(math.atan(b[2]))) < .5
    # sans cassure au milieu
    A = [angle(p, q) for p, q in zip(P, P[1:])]
    assert max(abs(p - q) for p, q in zip(A, A[1:])) < 1.0


def test_un_contact_observe_reste_a_sa_place():
    faille = dict(x0=500., z0=0., pente=1e6, mode="vertical", rejet=-100.,
                  sens="droite")
    courbe = cg.planar_interface(700, 0, -.36, 0, 1000, -500, 500)
    # observé à droite, du côté qui bouge : c'est la gauche qui remonte
    g, d = cg.apply_fault(courbe, faille, ancre=(700., 0.))
    assert abs(cg.z_topo(d, 700)) < 2
    assert abs(cg.z_topo(g, 300) - (.36 * 400 + 100)) < 2
    # observé à gauche : la droite descend
    g, d = cg.apply_fault(courbe, faille, ancre=(300., 144.))
    assert abs(cg.z_topo(g, 300) - 144) < 2
    assert abs(cg.z_topo(d, 700) + 100) < 2


def test_incliner_garde_la_direction():
    # coupe est-ouest, couche qui plonge au sud-est
    p, a = cg.dip_from_apparent(-math.tan(math.radians(20)), 135., 90.)
    assert abs(a - 135) < 1e-9
    assert abs(cg.apparent_dip(p, a, 90.) + 20) < 1e-9
    # on la bascule de l'autre côté
    p, a = cg.dip_from_apparent(math.tan(math.radians(20)), 135., 90.)
    assert abs(a - 315) < 1e-9
    assert abs(cg.apparent_dip(p, a, 90.) - 20) < 1e-9
    # couche presque dans la direction de la coupe : on repart de la coupe
    p, a = cg.dip_from_apparent(-1.0, 178., 90.)
    assert abs(p - 45) < 1e-9 and abs(a - 90) < 1e-9


def test_direction_ou_azimut():
    assert cg.dip_azimuth_from_field("40", "azimut") == 40
    assert cg.dip_azimuth_from_field(300, "direction") == 30
    assert cg.dip_azimuth_from_field(0, "STRIKE") == 90


def test_isolines():
    X, Z = np.arange(0, 21.), np.arange(0, 11.)
    T = np.hypot(X[None] - 10, Z[:, None] - 5)
    C = cg.isolines(X, Z, T, 3.0)
    assert len(C) == 1 and C[0][0] == C[0][-1]                    # fermée
    assert all(abs(math.hypot(x - 10, z - 5) - 3) < .1 for x, z in C[0])
    C = cg.isolines(X, Z, np.tile(Z[:, None], (1, 21)), 4.0)      # sur un nœud
    assert len(C) == 1 and len(C[0]) >= 21
    assert not cg.isolines(X, Z, T, 99.0)


# ── corrections gardées ─────────────────────────────────────────────────

def modele(decale=0.0):
    trace = [(1000.0 + decale, 5000.0), (3000.0 + decale, 5000.0)]
    m = dict(nom="Coupe A", trace=trace, x_min=0.0, x_max=2000.0, z_min=0.0,
             z_max=1000.0, topo=[(0., 800.), (2000., 900.)], interfaces=[],
             failles=[], charnieres=[], pendages=[], colonne=[],
             ref_nom="a / b")
    for x, nom in ((400., "a / b"), (900., "b / c"), (1500., "a / b")):
        x -= decale
        m["interfaces"].append(dict(
            nom=nom, x=x, z=cg.z_topo(m["topo"], x), pendage=10., azimut=90.,
            pendage_init=10., azimut_init=90., azimut_coupe=90., source="mnt",
            methode="busk", methode_init="busk", actif=True, courbe=[1]))
    m["failles"].append(dict(
        nom="F 1", x=1200. - decale, z=850., pendage=80., azimut=90.,
        pendage_init=80., azimut_init=90., azimut_coupe=90., mode="vertical",
        rejet=0., deplacement=0., sens="droite", sens_auto=True, actif=True,
        source="mesure"))
    m["pendages"].append(dict(x=600. - decale, z=830., pendage=5., azimut=90.,
                              source="mesure", actif=True))
    m["colonne"] = [dict(formation=f, epaisseur=50., origine="affleurement",
                         superficiel=False) for f in "abc"]
    return m


def test_rien_de_corrige_rien_d_enregistre():
    assert ce.extraire(modele()) == {}


def test_les_corrections_reviennent():
    m = modele()
    ce.incliner(m["interfaces"][2], -1.0)
    m["interfaces"][0]["actif"] = False
    m["failles"][0]["rejet"] = np.float64(-40.)
    m["pendages"].append(ce.pendage(m, 1000., 300., 25., 270.))
    m["pendages"][0]["actif"] = False
    m["interfaces"].append(ce.contact(m, 700., 400., "a", "b", 12., 90.))
    m["charnieres"].append(dict(nom="b / c", formations=["b", "c"], x=1100.,
                                z=200., pendage_apparent=3., libre=True,
                                actif=True))
    m["colonne"][1].update(epaisseur=75., origine="saisie")
    m["colonne"] = m["colonne"][::-1]
    m["ordre_saisi"] = True
    etat = json.loads(json.dumps(ce.extraire(m)))
    assert ce.combien(etat) == 9
    # le tracé a bougé de 30 m vers l'est, et les abscisses avec lui
    n = modele(30.0)
    repris, perdues = ce.appliquer(n, etat)
    assert repris == 9 and not perdues
    a = [q for q in n["interfaces"] if q["x"] == 1470.][0]
    assert abs(a["pendage"] - 45) < 1e-6 and a["source"] == "saisie"
    b = [q for q in n["interfaces"] if q["x"] == 370.][0]
    assert not b["actif"] and b["source"] == "mnt"
    assert n["failles"][0]["rejet"] == -40. and \
        n["failles"][0]["source"] == "mesure"
    assert abs(n["charnieres"][0]["x"] - 1070) < 1e-6
    assert [round(q["x"]) for q in n["interfaces"] if q.get("manuel")] == [670]
    assert not n["pendages"][0]["actif"] and n["pendages"][1]["manuel"]
    assert [u["formation"] for u in n["colonne"]] == ["c", "b", "a"]
    assert n["colonne"][1]["epaisseur"] == 75.


def test_un_autre_trace_perd_ce_qui_n_y_est_pas():
    m = modele()
    ce.incliner(m["interfaces"][0], -1.0)
    etat = ce.extraire(m)
    n = modele()
    n["trace"] = [(1000.0, 9000.0), (3000.0, 9000.0)]
    assert ce.appliquer(n, etat) == (0, ["a / b"])


def test_annuler():
    m = modele()
    avant = ce.photo(m)
    ce.incliner(m["interfaces"][1], .4)
    m["charnieres"].append(dict(nom="a / b", x=1., z=2.))
    ce.revenir(m, avant)
    assert m["interfaces"][1]["pendage"] == 10. and not m["charnieres"]
    assert ce.photo(m) == avant
