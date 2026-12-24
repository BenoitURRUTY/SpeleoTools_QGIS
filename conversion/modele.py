# -*- coding: utf-8 -*-
"""Modèle commun des relevés spéléo et écriture en Therion.

Chaque lecteur (Visual Topo, Compass, TopoCalc'R…) remplit ces objets ; un
seul endroit écrit du Therion. Aucune dépendance à QGIS.

Conventions du modèle, quelles que soient les unités du fichier d'origine :

- longueurs en mètres, angles en degrés décimaux ;
- azimut et pente dans le sens `de` → `vers`, pente positive vers le haut ;
- azimut **tel que lu à la boussole** : la déclinaison est dans la séance
  (`declinaison`, en degrés, positive vers l'est) et jamais ajoutée ;
- `vers` vaut None pour une antenne (habillage).
"""
import collections
import datetime
import math
import os
import re
import unicodedata

VERSION = 1


class ErreurFormat(Exception):
    """Fichier illisible ou d'un format que l'on ne sait pas lire."""


class Visee:
    """Une visée ou une antenne."""

    __slots__ = ("de", "vers", "longueur", "azimut", "pente", "dims",
                 "dims_a", "surface", "double", "sens", "commentaire",
                 "brut", "ligne")

    def __init__(self, de, vers, longueur, azimut, pente, dims=None,
                 dims_a="vers", surface=False, double=False, sens=None,
                 commentaire="", brut="", ligne=0):
        self.de = de
        self.vers = vers
        self.longueur = longueur
        self.azimut = azimut
        self.pente = pente
        self.dims = dims            # (gauche, droite, haut, bas), None = absent
        self.dims_a = dims_a        # station des dimensions : "de" ou "vers"
        self.surface = surface
        self.double = double        # hors développement
        self.sens = sens            # coupe développée : "right", "left", …
        self.commentaire = commentaire
        self.brut = brut            # lecture d'origine, si elle a été convertie
        self.ligne = ligne

    def vecteur(self, rotation=0.0):
        z = math.radians(self.pente or 0.0)
        a = math.radians((self.azimut or 0.0) + rotation)
        h = self.longueur * math.cos(z)
        return h * math.sin(a), h * math.cos(a), self.longueur * math.sin(z)


class Seance:
    """Visées partageant date, équipe et déclinaison."""

    def __init__(self, date=None, equipe=(), declinaison=None, titre="",
                 nord="magnetique", notes=()):
        self.date = date                    # datetime.date ou None
        self.equipe = [e for e in equipe if e and e.strip()]
        self.declinaison = declinaison
        self.titre = titre
        self.nord = nord     # "magnetique", "geographique" ou "quadrillage"
        self.notes = list(notes)
        self.visees = []
        self.ecartees = []      # (visée, raison), écrites en commentaire


class Cavite:
    """Un `survey` Therion : séances, points fixes, raccords, sous-parties."""

    def __init__(self, nom, titre=None):
        self.nom = nom
        self.titre = titre or nom
        self.cs = None                      # « EPSG:… », « long-lat » ou None
        self.fixes = []                     # (station, x, y, z, commentaire)
        self.entrees = {}                   # station → nom
        self.notes = []
        self.seances = []
        self.egalites = []                  # (station, station)
        self.sous = []                      # Cavite
        self.imports = []                   # fichiers lus par « import »
        self.dessin = None                  # voir topocalcr_dessin
        self.source = None                  # fichier, dans une synthèse
        self.stations = None    # noms présents ; None : pas de contrôle
        self.raccord = None     # nom → (cavité, nom) d'une autre source
        self.appelee = True     # False : écrite, mais « input » en attente

    def toutes(self):
        yield self
        for s in self.sous:
            for c in s.toutes():
                yield c

    def visees(self):
        for s in self.seances:
            for v in s.visees:
                yield v


