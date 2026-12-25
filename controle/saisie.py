# -*- coding: utf-8 -*-
"""Erreurs de saisie et oublis d'un projet Therion."""
import collections
import math
import os
import re

from .lecture import IGNORES, court, nombre

#: Du plus grave au moins grave.
GRAVE, VOIR, INFO = 0, 1, 2
NIVEAUX = ("À corriger", "À vérifier", "Pour information")

Constat = collections.namedtuple("Constat", "niveau quoi fichier ligne detail")


def controler(projet, modele=None, terrain=None, tolerance=8.0, voisinage=3.0):
    """Rend la liste des `Constat`, les plus graves d'abord.

    `modele` : le projet calculé, ou None s'il ne compile pas ; `terrain` :
    une `atlas.terrain.Grille`.
    """
    R = []

    def dit(niveau, quoi, fichier="", ligne=0, detail=""):
        R.append(Constat(niveau, quoi, fichier, ligne, detail))
    L = projet.lu
    for quoi, f, n, d in L.alertes:
        dit(GRAVE if "introuvable" in quoi else VOIR, quoi, f, n, d)
    _oublies(projet, dit)
    _seances(L, dit)
    _visees(L, dit)
    for double, v, d in recopiees(L.vraies()):
        dit(GRAVE if double else INFO,
            "série recopiée et comptée deux fois" if double else
            "série recopiée, marquée duplicate", v.fichier, v.ligne, d)
    _compteurs(L, dit)
    _fixes(projet, dit)
    _reseau(projet, dit)
    if modele is not None:
        if terrain is not None:
            _terrain(projet, modele, terrain, tolerance, dit)
        for d in superposees(modele, voisinage):
            dit(VOIR, "galeries superposées : comptées deux fois ?", detail=d)
    R.sort(key=lambda r: (r.niveau, r.quoi, r.fichier, r.ligne))
    return R


def _oublies(projet, dit):
    """Les .th et .th2 du dossier que rien n'appelle."""
    L = projet.lu
    lus = {os.path.normcase(os.path.abspath(f)) for f in L.fichiers}
    for d, sous, fichiers in os.walk(projet.dossier):
        sous[:] = [x for x in sous if not IGNORES.search(
            L.relatif(os.path.join(d, x)))]
        for f in sorted(fichiers):
            c = os.path.join(d, f)
            if not f.lower().endswith((".th", ".th2")) or os.path.normcase(
                    os.path.abspath(c)) in lus or os.path.getsize(c) > 4e6:
                continue
            with open(c, encoding="utf-8", errors="replace") as h:
                t = h.read()
            if re.search(r"(?m)^\s*scrap\s" if f.lower().endswith("2") else
                         r"(?m)^\s*(centerline|centreline)\b", t):
                dit(VOIR, "fichier jamais appelé par le projet", L.relatif(c),
                    0, "%d lignes" % (t.count("\n") + 1))


def _seances(L, dit):
    par = collections.defaultdict(list)
    for v in L.vraies():
        par[v.bloc].append(v)
    anonymes = collections.Counter()
    for b, vs in sorted(par.items()):
        B = L.blocs[b]
        ou = B.survey.split(".")[0]
        m = sum(v.L or 0 for v in vs)
        if any(v.az is not None and "x" not in v.brut for v in vs):
            if not B.date and B.declinaison is None:
                dit(VOIR, "ni date ni déclinaison : Therion en prend une "
                    "d'office", B.fichier, B.ligne, "%s, %.0f m" % (ou, m))
            elif B.date and B.declinaison is not None:
                dit(INFO, "date et déclinaison données ensemble : la "
                    "déclinaison l'emporte", B.fichier, B.ligne,
                    "%s : %s, %s" % (ou, B.date, B.declinaison))
        plat = [v for v in vs if (v.L or 0) > 2 and v.v is not None
                and ({"clino", "backclino"} & set(v.brut))
                and abs(v.pente or 0) < 1e-6]
        q = sum(v.L for v in plat)
        if q > 40 and q > .5 * m:
            dit(VOIR, "série saisie sans dénivelé", B.fichier, B.ligne,
                "%s : %.0f m à plat sur %.0f m" % (ou, q, m))
        if not B.equipe:
            anonymes[B.fichier] += m
    for f, m in anonymes.items():
        dit(INFO, "équipe non notée", f, 0, "%.0f m" % m)


