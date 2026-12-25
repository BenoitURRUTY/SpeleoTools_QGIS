# -*- coding: utf-8 -*-
"""Boucles qui ferment mal : l'écart, et les fautes simples qui l'expliquent.

On essaie toutes les fautes de carnet courantes sur chaque visée, et sur chaque
série de visées qui se suivent, et l'on garde celles qui font presque
disparaître l'écart. Il y en a souvent plusieurs : le calcul désigne où
regarder, il ne prouve rien.
"""
import collections
import heapq
import math

from .lecture import court, vecteur

#: Au-delà, la recherche par séries est limitée aux séries de cette taille.
SERIE_MAX = 400


def bilan(B):
    """Moyennes d'une liste de boucles, pondérées par la longueur."""
    S = sum(b["longueur"] for b in B) or 1.0
    return dict(
        nombre=len(B), longueur=S,
        moyenne=100 * sum(b["absolue"] for b in B) / S,
        simple=sum(b["relative"] for b in B) / max(1, len(B)),
        horizontale=100 * sum(math.hypot(b["dx"], b["dy"]) for b in B) / S,
        verticale=100 * sum(abs(b["dz"]) for b in B) / S)


def trop_belle(b):
    """Une boucle à 0 % n'existe pas : une série recopiée, ou un plan."""
    return b["absolue"] < .05 and b["longueur"] > 100


