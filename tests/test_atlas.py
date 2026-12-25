# -*- coding: utf-8 -*-
"""Atlas : ce qui se vérifie sans QGIS (lecture, découpage, liens)."""
import importlib
import os
import re
import struct
import sys
import types

import numpy as np
import pytest

# le paquet, sans exécuter son __init__ qui a besoin de QGIS
if "SpeleoTools" not in sys.modules:
    paquet = types.ModuleType("SpeleoTools")
    paquet.__path__ = [os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))]
    sys.modules["SpeleoTools"] = paquet
lecture, liens, planches, shp = (importlib.import_module(
    "SpeleoTools.atlas." + m) for m in ("lecture", "liens", "planches", "shp"))

rng = np.random.RandomState(3)


# ── shapefile ───────────────────────────────────────────────────────────

def _shp(chemin, genre, formes, champ, valeurs):
    """Un shapefile minimal, lignes ou polygones en 3D, points en 3D."""
    corps = b""
    for i, parts in enumerate(formes):
        P = np.vstack(parts)
        if genre == 11:
            c = struct.pack("<i", 11) + P[0].tobytes() + b"\0" * 8
        else:
            debuts = np.cumsum([0] + [len(p) for p in parts[:-1]])
            c = struct.pack("<i4dii", genre, 0, 0, 1, 1, len(parts), len(P))
            c += debuts.astype("<i4").tobytes()
            c += P[:, :2].astype("<f8").tobytes()
            c += struct.pack("<2d", 0, 1) + P[:, 2].astype("<f8").tobytes()
        corps += struct.pack(">ii", i + 1, len(c) // 2) + c
    with open(chemin + ".shp", "wb") as f:
        f.write(b"\0" * 100 + corps)
    L = [v.encode("utf-8").ljust(20) for v in valeurs]
    with open(chemin + ".dbf", "wb") as f:
        f.write(struct.pack("<4BIHH20x", 3, 126, 1, 1, len(L), 65, 21))
        f.write(champ.encode().ljust(11, b"\0") + b"C" + b"\0" * 4
                + bytes([20, 0]) + b"\0" * 14 + b"\r")
        f.write(b"".join(b" " + v for v in L))


def test_shapefile_anneaux_ouverts_et_accents(tmp_path):
    a = np.array([(0, 0, 5), (4, 0, 5), (4, 4, 5), (0, 3, 6)], float)
    _shp(str(tmp_path / "x"), 15, [[a, a / 2], [a + 1]], "NOM",
         ["Méandre", "b"])
    L = shp.lire(str(tmp_path / "x.shp"))
    assert [q["NOM"] for q, _ in L] == ["Méandre", "b"]
    assert len(L[0][1]) == 2 and np.allclose(L[0][1][0], a)
    assert np.allclose(L[1][1][0], a + 1)
    assert shp.lire(str(tmp_path / "absent.shp")) == []


# ── valeurs relues dans les .th2 ────────────────────────────────────────

def test_valeurs_dans_l_ordre_inverse(tmp_path):
    f = tmp_path / "a.th2"
    f.write_text("""encoding utf-8
scrap S1 -projection plan
point 0 0 station -name 1
point 10 0 height -value [-12 m]
point 10 20 label -text "height -value 3"
point 0 35 height -value +5
line wall
 0 0
 5 5
endline
endscrap
""", encoding="utf-8")
    d = lecture.valeurs_th2([str(f)])
    # le même dessin tourné, agrandi, et dans l'ordre où Therion l'exporte
    a = .7

    def P(x, y):
        return (100 + 2 * (x * np.cos(a) - y * np.sin(a)),
                50 + 2 * (x * np.sin(a) + y * np.cos(a)))
    points = [dict(type=t, xy=P(x, y), valeur="") for t, x, y in (
        ("height", 0, 35), ("label", 10, 20), ("height", 10, 0),
        ("station", 0, 0))]
    assert lecture.attacher_valeurs(points, d["S1"])
    assert [p["valeur"] for p in points] == ["+5", "", "-12 m", ""]
    # un point de plus dans le dessin : on préfère ne rien dire
    points[0]["valeur"] = points[2]["valeur"] = ""
    assert not lecture.attacher_valeurs(points[1:], d["S1"])
    assert points[2]["valeur"] == ""


def test_base_de_therion(tmp_path):
    f = tmp_path / "b.sql"
    f.write_text("""create table SURVEY (ID integer, PARENT_ID integer, \
NAME varchar(9), FULL_NAME varchar(9), TITLE varchar(9));
create table CENTRELINE (ID integer, SURVEY_ID integer, TITLE varchar(4), \
TOPO_DATE date, EXPLO_DATE date, LENGTH real, SURFACE_LENGTH real, \
DUPLICATE_LENGTH real);
create table PERSON (ID integer, NAME varchar(9), SURNAME varchar(9));
create table EXPLO (PERSON_ID integer, CENTRELINE_ID integer);
create table TOPO (PERSON_ID integer, CENTRELINE_ID integer);
begin transaction;
insert into SURVEY values (1, 0, 'a', 'a', 'Trou de l''Ours');
insert into CENTRELINE values (2, 1, NULL, '2001-05-02', NULL, 12.5, 0, 0);
insert into CENTRELINE values (3, 1, NULL, '2024-01-02', NULL, 7.5, 0, 0);
insert into PERSON values (1, 'Bruno', NULL);
insert into PERSON values (2, 'Alice', 'Martin');
insert into TOPO values (1, 2);
insert into TOPO values (2, 2);
insert into TOPO values (2, 3);
insert into SHOT values (1, 2, 3);
commit;
""", encoding="utf-8")
    b = lecture.lire_base(str(f))
    assert b["titres"] == {"a": "Trou de l'Ours"}
    assert b["longueurs"] == {"a": 20.0}
    assert b["topo"] == ["Alice Martin", "Bruno"]
    assert b["annees_topo"] == ("2001", "2024") and b["annees_explo"] == ()
    assert lecture.lire_base(str(tmp_path / "rien.sql"))["topo"] == []


# ── découpage ───────────────────────────────────────────────────────────

def _galerie(n=1500):
    a = np.cumsum(rng.uniform(-.25, .25, n))
    return np.column_stack([np.cumsum(np.cos(a)), np.cumsum(np.sin(a))]) * 3


@pytest.mark.parametrize("scipy", [True, False])
def test_planches_couvrent_tout(scipy, monkeypatch):
    if not scipy:
        monkeypatch.setattr(planches, "_optimiser", lambda *a: None)
    Q, den = _galerie(), 500
    tw, th = 186 * .5, 226 * .5
    T = planches.choisir(Q, tw, th, den, 10)
    bord = planches.BORD * .5
    assert np.any([planches.dans(t, Q, tw, th, bord) for t in T],
                  axis=0).all()
    # pas de planche inutile : bien moins que la longueur ne le ferait croire
    assert len(T) <= 4500 / th * 1.6
    # ce qui s'ajoute va à la fin, le reste ne bouge pas
    plus = np.vstack([Q, Q[:200] + (0, 3 * th)])
    U, n = planches.reprendre(T, plus, tw, th, den)
    assert U[:len(T)] == [list(t) for t in T] and n == len(U) - len(T) > 0
    assert np.any([planches.dans(t, plus, tw, th, bord) for t in U],
                  axis=0).all()
    assert planches.reprendre(T, Q, tw, th, den)[1] == 0


def test_ordre_le_long_du_reseau():
    """Un réseau qui file vers l'est et ondule : on tourne la page, on suit."""
    T = [[100.0 * i, 60 * np.sin(i)] for i in range(9)]
    melange = [T[k] for k in rng.permutation(9)]
    assert planches.ranger(melange, 90, 110) == T
    N = [[60 * np.sin(i), -100.0 * i] for i in range(9)]
    assert planches.ranger([N[k] for k in rng.permutation(9)], 90, 110) == N
    # un massif : chaque planche touche presque toujours la précédente
    G = [[80.0 * (k % 7), 100.0 * (k // 7)] for k in rng.permutation(49)]
    R = np.array(planches.ranger(G, 90, 110))
    pas = np.hypot(*(np.diff(R, axis=0) / (90, 110)).T)
    assert sorted(map(tuple, R)) == sorted(map(tuple, G))
    assert (pas < 1.5).mean() > .9
    assert planches.ranger([[5, 0]], 90, 110) == [[5, 0]]


def test_etaler():
    """Deux planches presque pareilles se partagent la place."""
    x = np.arange(0, 330, 1.5)
    Q = np.vstack([np.column_stack([x, 10 * np.sin(x / 20) + d])
                   for d in (0, 4)])
    den, tw, th = 500, 93.0, 113.0
    T = [[-6, -56], [2, -56], [75, -56], [155, -56], [240, -56]]
    bord = planches.BORD * .5

    def couvre(T):
        return np.any([planches.dans(t, Q, tw, th, bord) for t in T],
                      axis=0).all()
    U = planches.etaler(T, Q, tw, th, den)
    assert couvre(T) and couvre(U) and len(U) == 5
    ecarts = np.diff(sorted(t[0] for t in U))
    assert ecarts.min() > 40, ecarts
    assert max(abs(t[1] + th / 2 - 2) for t in U) < 12     # resté centré


def test_amas():
    a = rng.uniform(0, 30, (200, 2))
    g = planches.amas(np.vstack([a, a + (300, 0), a + (0, 500)]), 40)
    assert [len(set(g[k:k + 200])) for k in (0, 200, 400)] == [1, 1, 1]
    assert len(set(g)) == 3


@pytest.mark.parametrize("w,h,W,H,attendu", [
    (1000, 1000, 800, 800, 1), (700, 4000, 800, 900, 2),
    (4000, 500, 800, 900, 3)])
def test_bandes(w, h, W, H, attendu):
    den, n, sens = planches.bandes(w, h, W, H)
    assert n >= attendu and (n == 1 or sens == ("ns" if h > w else "oe"))
    # les bandes, mises bout à bout, couvrent l'emprise sans trou
    L = planches.cadres((0, 0, w, h), den, n, sens, 0, 0, W, H)
    k = den / 1000
    axe, taille = (1, 5) if sens == "ns" else (0, 4)
    I = sorted((q[axe], q[axe] + q[taille] * k) for q in L)
    if n > 1:
        assert I[0][0] <= .01 and I[-1][1] >= (h, w)[1 - axe] - .01
        assert all(a[1] > b[0] for a, b in zip(I, I[1:]))


def test_projections(tmp_path):
    (tmp_path / "a.th2").write_text(
        "scrap a -projection plan\nendscrap\n"
        "scrap b -scale [0 0 1 0 0 0 1 0 m] -projection [elevation 17]\n"
        "endscrap\nscrap c -proj [elevation  17]\nendscrap\n"
        "scrap d -projection extended\nendscrap\n"
        "scrap e -projection none\nendscrap\n", encoding="utf-8")
    (tmp_path / "a.th").write_text("survey a\ninput a.th2\nendsurvey\n")
    (tmp_path / "a.thconfig").write_text("source a.th\n")
    c = lecture.tc.Thconfig.lire(str(tmp_path / "a.thconfig"))
    assert lecture.projections(c) == [("[elevation 17]", 2), ("extended", 1)]
    assert lecture.nom_projection("[elevation 17]") == "coupe projetée (17°)"
    assert lecture.nom_projection("[elevation 120 grad]") == \
        "coupe projetée (120 grad)"
    assert lecture.nom_projection("elevation") == "coupe projetée"
    assert lecture.nom_projection("extended") == "coupe développée"


# ── liens ───────────────────────────────────────────────────────────────

def _pdf(chemin, n):
    """Un PDF de n pages vides, bâti comme ceux de Qt."""
    objets = {1: b"<</Type /Catalog\n/Pages 2 0 R\n>>",
              2: b"<</Type /Pages\n/Kids\n[\n%s]\n/Count %d\n>>" % (
                  b"".join(b"%d 0 R\n" % (3 + i) for i in range(n)), n)}
    for i in range(n):
        objets[3 + i] = (b"<<\n/Type /Page\n/Parent 2 0 R\n/Annots 99 0 R\n"
                         b"/MediaBox [0 0 595 842]\n>>")
    b, ou = b"%PDF-1.4\n", {}
    for k, o in objets.items():
        ou[k] = len(b)
        b += b"%d 0 obj\n%s\nendobj\n" % (k, o)
    x = len(b)
    b += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objets) + 1)
    b += b"".join(b"%010d 00000 n \n" % ou[k] for k in sorted(ou))
    b += b"trailer\n<<\n/Size %d\n/Root 1 0 R\n>>\nstartxref\n%d\n%%%%EOF\n" \
        % (len(objets) + 1, x)
    with open(chemin, "wb") as f:
        f.write(b)
    return b


def test_liens_et_signets(tmp_path):
    f = str(tmp_path / "a.pdf")
    avant = _pdf(f, 3)
    assert liens.ajouter(f, 297, [(1, 10, 20, 30, 25, 3), (1, 0, 0, 5, 5, 9)],
                         [("Été", 1), ("Fin", 3)],
                         [(1, "r", 1), (3, "D", 1), (4, "A", 1)])
    with open(f, "rb") as h:
        b = h.read()
    assert b.startswith(avant)                    # on ajoute, sans réécrire
    # chaque position de la nouvelle table tombe sur son objet
    debut = int(re.findall(rb"startxref\s+(\d+)", b)[-1])
    ou = liens._positions(b[debut:])
    for n, p in ou.items():
        assert b[p:].startswith(b"%d 0 obj" % n)
    page = b[ou[3]:].split(b"endobj")[0]
    assert page.count(b"/Annots") == 1 and page.count(b"/Subtype/Link") == 1
    assert b"/Dest[5 0 R/Fit]" in page and b"[28.35 771.02 85.04 785.20]" \
        in page
    assert "Été".encode("utf-16-be").hex().upper().encode() in b
    assert b"/Count 2" in b and b"/Outlines" in b[ou[1]:]
    # le lecteur affiche i, ii, 1 : les numéros imprimés
    assert b"/PageLabels<</Nums[0<</S/r/St 1>>2<</S/D/St 1>>]>>>>" in \
        b[ou[1]:]


def test_pdf_inconnu_laisse_tel_quel(tmp_path):
    f = tmp_path / "a.pdf"
    f.write_bytes(b"%PDF-1.7\nstartxref\n0\n%%EOF")
    assert not liens.ajouter(str(f), 297, [(1, 0, 0, 1, 1, 1)])
    assert f.read_bytes().endswith(b"%%EOF")
