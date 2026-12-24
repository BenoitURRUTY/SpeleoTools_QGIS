# -*- coding: utf-8 -*-
"""Réseau de stations tiré d'un ou plusieurs relevés, et comparaison.

Un `Graphe` met à plat les cavités, sous-parties et raccords de plusieurs
sources. `comparer` retrouve dans une source les visées déjà présentes dans
une autre : d'abord d'après les mesures, de proche en proche, sans se fier aux
noms ; puis, là où les mesures diffèrent, d'après les noms.
"""
import collections
import math
import re

import numpy as np

from .modele import convergence


def cle_nom(nom):
    """Forme d'un nom de station pour la comparaison : « Me52-3 » = « me52.3 »."""
    return re.sub(r"[^a-z0-9]+", ".", str(nom).lower()).strip(".")


class Arete:
    __slots__ = ("i", "j", "v", "s", "c", "brut", "mag", "vec", "active")

    def __init__(self, i, j, v, s, c):
        self.i, self.j, self.v, self.s, self.c = i, j, v, s, c
        self.brut = v.vecteur(0.0)
        self.mag = v.vecteur(s.declinaison or 0.0)
        self.vec = self.mag             # rapporté au quadrillage par situer()
        self.active = True


class Cav:
    """Une cavité mise à plat."""

    __slots__ = ("source", "cavite", "chemin", "index")

    def __init__(self, source, cavite, chemin, index):
        self.source, self.cavite = source, cavite
        self.chemin, self.index = chemin, index

    @property
    def titre(self):
        return self.cavite.titre