class Releve:
    """Le contenu d'un fichier, prêt à être écrit."""

    def __init__(self, format_, source, cavites=()):
        self.format = format_
        self.source = source
        self.cavites = list(cavites)
        self.egalites = []                  # entre cavités : « a@x », « b@y »
        self.infos = []
        self.avertissements = []

    def avertir(self, message):
        if message not in self.avertissements:
            self.avertissements.append(message)

    def informer(self, message):
        if message not in self.infos:
            self.infos.append(message)

    def toutes(self):
        for c in self.cavites:
            for s in c.toutes():
                yield s


# ── nombres, dates, textes ──────────────────────────────────────────────
def nombre(texte):
    """« 12,5 » ou « 12.5 » → 12.5 ; None si ce n'est pas un nombre."""
    if texte is None:
        return None
    if isinstance(texte, (int, float)):
        return float(texte) if math.isfinite(texte) else None
    t = str(texte).strip().replace("\u202f", "").replace("\xa0", "")
    t = t.replace("\u2212", "-")
    if re.match(r"^[-+]?\d{1,3}( \d{3})+([.,]\d*)?$", t):
        t = t.replace(" ", "")          # séparateur de milliers
    if "," in t and "." not in t:
        t = t.replace(",", ".")
    if not re.match(r"^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$", t):
        return None
    return float(t)


def ecrire(v, decimales=3):
    """Nombre sans zéros inutiles, jamais « -0 »."""
    t = "%.*f" % (decimales, v)
    if "." in t:
        t = t.rstrip("0").rstrip(".")
    return "0" if t in ("-0", "") else t


def faire_date(annee, mois, jour):
    """Date valide ou None ; les années sur deux chiffres sont complétées."""
    try:
        annee, mois, jour = int(annee), int(mois), int(jour)
        if annee < 100:
            annee += 2000 if annee < 60 else 1900
        d = datetime.date(annee, mois, jour)
    except (TypeError, ValueError):
        return None
    return d if d.year >= 1800 else None


def lire_octets(chemin):
    with open(chemin, "rb") as f:
        return f.read()


