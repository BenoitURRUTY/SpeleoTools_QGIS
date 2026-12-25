# -*- coding: utf-8 -*-
"""Tableurs (.xlsx, .xls, .ods, .csv, .txt) et export .csv de TopoCalc'R.

Beaucoup de topos anciennes n'existent plus que dans un tableur. Les colonnes
sont reconnues à leur titre ; sinon l'utilisateur les désigne.
"""
import csv
import io
import math
import os
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

from .modele import (Cavite, ErreurFormat, Releve, Seance, Visee, decoder,
                     ecrire, faire_date, lire_octets, nombre)
from .visualtopo import systeme

ROLES = (("de", "Départ"), ("vers", "Arrivée"), ("longueur", "Longueur"),
         ("azimut", "Azimut"), ("pente", "Pente"),
         ("denivele", "Dénivelé"), ("debut", "Topofil début"),
         ("fin", "Topofil fin"), ("gauche", "Gauche"), ("droite", "Droite"),
         ("haut", "Haut"), ("bas", "Bas"), ("date", "Date"),
         ("commentaire", "Commentaire"))
MOTS = {
    "de": r"^(de|depart|point (de )?depart|pt dep(art)?|dep|from|station( de)?"
          r"( depart)?|origine|st dep|du point|repere dep)$",
    "vers": r"^(a|vers|arrivee|point (d )?arrivee|pt arr(ivee)?|arr|to|visee"
            r"|st arr|au point|repere arr)$",
    "longueur": r"^(l|long|longueur|distance|dist|length|tape|lg)\b",
    "azimut": r"^(az|azimut|azimuth|direction|dir|boussole|compas|compass"
              r"|bearing|cap)\b",
    "pente": r"^(p|pente|clino|inclinaison|inclination|clinometre|inc|pte"
             r"|site)\b",
    "denivele": r"^(deniv|denivele|denivelee|dh|dz)\b",
    "debut": r"^(deb|debut)\b.*(tpf|topo|fil|count)|^fromcount",
    "fin": r"^fin\b.*(tpf|topo|fil|count)|^tocount",
    "gauche": r"^(g|l ga|gauche|left|lg gauche|larg(eur)? g(auche)?)$",
    "droite": r"^(d|l dr|droite|right|larg(eur)? d(roite)?)$",
    "haut": r"^(h|h sup|haut|up|plafond|hauteur h(aut(eur)?)?)$",
    "bas": r"^(b|h inf|bas|down|sol|hauteur b(as)?)$",
    "date": r"^date",
    "commentaire": r"^(com|commentaires?|rem|remarques?|obs|observations?"
                   r"|notes?|comments?)\b"}


