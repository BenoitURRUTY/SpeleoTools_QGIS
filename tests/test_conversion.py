# -*- coding: utf-8 -*-
"""Chaque lecteur doit redonner la même grotte inventée."""
import math
import os
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(
    __file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import conversion as k                              # noqa: E402
import grotte_inventee as g                         # noqa: E402
from conversion import modele as m, tableur, visualtopo     # noqa: E402

try:
    import osgeo.osr                                # noqa: F401
    OSR = True
except ImportError:
    OSR = False
THERION = shutil.which("therion")
CAVERN = shutil.which("cavern") and shutil.which("survexport")


def ecrire(dossier, nom, contenu):
    p = os.path.join(str(dossier), nom)
    with open(p, "wb") as f:
        f.write(contenu if isinstance(contenu, bytes)
                else contenu.encode("utf-8"))
    return p


CAS = {
    "essai.tro": g.tro, "essai.trox": g.trox, "essai.dat": g.compass_dat,
    "essai.text": g.toporobot_text, "essai.tab": g.toporobot_tab,
    "essai.gtx": g.gtx, "essai.srv": g.walls,
    "essai_pt.txt": g.pockettopo_txt, "essai.top": g.pockettopo_top,
    "survey.sql": g.topodroid_sql, "essai.csx": g.csurvey,
    "essai.csv": g.tableur, "v211.cav": lambda: g.cav(211),
    "v225.cav": lambda: g.cav(225), "v508.cav": lambda: g.cav(508),
    "v19.cav": g.cav19}


def nom_attendu(fichier, st):
    if fichier in ("essai.text", "essai.tab", "essai.gtx"):
        return g.STATIONS_TOPOROBOT[st]
    if fichier == "essai.srv":
        return "E." + st
    if fichier == "essai_pt.txt":
        return "1." + st
    return st


@pytest.mark.parametrize("fichier", sorted(CAS))
def test_positions(tmp_path, fichier):
    if fichier in ("v211.cav", "v225.cav", "v508.cav") and not OSR:
        pytest.skip("la convergence demande GDAL")
    p = ecrire(tmp_path, fichier, CAS[fichier]())
    r = k.ouvrir(p)
    assert len(r.cavites) == 1
    c = r.cavites[0]
    pos, morceaux, boucles = m.assembler(c)
    assert len(morceaux) == 1 and not boucles
    # sans déclinaison dans ces deux formats
    rot = 0.0 if fichier in ("essai.csv", "v19.cav") else g.DECL
    attendu = g.positions(rot)
    o = pos[nom_attendu(fichier, "0")]
    for st, p in attendu.items():
        q = pos[nom_attendu(fichier, st)]
        assert math.dist([a - b for a, b in zip(q, o)], p) < 0.02, st


@pytest.mark.parametrize("fichier", sorted(set(CAS) - {
    "essai.csv", "v19.cav"}))
def test_date_declinaison(tmp_path, fichier):
    if fichier.startswith("v") and not OSR:
        pytest.skip("la convergence demande GDAL")
    r = k.ouvrir(ecrire(tmp_path, fichier, CAS[fichier]()))
    s = [s for s in r.cavites[0].seances if s.visees][0]
    assert s.date == g.DATE
    assert abs(s.declinaison - g.DECL) < 0.01


def test_dimensions(tmp_path):
    for fichier in ("essai.tro", "essai.trox", "essai.dat", "essai.text",
                    "essai.gtx", "v225.cav", "v508.cav", "essai.csv"):
        r = k.ouvrir(ecrire(tmp_path, fichier, CAS[fichier]()))
        v = [v for v in r.cavites[0].visees()
             if v.vers == nom_attendu(fichier, "1")][0]
        assert v.dims == pytest.approx((1.0, 2.0, 3.0, 0.5), abs=0.01), \
            fichier


def test_antennes(tmp_path):
    for fichier in ("essai.tro", "essai.top", "essai_pt.txt", "survey.sql",
                    "v211.cav", "v225.cav", "v508.cav"):
        r = k.ouvrir(ecrire(tmp_path, fichier, CAS[fichier]()))
        a = [v for v in r.cavites[0].visees() if v.vers is None]
        assert len(a) == 2, fichier
        assert a[0].de == nom_attendu(fichier, "1")
        assert (a[0].longueur, a[0].azimut, a[0].pente) == pytest.approx(
            (2.0, 135.0, 9.0), abs=0.02), fichier


def test_topodroid_zip(tmp_path):
    p = str(tmp_path / "Essai.zip")
    g.topodroid_zip(p)
    r = k.ouvrir(p)
    c = r.cavites[0]
    assert c.cs == "long-lat" and c.fixes[0][3] == 1500.0
    # la moyenne des répétitions, sans la mesure aberrante ni la supprimée
    v = [v for v in c.visees() if v.vers]
    assert len(v) == 6 and v[0].longueur == pytest.approx(10.0)
    assert any("croquis" in i for i in r.infos)


def test_compass_projet(tmp_path):
    ecrire(tmp_path, "Essai.dat", g.compass_dat())      # casse différente
    r = k.ouvrir(ecrire(tmp_path, "projet.mak", g.compass_mak()))
    c = r.cavites[0]
    assert c.cs == "EPSG:32631"
    assert c.fixes[0][:4] == ("0", 700000.0, 5000000.0, 1500.0)
    v = list(c.visees())
    assert len(v) == 6 and v[5].double and v[5].commentaire == "hors total"


def test_compass_liaisons(tmp_path):
    ecrire(tmp_path, "A.DAT", g.compass_dat())
    ecrire(tmp_path, "B.DAT", g.compass_dat())
    r = k.ouvrir(ecrire(tmp_path, "p.mak", "#A.DAT;\r\n#B.DAT,3;\r\n"))
    assert len(r.cavites) == 2 and len(r.egalites) == 1


def test_degres_minutes_ou_decimaux():
    assert m.degres_minutes(12.30) == pytest.approx(12.5)
    assert m.degres_minutes(-1.1226) == pytest.approx(-1.207, abs=1e-3)
    assert m.degres_minutes(347.75) is None


def test_deg_decimaux_detectes(tmp_path):
    t = ("Version 5.02\n\nTrou X,0,0,0,\nEntree 0\n\nParam Deca Deg Clino "
         "Deg 0.0000 Dir,Dir,Dir Inc Std\n\n0 1 5.00 347.30 -11.39 * * * * N"
         " I\n1 2 5.00 12.75 0.00 * * * * N I\n")
    r = k.ouvrir(ecrire(tmp_path, "a.tro", t))
    v = list(r.cavites[0].visees())
    assert v[0].azimut == 347.30 and v[1].azimut == 12.75
    assert any("décimaux" in a for a in r.avertissements)
    r = visualtopo.lire_tro(str(tmp_path / "a.tro"), "minutes")
    assert list(r.cavites[0].visees())[0].azimut == pytest.approx(347.5)


def test_depart_vide(tmp_path):
    t = ("Version 4.5\nTrou X,0,0,0,\nEntree a\nParam Deca Degd Clino Degd "
         "0.0000 Dir,Dir,Dir Std\na b 5.00 10.00 0.00 * * * * N\n"
         "           c 6.00 20.00 0.00 * * * * N\n")
    v = list(k.ouvrir(ecrire(tmp_path, "a.tro", t)).cavites[0].visees())
    assert [(q.de, q.vers) for q in v] == [("a", "b"), ("b", "c")]


def test_tableau_vierge_rempli_puis_relu(tmp_path):
    """Celui qu'on donne pour recopier un carnet se relit sans rien régler."""
    import re
    import zipfile
    p = tableur.tableau_vierge(str(tmp_path / "carnet.xlsx"))
    F = tableur.feuilles(p)
    assert [n for n, _l in F] == ["Mesures", "Mode d'emploi"]
    assert len(F[0][1][0]) == 11
    with pytest.raises(m.ErreurFormat, match="aucune visée"):
        tableur.lire(p)
    lignes = [("1-20", "1-21", "10,5", "90", "-10", "1", "2", "3", "0,5",
               "12/08/1976", "seuil"), ("", "1-22", "4", "180", "0")]
    xml = "".join("<row r='%d'>%s</row>" % (i, "".join(
        "<c r='%s%d' t='inlineStr'><is><t>%s</t></is></c>"
        % (chr(65 + j), i, t) for j, t in enumerate(l)))
        for i, l in enumerate(lignes, 2))
    q = str(tmp_path / "rempli.xlsx")
    with zipfile.ZipFile(p) as z, zipfile.ZipFile(q, "w") as s:
        for n in z.namelist():
            t = z.read(n).decode("utf-8")
            if n.endswith("sheet1.xml"):
                assert len(re.findall('style="1"', t)) == 4
                t = t.replace("</sheetData>", xml + "</sheetData>")
            s.writestr(n, t)
    V = list(tableur.lire(q).cavites[0].visees())
    assert [(v.de, v.vers, v.longueur, v.azimut, v.pente) for v in V] == [
        ("1-20", "1-21", 10.5, 90.0, -10.0), ("1-21", "1-22", 4.0, 180.0, 0.0)]
    assert V[0].commentaire == "seuil"
    # les titres que le mode d'emploi dit d'écrire
    c = tmp_path / "grades.csv"
    c.write_text("Départ;Arrivée;Début topofil;Fin topofil;Azimut (grades);"
                 "Pente (grades)\n1;2;1000;2000;100;-50\n",
                 encoding="utf-8")
    v = next(iter(tableur.lire(str(c)).cavites[0].visees()))
    assert [round(x, 6) for x in (v.longueur, v.azimut, v.pente)] == [
        10, 90, -45]


def test_tableur_colonnes_designees(tmp_path):
    t = "1 0 100 300 80 45\n2 1 300 700 100 90\n"
    p = ecrire(tmp_path, "vieux.txt", t)
    with pytest.raises(k.ErreurFormat):
        k.ouvrir(p)
    r = tableur.lire(p, 0, dict(de=1, vers=0, debut=2, fin=3, pente=4,
                                azimut=5), 0, dict(
        unite_pente="zenith_gr", etalonnage=0.5))
    v = list(r.cavites[0].visees())
    assert (v[0].longueur, v[0].azimut, v[0].pente) == pytest.approx(
        (1.0, 45.0, 18.0))


def test_nombre():
    assert m.nombre("12,5") == 12.5 and m.nombre("1 234,5") == 1234.5
    assert m.nombre("2   0,5") is None and m.nombre("*") is None
    assert m.ecrire(-0.0001) == "0"


def test_personnes():
    assert m.personnes(["Alain Alex Loïc", "A. Durand, Paul", "X & Y"]) == [
        "Alain/Alex Loïc", "A. Durand", "Paul", "X", "Y"]


def test_noms_sans_collision():
    n = m.Noms()
    assert n("é1") == "e1" and n("e1") == "e1_2" and n("é1") == "e1"
    assert n("P 3@a.b") == "P_3@a.b"


def test_refus_clairs(tmp_path):
    for nom, octets in (("a.xtb", b"x"), ("a.abc", b"x"), ("a.tro", b"x"),
                        ("a.cav", b"\0" * 200), ("a.top", b"Top\x02aaaa"),
                        ("a.svx", b"*begin a\n*end a\n"), ("a.csv", b"x;y"),
                        ("a.cav", b"\x0a\0\0\0Version211" + b"\0" * 900)):
        with pytest.raises(k.ErreurFormat):
            k.ouvrir(ecrire(tmp_path, nom, octets))


def test_reconnaitre_au_contenu(tmp_path):
    # MapToDat enregistre en .DAT1 ; un ancien .cav peut avoir été renommé
    assert k.reconnaitre(ecrire(tmp_path, "x.DAT1",
                                g.compass_dat())).cle == "compass"
    assert k.reconnaitre(ecrire(tmp_path, "x.bak",
                                g.cav(211))).cle == "topocalcr"
    assert k.reconnaitre(ecrire(tmp_path, "x.txt",
                                g.tro())).cle == "visualtopo"


def test_isoles_et_points_perdus(tmp_path):
    t = g.tro().replace("[Configuration", "50 51 5.00 10.00 0.00 * * * * N I"
                        "\r\n[Configuration")
    r = k.ouvrir(ecrire(tmp_path, "a.tro", t))
    r.cavites[0].fixes.append(("perdu", 1.0, 2.0, 3.0, ""))
    b = k.convertir(r, str(tmp_path / "s"))
    assert "50 51 5.00" in open(os.path.join(
        b["dossier"], "visees_sans_lien.th"), encoding="utf-8").read()
    th = open(b["th"], encoding="utf-8").read()
    assert "50 51" not in th and "fix perdu" not in th
    assert "point connu hors du réseau : perdu" in th


def test_ne_rien_ecraser(tmp_path):
    p = ecrire(tmp_path, "essai.tro", g.tro())
    b = k.convertir(k.ouvrir(p), str(tmp_path / "s"))
    assert os.path.isfile(os.path.join(b["dossier"], "Source", "essai.tro"))
    assert "Visées : 6" in open(b["rapport"], encoding="utf-8").read()
    with pytest.raises(FileExistsError):
        k.convertir(k.ouvrir(p), str(tmp_path / "s"))


@pytest.mark.skipif(not CAVERN, reason="cavern absent")
def test_survex_comme_cavern(tmp_path):
    p = ecrire(tmp_path, "essai.svx", g.survex())
    subprocess.run(["cavern", "-q", "-o", str(tmp_path / "o.3d"), p],
                   check=True, capture_output=True)
    subprocess.run(["survexport", "--csv", str(tmp_path / "o.3d"),
                    str(tmp_path / "o.csv")], check=True,
                   capture_output=True)
    P = {}
    for l in open(str(tmp_path / "o.csv")).read().split("\n")[1:]:
        q = l.split(",")
        if len(q) > 3 and q[3]:
            P[q[3].split(".")[-1]] = [float(x) for x in q[:3]]
    a = g.positions(0)
    assert set(a) <= set(P)
    r = k.ouvrir(p)
    assert r.cavites[0].titre == g.NOM and len(r.cavites[0].sous) == 2
    pos = m.assembler(r.cavites[0].sous[0])[0]
    # cavern tourne aussi de la convergence : on compare les longueurs
    for s in ("1", "2", "3", "4", "5"):
        assert math.dist(pos[s], pos["0"]) == pytest.approx(
            math.dist(P[s], P["0"]), abs=0.02)
        assert pos[s][2] - pos["0"][2] == pytest.approx(
            P[s][2] - P["0"][2], abs=0.02)


SVX_STYLES = """*fix 1 0 0 0
*data diving from to tape compass depthchange
1 2 10 0 3
*data cylpolar from to tape compass fromdepth todepth
2 3 10 0 5 9
*data cylpolar from to tape compass depthchange
3 4 10 0 2
*calibrate depth 0 -1
*data diving from to tape compass fromdepth todepth
4 5 10 0 5 9
*calibrate counter 0 2
*data topofil from to fromcount tocount compass clino
5 6 100 110 90 0
*data normal from to backtape compass backcompass clino backclino
6 7 10 90 272 5 -7
*calibrate declination 2
*data normal from to tape compass clino
7 8 10 0 0
*units clino percent
8 9 10 90 100
"""
# positions données par cavern 1.4.4 pour ce fichier
SVX_CAVERN = {"2": (0, 9.54, 3), "3": (0, 19.54, 7), "4": (0, 29.54, 9),
              "5": (0, 38.70, 5), "6": (20, 38.70, 5),
              "7": (29.94, 38.53, 6.05), "8": (29.59, 48.52, 6.05),
              "9": (36.66, 48.77, 13.12)}


def test_survex_tous_les_styles(tmp_path):
    r = k.ouvrir(ecrire(tmp_path, "a.svx", SVX_STYLES))
    assert not r.avertissements
    pos = m.assembler(r.cavites[0])[0]
    for s, p in SVX_CAVERN.items():
        assert math.dist(pos[s], p) < 0.02, s


@pytest.mark.skipif(not THERION, reason="Therion absent")
@pytest.mark.parametrize("fichier", sorted(CAS) + ["essai.svx"])
def test_therion_compile(tmp_path, fichier):
    """Le dossier produit compile, et Therion trouve la bonne longueur."""
    contenu = g.survex if fichier == "essai.svx" else CAS[fichier]
    p = ecrire(tmp_path, fichier, contenu())
    b = k.convertir(k.ouvrir(p), str(tmp_path / "s"), nom="essai")
    r = subprocess.run(["therion", os.path.basename(b["thconfig"])],
                       cwd=b["dossier"], capture_output=True)
    sortie = (r.stdout + r.stderr).decode("utf-8", "replace")
    assert r.returncode == 0 and "error --" not in sortie, sortie[-900:]
    sql = open(os.path.join(b["dossier"], "Outputs", "essai.sql"),
               encoding="utf-8", errors="replace").read()
    import re
    Z = {q[0]: float(q[1]) for q in re.findall(
        r"insert into STATION values \(\d+, '([^']*)', \d+, [-\d.]+, "
        r"[-\d.]+, ([-\d.]+)\)", sql)}
    a = g.positions()
    st = lambda s: s if fichier == "essai.svx" else m.nom_station(
        nom_attendu(fichier, s))
    assert Z[st("5")] - Z[st("0")] == pytest.approx(a["5"][2], abs=0.05)


# ── dessin en plan de TopoCalc'R ────────────────────────────────────────
def _galerie_dessinee():
    """Deux galeries superposées, une couleur de paroi chacune."""
    import struct
    import types
    np = pytest.importorskip("numpy")
    X = np.array([[0, 0, 0], [20, 0, 0], [40, 0, 0], [60, 0, 0],
                  [30, -30, 40], [30, -10, 40], [30, 10, 40],
                  [30, 30, 40]], float)
    entete = b"\0" * 44 + struct.pack("<4d", 2, 2, 1, 1)
    styles = ["Paroi lissée", "Paroi haute"]
    b = entete
    for n, rgb in zip(styles, ((0, 0, 0), (200, 0, 0))):
        b += n.encode("cp1252") + b"\xff" * 4 + bytes(rgb)
    cav = types.SimpleNamespace(
        X=X, b=b, nom="invention.cav", styles=styles, situe=True,
        st={i: dict(nom=str(i), deb=0) for i in range(8)})
    vis = [dict(f=i, t=i + 1, l=20.0, az=0.0, cl=0.0,
                hab=[(0.0, 0.0, 2.0, "", i)], unites=(1, 1, 0.0))
           for i in (0, 1, 2, 4, 5, 6)]
    F, T = (np.array([v[k] for v in vis]) for k in "ft")
    d = X[T, :2] - X[F, :2]
    c = dict(nom="Invention", vis=vis, F=F, T=T,
             A=np.arctan2(d[:, 1], d[:, 0]), textes=[], autres=[],
             st={i: str(i) for i in range(8)})
    PT = np.dtype([("r", "<i4"), ("x", "<f8"), ("y", "<f8")])

    def ligne(base, cote):
        """Paroi à 2 m du cheminement de trois visées."""
        a = []
        for k in range(3):
            for s in np.arange(0, 20 if k < 2 else 20.1, 2.5):
                a.append((base + k, np.hypot(s, 2), cote * np.arctan2(2, s)))
        return np.array(a, PT)
    c["lignes"] = [(ligne(b_, k), s) for b_, s in ((0, 0), (3, 1))
                   for k in (1, -1)]
    return cav, c


def test_dessin_en_polygones():
    pytest.importorskip("shapely", minversion="2.0")
    from conversion import topocalcr_dessin as td
    from conversion import topocalcr_polygones as tp
    cav, c = _galerie_dessinee()
    d = td._Dessin(cav, c, tp).ecrire("invention", lambda n: n)
    assert not d.get("erreur") and not d["perdus"]
    assert d["couverture"] / d["long"] > 0.95
    # deux étages qui se croisent : deux scraps, dans deux couches
    assert len(d["scraps"]) == 2
    L = td.carte(d["scraps"])
    assert L[1] == "break"
    haut = next(s for s in d["scraps"] if s["z"] == 40)
    assert L[0] == haut["nom"]
    for s in d["scraps"]:
        assert 60 * 4 * .9 < s["R"].area < 60 * 4 * 1.1
    assert d["texte"].count("endscrap") == 2
    assert 'station -name "5"' in d["texte"]


def test_dessin_sans_shapely():
    from conversion import topocalcr_dessin as td
    cav, c = _galerie_dessinee()
    d = td._Dessin(cav, c).ecrire("invention", lambda n: n)
    assert d["scraps"] and sum(d["contours"]) == len(d["scraps"])
    assert td.carte(d["scraps"]) == [s["nom"] for s in d["scraps"]]
    assert "scrap TC-invention-1 -projection plan" in d["texte"]


def test_dessin_repli_si_la_geometrie_echoue():
    from conversion import topocalcr_dessin as td

    class Panne:
        @staticmethod
        def dessiner(*_a, **_k):
            raise ValueError("géométrie refusée")
    cav, c = _galerie_dessinee()
    d = td._Dessin(cav, c, Panne).ecrire("invention", lambda n: n)
    assert "géométrie refusée" in d["erreur"] and d["scraps"]
