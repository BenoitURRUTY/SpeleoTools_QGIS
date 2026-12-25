# -*- coding: utf-8 -*-
"""Contrôle d'un projet : lecture, fautes injectées, saisie, jonctions."""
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
boucles, dessins, jonctions, lecture, modele, saisie, chiffres = (
    importlib.import_module("SpeleoTools.controle." + m) for m in (
        "boucles", "dessins", "jonctions", "lecture", "modele", "saisie",
        "chiffres"))
tc = importlib.import_module("SpeleoTools.therion_core")
THERION = tc.trouver_therion()
avec_therion = pytest.mark.skipif(not THERION, reason="Therion absent")


def projet(dossier, **fichiers):
    """Écrit un projet ; `principal` est le .th appelé par le thconfig."""
    for nom, texte in fichiers.items():
        (dossier / (nom.replace("__", ".") if "__" in nom
                    else nom + ".th")).write_text(texte, encoding="utf-8")
    (dossier / "p.thconfig").write_text(
        "encoding utf-8\ncs EPSG:2154\nsource principal.th\n",
        encoding="utf-8")
    return modele.Projet(str(dossier / "p.thconfig"), THERION)


# ── lecture ─────────────────────────────────────────────────────────────

STYLES = """encoding utf-8
survey t
centreline
cs EPSG:2154
fix 0 900000 6500000 500
declination 0 degrees
%s
endcentreline
endsurvey
"""
CAS = {
    "grades": "units compass clino grads\ndata normal from to tape compass "
              "clino\n0 1 10 50 -20\n1 2 8 390 100",
    "pieds": "units length feet\ndata normal from to length compass clino\n"
             "0 1 100 45 10",
    "facteur": "units length 0.5 meters\ndata normal from to length compass "
               "clino\n0 1 100 45 10",
    "pourcent": "units clino percent\ndata normal from to length compass "
                "clino\n0 1 100 45 25",
    "vulcain": "calibrate clino 90 -1\ndata normal from to length compass "
               "clino\n0 1 10 45 80\n1 2 10 45 100",
    "zero_grades": "units clino grads\ncalibrate clino 100 -1\ndata normal "
                   "from to length compass clino\n0 1 10 45 80",
    "inverses": "data normal from to length compass backcompass clino "
                "backclino\n0 1 10 359 183 10 -12\n1 2 10 90 270 5 -5",
    "inverses_seules": "calibrate compass 2\ndata normal from to length "
                       "backcompass backclino\n0 1 10 180 -10",
    "vertical": "data normal from to length compass clino\n0 1 10 - down\n"
                "1 2 5 0 up\n2 3 4 90 0",
    "topofil": "units count 0.01 meters\ndata topofil from to fromcount "
               "tocount compass clino\n0 1 1000 2250 30 5\n1 2 2250 3000 40 0",
    "plongee": "data diving from to length compass fromdepth todepth\n"
               "0 1 20 90 0 -8\n1 2 20 90 -8 -3",
    "cylpolaire": "data cylpolar from to length compass depthchange\n"
                  "0 1 20 90 -5",
    "cartesien": "data cartesian from to easting northing altitude\n"
                 "0 1 3 4 -2",
    "entrelace": "data normal station newline length compass clino\n0\n"
                 "10 45 0\n1\n5 90 10\n2",
    "groupe": "data normal from to length compass clino\n0 1 10 45 0\n"
             "group\nunits compass grads\n1 2 10 100 0\nendgroup\n"
             "2 3 10 100 0",
    "noms": "station-names \"a\" \"z\"\nfix 1 900000 6500000 500\ndata normal "
            "from to length compass clino\n1 2 10 45 0",
    "mils": "units compass mils\ndata normal from to length compass clino\n"
            "0 1 10 100 0",
}


