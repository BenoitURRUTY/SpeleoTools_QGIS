# -*- coding: utf-8 -*-
"""Une grotte inventée, écrite dans tous les formats que le plugin sait lire.

Aucune donnée réelle : les tests vérifient que chaque lecteur redonne les
mêmes positions.
"""
import datetime
import math
import struct
import zipfile

NOM = "Trou d'Essai"
DATE = datetime.date(2015, 6, 14)
DECL = 1.5                  # 1°30'
FIXE = ("0", 700000.0, 5000000.0, 1500.0)       # EPSG:32631, pris au hasard

# départ, arrivée, longueur (m), azimut (°), pente (°), (G, D, H, B)
VISEES = [
    ("0", "1", 10.0, 90.0, -18.0, (1.0, 2.0, 3.0, 0.5)),
    ("1", "2", 12.5, 45.0, 9.0, (0.5, 0.5, 1.0, 1.5)),
    ("2", "3", 8.0, 351.0, -45.0, (1.5, 1.0, 2.0, 1.0)),
    ("3", "4", 20.0, 0.0, -90.0, (2.0, 2.0, 20.0, 0.0)),
    ("4", "5", 6.4, 207.0, 27.0, (0.4, 0.8, 1.2, 1.0)),
    ("2", "6", 15.0, 180.0, 0.0, (1.0, 1.0, 2.5, 1.5)),
]
ANTENNES = [("1", 2.0, 135.0, 9.0), ("4", 3.5, 27.0, 0.0)]


def positions(rotation=DECL):
    p = {"0": (0.0, 0.0, 0.0)}
    for de, vers, l, a, c, _d in VISEES:
        a, c = math.radians(a + rotation), math.radians(c)
        p[vers] = tuple(x + y for x, y in zip(p[de], (
            l * math.cos(c) * math.sin(a), l * math.cos(c) * math.cos(a),
            l * math.sin(c))))
    return p


def tro():
    """Visual Topo : topofil et Vulcain, grades inversés, degrés-minutes."""
    o = ["Version 5.12", "Verification 1", "",
         "Trou %s,700.00000,5000.00000,1500.00,UTM31E" % NOM, "Club Essai",
         "Entree 0", "Toporobot 0", "Couleur 0,0,0", ""]
    p = "Param %s Dir,Dir,Dir Arr Std 14/06/2015 M"
    f = "%-10s %-10s %s %8.2f %8.2f %s N I * N"
    d = lambda v: " ".join("%6.2f" % q for q in v[5])
    v = VISEES
    # topofil étalonné à 0,98 cm par graduation, avec un tour de compteur
    o += ["", p % "Topof 0.980 Gra Vulc Gra 1.3000", ""]
    compteur = 99500.0
    for q in v[:2]:
        fin = compteur + q[2] * 100 / 0.98
        o.append(f % (q[0], q[1], "%9.2f %9.2f" % (compteur, fin % 100000),
                      q[3] / 0.9, (90 - q[4]) / 0.9, d(q)))
        compteur = fin % 100000
    # visées inverses, en grades
    o += ["", "Param Deca Gra Clino Gra 1.3000 Inv,Inv,Dir Arr Std "
          "14/06/2015 M", ""]
    q = v[2]
    o.append(f % (q[0], q[1], "%9.2f" % q[2], (q[3] + 180) % 360 / 0.9,
                  -q[4] / 0.9, d(q)))
    # degrés-minutes
    o += ["", p % "Deca Deg Clino Deg 1.3000", ""]
    for q in v[3:]:
        o.append(f % (q[0], q[1], "%9.2f" % q[2], q[3], q[4], d(q)))
    o += ["%-10s %-10s %9.2f %8.2f %8.2f * * * * N E * M" % (
        a, "*", l, z, c) for a, l, z, c in ANTENNES]
    return "\r\n".join(o + ["", "[Configuration 5.12]", ""])


def trox():
    o = ['<?xml version="1.0" encoding="utf-8"?>', "<VisualTopo>",
         "<Version>5.13</Version>", "<Cavite><Nom>%s</Nom>" % NOM,
         '<Coordonnees X="700" Y="5000" Z="1500" Projection="UTM31"/>',
         "<Entree>0</Entree></Cavite>", "<Mesures>",
         '<Param InstrDist="Deca" UnitDir="Gra" InstrPte="Clino" '
         'UnitPte="Degd" Declin="1.3000" SensDir="Inv" SensPte="Dir" '
         'SensLar="Dir" DimPt="Arr" Date="2015-06-14">']
    for de, a, l, z, c, d in VISEES:
        o.append('<Visee Dep="%s" Arr="%s" Long="%.2f" Az="%.2f" Pte="%.2f" '
                 'G="%s" D="%s" H="%s" B="%s"/>' % (
                     (de, a, l, (z + 180) % 360 / 0.9, c) + d))
    return "\n".join(o + ["</Param>", "</Mesures>", "</VisualTopo>"])


