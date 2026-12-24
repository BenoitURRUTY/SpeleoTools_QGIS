# -*- coding: utf-8 -*-
"""Dessins en plan de TopoCalc'R → .th2.

Lecture des traits, puis écriture par `topocalcr_polygones` (méthode de
`topocalcr2therion.py` 2.0). Si shapely 2 manque, la fermeture des contours
est celle de la version 1.0, à la fin de ce fichier. Les lignes longues
viennent de ces scripts.
"""
import collections
import glob
import math
import os
import re
import struct

import numpy as np

from .modele import ErreurFormat

ECHELLE = 20.0            # unités de dessin par mètre dans les .th2
# point de dessin : (type), visée, distance, angle ; pas de type avant la 511
PT = {24: np.dtype([("t", "<i4"), ("r", "<i4"), ("x", "<f8"), ("y", "<f8")]),
      20: np.dtype([("r", "<i4"), ("x", "<f8"), ("y", "<f8")])}


class Options:
    def __init__(self, scrap=70.0, fermeture=25.0):
        self.scrap = scrap              # longueur de galerie par scrap (m)
        self.fermeture = fermeture      # plus long trait de raccord (m)


def preparer(cav, releve):
    """Lit les dessins et attache à chaque cavité de quoi écrire son .th2."""
    try:
        _styles(cav)
        _dessins(cav)
    except (ErreurFormat, struct.error, ValueError, IndexError) as e:
        releve.avertir("Dessins non lus (%s)." % (e or type(e).__name__))
        return
    if not cav.styles:
        releve.avertir("Styles de trait non lus : tout le dessin est "
                       "converti en parois.")
    try:
        from . import topocalcr_polygones as poly
    except ImportError:
        poly = None
    if poly is None and any(c["lignes"] for c in cav.cav):
        releve.avertir("Le module Python « shapely » (version 2) manque : les "
                       "contours sont fermés par une méthode plus simple, à "
                       "reprendre davantage à la main. Pour l'installer : "
                       "Extensions → SpeleoTools → Vérifier les "
                       "dépendances.")
    fleches = _fleches(cav, releve, poly)
    coupes = 0
    for k, c in zip(releve.cavites, cav.cav):
        coupes += len(c["autres"])
        if c["lignes"]:
            k.dessin = _Dessin(cav, c, poly, fleches)
    if coupes:
        releve.informer("%d dessin(s) en coupe non convertis : seul le plan "
                        "l'est." % coupes)


def _fleches(cav, releve, poly):
    """Flèches d'eau et d'air de l'export SVG « Plani » posé à côté du .cav."""
    base = os.path.splitext(releve.source)[0]
    voulus = {(os.path.basename(base) + s).lower() for s in (
        ".svg", "-plani.svg")}
    svg = [f for f in glob.glob(os.path.join(
        glob.escape(os.path.dirname(base) or "."), "*"))
        if os.path.basename(f).lower() in voulus]
    if not svg or poly is None or not cav.situe:
        return []
    R = poly.symboles_svg(svg[0], cav)
    nom = os.path.basename(svg[0])
    if R is None:
        releve.avertir("%s : stations non reconnues, flèches d'eau et d'air "
                       "non reprises." % nom)
    else:
        releve.informer("%d flèche(s) d'eau ou d'air lues dans %s."
                        % (len(R), nom))
    return R or []


class _Dessin:
    def __init__(self, cav, c, poly=None, fleches=()):
        self.cav, self.c, self.poly, self.fleches = cav, c, poly, fleches
        self.garder = None      # noms des stations d'un scrap → bool
        self.employees = set()  # stations citées par le .th2

    def ecrire(self, ident, noms, options=None):
        """dict : texte du .th2, scraps, traits perdus, et la qualité.

        La qualité est `couverture` et `long` (mètres de visées dessinées,
        dont ceux qui passent dans une galerie fermée) avec shapely, sinon
        `contours` (bons, partiels, à reprendre).
        """
        S, pre = self.c["st"], "TC-" + ident
        self.employees = set()

        def station(i):
            n = noms(S[i])
            if n:
                self.employees.add(S[i])
            return n
        garder = None if self.garder is None else (
            lambda ids: self.garder([S[i] for i in ids if i in S]))
        if self.poly:
            try:
                return self.poly.dessiner(self.cav, self.c, pre, station,
                                          fleches=self.fleches,
                                          garder=garder)
            except Exception as e:      # géométrie refusée par GEOS
                erreur = "%s : %s" % (type(e).__name__, e)
                self.employees = set()
        else:
            erreur = None
        t, scraps, perdus, q = dessin(self.cav, self.c, pre, station,
                                      options or Options(), garder)
        return dict(texte=t, scraps=[dict(nom=n) for n in scraps],
                    perdus=perdus, contours=q, erreur=erreur)


