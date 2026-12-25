# -*- coding: utf-8 -*-
"""Chaque cavité calculée depuis sa seule entrée, puis l'écart à chaque jonction.

C'est le contrôle le plus sévère : une faute n'y est plus cachée par la
compensation du réseau.
"""
import math

from .boucles import Reseau

#: Au-delà de cette part du parcours, une faute est probable.
SEUIL = 3.0


def mesurer(projet, ouvertes=()):
    """`(jonctions, gardées)`.

    `ouvertes` : [(station, station)], jonctions franchies mais laissées sans
    raccord dans le projet. Une jonction est un dict : `cavites`, `stations`,
    `plan`, `altitude`, `parcours`, `part` (en %), `ouverte`, `fichier`,
    `ligne`. `gardées` : les raccords laissés en place parce qu'une des deux
    cavités n'a pas d'entrée positionnée.
    """
    L = projet.lu
    cav = projet.cavite_de
    entre = [i for i, r in enumerate(L.raccords)
             if len({cav(e) for e in r.stations}) > 1]
    u = L.classes(set(entre))
    for v in L.vraies():
        u.unir(v.de, v.vers)
    fixees = {u(f.station) for f in L.fixes}
    gardees, bouge = [], True
    while bouge:
        bouge = False
        for i in entre:
            if i in gardees:
                continue
            q = {u(e) for e in L.raccords[i].stations}
            if len(q) < 2 or all(x in fixees for x in q):
                continue
            a = next((x for x in q if x in fixees), min(q))
            for x in q - {a}:
                if x not in fixees:
                    u.unir(a, x)
                    bouge = True
            fixees = {u(x) for x in fixees}
            gardees.append(i)
    ote = set(entre) - set(gardees)
    paires = [(L.raccords[i].stations, False, L.raccords[i]) for i in
              sorted(ote)]
    paires += [(list(q), True, None) for q in ouvertes]
    if not paires:
        return [], [L.raccords[i] for i in gardees]
    M = projet.calculer(ote)
    R = Reseau(projet, M, ote)
    P = M.positions
    tables = [R.distances(f.station)[0] for f in L.fixes]

    def parcours(s):
        k = R.classe(s)
        return min((t[k] for t in tables if k in t), default=0.0)
    sortie = []
    for E, ouverte, r in paires:
        a = E[0]
        for b in E[1:]:
            if a not in P or b not in P or cav(a) == cav(b):
                continue
            d = [y - x for x, y in zip(P[a], P[b])]
            la = parcours(a) + parcours(b)
            e = math.sqrt(sum(x * x for x in d))
            sortie.append(dict(
                cavites=(cav(a), cav(b)), stations=(a, b),
                plan=math.hypot(*d[:2]), altitude=d[2], parcours=la,
                part=100 * e / max(1.0, la), ecart=e, ouverte=ouverte,
                fichier=r.fichier if r else "", ligne=r.ligne if r else 0))
    sortie.sort(key=lambda j: -j["part"])
    return sortie, [L.raccords[i] for i in gardees]