@avec_therion
@pytest.mark.parametrize("cas", sorted(CAS))
def test_vecteurs_comme_therion(tmp_path, cas):
    P = projet(tmp_path, principal=STYLES % CAS[cas])
    M = P.calculer()
    assert not M.par_nom and M.paires
    rot = None
    for v, t in M.paires:
        c = [b - a for a, b in zip(t.a, t.b)]
        assert abs(math.sqrt(sum(x * x for x in c)) - v.L) < .02, v
        assert abs(c[2] - v.v[2]) < .02, v
        if math.hypot(*c[:2]) > 1:
            # déclinaison nulle : il ne reste que la convergence, constante
            r = math.degrees(math.atan2(c[0], c[1])
                             - math.atan2(v.v[0], v.v[1]))
            r = (r + 180) % 360 - 180
            rot = r if rot is None else rot
            assert abs(r - rot) < .2 and abs(r) < 3, (v, r)


def test_fichier_ligne_et_commentaires(tmp_path):
    d = tmp_path / "sous"
    d.mkdir()
    (d / "b.th").write_text("survey b\ncentreline\ndata normal from to length "
                            "compass clino\n0 1 5 90 0\nendcentreline\n"
                            "endsurvey\n")
    P = projet(tmp_path, principal="""survey a -title "Le #1"
input sous/b
centreline   # début
date 2020.01.02
data normal from to length \\
  compass clino
0 1 10 45 0   # note
1 - 2 0 0
endcentreline
equate 1 0@b
endsurvey
""")
    L = P.lu
    assert P.nom == "Le #1" and len(L.visees) == 3 and len(L.vraies()) == 2
    v = L.vraies()[1]
    assert (v.de, v.vers, v.ligne, v.fichier) == ("0@a", "1@a", 7,
                                                  "principal.th")
    assert L.blocs[v.bloc].date == "2020.01.02"
    assert L.raccords[0].stations == ["1@a", "0@b.a"]
    assert L.trouver("0@b") == "0@b.a"
    with pytest.raises(ValueError, match="plusieurs"):
        L.trouver("0")
    assert "# antenne" in L.texte_plat() and "equate" not in L.texte_plat({0})


# ── une boucle, et une faute ────────────────────────────────────────────

def anneau(faute=None, n=12, graine=4):
    """Lignes d'une boucle juste, où `faute(i, l, az, p)` peut tricher."""
    h = random.Random(graine)
    P = [(60 * math.cos(2 * math.pi * i / n) + h.uniform(-6, 6),
          40 * math.sin(2 * math.pi * i / n) + h.uniform(-6, 6),
          h.uniform(-8, 8)) for i in range(n)]
    o = []
    for i in range(n):
        a, b = P[i], P[(i + 1) % n]
        d = [y - x for x, y in zip(a, b)]
        l = math.sqrt(sum(x * x for x in d))
        m = [i, (i + 1) % n, l, math.degrees(math.atan2(d[0], d[1])) % 360,
             math.degrees(math.asin(d[2] / l))]
        if faute:
            m = faute(m)
        if m:
            o.append("%s %s %.2f %.1f %.1f" % tuple(m))
    return "\n".join(o)


TETE = ("survey s\ncentreline\ncs EPSG:2154\nfix 0 900000 6500000 500\n"
        "station 0 \"\" entrance\ndate 2020.05.06\nteam \"A B\"\n"
        "data normal from to length compass clino\n")
FIN = "\nendcentreline\nendsurvey\n"


def un(i, f):
    return lambda m: f(m) if m[0] == i else m


@avec_therion
@pytest.mark.parametrize("texte,faute", [
    ("visée à l'envers", un(4, lambda m: [m[1], m[0]] + m[2:])),
    ("azimut à 180°", un(4, lambda m: m[:3] + [(m[3] + 180) % 360, m[4]])),
    ("azimut faux de -20°", un(7, lambda m: m[:3] + [(m[3] + 20) % 360,
                                                     m[4]])),
    ("longueur fausse de -10 m", un(2, lambda m: m[:2] + [m[2] + 10]
                                    + m[3:])),
    ("série de", lambda m: m[:3] + [(m[3] + 180) % 360, m[4]]
     if 3 <= m[0] <= 7 else m)])