def _cle(t):
    t = unicodedata.normalize("NFKD", str(t).lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


# ── lecture des feuilles ────────────────────────────────────────────────
def _xlsx(z):
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    rel = "{http://schemas.openxmlformats.org/officeDocument/2006/" \
          "relationships}id"
    textes = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")):
            textes.append("".join(t.text or "" for t in si.iter(ns + "t")))
    liens = {r.get("Id"): r.get("Target") for r in ET.fromstring(
        z.read("xl/_rels/workbook.xml.rels"))}
    F = []
    for s in ET.fromstring(z.read("xl/workbook.xml")).iter(ns + "sheet"):
        cible = liens.get(s.get(rel), "").lstrip("/")
        cible = cible if cible.startswith("xl/") else "xl/" + cible
        if cible not in z.namelist():
            continue
        L = []
        for r in ET.fromstring(z.read(cible)).iter(ns + "row"):
            n = int(r.get("r", len(L) + 1))
            while len(L) < min(n - 1, 200000):
                L.append([])
            ligne = []
            for c in r.iter(ns + "c"):
                m = re.match(r"[A-Z]+", c.get("r", ""))
                if m:
                    i = 0
                    for ch in m.group():
                        i = i * 26 + ord(ch) - 64
                    while len(ligne) < i - 1:
                        ligne.append("")
                v = c.find(ns + "v")
                t = v.text if v is not None and v.text else ""
                if c.get("t") == "s" and t:
                    t = textes[int(t)]
                elif c.get("t") == "inlineStr":
                    t = "".join(q.text or "" for q in c.iter(ns + "t"))
                ligne.append(t)
            L.append(ligne)
        F.append((s.get("name"), L))
    return F


def _ods(z):
    o = "{urn:oasis:names:tc:opendocument:xmlns:%s:1.0}"
    T, X, O = o % "table", o % "text", o % "office"
    F = []
    for t in ET.fromstring(z.read("content.xml")).iter(T + "table"):
        L = []
        for r in t.iter(T + "table-row"):
            ligne = []
            for c in r:
                if not c.tag.startswith(T):
                    continue
                n = int(c.get(T + "number-columns-repeated", 1))
                v = c.get(O + "value") or c.get(O + "date-value") or " ".join(
                    "".join(p.itertext()) for p in c.iter(X + "p"))
                ligne += [v] * min(n, 60)
            while ligne and not ligne[-1]:
                ligne.pop()
            n = int(r.get(T + "number-rows-repeated", 1))
            L += [ligne] * (n if ligne else min(n, 3))
        F.append((t.get(T + "name"), L))
    return F


def _xls(chemin):
    try:
        import xlrd
        w = xlrd.open_workbook(chemin)
        return [(s.name, [["" if c.ctype == 0 else c.value
                           for c in s.row(i)] for i in range(s.nrows)])
                for s in w.sheets()]
    except ImportError:
        pass
    d = None
    try:
        from osgeo import gdal
        gdal.SetConfigOption("OGR_XLS_HEADERS", "DISABLE")
        d = gdal.OpenEx(chemin, gdal.OF_VECTOR, allowed_drivers=["XLS"])
    except Exception:
        pass
    if d is None:
        raise ErreurFormat("cette installation de QGIS ne sait pas lire les "
                           "anciens .xls : réenregistrez le fichier en "
                           ".xlsx, .ods ou .csv.")
    F = []
    for i in range(d.GetLayerCount()):
        c = d.GetLayer(i)
        F.append((c.GetName(), [
            ["" if f.GetField(k) is None else f.GetField(k)
             for k in range(f.GetFieldCount())] for f in c]))
    return F


def feuilles(chemin):
    """[(nom de la feuille, lignes)] ; chaque ligne est une liste."""
    b = lire_octets(chemin)
    if b[:4] == b"\xd0\xcf\x11\xe0":
        return _xls(chemin)
    if zipfile.is_zipfile(chemin):
        with zipfile.ZipFile(chemin) as z:
            if "xl/workbook.xml" in z.namelist():
                return _xlsx(z)
            if "content.xml" in z.namelist():
                return _ods(z)
        raise ErreurFormat("cette archive n'est pas un tableur.")
    if b"\0" in b[:2000] and b[:2] not in (b"\xff\xfe", b"\xfe\xff"):
        raise ErreurFormat("ce n'est ni un tableur ni un fichier texte.")
    texte = decoder(b)
    L = [l for l in texte.splitlines() if l.strip()]
    if not L:
        raise ErreurFormat("fichier vide.")
    votes = {s: sorted(l.count(s) for l in L)[len(L) // 2] for s in "\t;,"}
    sep = max("\t;,", key=lambda s: votes[s])
    if votes[sep] >= 2:
        return [("", [r for r in csv.reader(io.StringIO(texte),
                                            delimiter=sep)])]
    return [("", [l.split() for l in L])]


# ── colonnes ────────────────────────────────────────────────────────────
def _titres(l):
    """{rôle: colonne} et réglages lus dans une ligne de titres."""
    col, regl = {}, {}
    cles = [_cle(t) for t in l]
    if "a" in cles and "b" in cles and cles.index("b") == \
            cles.index("a") + 1:
        col["de"], col["vers"] = cles.index("a"), cles.index("b")
    if "lg" in cles and "ld" in cles:
        col["gauche"], col["droite"] = cles.index("lg"), cles.index("ld")
        if "p" in cles and "pente" in cles:     # plafond et profondeur
            col["bas"] = cles.index("p")
    for j, k in enumerate(cles):
        if not k or len(k) > 60 or j in col.values() or "calc" in k.split():
            continue
        court = re.sub(r"\b(inverse|inv|arriere|en|gr|grd|grades?|degres?|m"
                       r"|metres?|deg|\d+)\b", " ", k)
        court = " ".join(court.split())
        for role, motif in MOTS.items():
            if role in col or not court or not re.search(motif, court):
                continue
            col[role] = j
            if re.search(r"\b(inverse|inv|arriere)\b", k):
                regl[role + "_inverse"] = True
            if role == "pente" and re.search(r"\b0 a 200\b", k):
                regl["unite_pente"] = "zenith_gr"
            elif role == "pente" and re.search(r"\b0 a 180\b", k):
                regl["unite_pente"] = "zenith_deg"
            elif re.search(r"\b(gr|grd|grades?|400)\b", k):
                regl["unite_" + role] = "gr"
            break
    return col, regl


def deviner(lignes):
    """(première ligne de mesures, {rôle: colonne}, réglages devinés)."""
    meilleur = (0, None, {}, {})
    for i, l in enumerate(lignes[:80]):
        candidats = [(i + 1, l)]
        if i + 1 < len(lignes):     # titres sur deux lignes
            s = lignes[i + 1]
            pleines = [q for q in s if str(q).strip()]
            if pleines and sum(nombre(q) is None for q in pleines) > \
                    0.6 * len(pleines):
                n = max(len(l), len(s))
                candidats.append((i + 2, [" ".join(
                    str(q[j]) if j < len(q) else "" for q in (l, s))
                    for j in range(n)]))
        for suite, t in candidats:
            col, regl = _titres(t)
            note = len(col) + 3 * ({"de", "vers"} <= set(col)) + (
                3 * ("longueur" in col or "fin" in col))
            if note > meilleur[0]:
                meilleur = (note, suite, col, regl)
    if meilleur[0] < 9 or not {"de", "vers", "azimut"} <= set(meilleur[2]):
        return None, {}, {}
    return meilleur[1:]


def lire(chemin, feuille=None, colonnes=None, premiere=None, reglages=None,
         **_):
    """`colonnes` : {rôle: indice}, `premiere` : première ligne de mesures."""
    F = feuilles(chemin)
    for _n, L in F:
        if any(_cle(c) == "cavite" for l in L[:3] for c in l[:2]):
            return lire_topocalcr_csv(chemin, L)
    if feuille is None and colonnes is None:
        notes = [len(deviner(L)[1]) for _n, L in F]
        feuille = notes.index(max(notes)) if notes else 0
    nom, L = F[feuille or 0]
    g = dict(reglages or {})
    if colonnes is None:
        i, colonnes, devine = deviner(L)
        if i is None:
            raise ErreurFormat("colonnes non reconnues : indiquez celles du "
                               "départ, de l'arrivée, de la longueur, de "
                               "l'azimut et de la pente.")
        premiere = i
        for k, v in devine.items():
            g.setdefault(k, v)
    if not ({"de", "vers"} <= set(colonnes) and "azimut" in colonnes
            and ("longueur" in colonnes or "fin" in colonnes)):
        raise ErreurFormat("il faut au moins le départ, l'arrivée, la "
                           "longueur (ou le topofil) et l'azimut.")
    r = Releve("Tableur (%s)" % os.path.splitext(chemin)[1].lower(), chemin)
    c = Cavite(os.path.splitext(os.path.basename(chemin))[0])
    r.cavites.append(c)
    seances = {}
    ul = 0.3048 if g.get("unite_longueur") == "ft" else 1.0
    sautees, precedent, compteur, grands = 0, None, None, 0
    zero_z = g.get("unite_pente") in ("zenith_deg", "zenith_gr")
    for n, l in enumerate(L[premiere or 0:], (premiere or 0) + 1):
        def v(role):
            j = colonnes.get(role)
            return l[j] if j is not None and j < len(l) else ""

        def num(role):
            return nombre(re.sub(r"[°'gm\s]+$", "", str(v(role))))
        de, vers = (_station(v(k)) for k in ("de", "vers"))
        brut = ""
        lg = num("longueur")
        if lg is None and "fin" in colonnes:
            a, b = num("debut"), num("fin")
            a = compteur if a is None else a
            compteur = b if b is not None else compteur
            if a is not None and b is not None:
                if g.get("topofil_libre"):
                    b, a = max(a, b), min(a, b)
                b += 100000 if b < a else 0
                lg = (b - a) * (g.get("etalonnage") or 1.0) / 100.0
                brut = "topofil %s→%s" % (ecrire(a, 1), ecrire(b, 1))
        az = num("azimut")
        if lg is None or not (de or vers) or (az is None and num(
                "pente") is None and num("denivele") is None):
            if any(str(q).strip() for q in l):
                sautees += 1
            continue
        lg *= ul
        de = de or precedent
        if de is None:
            sautees += 1
            continue
        grands += (az or 0.0) > 360.0
        az = (az or 0.0) * (0.9 if g.get("unite_azimut") == "gr" else 1.0)
        if g.get("azimut_inverse"):
            az += 180.0
        p = num("pente")
        if p is not None:
            u = g.get("unite_pente", "deg")
            if u == "pct":
                p = math.degrees(math.atan(p / 100.0))
            elif u in ("gr", "zenith_gr"):
                p *= 0.9
            if zero_z:
                p = 90.0 - p
        elif num("denivele") is not None and lg:
            p = math.degrees(math.asin(max(-1, min(
                1, num("denivele") * ul / lg))))
        p = p or 0.0
        if g.get("pente_inverse"):
            p = -p
        d = None
        t = re.findall(r"\d+", str(v("date")))
        if len(t) >= 3:
            d = faire_date(*t[:3]) if len(t[0]) == 4 else faire_date(
                t[2], t[1], t[0])
        if d not in seances:
            seances[d] = Seance(d, declinaison=g.get("declinaison"))
            c.seances.append(seances[d])
        dims = tuple(num(k) for k in ("gauche", "droite", "haut", "bas"))
        antenne = vers in ("", ".", "-", "*")
        seances[d].visees.append(Visee(
            de, None if antenne else vers, lg, az % 360.0, p,
            dims if any(q is not None for q in dims) else None,
            "de" if g.get("dims_depart") else "vers",
            commentaire=str(v("commentaire")).strip(), brut=brut, ligne=n))
        if not antenne:
            precedent = vers
    if not any(True for _q in c.visees()):
        raise ErreurFormat("aucune visée lisible dans ce tableau.")
    titres = dict(ROLES)
    r.informer("Colonnes : " + ", ".join(
        "%s = %s" % (titres[k].lower(), _lettre(j))
        for k, j in sorted(colonnes.items(), key=lambda q: q[1])))
    m = [q for q, a in (
        ("azimut inversé", g.get("azimut_inverse")),
        ("pente inversée", g.get("pente_inverse")),
        ("azimut en grades", g.get("unite_azimut") == "gr"),
        ("pente en grades", g.get("unite_pente") == "gr"),
        ("pente en %", g.get("unite_pente") == "pct"),
        ("pente comptée depuis le zénith", zero_z)) if a]
    if m:
        r.informer("Réglages : " + ", ".join(m) + ".")
    if sautees:
        r.informer("%d ligne(s) sans mesure sautées." % sautees)
    if grands and g.get("unite_azimut") != "gr":
        r.avertir("Des azimuts dépassent 360 : sont-ils en grades ?")
    return r


def _lettre(j):
    t = ""
    j += 1
    while j:
        j, k = divmod(j - 1, 26)
        t = chr(65 + k) + t
    return t


def _station(v):
    if isinstance(v, float) and v == int(v):
        return str(int(v))
    t = str(v).strip()
    return t[:-2] if re.match(r"^\d+\.0$", t) else t


# ── export .csv de TopoCalc'R ───────────────────────────────────────────
def lire_topocalcr_csv(chemin, L):
    r = Releve("TopoCalc'R (export .csv)", chemin)
    c = Cavite(os.path.splitext(os.path.basename(chemin))[0])
    r.cavites.append(c)
    col, cs, conv_u, seance = {}, None, 1.0, None
    date, equipe, decl, titre = None, [], None, ""
    entree = None

    def g(l, k):
        j = col.get(k)
        return str(l[j]).strip() if j is not None and j < len(l) else ""

    def num(t):
        return nombre(re.sub(r"[^\d.,+-]", "", t))
    for l in L:
        l = [str(q) for q in l]
        t = _cle(l[0]) if l else ""
        suite = [q.strip() for q in l[1:]]
        if t == "cavite" and suite and suite[0]:
            c.nom = c.titre = suite[0]
        elif t.startswith("systeme de coordonnees"):
            cs = systeme(l[0].split(":", 1)[-1].strip() or (
                suite[0] if suite else ""))
        elif "az" in [_cle(q) for q in l] and "pente" in [
                _cle(q) for q in l]:
            col = {}
            for j, q in enumerate(l):
                col.setdefault(_cle(q), j)
        elif t.startswith("coordonnees de l entree"):
            entree = l
        elif t.startswith("galerie"):
            titre = suite[0] if suite else ""
            seance = None
        elif t.startswith("date du lever"):
            d = re.findall(r"\d+", suite[0] if suite else "")
            date = faire_date(d[2], d[1], d[0]) if len(d) == 3 else None
            q = re.search(r"(-?)(\d+)[°.](?:\s*(\d+))?", " ".join(suite[1:]))
            decl = None
            if q:
                brut = " ".join(suite[1:])
                k = re.search(r"(-?\d+)°\s*(\d+)'", brut)
                if k:
                    decl = abs(int(k.group(1))) + int(k.group(2)) / 60.0
                    decl = -decl if "-" in k.group(1) else decl
                else:
                    decl = num(suite[-1] if suite[-1] else suite[1])
            equipe, seance = [], None
        elif t.startswith("operateurs"):
            equipe, seance = [q for q in suite if q], None
        elif t.startswith("mesures des azimuts"):
            conv_u = 0.9 if "grades" in " ".join(suite) else 1.0
            seance = None
        elif col and g(l, "de") and g(l, "az"):
            de = g(l, "de")
            vers = re.sub(r"^[\s><^-]*(?:->|>>|><|\^)?\s*", "", g(l, "a"))
            antenne = "-->" in g(l, "a") or not vers
            az, inv = num(g(l, "az")), "i" in g(l, "az")
            if "g" in g(l, "az"):
                conv_u = 0.9
            lg = num(g(l, "l calc")) or num(g(l, "l"))
            pc = g(l, "pente calc")
            p = num(pc) if pc else 0.0
            if az is None or not lg:
                if de and vers and not antenne:     # raccord sans mesure
                    c.egalites.append((de, vers))
                continue
            if "g" in pc:
                p *= 0.9
            az = az * conv_u + (180.0 if inv else 0.0)
            if de == vers and not antenne:  # point de surface de même nom
                de += "_surface"
            if seance is None:
                seance = Seance(date, equipe, decl or None, titre)
                c.seances.append(seance)
            dims = tuple(num(g(l, k)) for k in (
                "l ga", "l dr", "h sup", "h inf"))
            seance.visees.append(Visee(
                de, None if antenne else vers, lg, az % 360.0, p or 0.0,
                dims if any(dims) else None, commentaire=g(
                    l, "commentaires")))
    if not any(True for _q in c.visees()):
        raise ErreurFormat("aucune visée dans cet export de TopoCalc'R.")
    if entree and cs:
        x, y, z = (num(g(entree, k)) for k in "xyz")
        st = next((q.strip() for q in entree[1:] if q.strip()), None)
        stations = {q for v in c.visees() for q in (v.de, v.vers)}
        if x and y and st:
            st = st if st in stations else next(c.visees()).de
            c.cs = cs
            c.fixes.append((st, x, y, z or 0.0, ""))
            c.entrees[st] = c.titre
    r.informer("Un export .csv arrondit les angles à 0,1° et les coordonnées "
               "à 0,1 m : préférez le .cav si vous l'avez.")
    return r


# ── un tableau vierge pour recopier un carnet ───────────────────────────
_VIERGE = (("Départ", 11), ("Arrivée", 11), ("Longueur (m)", 13),
           ("Azimut (degrés)", 16), ("Pente (degrés)", 15), ("Gauche", 9),
           ("Droite", 9), ("Haut", 9), ("Bas", 9), ("Date", 13),
           ("Commentaire", 42))
_CONSIGNES = (
    "Recopier un carnet de topo",
    "",
    "Une ligne par visée, dans la feuille « Mesures ». Ne changez que les "
    "titres, comme indiqué plus bas.",
    "Départ, Arrivée : le nom des stations, tel qu'il est écrit. Laissez "
    "Arrivée vide, ou mettez un point, pour une antenne.",
    "Départ vide : la visée part de l'arrivée précédente.",
    "Longueur en mètres ; Pente positive vers le haut.",
    "Boussole ou clinomètre en grades : écrivez « Azimut (grades) » ou "
    "« Pente (grades) » dans le titre.",
    "Clinomètre à zéro au zénith (Vulcain) : dites-le dans la page "
    "« Convertir une topo ».",
    "Topofil : remplacez le titre « Longueur (m) » par « Fin topofil », et "
    "ajoutez une colonne « Début topofil ».",
    "Gauche, Droite, Haut, Bas : en mètres, à la station d'arrivée. "
    "Facultatif.",
    "Date : 12/08/1976. Répétez-la à chaque ligne : elle donne la "
    "déclinaison magnétique.",
    "Commentaire : ce que dit le carnet, et ce que vous n'êtes pas sûr de "
    "lire.",
    "",
    "Ensuite, dans SpeleoTools : Topo ancienne, « Un carnet de mesures », "
    "« Convertir le tableau rempli… ».")


def tableau_vierge(chemin):
    """Écrit le tableau à remplir. Les stations et les dates sont en format
    texte : sinon Excel change « 1-21 » en « 21-janv »."""
    from xml.sax.saxutils import escape

    def case(ref, t, style):
        return ('<c r="%s" s="%d" t="inlineStr"><is><t>%s</t></is></c>'
                % (ref, style, escape(t)))
    tete = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    m = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    o = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    p = "http://schemas.openxmlformats.org/package/2006/"
    texte = ("Départ", "Arrivée", "Date", "Commentaire")
    mesures = (
        '<worksheet xmlns="%s"><sheetViews><sheetView workbookViewId="0">'
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" '
        'state="frozen"/></sheetView></sheetViews><cols>%s</cols><sheetData>'
        '<row r="1">%s</row></sheetData></worksheet>' % (
            m, "".join('<col min="%d" max="%d" width="%d" style="%d" '
                       'customWidth="1"/>' % (j, j, w, t in texte)
                       for j, (t, w) in enumerate(_VIERGE, 1)),
            "".join(case("%s1" % chr(65 + j), t, 2)
                    for j, (t, _w) in enumerate(_VIERGE))))
    aide = ('<worksheet xmlns="%s"><cols><col min="1" max="1" width="100" '
            'customWidth="1"/></cols><sheetData>%s</sheetData></worksheet>' % (
                m, "".join('<row r="%d">%s</row>' % (i, case(
                    "A%d" % i, t, 2 if i == 1 else 3))
                    for i, t in enumerate(_CONSIGNES, 1))))
    styles = (
        '<styleSheet xmlns="%s"><fonts count="2"><font><sz val="11"/><name '
        'val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/>'
        '</font></fonts><fills count="3"><fill><patternFill patternType="none"'
        '/></fill><fill><patternFill patternType="gray125"/></fill><fill>'
        '<patternFill patternType="solid"><fgColor rgb="FFD3E6E8"/>'
        '</patternFill></fill></fills><borders count="1"><border/></borders>'
        '<cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="4">'
        '<xf xfId="0"/><xf xfId="0" numFmtId="49" applyNumberFormat="1"/>'
        '<xf xfId="0" fontId="1" fillId="2" applyFont="1" applyFill="1"/>'
        '<xf xfId="0" applyAlignment="1"><alignment wrapText="1" '
        'vertical="top"/></xf></cellXfs><cellStyles count="1"><cellStyle '
        'name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>' % m)
    ct = "application/vnd.openxmlformats-officedocument.spreadsheetml."
    with zipfile.ZipFile(chemin, "w", zipfile.ZIP_DEFLATED) as z:
        for nom, t in (
                ("[Content_Types].xml", '<Types xmlns="%scontent-types">'
                 '<Default Extension="rels" ContentType="application/vnd.'
                 'openxmlformats-package.relationships+xml"/><Default '
                 'Extension="xml" ContentType="application/xml"/><Override '
                 'PartName="/xl/workbook.xml" ContentType="%ssheet.main+xml"/>'
                 '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="'
                 '%sworksheet+xml"/><Override PartName="/xl/worksheets/'
                 'sheet2.xml" ContentType="%sworksheet+xml"/><Override '
                 'PartName="/xl/styles.xml" ContentType="%sstyles+xml"/>'
                 '</Types>' % (p, ct, ct, ct, ct)),
                ("_rels/.rels", '<Relationships xmlns="%srelationships">'
                 '<Relationship Id="rId1" Type="%s/officeDocument" Target="xl/'
                 'workbook.xml"/></Relationships>' % (p, o)),
                ("xl/workbook.xml", '<workbook xmlns="%s" xmlns:r="%s"><sheets>'
                 '<sheet name="Mesures" sheetId="1" r:id="rId1"/><sheet name='
                 '"Mode d\'emploi" sheetId="2" r:id="rId2"/></sheets>'
                 '</workbook>' % (m, o)),
                ("xl/_rels/workbook.xml.rels", '<Relationships xmlns="%s'
                 'relationships"><Relationship Id="rId1" Type="%s/worksheet" '
                 'Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type='
                 '"%s/worksheet" Target="worksheets/sheet2.xml"/><Relationship '
                 'Id="rId3" Type="%s/styles" Target="styles.xml"/>'
                 '</Relationships>' % (p, o, o, o)),
                ("xl/styles.xml", styles),
                ("xl/worksheets/sheet1.xml", mesures),
                ("xl/worksheets/sheet2.xml", aide)):
            z.writestr(nom, tete + t)
    return chemin