def compass_dat():
    p = 1 / 0.3048
    o = [NOM, "SURVEY NAME: A", "SURVEY DATE: 6 14 2015  COMMENT:essai",
         "SURVEY TEAM:", "Jean Dupont,Marie Durand",
         "DECLINATION: 1.50  FORMAT: DMMDLRUDLADadBT  CORRECTIONS: 0.50 "
         "-1.00 0.10 CORRECTIONS2: 0.50 0.00", "",
         "FROM TO LEN BEAR INC LEFT UP DOWN RIGHT AZM2 INC2 FLAGS COMMENTS",
         ""]
    for i, (de, a, l, z, c, d) in enumerate(VISEES):
        inv = ("%.2f %.2f" % ((z + 180) % 360 - 0.5, -c) if i % 2
               else "-999.00 -999.00")
        o.append("%s %s %.3f %.2f %.2f %.2f %.2f %.2f %.2f %s%s" % (
            de, a, l * p - 0.1, z - 0.5, c + 1.0, d[0] * p, d[2] * p,
            d[3] * p, d[1] * p, inv, " #|L# hors total" if i == 5 else ""))
    # un raccourci que Compass ignore : il ne doit pas créer de boucle
    o.append("0 5 1.00 0.00 0.00 0 0 0 0 -999 -999 #|X#")
    return "\r\n".join(o) + "\r\n\x0c\r\n\x1a"


def compass_mak():
    return ("@700000.000,5000000.000,1500.000,31,2.0;\r\n&WGS 1984;\r\n"
            "/un commentaire/\r\n#ESSAI.DAT,0[m,700000.0,5000000.0,1500.0];"
            "\r\n")


def survex():
    o = ["; essai", "*begin essai", "*title \"%s\"" % NOM, "*cs EPSG:32631", "*cs out EPSG:32631",
         "*fix a.0 700000 5000000 1500", "*entrance a.0", "*begin a",
         "*date 2015.06.14", "*team \"Jean Dupont\" notes",
         "*declination 1.5 degrees", "*units compass clino grads",
         "*calibrate tape +0.2",
         "*data normal from to compass clino tape"]
    v = VISEES
    for de, a, l, z, c, _d in v[:3]:
        o.append("%s %s %.4f %.4f %.3f" % (de, a, z / 0.9, c / 0.9, l + 0.2))
    o += ["1 .. %.4f %.4f %.3f" % (135 / 0.9, 9 / 0.9, 2.2),
          "*units default", "*calibrate default", "*declination 1.5 degrees",
          "3 4 - DOWN 20 ; puits"]
    o += ["*data diving from to tape compass fromdepth todepth",
          "4 5 6.4 207 10 %.5f" % (10 + 6.4 * math.sin(math.radians(27))),
          "*end a", "*begin b",
          "*data normal station newline tape compass clino", "2",
          "15 171.5 0", "6", "*end b", "*equate a.2 b.2", "*end essai"]
    # la partie b n'a ni date ni déclinaison : azimut 180 + 1,5 lu tel quel
    return "\n".join(o).replace("15 171.5 0", "15 181.5 0")


def walls():
    p = 1 / 0.3048
    v = VISEES
    o = ["; essai", "#Units Feet Order=DAV Decl=1.5 IncA=-1",
         "#Date 2015-06-14", "#Prefix E"]
    for de, a, l, z, c, d in v[:3]:
        o.append("%s\t%s\t%.4f\t%.3f\t%.3f\t<%.3f,%.3f,%.3f,%.3f>" % (
            (de, a, l * p, z + 1, c) + tuple(q * p for q in (
                1.0, 1.0, 1.0, 1.0))))
    o += ["#Units Save Meters IncA=0 A=G V=P",
          "3 4 20 -- -90d ;puits",
          "4 5 6.4 %.4f %.5f #S L" % (
              207 / 0.9, 100 * math.tan(math.radians(27))),
          "1 - 2 %.4f %.5f" % (135 / 0.9, 100 * math.tan(math.radians(9))),
          "#Units Restore", "#Units meters IncA=0", "#[", "9 9 9", "#]",
          "2 6 15 S0E/N0E 0/0",
          "#Fix 0 700000 5000000 1500 (R5,?) /entrée",
          "#Flag 0 /Entrance"]
    return "\n".join(o)