def test_faute_retrouvee(tmp_path, texte, faute):
    P = projet(tmp_path, principal=TETE + anneau(faute) + FIN)
    B = boucles.examiner(P, P.calculer())
    assert len(B) == 1 and B[0]["suspecte"]
    H = [boucles.situer(h) for h in B[0]["hypotheses"]]
    i = next(k for k, h in enumerate(H) if texte in h[0])
    assert i < 4, H
    lignes = {"visée à l'envers": 13, "azimut à 180°": 13,
              "azimut faux de -20°": 16, "longueur fausse de -10 m": 11}
    assert H[i][2] == lignes.get(texte, H[i][2])


@avec_therion
def test_boucle_juste(tmp_path):
    P = projet(tmp_path, principal=TETE + anneau() + FIN)
    M = P.calculer()
    B = boucles.examiner(P, M)
    assert not B[0]["suspecte"] and B[0]["absolue"] < .3
    R = saisie.controler(P, M)
    assert not [r for r in R if r.niveau < saisie.INFO], R
    L = chiffres.tableau(P, M)
    assert L[-1][0] == "total" and L[-1][5] == 12
    assert abs(L[-1][2] - B[0]["longueur"]) < .1 and L[-1][11] == "2020"


# ── deux cavités qui se rejoignent ──────────────────────────────────────

def deux(decalage, raccord=True):
    t = "survey r\n"
    for nom, x in (("a", 0), ("b", 100 + decalage)):
        t += ("survey %s -title \"Trou %s\"\ncentreline\ncs EPSG:2154\n"
              "fix 0 %.2f 6500000 500\nstation 0 \"\" entrance\n"
              "declination 0 degrees\ndata normal from to length compass "
              "clino\n0 1 30 180 0\n1 2 50 %d 0\nendcentreline\nendsurvey\n"
              % (nom, nom, 700000 + x, 90 if nom == "a" else 270))
    return t + ("equate 2@a 2@b\n" if raccord else "") + "endsurvey\n"


@avec_therion
def test_jonction_et_faute_entre_deux_entrees(tmp_path):
    P = projet(tmp_path, principal=deux(12.0))
    J, gardes = jonctions.mesurer(P)
    assert len(J) == 1 and not gardes
    assert abs(J[0]["plan"] - 12) < .3 and abs(J[0]["altitude"]) < .05
    assert J[0]["parcours"] == 160 and J[0]["cavites"] == ("Trou a", "Trou b")
    phrase, E, longueur, H = boucles.chercher_faute(P, "2@a", "2@b")
    assert abs(math.hypot(*E[:2]) - 12) < .3 and longueur == 160
    assert any("longueur fausse de +10 m" in h.texte for h in H)
    # entre les deux entrées, le raccord restant en place
    phrase, E, longueur, H = boucles.chercher_faute(P, "0@a", "0@b")
    assert "coordonnées" in phrase and abs(math.hypot(*E[:2]) - 12) < .3
    with pytest.raises(modele.ErreurControle, match="introuvable"):
        boucles.chercher_faute(P, "99@a", "2@b")


@avec_therion
def test_jonction_laissee_ouverte(tmp_path):
    P = projet(tmp_path, principal=deux(5.0, raccord=False))
    assert jonctions.mesurer(P)[0] == []
    J, _ = jonctions.mesurer(P, [("2@a.r", "2@b.r")])
    assert J[0]["ouverte"] and abs(J[0]["ecart"] - 5) < .3


# ── saisie ──────────────────────────────────────────────────────────────