def carte(scraps):
    """Lignes d'une map ; un « break » entre scraps superposés."""
    if not all("R" in s for s in scraps):
        return [s.get("ref", s["nom"]) for s in scraps]
    from .topocalcr_polygones import couches
    o = []
    for n, C in enumerate(couches(scraps)):
        o += (["break"] if n else []) + [s.get("ref", s["nom"]) for s in C]
    return o


# --- styles de trait ----------------------------------------------------
def _styles(cav):
    b, L = cav.b, []
    fin = min(s["deb"] for s in cav.st.values()) + 200000
    o = b.find(b"\x05\0\0\0Paroi\xff\xff\xff\xff", 0, fin)
    if o > 4:
        N = cav.i4(o - 4)
        while len(L) < N:
            n = cav.i4(o)
            if not 0 < n < 80:
                break
            L.append(cav.txt(o + 4, n))
            q, o = o + 8 + n, None
            for d in range(20, 60):
                m = cav.i4(q + d)
                if 0 < m < 60 and b[q + d + 4 + m:q + d + 8 + m] == b"\xff\xff\xff\xff" and all(c >= 32 for c in b[q + d + 4:q + d + 4 + m]):
                    o = q + d
                    break
            if o is None:
                break
    cav.styles = L

# --- dessins ------------------------------------------------------------
def _ligne(cav, o, rmax):
    b = cav.b
    c = cav.i4(o)
    e = o + 4 + cav.tp * c
    if not 0 < c < 50000 or e + 18 > len(b):
        raise ErreurFormat
    a = np.frombuffer(b, PT[cav.tp], c, o + 4)
    if a["r"].min() < 0 or a["r"].max() >= rmax:
        raise ErreurFormat
    if not (np.isfinite(a["x"]).all() and np.isfinite(a["y"]).all()) or np.abs(a["x"]).max() > 1e5 or np.abs(a["y"]).max() > 100:
        raise ErreurFormat
    if cav.tp == 24:
        if a["t"].min() < 0 or a["t"].max() > 50 or cav.i4(e) != 0:
            raise ErreurFormat
        e += 4
    s = cav.i4(e)
    if not 0 <= s < 1000:
        raise ErreurFormat
    return (a, s), e + 14

def plan(cav, a, c):
    """Points d'une ligne -> coordonnées. Chaque point est repéré par (distance, angle)
    depuis la station de départ de sa visée, l'angle étant compté depuis la visée."""
    r = a["r"]
    t = c["A"][r] - a["y"]
    return cav.X[c["F"][r], :2] + np.c_[a["x"] * np.cos(t), a["x"] * np.sin(t)]

def _saut(cav, L, c):
    J = [np.linalg.norm(np.diff(plan(cav, a, c), axis=0), axis=1) for a, _ in L if len(a) > 1]
    return float(np.percentile(np.concatenate(J), 85)) if J else 9e9

