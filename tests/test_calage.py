# -*- coding: utf-8 -*-
"""Caler un plan scanné : échelle, rotation, point fautif, plan retourné."""
import importlib
import math
import os
import random
import sys
import types

import pytest

if "SpeleoTools" not in sys.modules:
    paquet = types.ModuleType("SpeleoTools")
    paquet.__path__ = [os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))]
    sys.modules["SpeleoTools"] = paquet
calage = importlib.import_module("SpeleoTools.calage")


def points(n=6, k=12.5, angle=20.0, bruit=0.0, miroir=False, graine=2):
    """Des stations, et leur place sur un scan dont le nord est tourné."""
    h, a, P = random.Random(graine), math.radians(angle), []
    for _ in range(n):
        x, y = h.uniform(0, 200), h.uniform(0, 120)
        u = -x if miroir else x
        P.append((700000 + x, 6500000 + y,
                  900 + k * (u * math.cos(a) + y * math.sin(a))
                  + h.gauss(0, bruit * k),
                  2000 - k * (-u * math.sin(a) + y * math.cos(a))
                  + h.gauss(0, bruit * k)))
    return P


def test_echelle_rotation_et_retour():
    P = points()
    c = calage.Calage(P)
    assert abs(c.pixels_par_metre - 12.5) < 1e-6
    assert abs(c.rotation - 20) < 1e-6 and c.moyen < 1e-6
    q = c.vers_image([p[:2] for p in P])
    assert abs(q - [p[2:] for p in P]).max() < 1e-4
    assert abs(c.vers_terrain(q) - [p[:2] for p in P]).max() < 1e-6


def test_ecarts_en_metres():
    P = points(bruit=.5, n=40)
    c = calage.Calage(P)
    assert .4 < c.moyen < 1.0 and len(c.ecarts) == 40


@pytest.mark.parametrize("n", [4, 6, 12])
def test_un_clic_faux_est_designe(n):
    P = points(n, bruit=.1)
    assert calage.suspect(P) is None
    x = P[2]
    P[2] = x[:2] + (x[2] + 12.5 * 15, x[3])              # 15 m à côté
    assert calage.suspect(P) == 2


def test_trois_points_ne_designent_personne():
    P = points(3)
    P[0] = P[0][:2] + (0, 0)
    assert calage.suspect(P) is None


def test_plan_retourne():
    P = points(miroir=True)
    assert calage.retourne(P) and not calage.retourne(points(bruit=.3))
    c = calage.Calage(P, True)
    assert c.moyen < 1e-6
    q = c.vers_image([p[:2] for p in P])
    assert abs(c.vers_terrain(q) - [p[:2] for p in P]).max() < 1e-6


def test_refus():
    with pytest.raises(ValueError, match="deux"):
        calage.Calage(points(1))
    with pytest.raises(ValueError, match="même endroit"):
        calage.Calage([points(1)[0]] * 2)


def test_fichier(tmp_path):
    f = str(tmp_path / "x" / "a.csv")
    calage.ecrire(f, [("1.2@é.b", 10.25, 20), ("3@b", 5, 6)])
    assert calage.lire(f) == [("1.2@é.b", 10.2, 20.0), ("3@b", 5.0, 6.0)]
    # celui de la boîte à outils, écrit à la main
    (tmp_path / "b.csv").write_text("station;x;y\n1@a ; 10,5 ; 20 # note\n\n")
    assert calage.lire(str(tmp_path / "b.csv")) == [("1@a", 10.5, 20.0)]
    assert calage.lire(str(tmp_path / "rien.csv")) == []


def test_meme_transformation_pour_topo_ancienne():
    P = points(bruit=.2)
    c = calage.Calage(P)
    T = c.similitude()
    for _X, _Y, x, y in P:
        a, b = T.apply_pixel(x, y), c.vers_terrain([(x, y)])[0]
        assert math.hypot(a[0] - b[0], a[1] - b[1]) < 1e-5
    with pytest.raises(ValueError, match="envers"):
        calage.Calage(points(miroir=True), True).similitude()


@pytest.mark.parametrize("texte, attendu", [
    ("700123,4 6500456,7", (700123.4, 6500456.7)),
    (" 700123.4 ; 6500456 ", (700123.4, 6500456.0)),
    ("12", None), ("12@riviere", None), ("1.2 a", None)])
def test_coordonnees(texte, attendu):
    assert calage.coordonnees(texte) == attendu