def decoder(octets, defaut="cp1252"):
    """Texte d'un fichier dont on ne connaît pas l'encodage."""
    if octets[:3] == b"\xef\xbb\xbf":
        return octets[3:].decode("utf-8", "replace")
    if octets[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return octets.decode("utf-16", "replace")
    try:
        return octets.decode("utf-8")
    except UnicodeDecodeError:
        return octets.decode(defaut, "replace")


def lignes(texte):
    return texte.replace("\r\n", "\n").replace("\r", "\n").split("\n")


def degres_minutes(v):
    """ddd.mmss → degrés décimaux ; None si minutes ou secondes ≥ 60."""
    signe = -1 if v < 0 else 1
    t = "%.4f" % abs(v)
    d, f = t.split(".")
    m, s = int(f[:2]), int(f[2:])
    if m >= 60 or s >= 60:
        return None
    return signe * (int(d) + m / 60.0 + s / 3600.0)


# ── noms Therion ────────────────────────────────────────────────────────
def _ascii(texte):
    t = unicodedata.normalize("NFKD", texte)
    return "".join(c for c in t if not unicodedata.combining(c))


def nom_survey(texte, repli="cavite"):
    t = _ascii(texte or "").replace("'", "_")
    t = re.sub(r"[^A-Za-z0-9_-]+", "_", t).strip("_-")
    return t or repli


def nom_station(texte):
    """Nom accepté par Therion, le plus proche possible de l'original."""
    t = _ascii(str(texte)).strip()
    t = t.replace('"', "''").replace("\u2019", "'")
    t = re.sub(r"[^A-Za-z0-9_/+*.,'-]", "_", t)
    if not t or not re.match(r"[A-Za-z0-9_/]", t[0]):
        t = "_" + t
    return t


class Noms:
    """Correspondance nom d'origine → nom Therion, sans collision."""

    def __init__(self):
        self.table = {}
        self.pris = {}

    def __call__(self, nom):
        nom = str(nom)
        if nom not in self.table:
            # « 1@a.b » : on ne nettoie que la station
            base, arobase, reste = nom.partition("@")
            n = b = nom_station(base)
            i = 2
            while self.pris.get(n + arobase + reste, nom) != nom:
                n = "%s_%d" % (b, i)
                i += 1
            n += arobase + reste
            self.pris[n] = nom
            self.table[nom] = n
        return self.table[nom]

    def changes(self):
        return [(a, b) for a, b in self.table.items() if a != b]


def noms_distincts(cavites):
    """Donne à chaque cavité un nom de survey valide et unique."""
    vus = collections.Counter()
    for c in cavites:
        n = nom_survey(c.nom)
        vus[n.lower()] += 1
        c.ident = n if vus[n.lower()] == 1 else "%s_%d" % (
            n, vus[n.lower()])
        noms_distincts(c.sous)


# ── convergence des méridiens ───────────────────────────────────────────
def convergence(cs, x, y):
    """Azimut géographique du nord du quadrillage (°), ou None.

    Therion rapporte tout au nord géographique : des visées déjà rapportées
    au quadrillage doivent recevoir cette valeur en déclinaison.
    """
    m = re.match(r"(?:EPSG:(\d+)|UTM(\d+)([NS]?))$", cs or "", re.I)
    if not m:
        return None
    code = int(m.group(1)) if m.group(1) else (
        (32700 if (m.group(3) or "").upper() == "S" else 32600)
        + int(m.group(2)))
    try:
        from osgeo import osr
        a, b = osr.SpatialReference(), osr.SpatialReference()
        if a.ImportFromEPSG(code) or b.ImportFromEPSG(4326):
            return None
        for s in (a, b):
            s.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
        t = osr.CoordinateTransformation(a, b)
        x1, y1 = t.TransformPoint(x, y)[:2]
        x2, y2 = t.TransformPoint(x, y + 1000.0)[:2]
        return math.degrees(math.atan2(
            (x2 - x1) * math.cos(math.radians((y1 + y2) / 2)), y2 - y1))
    except Exception:
        return None


# ── contrôle : assemblage simple, sans compensation ─────────────────────
def assembler(cavite):
    """Positions relatives, morceaux séparés et boucles d'une cavité.

    Rend `(positions, morceaux, boucles)` ; `boucles` contient l'écart de
    fermeture et la longueur du parcours de chaque boucle simple.
    """
    voisins = collections.defaultdict(list)
    aretes = []
    for s in cavite.seances:
        for v in s.visees:
            if v.vers is None or v.vers == v.de:
                continue
            i = len(aretes)
            d = v.vecteur(s.declinaison or 0.0)
            aretes.append((v.de, v.vers, d, v.longueur))
            voisins[v.de].append((v.vers, d, i, 1))
            voisins[v.vers].append((v.de, d, i, -1))
    for a, b in cavite.egalites:
        i = len(aretes)
        aretes.append((a, b, (0.0, 0.0, 0.0), 0.0))
        voisins[a].append((b, (0.0, 0.0, 0.0), i, 1))
        voisins[b].append((a, (0.0, 0.0, 0.0), i, -1))
    pos, dist, morceaux, utiles = {}, {}, [], set()
    departs = [f[0] for f in cavite.fixes] + list(voisins)
    for d in departs:
        if d in pos or d not in voisins:
            continue
        pos[d], dist[d] = (0.0, 0.0, 0.0), 0.0
        file, morceau = collections.deque([d]), [d]
        while file:
            a = file.popleft()
            for b, w, i, sgn in voisins[a]:
                if b not in pos:
                    pos[b] = tuple(p + sgn * q for p, q in zip(pos[a], w))
                    dist[b] = dist[a] + aretes[i][3]
                    utiles.add(i)
                    file.append(b)
                    morceau.append(b)
        morceaux.append(morceau)
    boucles = []
    for i, (a, b, w, l) in enumerate(aretes):
        if i in utiles:
            continue
        e = math.sqrt(sum((pos[a][k] + w[k] - pos[b][k]) ** 2
                          for k in range(3)))
        boucles.append((e, dist[a] + dist[b] + l, a, b))
    return pos, morceaux, boucles


def bilan(releve):
    """Chiffres d'ensemble, pour le compte rendu et l'aperçu."""
    r = dict(cavites=0, visees=0, antennes=0, longueur=0.0, stations=0,
             fixes=0, boucles=0, morceaux=0, denivele=0.0, seances=0)
    for c in releve.toutes():
        n = 0
        for s in c.seances:
            if s.visees:
                r["seances"] += 1
            for v in s.visees:
                if v.vers is None:
                    r["antennes"] += 1
                    continue
                if v.vers == v.de:          # ligne d'origine de Visual Topo
                    continue
                n += 1
                if not v.surface and not v.double:
                    r["longueur"] += v.longueur
        r["visees"] += n
        r["fixes"] += len(c.fixes)
        if n or c.imports:
            r["cavites"] += 1
        if n:
            pos, morceaux, boucles = assembler(c)
            r["stations"] += len(pos)
            r["boucles"] += len(boucles)
            r["morceaux"] += len(morceaux) - 1
            for m in morceaux:
                z = [pos[k][2] for k in m]
                r["denivele"] = max(r["denivele"], max(z) - min(z))
    return r


# ── écriture ────────────────────────────────────────────────────────────
def _propre(texte):
    return " ".join(str(texte or "").replace("#", "n°").split())


def _guillemets(texte):
    return '"%s"' % " ".join(str(texte).replace('"', "''").split())


def personnes(textes):
    """Noms acceptés par Therion : « prénom nom » ou « prénom/nom composé »."""
    r = []
    for t in textes:
        for n in re.split(r"\s*(?:[,;/&+]|\bet\b|\band\b)\s*", str(t)):
            m = n.replace('"', "").split()
            if len(m) > 2:
                m = [m[0] + "/" + " ".join(m[1:])]
            n = " ".join(m)
            if n and n not in r:
                r.append(n)
    return r


def _entete_seance(s, cavite, o, p):
    if s.titre:
        o.append(p + "# " + _propre(s.titre))
    for n in s.notes:
        o.append(p + "# " + _propre(n))
    if s.date:
        o.append(p + "date %04d.%02d.%02d" % (
            s.date.year, s.date.month, s.date.day))
    for e in personnes(s.equipe):
        o.append(p + "team " + _guillemets(e))
    d = s.declinaison
    if s.nord == "geographique":
        o.append(p + "declination 0 degrees  # azimuts déjà rapportés au "
                 "nord géographique")
    elif s.nord == "quadrillage":
        g = None
        if cavite.fixes and cavite.cs:
            g = convergence(cavite.cs, *cavite.fixes[0][1:3])
        o.append(p + "declination %s degrees  # azimuts rapportés au "
                 "quadrillage%s" % (
                     ecrire((g or 0.0) + (d or 0.0), 4),
                     " : c'est la convergence des méridiens" if g is not None
                     else " (convergence non calculée)"))
    elif d is not None:
        o.append(p + "declination %s degrees" % ecrire(d, 4))


def _seance(s, cavite, noms, o, p):
    o.append(p + "centreline")
    q = p + "  "
    _entete_seance(s, cavite, o, q)
    o += [q + "units length metres", q + "units compass clino degrees",
          q + "data normal from to length compass clino"]
    sens, surface, double, dims, egaux = None, False, False, [], []
    for v in s.visees:
        if v.dims and any(d is not None for d in v.dims):
            st = v.de if v.dims_a == "de" or v.vers is None else v.vers
            dims.append((st, v.dims))
        if v.vers is not None and v.vers == v.de:
            continue
        if v.vers is not None and v.longueur < 0.0005:
            egaux.append((v.de, v.vers))
            continue
        if v.vers is not None:
            if v.sens and v.sens != sens:
                sens = v.sens
                o.append(q + "extend " + sens)
            if v.surface != surface:
                surface = v.surface
                o.append(q + "flags %ssurface" % ("" if surface else "not "))
            if v.double != double:
                double = v.double
                o.append(q + "flags %sduplicate" % (
                    "" if double else "not "))
        notes = [n for n in (_propre(v.commentaire), _propre(v.brut)) if n]
        o.append(q + "%s %s %s %s %s%s" % (
            noms(v.de), "." if v.vers is None else noms(v.vers),
            ecrire(v.longueur), ecrire((v.azimut or 0.0) % 360.0),
            ecrire(v.pente or 0.0),
            "  # " + " | ".join(notes) if notes else ""))
    if dims:
        o.append(q + "data dimensions station left right up down")
        faits = {}
        for st, d in dims:
            faits[st] = [a if a is not None else b for a, b in zip(
                d, faits.get(st, (None,) * 4))]
        for st, d in faits.items():
            o.append(q + "%s %s" % (noms(st), " ".join(
                "-" if a is None else ecrire(a) for a in d)))
    for v, raison in s.ecartees:
        o.append(q + "# écartée : %s %s %s %s %s  (%s)" % (
            noms(v.de), "." if v.vers is None else noms(v.vers),
            ecrire(v.longueur), ecrire((v.azimut or 0.0) % 360.0),
            ecrire(v.pente or 0.0), _propre(raison)))
    o += [p + "endcentreline", ""]
    return egaux


def texte_cavite(c, niveau=0, suite=()):
    """Lignes Therion d'une cavité ; `suite` s'ajoute avant `endsurvey`."""
    p = "  " * niveau
    q = p + "  "
    noms = c.noms = Noms()
    o = [p + "survey %s -title %s" % (c.ident, _guillemets(c.titre)), ""]
    for n in c.notes:
        o.append(q + "# " + _propre(n))
    if c.notes:
        o.append("")
    if c.fixes or c.entrees:
        o.append(q + "centreline")
        if c.fixes and c.cs:
            o.append(q + "  cs " + c.cs)
        for st, x, y, z, com in c.fixes:
            o.append(q + "  fix %s %s %s %s%s" % (
                noms(st), ecrire(x, 8 if c.cs == "long-lat" else 3),
                ecrire(y, 8 if c.cs == "long-lat" else 3), ecrire(z),
                "  # " + _propre(com) if com else ""))
        for st, n in c.entrees.items():
            o.append(q + "  station %s %s entrance" % (
                noms(st), _guillemets(n or c.titre)))
        o += [q + "endcentreline", ""]
    for f in c.imports:
        o += [q + "import %s -surveys use" % _guillemets(f), ""]
    egaux = []
    for s in c.seances:
        if s.visees or s.ecartees:
            egaux += _seance(s, c, noms, o, q)
    for s in c.sous:
        o += texte_cavite(s, niveau + 1)
    faits = set()
    for a, b in list(c.egalites) + egaux:
        cle = frozenset((a, b))
        if a != b and cle not in faits:
            faits.add(cle)
            o.append(q + "equate %s %s" % (noms(a), noms(b)))
    o += list(suite)
    if o[-1]:
        o.append("")
    o += [p + "endsurvey", ""]
    return o


def separer_isoles(cavite):
    """Retire les visées sans lien avec un point connu.

    Therion refuse un morceau de réseau qu'il ne peut pas positionner. On les
    rend à part pour les écrire dans un fichier que rien n'appelle.
    """
    if cavite.sous:
        return []
    _, morceaux, _ = assembler(cavite)
    if not morceaux:
        return []
    tout = set().union(*map(set, morceaux))
    perdus = [f for f in cavite.fixes if f[0] not in tout]
    for f in perdus:
        cavite.notes.append("point connu hors du réseau : %s %s %s %s" % (
            f[0], ecrire(f[1], 6), ecrire(f[2], 6), ecrire(f[3])))
    cavite.fixes = [f for f in cavite.fixes if f[0] in tout]
    fixes = {f[0] for f in cavite.fixes}
    gardes = [m for m in morceaux if fixes & set(m)]
    if not gardes:
        gardes = [max(morceaux, key=len)]
    dedans = set().union(*map(set, gardes))
    otees = []
    for s in cavite.seances:
        hors = [v for v in s.visees if v.de not in dedans]
        if hors:
            s.visees = [v for v in s.visees if v.de in dedans]
            otees.append((s, hors))
    cavite.egalites = [(a, b) for a, b in cavite.egalites if a in dedans]
    cavite.entrees = {a: n for a, n in cavite.entrees.items() if a in dedans}
    return otees


def nom_fichier(chemin):
    return nom_survey(os.path.splitext(os.path.basename(chemin))[0], "releve")
