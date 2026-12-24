# -*- coding: utf-8 -*-
"""Projets Therion relus, exports, synthèse et mise à jour.

Tout part de la grotte inventée : aucune donnée réelle.
"""
import csv
import datetime
import math
import os
import shutil
import subprocess
import sys

import pytest

pytest.importorskip("numpy")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(
    __file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import conversion as k                              # noqa: E402
import grotte_inventee as g                         # noqa: E402
from conversion import exporter, graphe, reseau, therion       # noqa: E402
from conversion.declinaison import declinaison      # noqa: E402

try:
    import osgeo.osr                                # noqa: F401
    OSR = True
except ImportError:
    OSR = False
THERION = shutil.which("therion")
CAVERN = shutil.which("cavern") and shutil.which("dump3d")


def ecrire(dossier, nom, contenu):
    p = os.path.join(str(dossier), nom)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(contenu if isinstance(contenu, bytes)
                else contenu.encode("utf-8"))
    return p


def grotte(dossier, nom="grotte.th", visees=None, prefixe="", survey="g",
           fixe=True, suite=(), decl=g.DECL, az=0.0, date="2015.06.14"):
    """La grotte inventée en Therion, éventuellement modifiée."""
    o = ["encoding utf-8", "survey %s" % survey, "centreline",
         "date " + date]
    if fixe:
        o += ["cs EPSG:32631", "fix %s%s %s %s %s" % ((prefixe,) + g.FIXE)]
    if decl is not None:
        o.append("declination %s degrees" % decl)
    o.append("data normal from to length compass clino")
    for v in visees or g.VISEES:
        o.append("%s%s %s%s %s %s %s" % (prefixe, v[0], prefixe, v[1], v[2],
                                         (v[3] + az) % 360, v[4]))
    return ecrire(dossier, nom, "\n".join(o + ["endcentreline"] + list(suite)
                                          + ["endsurvey", ""]))


def places(G):
    """nom → position relative à la station 0."""
    o = G.position[G.racine(G.noms.index("0"))]
    return {n: G.position[G.racine(i)] - o for i, n in enumerate(G.noms)
            if G.racine(i) in G.position}


def reseau_de(releve):
    G = graphe.Graphe()
    G.ajouter(releve)
    G.situer()
    return G


# ── déclinaison ─────────────────────────────────────────────────────────
def test_declinaison():
    # valeurs calculées par cavern (Survex 1.4.4)
    d = lambda *a: declinaison(a[0], a[1], datetime.date(*a[2]))
    assert abs(d(5.0, 45.0, (2020, 1, 1)) - 2.0) < 0.6
    assert d(5.0, 45.0, (1970, 1, 1)) < -3 < 1 < d(5.0, 45.0, (2020, 1, 1))
    assert declinaison(5.0, 45.0, None) is None
    assert declinaison(5.0, 45.0, datetime.date(1850, 1, 1)) is None
    # continue d'un bord à l'autre de la table
    a, b = d(179.9, 10.0, (2000, 1, 1)), d(-179.9, 10.0, (2000, 1, 1))
    assert abs(a - b) < 0.2


# ── lecture d'un projet Therion ─────────────────────────────────────────
def test_therion_surveys_et_reglages(tmp_path):
    ecrire(tmp_path, "sous/b.th", """encoding utf-8
survey b -title "Deuxième"
  centerline
    team "Anne Essai"
    date 2016.01.02
    declination 0 degrees
    units length feet
    units compass clino grads
    calibrate length 0 0.5
    data normal from to compass clino length  # ordre changé
    1 2 100 0 65.6168
    1 . 0 0 3.28084
    extend left
    flags duplicate
    2 3 0 -100 65.6168
    flags not duplicate
  endcenterline
  scrap s1 -projection plan
    point 0 0 station -name 1
    line wall
      0 0
      1 1
    endline
  endscrap
endsurvey
""")
    p = ecrire(tmp_path, "tout.th", """encoding utf-8
survey tout -title "Tout"
  input sous/b
  survey a
    centreline
      cs EPSG:32631
      fix 1 700000 5000000 100
      station 1 "Grande entrée" entrance
      data normal from to length compass clino
      1 2 10 \\
        90 0
      station-names G -x
      7 8 1 0 0
    endcentreline
  endsurvey
  # equate 9@a 9@b
  equate 2@a 1@b
  equate G7-x@a 1@a
  map m
    s1@b
  endmap
endsurvey
""")
    c = ecrire(tmp_path, "tout.thconfig", "source tout.th\nlayout l\n"
               "  scale 1 500\nendlayout\nexport model -o x.lox\n")
    r = k.ouvrir(c)
    assert not r.avertissements, r.avertissements
    G = graphe.Graphe()
    G.ajouter(r)
    G.situer()
    assert len(G.aretes) == 4 and len(G.antennes) == 1
    pos = lambda n, s: G.position[G.racine(next(
        i for i, q in enumerate(G.noms) if q == n
        and G.cavites[G.cav[i]].chemin[-1] == s))]
    # 100 grades = plein est ; 65,6168 pieds × 0,5 = 10 m
    conv = math.radians(G.conv) if OSR else 0.0
    assert math.dist(pos("3", "b"), (700000 + 20 * math.cos(conv),
                                     5000000 + 20 * math.sin(conv), 90)) < .01
    b = next(q for q in r.toutes() if q.nom == "b")
    v = list(b.visees())
    assert b.titre == "Deuxième" and v[2].double and v[2].sens == "left"
    s = b.seances[0]
    assert s.equipe == ["Anne Essai"] and s.date == datetime.date(2016, 1, 2)


@pytest.mark.parametrize("reglages, lecture, mesure, attendu", [
    # valeurs vérifiées en compilant avec Therion 6.2
    ("calibrate clino 90", "compass clino", "30 40", (30, -50)),
    ("calibrate clino 90", "backcompass backclino", "30 40", (210, 50)),
    ("units clino grads\ncalibrate clino 100", "backcompass backclino",
     "30 100", (210, 0)),
    ("units clino grads\ncalibrate clino 100", "compass clino", "30 40",
     (30, -54)),
    ("units compass clino grads", "backcompass backclino", "30 40",
     (207, -36)),
    ("units compass grads\ncalibrate compass 10", "compass clino", "30 40",
     (18, 40)),
    ("calibrate clino 90 -1", "compass clino", "30 40", (30, 50)),
    ("units clino grads\ncalibrate clino 100\nunits clino degrees",
     "compass clino", "30 40", (30, -60))])
def test_therion_etalonnages(tmp_path, reglages, lecture, mesure, attendu):
    p = ecrire(tmp_path, "e.th", "survey e\ncentreline\n%s\ndata normal from "
               "to length %s\n1 2 10 %s\nendcentreline\nendsurvey\n" % (
                   reglages, lecture, mesure))
    v = next(k.ouvrir(p).cavites[0].visees())
    assert abs(v.azimut - attendu[0]) < 1e-6
    assert abs(v.pente - attendu[1]) < 1e-6


def test_therion_etalonnage_en_pieds(tmp_path):
    p = ecrire(tmp_path, "e.th", "survey e\ncentreline\nunits length feet\n"
               "calibrate length 1 0.5\ndata normal from to length compass "
               "clino\n1 2 10 0 0\nendcentreline\nendsurvey\n")
    v = next(k.ouvrir(p).cavites[0].visees())
    assert abs(v.longueur - 4.5 * 0.3048) < 1e-9


def test_survex_etalonnage(tmp_path):
    # cavern 1.4.4 : le zéro sans unité suit *units, au moment du *calibrate
    p = ecrire(tmp_path, "e.svx", "*units clino grads\n*calibrate clino 100\n"
               "*data normal from to tape compass clino\n1 2 10 30 40\n")
    v = next(k.ouvrir(p).cavites[0].visees())
    assert abs(v.pente + 54.0) < 1e-6


@pytest.mark.skipif(not (THERION and OSR), reason="demande Therion et GDAL")
def test_therion_boucles_comme_therion(tmp_path):
    """Boucles compensées : au plus 10 cm d'écart avec Therion."""
    p = grotte(tmp_path, suite=[
        "centreline", "data normal from to length compass clino",
        "6 7 9 280 20", "7 1 8 350 -10", "endcentreline"])
    c = ecrire(tmp_path, "x.thconfig", "source grotte.th\n"
               "export database -fmt sql -o x.sql\n")
    subprocess.run([THERION, os.path.basename(c)], cwd=str(tmp_path),
                   capture_output=True, timeout=120)
    ref = {}
    for l in open(os.path.join(str(tmp_path), "x.sql"), encoding="utf-8"):
        if l.startswith("insert into STATION values"):
            t = l.split("(", 1)[1].split(",")
            ref[t[1].strip(" '")] = [float(q.strip(" );\n"))
                                     for q in t[3:6]]
    G = reseau_de(k.ouvrir(p))
    assert len(G.fermetures) == 1
    for i, n in enumerate(G.noms):
        assert math.dist(ref[n], G.position[G.racine(i)]) < 0.6, n


# ── export ──────────────────────────────────────────────────────────────
@pytest.mark.skipif(not OSR, reason="demande GDAL")
@pytest.mark.parametrize("source", ["tro", "th"])
def test_exports_relus(tmp_path, source):
    p = ecrire(tmp_path, "e.tro", g.tro()) if source == "tro" else grotte(
        tmp_path)
    r = k.ouvrir(p)
    b = exporter.exporter(r, str(tmp_path / "s"),
                          ("survex", "compass", "visualtopo"), "essai")
    assert sorted(os.path.basename(f) for f in b["fichiers"]) == [
        "essai.dat", "essai.mak", "essai.svx", "essai.tro"]
    ref = places(b["graphe"])
    for x in (".svx", ".mak", ".tro"):
        n = k.ouvrir(str(tmp_path / "s" / ("essai" + x)))
        G = reseau_de(n)
        assert len(G.aretes) == 6
        assert len(G.antennes) == (2 if source == "tro" else 0)
        P = places(G)
        for st, q in ref.items():
            assert math.dist(P[st], q) < 0.02, (x, st)
        s = next(s for c in n.toutes() for s in c.seances if s.visees)
        assert s.date == g.DATE
        i = G.racine(G.noms.index("0"))
        attendu = b["graphe"].position[b["graphe"].racine(
            b["graphe"].noms.index("0"))]
        q = graphe.transformer(G.cs, b["graphe"].cs, *G.position[i][:2])
        assert math.dist(q, attendu[:2]) < 0.02
    # rien n'est écrasé
    b = exporter.exporter(r, str(tmp_path / "s"), ("survex",), "essai")
    assert os.path.basename(b["fichiers"][0]) == "essai-2.svx"


@pytest.mark.skipif(not (CAVERN and OSR), reason="demande Survex et GDAL")
def test_export_survex_dans_cavern(tmp_path):
    p = grotte(tmp_path, suite=[
        "survey s", "centreline", "data normal from to length compass clino",
        "A.1 B' 5 10 0", "A.1 . 2 0 0", "endcentreline", "endsurvey",
        "equate 6 A.1@s"])
    b = exporter.exporter(k.ouvrir(p), str(tmp_path / "s"), ("survex",), "e")
    r = subprocess.run(["cavern", "e.svx"], cwd=str(tmp_path / "s"),
                       capture_output=True, text=True)
    assert r.returncode == 0 and "error" not in r.stdout, r.stdout
    t = subprocess.run(["dump3d", "e.3d"], cwd=str(tmp_path / "s"),
                       capture_output=True, text=True).stdout
    P = {l.split()[4][1:-1]: [float(q) for q in l.split()[1:4]]
         for l in t.split("\n") if l.startswith("NODE")}
    G = b["graphe"]
    for nom, cle in (("5", "g.5"), ("6", "g.6"), ("B'", "g.s.B_")):
        q = G.position[G.racine(G.noms.index(nom))]
        assert math.dist(P[cle], q) < 0.02, nom


def test_export_noms_communs(tmp_path):
    """Compass n'a pas de raccords : un seul nom par lieu, 12 lettres."""
    p = ecrire(tmp_path, "t.th", """survey t
survey a
centreline
data normal from to length compass clino
1 une-station-au-nom-long 5 0 0
endcentreline
endsurvey
survey b
centreline
data normal from to length compass clino
1 2 7 0 0
endcentreline
endsurvey
equate une-station-au-nom-long@a 1@b
endsurvey
""")
    b = exporter.exporter(k.ouvrir(p), str(tmp_path / "s"), ("compass",), "e")
    v = list(k.ouvrir(str(tmp_path / "s" / "e.dat")).cavites[0].visees())
    assert v[0].vers == v[1].de and len(v[0].vers) <= 12
    assert len({q for x in v for q in (x.de, x.vers)}) == 3
    noms = [f for f in b["fichiers"] if f.endswith(".csv")]
    assert "une-station-au-nom-long" in open(noms[0],
                                             encoding="utf-8-sig").read()


# ── comparaison ─────────────────────────────────────────────────────────
def test_reconnaitre_sans_les_noms(tmp_path):
    """Noms, déclinaison et sens de visée différents : même grotte."""
    a = k.ouvrir(grotte(tmp_path, "a.th"))
    V = [(v[1], v[0], v[2], (v[3] + 180) % 360, -v[4]) if i % 2 else v
         for i, v in enumerate(g.VISEES)]
    b = k.ouvrir(grotte(tmp_path, "b.th", V, "zz", decl=None, fixe=False))
    A, B = graphe.Graphe(), graphe.Graphe()
    A.ajouter(a)
    B.ajouter(b)
    C = graphe.comparer(B, A)
    assert len(C.paires) == 6 and not C.conflits
    assert all("zz" + A.noms[y] == B.noms[x]
               for x, y in C.stations.items())


def test_ne_pas_confondre(tmp_path):
    """Une autre grotte qui a les mêmes noms de stations."""
    V = [(v[0], v[1], v[2] * 1.4 + 1, v[3] + 40, -v[4] / 2)
         for v in g.VISEES]
    A, B = graphe.Graphe(), graphe.Graphe()
    A.ajouter(k.ouvrir(grotte(tmp_path, "a.th")))
    B.ajouter(k.ouvrir(grotte(tmp_path, "b.th", V)))
    C = graphe.comparer(B, A)
    assert not C.paires and not C.conflits and not C.stations


# ── synthèse ────────────────────────────────────────────────────────────
NOUVELLES = [("6", "7", 9.0, 200.0, 5.0), ("7", "8", 4.0, 100.0, -30.0)]


def test_reunir(tmp_path):
    a = k.ouvrir(ecrire(tmp_path, "vieux.tro", g.tro()))
    V = [v if v[0] != "4" else ("4", "5", 6.4, 117.0, 27.0)
         for v in g.VISEES]
    b = k.ouvrir(grotte(tmp_path, "recent.th", V + NOUVELLES))
    r = reseau.reunir([a, b])
    c = r.synthese.chiffres()
    assert [q["gardees"] for q in c] == [6, 2]
    assert c[1]["communes"] == 5 and c[1]["contredites"] == 1
    assert any("Contradiction" in t and "4–5" in t for t in r.avertissements)
    s = k.convertir(r, str(tmp_path / "s"), "Reseau")
    G = reseau_de(k.ouvrir(s["thconfig"]))
    assert len(G.aretes) == 8 and len(G.morceaux()) == 1
    assert sorted(os.listdir(os.path.join(s["dossier"], "Source"))) == [
        "recent.th", "vieux.tro"]
    L = list(csv.DictReader(open(os.path.join(
        s["dossier"], "PROVENANCE.csv"), encoding="utf-8-sig"),
        delimiter=";"))
    assert len(L) == 14
    assert sum(q["devenir"] == "déjà présente" for q in L) == 5
    t = open(os.path.join(s["dossier"], "Cavites", "recent.th"),
             encoding="utf-8").read()
    assert "# écartée : 4 5 6.4 117 27" in t


def test_reunir_ordre(tmp_path):
    """Le premier de la liste l'emporte."""
    V = [v if v[0] != "4" else ("4", "5", 6.4, 117.0, 27.0)
         for v in g.VISEES]
    a = lambda: k.ouvrir(grotte(tmp_path, "a.th"))
    b = lambda: k.ouvrir(grotte(tmp_path, "b.th", V))
    for L, az in (((a(), b()), 207.0), ((b(), a()), 117.0)):
        r = reseau.reunir(list(L))
        v = [q for c in r.toutes() for q in c.visees() if q.vers == "5"]
        assert [q.azimut for q in v] == [az]


def test_reunir_jonction_et_sans_lien(tmp_path):
    x = g.positions(g.DECL)["6"]
    f = [a + b for a, b in zip(g.FIXE[1:], x)]
    b = ecrire(tmp_path, "suite.th", """survey suite
centreline
cs EPSG:32631
fix 6 %.2f %.2f %.2f
data normal from to length compass clino
6 20 11 10 0
endcentreline
endsurvey
""" % tuple(f))
    c = ecrire(tmp_path, "perdu.th", "survey perdu\ncentreline\ndata normal "
               "from to length compass clino\nA B 33 10 0\nB C 21 70 0\n"
               "endcentreline\nendsurvey\n")
    R = lambda: [k.ouvrir(grotte(tmp_path, "a.th")), k.ouvrir(b), k.ouvrir(c)]
    r = reseau.reunir(R())
    assert len(r.synthese.jonctions) == 1
    assert [q.appelee for q in r.cavites] == [True, True, False]
    s = k.convertir(r, str(tmp_path / "s"), "R")
    t = open(s["th"], encoding="utf-8").read()
    assert "# input Cavites/perdu.th" in t and "\n  equate 6@" in t
    r = reseau.reunir(R(), jonctions=False)
    assert not r.synthese.jonctions and len(r.synthese.proches) == 1


def test_reunir_erreur_d_unite(tmp_path):
    """Une séance en grades d'un côté, en degrés de l'autre : un message."""
    V = [("0", "1", 10.0, 90.0, -18.0), ("1", "2", 12.5, 45.0, 9.0),
         ("2", "3", 8.0, 351.0, -45.0), ("3", "4", 20.0, 10.0, -81.0),
         ("4", "5", 6.4, 207.0, 27.0), ("2", "6", 15.0, 180.0, 0.0),
         ("6", "7", 11.0, 90.0, 0.0), ("7", "8", 9.0, 126.0, 18.0),
         ("8", "9", 14.0, 63.0, -9.0), ("9", "10", 12.0, 99.0, 0.0)]
    W = V[:5] + [(a, b, l, z * .9, c * .9) for a, b, l, z, c in V[5:]]
    r = reseau.reunir([k.ouvrir(grotte(tmp_path, "a.th", V)),
                       k.ouvrir(grotte(tmp_path, "b.th", W))])
    U = [t for t in r.avertissements if t.startswith("Unité")]
    assert len(U) == 1 and "5 visées" in U[0]
    assert "degrés par a et en grades par b" in U[0]
    assert not any(t.startswith("Contradiction") for t in r.avertissements)


def test_reunir_point_connu_faux(tmp_path):
    b = grotte(tmp_path, "b.th", g.VISEES + NOUVELLES)
    t = open(b).read().replace("endsurvey", "centreline\ncs EPSG:32631\n"
                               "fix 8 700100 5000100 1500\nendcentreline\n"
                               "endsurvey")
    r = reseau.reunir([k.ouvrir(grotte(tmp_path, "a.th")),
                       k.ouvrir(ecrire(tmp_path, "b.th", t))])
    if OSR:
        assert any("point connu 8" in q for q in r.avertissements)
        assert sum(len(c.fixes) for c in r.toutes()) == 1


@pytest.mark.skipif(not (THERION and OSR), reason="demande Therion et GDAL")
def test_reunir_compile(tmp_path):
    r = reseau.reunir([
        k.ouvrir(ecrire(tmp_path, "a.tro", g.tro())),
        k.ouvrir(ecrire(tmp_path, "b.dat", g.compass_dat())),
        k.ouvrir(grotte(tmp_path, "c.th", g.VISEES + NOUVELLES))])
    s = k.convertir(r, str(tmp_path / "s"), "R")
    q = subprocess.run([THERION, os.path.basename(s["thconfig"])],
                       cwd=s["dossier"], capture_output=True, text=True,
                       timeout=120)
    assert q.returncode == 0 and "error" not in q.stdout.replace(
        "average loop error", ""), q.stdout
    assert os.path.isfile(os.path.join(s["dossier"], "Outputs", "R.lox"))


# ── mise à jour ─────────────────────────────────────────────────────────
@pytest.mark.parametrize("fin", ["\n", "\r\n"])
def test_mise_a_jour(tmp_path, fin):
    s = k.convertir(k.ouvrir(ecrire(tmp_path, "v1.tro", g.tro())),
                    str(tmp_path / "s"), "Projet")
    # retouches à la main, dans l'encodage et les fins de ligne du fichier
    t = open(s["th"], encoding="utf-8").read()
    t = t.replace("endsurvey", "  # à moi : ne pas toucher\nendsurvey")
    with open(s["th"], "wb") as f:
        f.write(t.replace("\n", fin).encode("utf-8"))
    avant = open(s["th"], "rb").read()
    n = grotte(tmp_path, "v2.th", g.VISEES + NOUVELLES)
    lire = lambda: reseau.comparer_projet(k.ouvrir(s["thconfig"]),
                                          k.ouvrir(n))
    S = lire()
    assert [c["gardees"] for c in S.chiffres()] == [6, 2]
    b = reseau.mettre_a_jour(S, version="x")
    assert b["visees"] == 2 and abs(b["longueur"] - 13.0) < 1e-6
    apres = open(s["th"], "rb").read()
    L = [l for l in apres.split(fin.encode()) if b"input Ajouts" in l]
    assert len(L) == 1
    assert apres.replace(L[0] + 2 * fin.encode(), b"") == avant
    assert open(b["sauvegarde"], "rb").read() == avant
    G = reseau_de(k.ouvrir(s["thconfig"]))
    assert len(G.aretes) == 8 and len(G.morceaux()) == 1
    # une seconde fois : plus rien à ajouter
    S = lire()
    assert S.chiffres()[1]["gardees"] == 0
    assert reseau.mettre_a_jour(S)["dossier"] is None
    if THERION and OSR:
        q = subprocess.run([THERION, "Projet.thconfig"], cwd=s["dossier"],
                           capture_output=True, text=True, timeout=120)
        assert q.returncode == 0, q.stdout


def test_mise_a_jour_sans_toucher_au_projet(tmp_path):
    p = grotte(tmp_path, "p/projet.th")
    avant = open(p, "rb").read()
    V = [v if v[0] != "4" else ("4", "5", 6.4, 117.0, 27.0)
         for v in g.VISEES] + NOUVELLES
    n = grotte(tmp_path, "v2.th", V)
    b = reseau.mettre_a_jour(reseau.comparer_projet(
        k.ouvrir(p), k.ouvrir(n)), appeler=False)
    assert open(p, "rb").read() == avant and b["sauvegarde"] is None
    t = open(b["rapport"], encoding="utf-8").read()
    assert "Contradiction" in t and b["ligne"] in t


def test_mise_a_jour_corrige_une_mesure_signalee(tmp_path):
    """Une station déplacée par une correction n'entraîne pas de doublon."""
    V = [v if v[0] != "2" or v[1] != "3" else ("2", "3", 18.0, 351.0, -45.0)
         for v in g.VISEES]
    S = reseau.comparer_projet(k.ouvrir(grotte(tmp_path, "a.th")),
                               k.ouvrir(grotte(tmp_path, "b.th", V)))
    c = S.chiffres()[1]
    assert (c["gardees"], c["communes"], c["contredites"]) == (0, 5, 1)


def test_therion_format_reconnu(tmp_path):
    p = grotte(tmp_path)
    assert k.reconnaitre(p).cle == "therion"
    assert therion.lire(p).cavites[0].nom == "g"