def test_erreurs_de_saisie(tmp_path):
    (tmp_path / "oublie.th").write_text("centreline\nendcentreline\n")
    os.makedirs(str(tmp_path / "archives"))
    (tmp_path / "archives" / "vieux.th").write_text("centreline\n")
    copie = "\n".join("%d %d %d.%d %d 5" % (i, i + 1, 7 + i, i, 31 * i)
                      for i in range(20, 26))
    P = projet(tmp_path, principal="""survey t
input absent.th
centreline
date 2001.02.03
team "A B"
data normal from to length compass clino
0 1 10 370 0
1 2 10 90 95
2 2 5 10 0
3 4 0 0 0
4 5 70 10 5
0 1 14 10 0
4 5 70 10 5
5 6 abc 10 0
units length lieues
endcentreline
centreline
data normal from to length compass clino
%s
endcentreline
centreline
date 2003
data normal from to length compass clino
%s
data topofil from to fromcount tocount compass clino
40 41 1000 2000 10 0
41 42 1500 2600 10 0
endcentreline
endsurvey
""" % (copie, "\n".join(
        "k" + l.split(" ")[0] + " k" + " ".join(l.split(" ")[1:])
        for l in copie.split("\n"))))
    R = saisie.controler(P)
    q = {r.quoi: r for r in R[::-1]}      # le premier de chaque sorte
    attendus = {
        "fichier appelé introuvable": 2,
        "azimut au-dessus de 360 : grades ?": 7, "pente au-dessus de 90°": 8,
        "visée d'une station vers elle-même": 9, "visée de longueur nulle": 10,
        "visée très longue, peu inclinée": None,
        "même visée saisie deux fois, avec des valeurs différentes": 12,
        "visée en double, comptée deux fois (duplicate oublié)": 13,
        "visée illisible ou sans longueur": 14, "unité inconnue": 15,
        "ni date ni déclinaison : Therion en prend une d'office": 17,
        "série recopiée et comptée deux fois": 29,
        "compteur topofil qui revient en arrière : chiffre mal lu ?": 37,
        "fichier jamais appelé par le projet": 0}
    for quoi, ligne in attendus.items():
        assert quoi in q, (quoi, sorted(q))
        assert ligne is None or q[quoi].ligne == ligne, (quoi, q[quoi])
    assert [r.fichier for r in R if "jamais appelé" in r.quoi] == ["oublie.th"]
    assert [r.niveau for r in R] == sorted(r.niveau for r in R)


@avec_therion
def test_serie_flottante_et_entree_en_l_air(tmp_path):
    P = projet(tmp_path, principal=TETE + "0 1 10 0 0\n8 9 10 0 0" + FIN)
    sol = types.SimpleNamespace(altitude=lambda x, y: 480.0)
    with pytest.raises(modele.ErreurControle, match="reliée|calculer"):
        P.calculer()
    q = {r.quoi for r in saisie.controler(P)}
    assert "série non reliée à une entrée" in q
    P = projet(tmp_path, principal=TETE + "0 1 10 0 0" + FIN)
    q = {r.quoi: r for r in saisie.controler(P, P.calculer(), sol)}
    assert "+20 m" in q["entrée loin du terrain"].detail
    assert "galerie au-dessus du sol" in q


# ── dessins ─────────────────────────────────────────────────────────────

def test_dessins_incomplets(tmp_path):
    P = projet(tmp_path, principal="""survey t
input d.th2
centreline
data normal from to length compass clino
0 1 10 0 0
endcentreline
map M
 S1
 S9
endmap
endsurvey
""", d__th2="""encoding utf-8
scrap S1 -projection plan
point 0 0 station -name 0
point 1 1 air-draught:winter -orientation 30 -scale l
point 1 2 air-draught
point 2 2 label -text "Salle <br>du thé"
point 2 3 height
line wall
 0 0
 1 1
endline
endscrap
scrap S2 -projection plan -scale 1
endscrap
""")
    R, T = dessins.controler(P)
    q = {r.quoi: r.ligne for r in R}
    assert q["courant d'air sans orientation"] == 5
    assert q["courant d'air sans saison"] == 5
    assert q["height sans texte ni valeur"] == 7
    assert q["map qui cite un dessin inexistant"] == 9
    assert q["dessin absent de toutes les maps : il ne sera pas imprimé"] == 13
    assert q["dessin calé sur moins de deux stations"] in (2, 13)
    assert T == [("d.th2", 6, "S1", "label", "Salle du thé")]