class Graphe:
    def __init__(self):
        self.sources = []           # (relevé, étiquette)
        self.cavites = []           # Cav
        self.noms, self.cav = [], []
        self.pere = []
        self.index = {}             # (cavité, nom) → nœud
        self.aretes, self.antennes = [], []
        self.fixes = []             # (nœud, cs, x, y, z, commentaire)
        self.entrees = []           # (nœud, nom)
        self.perdues = []           # raccords vers une station introuvable
        self.position = {}          # racine → (x, y, z), après situer()
        self.cs = None

    # ── construction ────────────────────────────────────────────────
    def noeud(self, k, nom):
        q = self.index.get((k, nom))
        if q is None:
            q = self.index[(k, nom)] = len(self.noms)
            self.noms.append(nom)
            self.cav.append(k)
            self.pere.append(q)
        return q

    def racine(self, i):
        p = self.pere
        while p[i] != i:
            p[i] = p[p[i]]
            i = p[i]
        return i

    def unir(self, a, b):
        a, b = self.racine(a), self.racine(b)
        if a != b:
            self.pere[max(a, b)] = min(a, b)

    def ajouter(self, releve, etiquette=""):
        """Met un relevé à plat ; rend le numéro de la source."""
        n = len(self.sources)
        self.sources.append((releve, etiquette))
        ou, enfants, parent = {}, {}, {}

        def descendre(c, chemin, haut):
            k = len(self.cavites)
            self.cavites.append(Cav(n, c, chemin, k))
            if getattr(c, "transparent", False) and haut is not None:
                ou[id(c)] = ou[id(haut)]
            else:
                ou[id(c)] = k
            parent[id(c)] = haut
            enfants[id(c)] = c.sous
            for s in c.sous:
                descendre(s, chemin + (s.nom,), c)
        for c in releve.cavites:
            descendre(c, (c.nom,), None)

        def trouver(c, nom, creer=True):
            """Nœud de « 1@a.b » vu depuis la cavité c."""
            nom = str(nom)
            st, ar, chemin = nom.partition("@")
            if ar:
                q = c
                for m in reversed(chemin.split(".")):
                    q = next((x for x in enfants.get(id(q), ())
                              if x.nom == m), None)
                    if q is None:
                        break
                if q is not None:
                    return self.noeud(ou[id(q)], st)
            return self.noeud(ou[id(c)], nom)
        raccords = []
        debut = len(self.cavites) - len(ou)
        for k in range(debut, len(self.cavites)):
            c = self.cavites[k].cavite
            for s in c.seances:
                for v in s.visees:
                    if v.vers is not None and v.vers == v.de:
                        trouver(c, v.de)
                        continue
                    i = trouver(c, v.de)
                    if v.vers is None:
                        self.antennes.append(Arete(i, None, v, s, k))
                    elif v.longueur < 0.0005:
                        raccords.append((i, trouver(c, v.vers)))
                    else:
                        self.aretes.append(Arete(
                            i, trouver(c, v.vers), v, s, k))
            for a, b in c.egalites:
                raccords.append((trouver(c, a), trouver(c, b)))
            for st, x, y, z, com in c.fixes:
                cs = c.cs
                if com.startswith("cs "):
                    cs = com[3:]
                self.fixes.append((trouver(c, st), cs, x, y, z, com))
            for st, nom in c.entrees.items():
                self.entrees.append((trouver(c, st), nom or c.titre))
        for (a, x), (b, y) in releve.egalites:
            raccords.append((trouver(a, x), trouver(b, y)))
        for a, b in raccords:
            self.unir(a, b)
        return n

    def voisins(self, choix=None):
        """racine → [(arête, autre racine, +1 ou -1)]."""
        V = collections.defaultdict(list)
        for e in self.aretes:
            if e.active and (choix is None or choix(e)):
                a, b = self.racine(e.i), self.racine(e.j)
                if a != b:
                    V[a].append((e, b, 1))
                    V[b].append((e, a, -1))
        return V

    def cles(self):
        """racine → noms simplifiés de toutes les stations confondues."""
        N = collections.defaultdict(set)
        for i, n in enumerate(self.noms):
            N[self.racine(i)].add(cle_nom(n))
        return N

    def morceaux(self):
        V, vus, R = self.voisins(), set(), []
        for d in list(V):
            if d in vus:
                continue
            vus.add(d)
            m, file = [d], [d]
            while file:
                for _e, b, _s in V[file.pop()]:
                    if b not in vus:
                        vus.add(b)
                        m.append(b)
                        file.append(b)
            R.append(m)
        return sorted(R, key=len, reverse=True)

    # ── coordonnées ─────────────────────────────────────────────────
    def choisir_cs(self):
        """Système plan le plus employé, ou UTM si tout est en degrés."""
        n = collections.Counter(f[1] for f in self.fixes if f[1])
        plans = [c for c, _ in n.most_common() if not _degres(c)]
        if plans:
            return plans[0]
        for _i, cs, x, y, _z, _c in self.fixes:
            if cs and _degres(cs):
                lon, lat = (y, x) if cs.lower() == "lat-long" else (x, y)
                return "EPSG:%d" % ((32600 if lat >= 0 else 32700)
                                    + int((lon + 180) // 6) % 60 + 1)
        return None

    def situer(self, cs=None):
        """Calcule les positions, boucles compensées, dans un seul système."""
        self.cs = cs = cs or self.choisir_cs()
        connus = {}
        self.sans_cs = 0
        for i, c, x, y, z, _com in self.fixes:
            p = transformer(c, cs, x, y) if cs else (x, y)
            if p is None:
                self.sans_cs += 1
                continue
            connus.setdefault(self.racine(i), (p[0], p[1], z))
        lon = lat = None
        conv = 0.0
        if connus and cs:
            m = np.median(np.array([q[:2] for q in connus.values()]), axis=0)
            conv = convergence(cs, float(m[0]), float(m[1])) or 0.0
            p = transformer(cs, "EPSG:4326", float(m[0]), float(m[1]))
            if p:
                lon, lat = p
        self.conv, self.lieu, self.sans_decl = conv, (lon, lat), 0
        rot = {}
        for e in self.aretes + self.antennes:
            r = rot.get(id(e.s))
            if r is None:
                r = rot[id(e.s)] = self.rotation(e.s)
            e.vec = e.v.vecteur(r)
        self.rot = rot
        self.position, self.ancres, self.fermetures = compenser(
            self.voisins(), connus)
        return self.position

    def declinaison(self, s):
        """Déclinaison d'une séance : la sienne, sinon celle du modèle."""
        if s.declinaison is not None or s.nord != "magnetique":
            return s.declinaison or 0.0
        if self.lieu[0] is not None and s.date:
            from .declinaison import declinaison
            d = declinaison(self.lieu[0], self.lieu[1], s.date)
            if d is not None:
                return d
        return None

    def rotation(self, s):
        """Angle à ajouter aux azimuts pour les rapporter au quadrillage."""
        d = self.declinaison(s)
        if d is None:
            self.sans_decl += 1
            d = 0.0
        return d if s.nord == "quadrillage" else d - self.conv


def _degres(cs):
    return cs.lower() in ("long-lat", "lat-long", "epsg:4326")


def _epsg(cs):
    m = re.match(r"^EPSG:(\d+)$", cs or "", re.I)
    if m:
        return int(m.group(1))
    m = re.match(r"^UTM(\d+)([NS]?)$", cs or "", re.I)
    if m:
        return (32700 if m.group(2).upper() == "S" else 32600) + int(
            m.group(1))
    return {"long-lat": 4326, "lat-long": 4326}.get((cs or "").lower())


_TRANSFO = {}


def transformer(de, vers, x, y):
    """(x, y) d'un système à l'autre, ou None."""
    if de == vers:
        return x, y
    a, b = _epsg(de), _epsg(vers)
    if a is None or b is None:
        return None
    if (de or "").lower() == "lat-long":
        x, y = y, x
    if a == b:
        return x, y
    t = _TRANSFO.get((a, b))
    if t is None:
        try:
            from osgeo import osr
            s = []
            for k in (a, b):
                r = osr.SpatialReference()
                if r.ImportFromEPSG(k):
                    return None
                r.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
                s.append(r)
            t = _TRANSFO[(a, b)] = osr.CoordinateTransformation(*s)
        except Exception:
            return None
    p = t.TransformPoint(x, y)
    return (p[0], p[1]) if math.isfinite(p[0]) else None


def compenser(V, connus, maxi=2500):
    """Positions au sens des moindres carrés, morceau par morceau.

    On suit un arbre depuis les points connus ; chaque visée hors de l'arbre
    ferme une boucle, et l'on répartit les écarts en résolvant un système de
    la taille du nombre de boucles. Rend (positions, racine → morceau connu,
    [(écart, longueur, arête)]).
    """
    pos, connue, ecarts = {}, {}, []
    departs = [i for i in connus if i in V] + list(V)
    for d in departs:
        if d in pos:
            continue
        # tous les points connus du morceau partent ensemble
        vus, file, noeuds = {d}, [d], [d]
        while file:
            for _e, b, _s in V[file.pop()]:
                if b not in vus:
                    vus.add(b)
                    file.append(b)
                    noeuds.append(b)
        ici = [i for i in noeuds if i in connus]
        prec, ordre = {}, []
        if ici:
            for i in ici:
                pos[i], prec[i] = np.array(connus[i], float), None
        else:
            pos[d], prec[d] = np.zeros(3), None
        file = collections.deque(ici or [d])
        arbre = set()
        while file:
            a = file.popleft()
            ordre.append(a)
            for e, b, s in V[a]:
                if b not in prec:
                    prec[b] = (a, e, s)
                    arbre.add(id(e))
                    pos[b] = pos[a] + s * np.array(e.vec)
                    file.append(b)
        for i in noeuds:
            connue[i] = bool(ici)
        prof = {}
        for a in ordre:
            prof[a] = 0 if prec[a] is None else prof[prec[a][0]] + 1
        rang, boucles, faites = {}, [], set()
        for a in noeuds:
            for e, b, s in V[a]:
                if s < 0 or id(e) in arbre or id(e) in faites:
                    continue
                faites.add(id(e))
                L, chemin = 0.0, {}
                x, y = a, b             # remonte vers l'ancêtre commun
                chemin[id(e)] = 1.0
                rang.setdefault(id(e), (len(rang), e))
                L += e.v.longueur
                while x != y:
                    if prof[x] >= prof[y] and prec[x] is not None:
                        p, q, t = prec[x]
                        chemin[id(q)] = chemin.get(id(q), 0) + t
                        x = p
                    elif prec[y] is not None:
                        p, q, t = prec[y]
                        chemin[id(q)] = chemin.get(id(q), 0) - t
                        y = p
                    else:
                        break           # deux points connus différents
                    rang.setdefault(id(q), (len(rang), q))
                    L += q.v.longueur
                w = pos[b] - pos[a] - np.array(e.vec)
                boucles.append((chemin, w))
                ecarts.append((float(np.linalg.norm(w)), L, e))
        if not boucles or len(boucles) > maxi:
            continue
        n = len(rang)
        B = np.zeros((len(boucles), n))
        for k, (chemin, _w) in enumerate(boucles):
            for q, t in chemin.items():
                B[k, rang[q][0]] = t
        var = np.empty(n)
        for k, e in rang.values():
            var[k] = 0.05 ** 2 + (0.0175 * e.v.longueur) ** 2
        W = np.array([w for _c, w in boucles])
        M = (B * var) @ B.T
        M[np.diag_indices_from(M)] += 1e-9
        c = (var[:, None] * B.T) @ np.linalg.solve(M, W)
        corr = {id(e): c[k] for k, e in rang.values()}
        for a in ordre:
            if prec[a] is not None:
                p, e, s = prec[a]
                pos[a] = pos[p] + s * (np.array(e.vec)
                                       + corr.get(id(e), 0.0))
    return pos, connue, ecarts


# ── comparaison ─────────────────────────────────────────────────────────
class Comparaison:
    """Ce qu'une source B partage avec un graphe A."""

    def __init__(self):
        self.stations = {}      # racine B → racine A
        self.paires = []        # (arête B, arête A, +1 ou -1)
        self.conflits = []      # (arête B, arête A, écart en m)
        self.douteuses = []     # (arête B, arête A) : trop peu pour conclure


def tolerance(longueur):
    """Écart admis entre deux copies d'une même visée (arrondis, moyennes)."""
    return 0.04 + 0.009 * longueur


CELLULE = 0.35


def _cellule(v):
    return tuple(int(math.floor(q / CELLULE)) for q in v)


def _ecart(eb, sb, ea, sa):
    """Plus petit écart entre deux visées, avec ou sans déclinaison."""
    s = sb * sa
    return min(math.dist(eb.brut, [s * q for q in ea.brut]),
               math.dist(eb.mag, [s * q for q in ea.mag]))


def comparer(B, A, dans_b=None, dans_a=None):
    """Retrouve les visées de B (un `Graphe`) dans A.

    B et A peuvent être le même graphe, avec `dans_b` et `dans_a` pour choisir
    les arêtes de chacun.
    """
    R = Comparaison()
    VA, VB = A.voisins(dans_a), B.voisins(dans_b)
    NA, NB = A.cles(), B.cles()
    grilles = [collections.defaultdict(list) for _ in range(2)]
    for a, L in VA.items():
        for e, _b, s in L:
            for g, v in zip(grilles, (e.brut, e.mag)):
                g[_cellule([s * q for q in v])].append((e, s))
    m, inverse = R.stations, {}
    prises = {}                     # id(arête B) → arête A
    meme = lambda b, a: bool(NB[b] & NA[a])

    def candidates(e):
        vus = set()
        t = tolerance(e.v.longueur)
        n = int(math.ceil(t / CELLULE))
        for g, v in zip(grilles, (e.brut, e.mag)):
            x, y, z = _cellule(v)
            for i in range(x - n, x + n + 1):
                for j in range(y - n, y + n + 1):
                    for k in range(z - n, z + n + 1):
                        for ea, s in g.get((i, j, k), ()):
                            if (id(ea), s) not in vus and _ecart(
                                    e, 1, ea, s) <= t:
                                vus.add((id(ea), s))
                                yield ea, s

    def grandir(debut):
        """Étend une correspondance de proche en proche."""
        loc, inv, P = {}, {}, {}
        file = collections.deque()

        def poser(b, a):
            # deux stations de B pour une de A : seulement si A, qui les a
            # reliées par un raccord, connaît aussi ce nom
            if m.get(b, loc.get(b, a)) != a or inverse.get(
                    a, inv.get(a, b)) != b and not meme(b, a):
                return False
            if b not in m and b not in loc:
                loc[b], inv[a] = a, b
                file.append(b)
            return True
        for b, a in debut:
            if not poser(b, a):
                return None
        while file:
            b = file.popleft()
            a = loc[b]
            for eb, b2, sb in VB[b]:
                if id(eb) in prises or id(eb) in P:
                    continue
                t, best = tolerance(eb.v.longueur), None
                vu = m.get(b2, loc.get(b2))
                for ea, a2, sa in VA.get(a, ()):
                    if vu is not None and a2 != vu:
                        continue
                    if vu is None and (a2 in inverse or a2 in inv) and \
                            not meme(b2, a2):
                        continue
                    d = _ecart(eb, sb, ea, sa)
                    if d <= t:
                        q = (not meme(b2, a2), d)
                        if best is None or q < best[0]:
                            best = (q, ea, a2, sb * sa)
                if best and poser(b2, best[2]):
                    P[id(eb)] = (eb, best[1], best[3])
        return loc, P

    def valable(loc, P):
        if not P:
            return False
        lg = sum(p[0].v.longueur for p in P.values())
        egaux = sum(meme(b, a) for b, a in loc.items()) / len(loc)
        n = len(P)
        return (n >= 4 and lg > 6) or (n >= 2 and egaux > .7 and lg > 2) \
            or (egaux == 1 and lg > 1.0)

    def garder(loc, P):
        for b, a in loc.items():
            m[b], inverse[a] = a, b
        for k, (eb, ea, s) in P.items():
            prises[k] = ea
            R.paires.append((eb, ea, s))

    # 1. d'après les mesures
    aretes = {id(e): (e, b) for b, L in VB.items() for e, _x, s in L
              if s > 0}
    ordre = sorted(aretes.values(), key=lambda q: -q[0].v.longueur)
    for tour in (0, 1):
        for e, b in ordre:
            if id(e) in prises or e.v.longueur < 0.5:
                continue
            b2 = B.racine(e.j)
            best = None
            for ea, s in candidates(e):
                a, a2 = A.racine(ea.i), A.racine(ea.j)
                if s < 0:
                    a, a2 = a2, a
                noms = meme(b, a) and meme(b2, a2)
                if tour == 0 and not noms:
                    continue
                g = grandir([(b, a), (b2, a2)])
                if g is None:
                    continue
                if id(e) not in g[1]:       # visée doublée
                    g[1][id(e)] = (e, ea, s)
                q = (len(g[1]), noms)
                if best is None or q > best[0]:
                    best = (q, g, ea)
                if tour == 1 and q[0] > 25:
                    break
            if best is None:
                continue
            if valable(*best[1]):
                garder(*best[1])
            elif tour == 1 and best[0][0] >= 2:
                R.douteuses.append((e, best[2]))
    # 2. d'après les noms, autour de ce qui est déjà reconnu
    file = collections.deque(m)
    vues = set()
    while file:
        b = file.popleft()
        a = m[b]
        for eb, b2, sb in VB[b]:
            if id(eb) in prises or id(eb) in vues:
                continue
            for ea, a2, sa in VA.get(a, ()):
                if b2 in m:
                    if m[b2] != a2:
                        continue
                elif not meme(b2, a2):
                    continue
                d = _ecart(eb, sb, ea, sa)
                vues.add(id(eb))
                if d <= tolerance(eb.v.longueur):
                    prises[id(eb)] = ea
                    R.paires.append((eb, ea, sb * sa))
                else:
                    R.conflits.append((eb, ea, d))
                if b2 not in m:
                    m[b2], inverse[a2] = a2, b2
                    file.append(b2)
                break
    R.prises = prises
    return R