def _dessins(cav):
    b = cav.b
    rmax = max(len(c["vis"]) for c in cav.cav)
    o, blocs = cav.fin_visees, []
    while o < len(b) - 60:
        N = cav.i4(o)
        if 0 < N < 200000 and 0 < cav.i4(o + 4) < 50000:
            try:
                p, L = o + 4, []
                for _ in range(N):
                    l, p = _ligne(cav, p, rmax)
                    L.append(l)
                if sum(len(a) for a, _ in L) >= 2 * N:
                    blocs.append(dict(L=L, deb=o, fin=p))
                    o = p
                    continue
            except (ErreurFormat, struct.error):
                pass
        o += 1
    # les blocs suivent l'ordre des cavités ; pour chaque cavité, le plan est le bloc le plus continu
    m, K = len(cav.cav), []
    for bl in blocs:
        rm = max(int(a["r"].max()) for a, _ in bl["L"])
        K.append([_saut(cav, bl["L"], c) if rm < len(c["vis"]) else 9e9 for c in cav.cav])
    # affectation croissante (programmation dynamique) minimisant le saut
    for c in cav.cav:
        c["lignes"], c["textes"], c["autres"] = [], [], []
    if blocs:
        q = np.minimum(np.array(K), 60.0)
        poids = np.array([math.log(1 + sum(len(a) for a, _ in bl["L"])) for bl in blocs])
        D = q * poids[:, None]
        # une cavité sans bloc coûte un peu, un même indice peut prendre plusieurs blocs
        nb = len(blocs)
        T = np.full((nb, m), np.inf)
        pr = np.zeros((nb, m), int)
        T[0] = D[0] + 2.0 * np.arange(m)
        for i in range(1, nb):
            for j in range(m):
                cand = [T[i - 1, h] + (0 if h == j else 2.0 * (j - h - 1)) + (4.0 if h == j else 0) for h in range(j + 1)]
                h = int(np.argmin(cand))
                T[i, j], pr[i, j] = cand[h] + D[i, j], h
        j = int(np.argmin(T[-1] + 2.0 * (m - 1 - np.arange(m))))
        aff = [0] * nb
        for i in range(nb - 1, -1, -1):
            aff[i] = j
            j = pr[i, j]
        for j, c in enumerate(cav.cav):
            bl = [(q[i, j], i) for i in range(nb) if aff[i] == j]
            if not bl:
                continue
            # le plan précède les coupes ; les petits blocs annexes sont écartés
            np_ = {i: sum(len(a) for a, _ in blocs[i]["L"]) for _, i in bl}
            mx = max(np_.values())
            bon = [(s, i) for s, i in bl if s < 8 and np_[i] >= .1 * mx]
            s, i = min(bon, key=lambda t: t[1]) if bon else min(bl)
            c["saut"] = s
            if s < 8:
                c["lignes"] = blocs[i]["L"]
                c["textes"] = _textes(cav, blocs[i]["fin"] + 4, len(c["vis"]))
            c["autres"] = [blocs[h]["L"] for _, h in bl if h != i or s >= 8]

def _textes(cav, o, rmax):
    b, T = cav.b, []
    try:
        N = cav.i4(o)
        if not 0 < N < 20000:
            return T
        o += 4
        for _ in range(N):
            m = cav.i4(o)
            if not 0 < m < 500:
                break
            a = np.frombuffer(b, PT[cav.tp], m, o + 4)
            e = o + 4 + cav.tp * m - (0 if cav.tp == 24 else 4)
            q = None
            for d in (23, 55):
                c = cav.i4(e + d)
                if 0 <= c < 2000 and all(ch >= 9 for ch in b[e + d + 4:e + d + 4 + c]):
                    q = e + d
                    break
            if q is None or a["r"].min() < 0 or a["r"].max() >= rmax:
                break
            T.append((a, cav.txt(q + 4, c).strip()))
            o = q + 4 + c + 13
    except (struct.error, ValueError):
        pass
    return T


def type_therion(nom):
    n = nom.lower()
    if "puits" in n: return "pit"
    if "ressaut" in n or "marche" in n: return "floor-step"
    if "chemin" in n: return "chimney"
    if "tiret" in n or "pointill" in n or "non lev" in n or "inférieur" in n: return "wall -subtype presumed"
    if "rocher" in n: return "rock-border"
    if "marmite" in n: return "water"
    if "courbe" in n: return "contour"
    if "circulation" in n: return "water-flow"
    if any(k in n for k in ("limite eau", "fin", "courbe", "marmite", "éboulis", "argil", "sable", "choco", "profonde", "massif")): return "border"
    return "wall"