def _toporobot(onglets):
    def ligne(s, st, code, exp, *v):
        if onglets:
            return "\t".join(str(q) for q in (s, st, code, 1, exp) + v)
        return " %5d%6d%4d%4d%4d" % (s, st, code, 1, exp) + "".join(
            "%8.2f" % q if isinstance(q, float) else (
                "%8d" % q if isinstance(q, int) else " " + q) for q in v)
    o = [ligne(-6, 1, 1, 1, NOM),
         ligne(-5, 1, 1, 1, 700000.0, 5000000.0, 1500.0, 1, 0)
         if onglets else " %5d%6d%4d%4d%4d%12.2f%12.2f%12.2f%8d%8d" % (
             -5, 1, 1, 1, 1, 700000, 5000000, 1500, 1, 0)]
    if onglets:
        o.append(ligne(-2, 1, 1, 1, "14/06/15", "Dupont", "Durand", 0, 1.5))
    else:
        o.append(" %5d%6d%4d%4d%4d  %-10s%-14s%-12s%2d%8.2f" % (
            -2, 1, 1, 1, 1, "14/06/15", "Dupont", "Durand", 0, 1.5))
    o += [ligne(-1, 1, 1, 1, 400.0, 360.0, 0.05, 1.0, 1.0, 100.0),
          ligne(-1, 2, 1, 1, 350.0, 350.0, 0.05, 1.0, 1.0, 100.0)]
    # série 1 : 0-1-2-3-4-5 ; série 2 : part de 1.2 et va en 6
    o += [ligne(1, -2, 1, 1, "Principale"),
          ligne(1, -1, 1, 1, 1, 0, 1, 5, 5, 0, 0),
          ligne(1, 0, 1, 1, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)]
    for i, (_de, _a, l, z, c, d) in enumerate(VISEES[:5], 1):
        if i % 2:
            o.append(ligne(1, i, 1, 1, l, z / 0.9, c, *d))
        else:
            o.append(ligne(1, i, 2, 1, l, (z + 180) % 360, -c, *d))
    o.append("(un commentaire")
    q = VISEES[5]
    o += [ligne(2, -2, 1, 1, "Affluent"),
          ligne(2, -1, 1, 1, 1, 2, 2, 1, 1, 0, 0),
          ligne(2, 0, 1, 1, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
          ligne(2, 1, 1, 1, q[2], q[3] / 0.9, q[4], *q[5])]
    return o


def toporobot_text():
    return "\r".join(_toporobot(False)) + "\r"      # fins de ligne Mac


def toporobot_tab():
    return "\n".join(_toporobot(True))


STATIONS_TOPOROBOT = {"0": "1.0", "1": "1.1", "2": "1.2", "3": "1.3",
                      "4": "1.4", "5": "1.5", "6": "2.1"}


def gtx():
    tir = ('<Shot Code="1" Trip="1" Length="%.3f" Az="%.3f" Incl="%.3f" '
           'Left="%s" Right="%s" Up="%s" Down="%s"/>')
    s = lambda q: tir % ((q[2], q[3], 90 - q[4]) + q[5])
    zero = tir % (0, 0, 0, 0, 0, 0, 0)
    return "\n".join([
        '<?xml version="1.0" encoding="utf-8"?>', "<GHTopo>", "<General>",
        '<Cavite FolderName="%s" CoordsSystemEPSG="32631"/>' % (
            "Trou d&apos;Essai"), "</General>",
        "<Entrances>", '<Entrance Numero="1" Name="Trou" RefSerie="1" '
        'RefPoint="0" X="700000" Y="5000000" Z="1500"/>', "</Entrances>",
        "<Codes>", '<Code Numero="1" CompassUnit="360" ClinoUnit="361" '
        'FactLong="1"/>', "</Codes>", "<Seances>",
        '<Trip Numero="1" Date="2015-06-14" Surveyor1="Dupont" '
        'Declination="1.5"/>', "</Seances>", "<Series>",
        '<Serie Numero="1" Name="P" SerDep="1" PtDep="0" SerArr="1" '
        'PtArr="5"><Stations>', zero] + [s(q) for q in VISEES[:5]] + [
            "</Stations></Serie>",
            '<Serie Numero="2" Name="A" SerDep="1" PtDep="2" SerArr="2" '
            'PtArr="1"><Stations>', zero, s(VISEES[5]),
            "</Stations></Serie>", "</Series>", "<AntennaShots>",
            '<AntennaShot SerDep="1" PtDep="1" Length="2" Az="135" '
            'Incl="81"/>', "</AntennaShots>", "</GHTopo>"])


def pockettopo_txt():
    o = ["%s (m, 360)" % "Trou d Essai", "",
         '[1]: 2015/06/14  1.50 "essai"', ""]
    o.append("1.0\t\t0.000\t0.00\t0.00 [1]")
    for de, a, l, z, c, _d in VISEES:
        for _i in range(3):         # chaque visée est notée trois fois
            o.append("1.%s\t1.%s\t%.3f\t%.2f\t%.2f\t> [1]" % (
                de, a, l, z, c))
    for de, l, z, c in ANTENNES:
        o.append('1.%s\t\t%.3f\t%.2f\t%.2f [1] "bord"' % (de, l, z, c))
    return "\r\n".join(o)


def pockettopo_top():
    u = lambda v: struct.pack("<h", ((int(round(v * 65536 / 360)) + 32768)
                                     % 65536) - 32768)
    st = lambda n: struct.pack("<I", 0x80000001 + int(n))
    vide = struct.pack("<I", 0x80000000)
    texte = lambda t: bytes([len(t.encode())]) + t.encode()
    ticks = (datetime.datetime(2015, 6, 14) - datetime.datetime(1, 1, 1)
             ).days * 864000000000
    b = b"Top\x03" + struct.pack("<i", 1) + struct.pack("<q", ticks) \
        + texte("essai") + u(DECL)
    tirs = [(st(d), st(a), l, z, c, "") for d, a, l, z, c, _ in VISEES] + [
        (st(d), vide, l, z, c, "bord") for d, l, z, c in ANTENNES]
    b += struct.pack("<i", len(tirs))
    for d, a, l, z, c, t in tirs:
        b += d + a + struct.pack("<i", int(round(l * 1000))) + u(z) + u(c) \
            + struct.pack("<BBh", 2 if t else 0, 0, 0) + (
                texte(t) if t else b"")
    return b + struct.pack("<i", 1) + st("0") + struct.pack(
        "<qqi", 700000000, 5000000000, 1500000) + texte("GPS") + b"\0" * 24


def topodroid_sql():
    o = ['INSERT into surveys values( 7, "Essai", "2015.06.14", "Jean '
         'Dupont, Marie Durand", 1.5000, "note", "0", 0, 0, 0, 0 );']
    n = 0

    def tir(de, a, l, z, c, ext=1, leg=0, statut=0):
        nonlocal n
        n += 1
        o.append('INSERT into shots values( 7, %d, "%s", "%s", %.4f, %.4f, '
                 '%.4f, 0.00, 1.00, 1.00, 1.00, %d, 0, %d, %d, "", 0, 1, 0, '
                 '0.00, "" );' % (n, de, a, l, z, c, ext, leg, statut))
    for de, a, l, z, c, _d in VISEES:
        tir(de, a, l, z, c)
        tir("", "", l + 0.02, z, c, 2, 1)       # répétitions
        tir("", "", l - 0.02, z, c, 2, 1)
        tir("", "", l, z + 40, c, 2, 0)         # aberrante, sans « leg »
    for de, l, z, c in ANTENNES:
        tir(de, "", l, z, c, 2)
    tir("5", "99", 50.0, 0.0, 0.0, 1, 0, 1)     # supprimée
    o.append('INSERT into fixeds values( 7, -1, "0", 5.5, 45.1, 1550.0, '
             '1500.0, "gps", 0, 2, "", 0.0, 0.0, 0.0, 2, 2, 0.0 );')
    return "\n".join(o) + "\n"


def topodroid_zip(chemin):
    with zipfile.ZipFile(chemin, "w") as z:
        z.writestr("manifest", "6.4.50 604050\n60\nEssai\n2015.06.14\n")
        z.writestr("survey.sql", topodroid_sql())
        z.writestr("Essai-1p.tdr", b"\0")


def csurvey():
    o = ['<?xml version="1.0"?>', '<csurvey version="1.11">', "<properties>",
         '<sessions><session date="2015-06-14" description="s1" '
         'team="Dupont" declination="1.5"/></sessions>', "</properties>",
         "<segments>"]
    for de, a, l, z, c, d in VISEES:
        o.append('<segment cave="Essai" session="20150614_s1" from="%s" '
                 'to="%s" distance="%s" bearing="%s" inclination="%s" l="%s" '
                 'r="%s" u="%s" d="%s"/>' % ((de, a, l, z, c) + d))
    o.append('<segment cave="Essai" session="20150614_s1" from="1" '
             'to="1(1)" splay="1" distance="2" bearing="135" '
             'inclination="9"/>')
    return "\n".join(o + ["</segments>", "</csurvey>"])


def tableur():
    """Titres sur deux lignes, grades et zéro au zénith, comme autrefois."""
    o = ["Topo du trou;;;;;;;;;", "Repere;;Longueur;Azimut;Pente;Largeur G;"
         "Largeur D;Hauteur H;Hauteur B;Commentaires",
         "dep;arr;(m);(400 GRD);(0 à 200);(m);(m);(m);(m);"]
    for de, a, l, z, c, d in VISEES:
        o.append(";".join([de, a] + [("%.3f" % q).replace(".", ",") for q in (
            (l, z / 0.9, (90 - c) / 0.9) + d)] + ["x"]))
    return "\r\n".join(o)


def cav(version):
    """Un .cav minimal, avec la disposition observée pour cette version."""
    i4 = lambda *v: struct.pack("<%di" % len(v), *v)
    f8 = lambda *v: struct.pack("<%dd" % len(v), *v)
    s = lambda t: i4(len(t.encode("cp1252"))) + t.encode("cp1252")
    neuf = version >= 500
    conv = 1.83     # recalculée par le lecteur ; voir `convergence_essai`
    conv = convergence_essai(conv)
    P = positions(DECL - conv)
    noms = list(P)
    b = s("Version%d" % version) + s("Essai") + b"\0" * 8 + s("UTM") \
        + i4(31) + i4(2) + s("Jean Dupont") + s("Marie Durand") + b"\0" * 60
    b += s(NOM) + i4(1)
    jours = (DATE - datetime.date(1899, 12, 30)).days
    b += f8(jours, 0.0, 1.0, 1.0, DECL) + b"\0" * 28 + i4(2, 0, 1) \
        + i4(0, 1, 2, 3) + i4(0) + b"\0" * (18 if neuf else 17)
    dims = {q[1]: q[5] for q in VISEES}
    dist = {"0": 0.0}
    for de, a, l, *_r in VISEES:
        dist[a] = dist[de] + l
    for k, n in enumerate(noms):
        x, y, z = (p + q for p, q in zip(P[n], FIXE[1:]))
        g, d, h, bas = dims.get(n, (0, 0, 0, 0))
        b += i4(k, max(k - 1, 0), -1) + f8(x, y, z, dist[n], d, g, h, bas)
        b += (b"\0" + i4(-1)) if neuf else (b"\0" * 8 + i4(1, -1))
        b += s(n) + i4(1) + s("point %s" % n) + b"\0" * 20
    b += b"\0" * 40 + i4(len(VISEES))
    for i, (de, a, l, z, c, _d) in enumerate(VISEES):
        inv = i == 1        # une visée relevée à l'envers
        L = [q for q in ANTENNES if q[0] == a]
        r = i4(noms.index(de), noms.index(a)) + b"\0" + i4(0) + f8(
            ((z + 180) % 360 if inv else z) / 0.9,
            (-c if inv else c) / 0.9, l)
        r += b"\0" * ((74 if neuf else 89) - len(r)) + i4(len(L))
        for q in L:
            t = "bord"
            e = (b"\0" + i4(-1)) if version >= 224 else i4(
                noms.index(a), -1)
            e += f8(q[2] / 0.9, q[3] / 0.9, q[1])
            oc, reste = (66, 8) if neuf else (
                (81, 8) if version >= 224 else (84, 0))
            r += e + b"\0" * (oc - len(e)) + s(t) + b"\0" * reste
        b += r
    return b + b"\0" * 500


def convergence_essai(defaut):
    from conversion.modele import convergence
    c = convergence("EPSG:32631", FIXE[1], FIXE[2])
    return defaut if c is None else c


def cav19():
    """TopoCalc'R de 2011 : azimuts en grades, pentes en degrés."""
    i4 = lambda *v: struct.pack("<%di" % len(v), *v)
    s = lambda t: i4(len(t.encode("cp1252"))) + t.encode("cp1252")
    P = positions(0.0)
    noms = [q[1] for q in VISEES]
    b = s("Version19") + s("Essai") + b"\0" * 40 + s("Altitudes") \
        + b"\0" * 60 + i4(1) + s("0") + b"\0" * 8 + i4(2) + b"\0" * 80
    b += struct.pack("<d", (DATE - datetime.date(1899, 12, 30)).days)
    b += b"\0" * 30
    for de, a, l, z, c, _d in VISEES:
        prec = noms.index(de) if de in noms else 0
        r = i4(prec, -1, 0) + struct.pack(
            "<4d", z / 0.9, c, l, l * math.cos(math.radians(c)))
        r += b"\0" * 16 + struct.pack("<3d", *P[a])
        r += b"\0" * (160 - len(r)) + s(a) + s("com") + b"\0" * 20
        b += r
    return b + b"\0" * 300
