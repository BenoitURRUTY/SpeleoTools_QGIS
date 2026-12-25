# -*- coding: utf-8 -*-
"""Ce qu'une modification du projet fait aux dessins.

On garde une photo du plan calculé, on modifie, on compare. Un dessin étiré de
plus de quelques pour cent après un raccord : l'écart cache une faute.
"""
import collections
import datetime
import json
import math
import os
import shutil

import numpy as np

from ..atlas import shp

#: Étirement moyen, en %, au-delà duquel un dessin est « plié ».
PLIE = 5.0


def dossier_photo(travail):
    return os.path.join(travail, "photo")


def photographier(travail):
    """Garde le plan qui vient d'être exporté. Rend le nombre de dessins."""
    d = dossier_photo(travail)
    shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(os.path.join(travail, "plan"), d)
    n = len(lire(d))
    with open(os.path.join(d, "photo.json"), "w", encoding="utf-8") as f:
        json.dump(dict(date=datetime.datetime.now().isoformat(
            " ", "minutes"), dessins=n), f)
    return n


def photo(travail):
    """`dict(date, dessins)` de la photo, ou None."""
    try:
        with open(os.path.join(dossier_photo(travail), "photo.json"),
                  encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def lire(d):
    """{(scrap, survey): [lignes]}"""
    noms = {a["_ID"]: (a["_NAME"], a.get("_SURVEY") or "") for a, _ in
            shp.lire(os.path.join(d, "outline2d.shp"), textes=("_NAME",
                                                               "_SURVEY"))}
    D = collections.defaultdict(list)
    for a, parts in shp.lire(os.path.join(d, "lines2d.shp")):
        if a["_TYPE"] != "centerline" and a["_SCRAP_ID"] in noms:
            D[noms[a["_SCRAP_ID"]]] += [p[:, :2] for p in parts if len(p) > 1]
    return dict(D)


def _egaliser(P, n=40):
    """Une ligne ramenée à n points régulièrement espacés."""
    d = np.r_[0, np.cumsum(np.hypot(*np.diff(P, axis=0).T))]
    t = np.linspace(0, d[-1], n)
    return np.column_stack([np.interp(t, d, P[:, 0]),
                            np.interp(t, d, P[:, 1])])


def comparer(avant, apres):
    """`(dessins, non comparables)` ; un dessin est un dict : `nom`, `survey`,
    `etirement` (moyen, %), `extreme` (95e centile, %), `deplacement` (m),
    `rotation` (°)."""
    A, B = lire(avant), lire(apres)
    sortie, autres = [], []
    for k, lignes in B.items():
        if k not in A or len(A[k]) != len(lignes):
            autres.append(k)
            continue
        q = [(x, y) if len(x) == len(y) else (_egaliser(x), _egaliser(y))
             for x, y in zip(A[k], lignes)]
        X, Y = (np.vstack([p[i] for p in q]) for i in (0, 1))
        a, b = (np.concatenate([np.hypot(*np.diff(p[i], axis=0).T)
                                for p in q]) for i in (0, 1))
        g = a > .3
        if not g.any():
            g = a > 0
        if not g.any():
            continue
        e = np.abs(b[g] / a[g] - 1)
        x, y = X - X.mean(0), Y - Y.mean(0)
        rot = math.degrees(math.atan2((x[:, 0] * y[:, 1] - x[:, 1] * y[:, 0])
                                      .sum(), (x * y).sum()))
        sortie.append(dict(
            nom=k[0], survey=k[1], etirement=100 * float(
                (e * a[g]).sum() / a[g].sum()),
            extreme=100 * float(np.percentile(e, 95)),
            deplacement=float(np.hypot(*(Y - X).T).mean()), rotation=rot))
    sortie.sort(key=lambda r: (-r["etirement"], -r["deplacement"]))
    return sortie, autres + [k for k in A if k not in B]