def _visees(L, dit):
    vues = {}
    for v in L.vraies():
        t = "%s → %s" % (court(v.de), court(v.vers))
        ici = (v.fichier, v.ligne)
        if v.v is None:
            if "length" in v.brut or "tocount" in v.brut:
                dit(GRAVE, "visée illisible ou sans longueur", *ici, detail=t)
            continue
        if v.L == 0:
            dit(INFO, "visée de longueur nulle", *ici, detail=t)
        if v.L < 0:
            dit(GRAVE, "longueur négative", *ici, detail=t)
        if v.L > 60 and abs(v.pente or 0) < 60 and "x" not in v.brut:
            dit(VOIR, "visée très longue, peu inclinée", *ici,
                detail="%s : %.1f m" % (t, v.L))
        for k in ("compass", "backcompass"):
            x = nombre(v.brut.get(k))
            if x is None:
                continue
            lu = v.az if k == "compass" else (v.az + 180) % 360
            en_degres = "back" + k not in v.brut and \
                "compass" in k and abs((lu - x + 180) % 360 - 180) < .2
            if x > 400 or x > 360 and en_degres:
                dit(GRAVE, "azimut au-dessus de 360 : grades ?", *ici,
                    detail="%s : %g" % (t, x))
        if v.pente is not None and abs(v.pente) > 90.01:
            dit(GRAVE, "pente au-dessus de 90°", *ici,
                detail="%s : %.1f°" % (t, v.pente))
        if v.de == v.vers:
            dit(GRAVE, "visée d'une station vers elle-même", *ici, detail=t)
        k = tuple(sorted((v.de, v.vers)))
        o = vues.get(k)
        if o is None:
            vues[k] = v
            continue
        s = 1 if o.de == v.de else -1
        e = math.sqrt(sum((a - s * b) ** 2 for a, b in zip(v.v, o.v)))
        if e > max(.5, .05 * v.L):
            dit(GRAVE, "même visée saisie deux fois, avec des valeurs "
                "différentes", *ici, detail="%s : %.1f m d'écart avec la "
                "ligne %d de %s" % (t, e, o.ligne, os.path.basename(
                    o.fichier)))
        elif "duplicate" not in v.drapeaux | o.drapeaux:
            dit(VOIR, "visée en double, comptée deux fois (duplicate oublié)",
                *ici, detail=t)


def recopiees(V, mini=4):
    """Suites de visées aux mêmes valeurs à deux endroits : une copie, pas une
    seconde mesure. Rend `[(comptée deux fois, visée, détail)]`."""
    def cle(v):
        return (round(v.L, 2), round(v.az, 1), round(v.pente or 0, 1)) \
            if v.L and v.az is not None and v.L > .5 else None
    C = [cle(v) for v in V]
    ou = collections.defaultdict(list)
    for i, k in enumerate(C):
        if k:
            ou[k].append(i)
    vus, sortie, n = set(), [], len(V)
    for i, k in enumerate(C):
        if not k or len(ou[k]) > 50:            # valeur trop banale
            continue
        for j in ou[k]:
            if j <= i or (i, j) in vus:
                continue
            a, b, saut, S = i, j, 0, []
            while a < j and b < n and saut < 3:
                if C[a] and C[a] == C[b]:
                    S.append((a, b))
                    a, b, saut = a + 1, b + 1, 0
                    continue
                # quelques visées ont pu être refaites au milieu
                pas = next(((x, y) for s in range(1, 8) for x in range(s + 1)
                            for y in (s - x,) if a + x < n and b + y < n
                            and C[a + x] and C[a + x] == C[b + y]), None)
                if not pas:
                    break
                a, b, saut = a + pas[0], b + pas[1], saut + 1
            vus |= set(S)
            if len(S) < mini:
                continue
            p, q, r = V[S[0][0]], V[S[0][1]], V[S[-1][1]]
            sortie.append((
                not all("duplicate" in V[x].drapeaux | V[y].drapeaux
                        for x, y in S), q,
                "%d visées, %.0f m, de %s à %s : mêmes valeurs que %s, ligne "
                "%d" % (len(S), sum(V[x].L for x, _ in S), court(q.de),
                        court(r.vers), p.fichier, p.ligne)))
    return sortie


def _compteurs(L, dit):
    """Topofil : le départ doit reprendre l'arrivée précédente."""
    avant, sauts = None, collections.defaultdict(list)
    for sv, a, b, p, q, f, n in L.compteurs:
        t = "%s → %s" % (a, b)
        if avant and avant[0] == sv and avant[2] == a:
            if 0 < avant[4] - p < 5000 and p > 50:
                dit(VOIR, "compteur topofil qui revient en arrière : chiffre "
                    "mal lu ?", f, n, "%s : repart à %g après %g" % (
                        t, p, avant[4]))
            elif p - avant[4] > 5:
                sauts[f].append((p - avant[4], n))
        if q < p:
            dit(GRAVE, "compteur topofil qui diminue : Therion le refuse", f,
                n, "%s : %g → %g" % (t, p, q))
        avant = (sv, a, b, p, q)
    for f, s in sauts.items():
        dit(INFO, "compteur topofil avec des sauts : fil déroulé sans mesure",
            f, max(s)[1], "%d sauts, le plus grand de %g" % (
                len(s), max(s)[0]))