DROIT = ("paroi", "pointillé", "rochers pas lissés")     # styles tracés en segments, les autres sont lissés


# Géométrie : découpe en scraps, lissage, fermeture des contours
def _croise(p, q, r, s):
    d = lambda a, b, c: (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    return d(p, q, r) * d(p, q, s) < 0 and d(r, s, p) * d(r, s, q) < 0


def decouper(vis, X, lmax):
    """Regroupe les visées en scraps d'environ lmax mètres, sans croisement de visées dans un scrap."""
    adj = collections.defaultdict(list)
    for i, (a, b) in enumerate(vis):
        adj[a].append(i)
        adj[b].append(i)
    reste, ch, k, attente = set(range(len(vis))), {}, 0, []
    while reste:
        g = next((i for i in attente if i in reste), None)
        g = min(reste) if g is None else g
        C, L, file, vus = [], 0.0, collections.deque([g]), {g}
        while file:
            i = file.popleft()
            if i not in reste:
                continue
            a, b = vis[i]
            l = math.dist(X[a], X[b])
            if C and (L + l > lmax or any(_croise(X[a], X[b], X[vis[j][0]], X[vis[j][1]]) for j in C if not {a, b} & set(vis[j]))):
                attente.insert(0, i)
                continue
            C.append(i)
            reste.discard(i)
            ch[i] = k
            L += l
            for q in (b, a):
                for j in adj[q]:
                    if j in reste and j not in vus:
                        vus.add(j)
                        file.append(j)
        attente = [i for i in attente if i in reste]
        k += 1
    return ch, k


def couper(pts, ids, mini=3):
    """Coupe une ligne là où elle change de scrap ; les morceaux gardent le point commun."""
    r, i, n = [], 0, len(ids)
    while i < n:
        j = i
        while j < n and ids[j] == ids[i]:
            j += 1
        r.append([ids[i], i, j])
        i = j
    while len(r) > 1:
        m = min(range(len(r)), key=lambda q: r[q][2] - r[q][1])
        if r[m][2] - r[m][1] >= mini:
            break
        q = max((q for q in (m - 1, m + 1) if 0 <= q < len(r)), key=lambda q: r[q][2] - r[q][1])
        a, c = min(m, q), max(m, q)
        r[a:c + 1] = [[r[q][0], r[a][1], r[c][2]]]
        k = 1
        while k < len(r):
            if r[k][0] == r[k - 1][0]:
                r[k - 1][2] = r[k][2]
                del r[k]
            else:
                k += 1
    return [(q, pts[i:min(j + 1, n)]) for q, i, j in r]


def bezier(P, ferme):
    n, o = len(P), [(P[0], None)]
    for i in range(1, n):
        p0 = P[i - 2] if i > 1 else (P[-2] if ferme else P[0])
        p1, p2 = P[i - 1], P[i]
        p3 = P[i + 1] if i + 1 < n else (P[1] if ferme else P[-1])
        o.append((p2, (p1 + (p2 - p0) / 6, p2 - (p3 - p1) / 6)))
    return o


def _dans(p, poly):
    x, y = poly[:, 0], poly[:, 1]
    x2, y2 = np.roll(x, 1), np.roll(y, 1)
    with np.errstate(all="ignore"):
        c = ((y > p[1]) != (y2 > p[1])) & (p[0] < (x2 - x) * (p[1] - y) / (y2 - y) + x)
    return bool(c.sum() % 2)


def _coupes(P, Q, A, B):
    """Nombre de segments A-B traversés par chaque segment P-Q."""
    if not len(A) or not len(P):
        return np.zeros(len(P), int)
    v = lambda a, b, c: (b[..., 0] - a[..., 0]) * (c[..., 1] - a[..., 1]) - (b[..., 1] - a[..., 1]) * (c[..., 0] - a[..., 0])
    p, q, a, b = P[:, None], Q[:, None], A[None], B[None]
    return ((v(p, q, a) * v(p, q, b) < -1e-9) & (v(a, b, p) * v(a, b, q) < -1e-9)).sum(1)


def _simple(poly):
    """Vrai si le polygone fermé ne se recoupe pas."""
    A, B = poly, np.roll(poly, -1, 0)
    g = np.linalg.norm(A - B, axis=1) > 1e-6
    A, B = A[g], B[g]
    return len(A) > 2 and all(not _coupes(A[i:i + 200], B[i:i + 200], A, B).any() for i in range(0, len(A), 200))


def _aire(p):
    return abs(float(np.dot(p[:, 0], np.roll(p[:, 1], 1)) - np.dot(p[:, 1], np.roll(p[:, 0], 1)))) / 2


def fermer(parois, visees_, stations, dmax):
    """Cherche le contour d'un scrap : une boucle unique qui enchaîne les parois ouvertes, chaque raccord étant
    pénalisé s'il traverse une paroi ou une visée.
    parois : liste de (points, fermé). Renvoie (segments de raccord, indices des parois du contour, qualité)
    où qualité est la part des stations contenues dans le contour (0 si aucun contour correct)."""
    def note(poly):
        if not _simple(poly) or _aire(poly) < .5:
            return 0.0
        n = sum(_dans(q, poly) or np.linalg.norm(poly - q, axis=1).min() < .6 for q in stations)
        return n / max(1, len(stations))
    best = (0.0, [], [], 0.0)
    for i, (p, f) in enumerate(parois):
        if f:
            q = note(p[:-1])
            if (q, _aire(p)) > (best[0], best[3]):
                best = (q, [], [i], _aire(p))
    ouv = [i for i, (p, f) in enumerate(parois) if not f]
    lg = {i: float(np.linalg.norm(np.diff(parois[i][0], axis=0), axis=1).sum()) for i in ouv}
    ouv = sorted((i for i in ouv if lg[i] > .3), key=lambda i: -lg[i])[:60]
    if ouv and best[0] < .9:
        bout = np.array([parois[i][0][e] for i in ouv for e in (0, -1)])      # bout 2k = début, 2k+1 = fin
        m = len(bout)
        I, J = np.triu_indices(m, 1)
        U, V = bout[I], bout[J]
        d = np.linalg.norm(U - V, axis=1)
        A = np.concatenate([p[:-1] for p, _ in parois])
        B = np.concatenate([p[1:] for p, _ in parois])
        # segments raccourcis de 2 % : un contact au bout n'est pas une traversée
        u, w = U + .02 * (V - U), V - .02 * (V - U)
        k = np.concatenate([_coupes(u[i:i + 300], w[i:i + 300], A, B) for i in range(0, len(u), 300)])
        kv = _coupes(U, V, visees_[:, 0], visees_[:, 1]) if len(visees_) else 0
        c = d * (1 + 2 * np.minimum(k, 3) + 1.5 * np.minimum(kv, 2)) + 2 * np.minimum(k, 3) + np.maximum(0, d - dmax) * 10
        C = np.zeros((m, m))
        C[I, J] = C[J, I] = c
        e, s = (lambda t: 2 * t[0] + t[1]), (lambda t: 2 * t[0] + 1 - t[1])

        def boucle(pris, seuil):
            """Insertion progressive de (paroi, sens), puis renversements de portions ; sens 0 = du début vers la fin."""
            T = [(pris[0], 0)]
            for q in pris[1:]:
                r = min((C[s(T[h]), 2 * q + z] + C[2 * q + 1 - z, e(T[(h + 1) % len(T)])] - C[s(T[h]), e(T[(h + 1) % len(T)])], h, z)
                        for h in range(len(T)) for z in (0, 1))
                if r[0] <= seuil[0] * lg[ouv[q]] + seuil[1]:
                    T.insert(r[1] + 1, (q, r[2]))
            mieux, n = True, len(T)
            while mieux and n > 1:
                mieux = False
                for x in range(n):
                    for y in range(x, n - (x == 0)):
                        av, ap = T[x - 1], T[(y + 1) % n]
                        if C[s(av), s(T[y])] + C[e(T[x]), e(ap)] < C[s(av), e(T[x])] + C[s(T[y]), e(ap)] - 1e-6:
                            T[x:y + 1] = [(q, 1 - z) for q, z in reversed(T[x:y + 1])]
                            mieux = True
            return T

        faits = set()

        def essayer(pris, seuil):
            nonlocal best
            T = boucle(pris, seuil)
            cle = frozenset(T)
            if cle in faits:
                return T
            faits.add(cle)
            poly = np.concatenate([parois[ouv[q]][0][::-1] if z else parois[ouv[q]][0] for q, z in T])
            q, a = note(poly), _aire(poly)
            if q > best[0] + .05 or (q >= best[0] - .001 and q > 0 and a > best[3]):
                seg = [(bout[s(T[h])], bout[e(T[(h + 1) % len(T)])]) for h in range(len(T))]
                best = (q, [g for g in seg if np.linalg.norm(g[0] - g[1]) > .01], [ouv[t] for t, _ in T], a)
            return T

        tous = list(range(len(ouv)))
        for seuil in ((4, 6), (1.5, 2), (.7, .5)):
            for d0 in tous[:4]:
                essayer([d0] + [q for q in tous if q != d0], seuil)
                if best[0] >= .95:
                    break
            if best[0] >= .9:
                break
        # en dernier recours, retirer une à une les parois dont les raccords coûtent le plus
        pris = tous
        while best[0] < .8 and len(pris) > 1 and len(tous) - len(pris) < 8:
            T = essayer(pris, (4, 6))
            if len(T) < 2:
                break
            w = max(range(len(T)), key=lambda h: (C[s(T[h - 1]), e(T[h])] + C[s(T[h]), e(T[(h + 1) % len(T)])]) / (lg[ouv[T[h][0]]] + 1))
            pris = [q for q in pris if q != T[w][0]]
    return best[1], best[2], best[0]


def dessin(cav, c, pre, station, opt, garder=None):
    """Texte du .th2 d'une cavité. station(id) -> nom Therion ou None."""
    X = cav.X
    vis = [(v["f"], v["t"]) for v in c["vis"]]
    ch, n = decouper(vis, X[:, :2], opt.scrap)
    org = np.nanmean(X[c["T"], :2], axis=0)
    partage = collections.defaultdict(set)

    def repartir():
        St, Li, Tx = (collections.defaultdict(d) for d in (dict, list, list))
        for j, (a, b) in enumerate(vis):
            for q in (a, b):
                nm = station(q)
                if nm:
                    St[ch[j]][nm] = X[q, :2] - org
        for a, s in c["lignes"]:
            p = plan(cav, a, c) - org
            garde = np.r_[True, np.linalg.norm(np.diff(p, axis=0), axis=1) > 1e-4]
            p, r = p[garde], a["r"][garde]
            if len(p) < 2:
                continue
            nom = cav.styles[s] if s < len(cav.styles) else "Paroi lissée"
            ferme = len(p) > 3 and np.linalg.norm(p[0] - p[-1]) < .02
            if ferme:
                p[-1] = p[0]
                k = collections.Counter(ch[int(q)] for q in r).most_common(1)[0][0]
                parts = [(k, p)]
            else:
                parts = couper(p, [ch[int(q)] for q in r])
            for k, q in parts:
                if len(q) > 1:
                    Li[k].append([type_therion(nom).replace("water", "border") if "marmite" in nom.lower() else type_therion(nom), q, ferme, nom.lower() in DROIT])
        for a, t in c["textes"]:
            if t:
                Tx[ch[int(a["r"][0])]].append((plan(cav, a, c)[0] - org, t))
        partage.clear()
        for j, (a_, b_) in enumerate(vis):
            partage[a_].add(ch[j])
            partage[b_].add(ch[j])
        return St, Li, Tx

    def contour(k, L):
        """Contour du scrap k : (raccords, parois du contour, qualité)."""
        murs = [l for l in L if l[0].startswith("wall")]
        js = [j for j in ch if ch[j] == k]
        # seules les visées intérieures comptent : un raccord peut couper une visée qui sort du scrap
        lv = np.array([[X[vis[j][0], :2] - org, X[vis[j][1], :2] - org] for j in js if max(len(partage[q]) for q in vis[j]) == 1]).reshape(-1, 2, 2)
        # les stations partagées avec un scrap voisin sont sur le bord : elles ne comptent pas
        T = {q for j in js for q in vis[j]}
        T = [q for q in T if len(partage[q]) == 1] or list(T)
        return fermer([(l[1], l[2]) for l in murs], lv, [X[q, :2] - org for q in T], opt.fermeture)

    St, Li, Tx = repartir()
    cont = {}
    if opt.fermeture > 0:
        cont = {k: contour(k, Li[k]) for k in range(n) if Li.get(k)}
        lj = [math.dist(X[a_][:2], X[b_][:2]) + .1 for a_, b_ in vis]
        for _ in range(2):
            # un scrap dont le contour est mauvais est recoupé en morceaux plus courts, si cela permet de les fermer
            coupes = {}
            for k, (_, _, q) in cont.items():
                js = [j for j in ch if ch[j] == k]
                long = sum(lj[j] for j in js)
                if q >= .8 or len(js) < 4 or long < 30:
                    continue
                c2, n2 = decouper([vis[j] for j in js], X[:, :2], max(15, long / 2.2))
                if n2 < 2:
                    continue
                for z, j in enumerate(js):
                    if c2[z]:
                        ch[j] = n + c2[z] - 1
                coupes[k] = js
                n += n2 - 1
            if not coupes:
                break
            St, Li, Tx = repartir()
            neuf = {k: contour(k, Li[k]) for k in range(n) if Li.get(k)}
            for k, js in coupes.items():
                gain = sum(lj[j] * (neuf.get(ch[j], (0, 0, 0))[2] - cont[k][2]) for j in js) / sum(lj[j] for j in js)
                if gain < .3:
                    for j in js:
                        ch[j] = k
            St, Li, Tx = repartir()
            cont = {k: contour(k, Li[k]) for k in range(n) if Li.get(k)}
    f = lambda v: "%.2f" % (v * ECHELLE)
    o = ["encoding  utf-8", "# %s : dessin en plan converti de TopoCalc'R (%s) " % (c["nom"], cav.nom), ""]
    noms, perdues, qual = [], 0, [0, 0, 0]
    for k in range(n):
        S, L = St.get(k, {}), Li.get(k, [])
        if not L or garder and not garder(
                {q for j in ch if ch[j] == k for q in vis[j]}):
            continue
        if len(S) < 2:
            perdues += len(L)
            continue
        nm = "%s-%d" % (pre, len(noms) + 1)
        noms.append(nm)
        murs = [l for l in L if l[0].startswith("wall")]
        seg, opts = [], {}
        if k in cont:
            seg, dedans, q = cont[k]
            qual[0 if q >= .8 else 1 if q > 0 else 2] += 1
            if q > 0:           # le contour est connu : les autres parois n'y participent pas
                for i, l in enumerate(murs):
                    if i not in dedans:
                        opts[id(l)] = " -outline none"
        o += ["scrap %s -projection plan -scale [0 0 %g 0 0 0 10 0 m]" % (nm, 10 * ECHELLE), ""]
        for s, (x, y) in sorted(S.items()):
            o.append('  point %s %s station -name "%s"' % (f(x), f(y), s))
        o.append("")
        for l in L:
            ty, q, ferme, droit = l
            o.append("  line %s%s%s" % (ty, " -close on" if ferme else "", opts.get(id(l), "")))
            for p, cp in ([(p, None) for p in q] if droit or len(q) < 3 else bezier(q, ferme)):
                o.append("    " + " ".join(f(v) for w in ((cp[0], cp[1], p) if cp else (p,)) for v in w))
            o.append("  endline")
        for a, b in seg:
            o += ["  line wall -subtype invisible", "    %s %s" % (f(a[0]), f(a[1])), "    %s %s" % (f(b[0]), f(b[1])), "  endline"]
        for (x, y), t in Tx.get(k, []):
            t = re.sub(r"\s*[\r\n]+\s*", "<br>", t.replace('"', "'"))
            o.append('  point %s %s label -scale xs -text "%s"' % (f(x), f(y), t))
        o += ["endscrap", ""]
    return "\n".join(o), noms, perdues, qual