class Reseau:
    """Les visées brutes, remises dans le repère du calcul.

    La déclinaison et la convergence se déduisent, séance par séance, de la
    rotation entre les visées écrites et les visées calculées.
    """

    def __init__(self, projet, modele, sauf=()):
        L = projet.lu
        self.M, self.classe = modele, L.classes(sauf)
        rot = collections.defaultdict(list)
        for v, s in modele.paires:
            if v.v and v.az is not None and math.hypot(*v.v[:2]) > 1.5:
                az = math.degrees(math.atan2(s.b[0] - s.a[0],
                                             s.b[1] - s.a[1]))
                rot[v.bloc].append((az - v.az + 180) % 360 - 180)
        tous = sorted(x for r in rot.values() for x in r)
        milieu = tous[len(tous) // 2] if tous else 0.
        self.rotation = collections.defaultdict(lambda: milieu)
        for b, r in rot.items():
            if len(r) >= 3:
                self.rotation[b] = sorted(r)[len(r) // 2]
        self.G = collections.defaultdict(list)
        for v, _s in modele.paires:
            if v.v:
                a, b = self.classe(v.de), self.classe(v.vers)
                self.G[a].append((b, v, 1))
                self.G[b].append((a, v, -1))

    def vecteur(self, v, az=None, pente=None, L=None):
        if v.az is None and abs(v.pente or 0) < 89 and az is None:
            return tuple(v.v)
        return vecteur(v.L if L is None else L,
                       (v.az if az is None else az or 0)
                       + self.rotation[v.bloc] if v.az is not None or
                       az is not None else 0,
                       v.pente if pente is None else pente)

    def distances(self, depart):
        """Plus courts chemins depuis une station : `(longueurs, précédents)`"""
        a = self.classe(depart)
        D, avant, H, n = {a: 0.}, {}, [(0., 0, a)], 0
        while H:
            d, _, x = heapq.heappop(H)
            if d > D[x]:
                continue
            for y, v, s in self.G.get(x, ()):
                e = d + (v.L or .01)
                if e < D.get(y, 1e18):
                    D[y], avant[y] = e, (x, v, s)
                    n += 1
                    heapq.heappush(H, (e, n, y))
        return D, avant

    def chemin(self, a, b, connu=None):
        """[(visée, sens)] de `a` à `b`, ou None."""
        D, avant = connu or self.distances(a)
        a, b = self.classe(a), self.classe(b)
        if b not in D:
            return None
        C = []
        while b != a:
            x, v, s = avant[b]
            C.append((v, s))
            b = x
        return C[::-1]

    def suite(self, stations):
        """Les visées d'une boucle, d'après la liste de ses stations."""
        C = []
        for a, b in zip(stations, stations[1:]):
            a, b = self.classe(a), self.classe(b)
            if a == b:
                continue
            c = [(v, s) for y, v, s in self.G.get(a, ()) if y == b]
            if not c:
                return None
            C.append(c[0])
        return C


Hypothese = collections.namedtuple("Hypothese", "reste poids texte visees")


def _norme(E):
    return math.sqrt(sum(x * x for x in E))


def hypotheses(R, C, attendu=(0, 0, 0)):
    """Écart d'un cheminement, et les fautes qui le feraient disparaître.

    `C` : [(visée, sens)] ; `attendu` : le vecteur qu'il devrait donner. Rend
    `(écart, [Hypothese])`, la plus vraisemblable d'abord.
    """
    W = [R.vecteur(v) for v, _ in C]
    E = [sum(s * w[i] for (_v, s), w in zip(C, W)) - attendu[i]
         for i in range(3)]
    n0, H = _norme(E), []

    def essai(k, w, poids, texte):
        s = C[k][1]
        H.append(Hypothese(_norme([E[i] + s * (w[i] - W[k][i])
                                   for i in range(3)]),
                           poids, texte, (C[k][0],)))
    for k, (v, _s) in enumerate(C):
        if (v.L or 0) < .5:
            continue
        w, p = W[k], v.pente or 0
        essai(k, (-w[0], -w[1], -w[2]), 1, "visée à l'envers")
        if v.az is not None:
            essai(k, (-w[0], -w[1], w[2]), 1, "azimut à 180°")
            for d in (10, 20, 30, 50, 90, 100):
                for q in (-d, d):
                    essai(k, R.vecteur(v, az=v.az + q), 2,
                          "azimut faux de %+d°" % q)
            t = "%03d" % round(v.az)
            for q in {t[1] + t[0] + t[2], t[0] + t[2] + t[1],
                      t[2] + t[1] + t[0]} - {t}:
                if int(q) < 360:
                    essai(k, R.vecteur(v, az=float(q)), 2,
                          "azimut %s noté %s (chiffres permutés)" % (q, t))
        if abs(p) > 1:
            essai(k, (w[0], w[1], -w[2]), 1, "signe de la pente")
        for d in (-20, -10, 10, 20):
            if abs(p + d) <= 90:
                essai(k, R.vecteur(v, pente=p + d), 2,
                      "pente fausse de %+d°" % d)
        for d in (-20, -10, -5, -1, 1, 5, 10, 20):
            if v.L + d > 0:
                essai(k, [x * (v.L + d) / v.L for x in w], 2,
                      "longueur fausse de %+d m" % d)
        essai(k, (0, 0, 0), 3, "visée en trop")
        essai(k, [2 * x for x in w], 3,
              "visée oubliée, du même ordre que celle-ci")
    # des visées qui se suivent, dans un même fichier
    G1 = [R.vecteur(v, az=v.az * .9) if v.az is not None else w
          for (v, _), w in zip(C, W)]
    G2 = [R.vecteur(v, az=v.az / .9) if v.az is not None else w
          for (v, _), w in zip(C, W)]
    for i in range(len(C)):
        a, g1, g2 = [0.] * 3, [0.] * 3, [0.] * 3
        for j in range(i, min(len(C), i + SERIE_MAX)):
            v, s = C[j]
            if v.fichier != C[i][0].fichier:
                break
            for q in range(3):
                a[q] += s * W[j][q]
                g1[q] += s * (G1[j][q] - W[j][q])
                g2[q] += s * (G2[j][q] - W[j][q])
            n = j - i + 1
            if n < 3:
                continue
            for d, t in (([-2 * x for x in a], "visées à l'envers"),
                         ([-2 * a[0], -2 * a[1], 0], "azimuts à 180°"),
                         ([0, 0, -2 * a[2]], "signe des pentes")) + ((
                    (g1, "azimuts en grades notés en degrés"),
                    (g2, "azimuts en degrés notés en grades"))
                    if n > 4 else ()):
                r = _norme([E[q] + d[q] for q in range(3)])
                if r < .5 * n0:
                    H.append(Hypothese(
                        r, 1.5, "série de %d visées : %s" % (n, t), (i, j)))
    total = sum(v.L or 0 for v, _ in C)
    seuil = max(.35 * n0, min(.5 * n0, .01 * total))
    H = sorted((h for h in H if h.reste < seuil),
               key=lambda h: h.reste + .05 * n0 * h.poids)
    # une série décalée d'une visée donne presque le même résultat
    sortie, vus = [], []
    for h in H:
        if isinstance(h.visees[0], int):
            i, j = h.visees
            h = h._replace(visees=tuple(c[0] for c in C[i:j + 1]))
        ids = {(v.fichier, v.ligne) for v in h.visees}
        t = h.texte.split(" visées : ")[-1]
        if any(t == u and len(ids & w) > .6 * max(len(ids), len(w))
               for u, w in vus):
            continue
        vus.append((t, ids))
        sortie.append(h)
        if len(sortie) >= 30:
            break
    return E, sortie


def situer(h):
    """`(texte, fichier, ligne)` d'une hypothèse."""
    a, b = h.visees[0], h.visees[-1]
    if len(h.visees) == 1:
        ou = "%s → %s" % (court(a.de), court(a.vers))
    else:
        ou = "de %s–%s à %s–%s" % (court(a.de), court(a.vers), court(b.de),
                                   court(b.vers))
    ici = [v.ligne for v in h.visees if v.fichier == a.fichier]
    return "%s, %s : resterait %s m" % (
        ou, h.texte, ("%.1f" % h.reste).replace(".", ",")), a.fichier, min(ici)


def examiner(projet, modele, pct=2.0, metres=3.0):
    """Chaque boucle, de la plus mauvaise à la meilleure.

    Rend une liste de dicts : la boucle du journal, plus `cavites`,
    `suspecte`, `ecart`, `hypotheses` (None si le chemin est introuvable).
    """
    R = Reseau(projet, modele)
    sortie = []
    for b in modele.boucles:
        b = dict(b, suspecte=b["relative"] > pct and b["absolue"] > metres,
                 ecart=None, hypotheses=None)
        b["cavites"] = sorted({projet.cavite_de(s) for s in b["stations"]})
        if b["suspecte"]:
            C = R.suite(b["stations"])
            if C:
                a, z = b["stations"][0], b["stations"][-1]
                P = modele.positions
                attendu = (0, 0, 0) if R.classe(a) == R.classe(z) or \
                    a not in P or z not in P else [
                        q - p for p, q in zip(P[a], P[z])]
                b["ecart"], b["hypotheses"] = hypotheses(R, C, attendu)
        sortie.append(b)
    return sortie


def chercher_faute(projet, a, b):
    """Deux stations devraient coïncider, ou sont deux points fixes : où est
    la faute ? Rend `(phrase, écart, longueur, hypothèses)`."""
    from .modele import ErreurControle
    L = projet.lu
    try:
        a, b = L.trouver(a), L.trouver(b)
    except ValueError as e:
        raise ErreurControle(str(e))
    # si le projet les raccorde déjà, on défait ce raccord
    sauf = {i for i, r in enumerate(L.raccords)
            if a in r.stations and b in r.stations}
    M = projet.calculer(sauf)
    R = Reseau(projet, M, sauf)
    fixes = {R.classe(f.station): f.station for f in L.fixes}
    A, B = R.classe(a), R.classe(b)
    P = M.positions
    depuis_a = R.distances(a)
    C, attendu = R.chemin(a, b, depuis_a), (0, 0, 0)
    if A in fixes and B in fixes and A != B:
        if C is None:
            raise ErreurControle("Ces deux points fixes ne sont pas reliés par "
                                 "la topo.")
        attendu = [q - p for p, q in zip(P[fixes[A]], P[fixes[B]])]
        phrase = "De %s à %s, comparé à leurs coordonnées" % (
            court(a), court(b))
    elif C is not None:
        phrase = "La boucle qui relie %s et %s par la topo" % (
            court(a), court(b))
    else:
        def depuis_entree(s, connu):
            q = [(connu[0][f], f) for f in fixes if f in connu[0]]
            if not q:
                raise ErreurControle("%s n'est reliée à aucun point fixe." % s)
            f = min(q)[1]
            return fixes[f], [(v, -n) for v, n in
                              R.chemin(s, f, connu)[::-1]]
        fa, ca = depuis_entree(a, depuis_a)
        fb, cb = depuis_entree(b, R.distances(b))
        C = ca + [(v, -s) for v, s in cb[::-1]]
        attendu = [q - p for p, q in zip(P[fa], P[fb])]
        phrase = "De l'entrée %s jusqu'à %s, puis de %s à l'entrée %s" % (
            court(fa), court(a), court(b), court(fb))
    E, H = hypotheses(R, C, attendu)
    return phrase, E, sum(v.L or 0 for v, _ in C), H