def _fixes(projet, dit):
    L = projet.lu
    for f in L.fixes:
        ici = (f.fichier, f.ligne)
        if None in f.xyz or len(f.xyz) < 3:
            dit(GRAVE, "point fixe incomplet", *ici, detail=court(f.station))
            continue
        x, y = f.xyz[:2]
        if f.cs and "2154" in f.cs and not (0 < x < 1.3e6
                                            and 6e6 < y < 7.2e6):
            dit(GRAVE, "coordonnées qui ne vont pas avec le système déclaré",
                *ici, detail="%s, %s" % (court(f.station), f.cs))
        if not f.cs and projet.epsg:
            dit(VOIR, "point fixe sans système de coordonnées", *ici,
                detail=court(f.station))


def _reseau(projet, dit):
    """Morceaux flottants, réseaux calés sur plusieurs entrées."""
    L = projet.lu
    u = L.classes()
    for v in L.vraies():
        u.unir(v.de, v.vers)
    fixes = collections.defaultdict(list)
    for f in L.fixes:
        fixes[u(f.station)].append(f)
    morceaux = collections.defaultdict(list)
    for v in L.vraies():
        morceaux[u(v.de)].append(v)
    c = L.classes()
    for r, vs in morceaux.items():
        F = fixes.get(r, [])
        if not F and L.fixes:
            dit(GRAVE, "série non reliée à une entrée", vs[0].fichier,
                vs[0].ligne, "%d visées, %s" % (len(vs),
                                                vs[0].survey.split(".")[0]))
        noms = {c(f.station): f for f in F}
        if len(noms) > 1:
            dit(INFO, "réseau calé sur plusieurs points fixes : cherchez une "
                "faute entre deux d'entre eux", "", 0, ", ".join(sorted(
                    f.station for f in noms.values())))
    entrees = {projet.cavite_de(e) for e in L.entrees}
    for nom in sorted({projet.cavite(v.survey) for v in L.vraies()} - entrees):
        dit(VOIR, "cavité sans station marquée « entrance »", "", 0, nom)


def _terrain(projet, M, terrain, tolerance, dit):
    L, P = projet.lu, M.positions
    lieu = {f.station: f for f in L.fixes}
    for s in sorted(set(L.entrees) | set(lieu)):
        if s not in P:
            continue
        x, y, z = P[s]
        sol = terrain.altitude(x, y)
        if sol is not None and abs(z - sol) > tolerance:
            f = lieu.get(s)
            dit(VOIR, "entrée loin du terrain", f.fichier if f else "",
                f.ligne if f else 0, "%s : %.0f m, sol à %.0f m (%+.0f m)" % (
                    s, z, sol, z - sol))
    dehors = collections.defaultdict(list)
    for v, t in M.paires:
        if t.surface:
            continue
        sol = terrain.altitude(*t.a[:2])
        if sol is not None and t.a[2] > sol + tolerance:
            dehors[v.survey].append((t.a[2] - sol, v))
    for sv, e in sorted(dehors.items()):
        h, v = max(e, key=lambda q: q[0])
        dit(VOIR, "galerie au-dessus du sol", v.fichier, v.ligne,
            "%s : %d stations, jusqu'à %.0f m" % (sv.split(".")[0], len(e), h))


def superposees(M, voisinage=3.0, maille=25.0):
    """Visées parallèles et très proches, dans deux surveys différents."""
    S = [(v, t) for v, t in M.paires if not t.double and not t.surface
         and math.dist(t.a[:2], t.b[:2]) >= 4]
    G = collections.defaultdict(set)
    for i, (_v, t) in enumerate(S):
        n = int(math.dist(t.a, t.b) // 5) + 1
        for k in range(n + 1):
            p = [a + (b - a) * k / n for a, b in zip(t.a, t.b)]
            G[int(p[0] // maille), int(p[1] // maille)].add(i)
    T = collections.Counter()
    for v, t in S:
        m = [(p + q) / 2 for p, q in zip(t.a, t.b)]
        az = math.atan2(t.b[0] - t.a[0], t.b[1] - t.a[1])
        i, j = int(m[0] // maille), int(m[1] // maille)
        for k in {k for x in (-1, 0, 1) for y in (-1, 0, 1)
                  for k in G.get((i + x, j + y), ())}:
            u, o = S[k]
            if u.survey == v.survey:
                continue
            w = [q - p for p, q in zip(o.a, o.b)]
            s = sum((x - p) * q for x, p, q in zip(m, o.a, w)) \
                / sum(q * q for q in w)
            if not 0 <= s <= 1 or math.dist(
                    m, [p + s * q for p, q in zip(o.a, w)]) > voisinage:
                continue
            d = (math.degrees(math.atan2(w[0], w[1]) - az) + 90) % 180 - 90
            if abs(d) < 25:
                T[tuple(sorted((v.survey, u.survey)))] += math.dist(t.a, t.b)
                break
    return ["%s et %s : %.0f m en regard" % (a, b, l / 2)
            for (a, b), l in T.most_common() if l > 20]


