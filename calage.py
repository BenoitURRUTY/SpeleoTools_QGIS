# -*- coding: utf-8 -*-
"""Caler un plan scanné sur la polygonale, et mesurer où ils divergent.

Un plan juste ne demande qu'une échelle, une rotation et une position. On ne le
déforme donc jamais : ce qui dépasse est une erreur du plan, de la topo, ou d'un
clic. Pixels : x vers la droite, y vers le bas, depuis le coin haut-gauche.
"""
import math
import os
import re

import numpy as np


class Calage:
    """`points` : [(X, Y, x, y)], terrain en mètres puis image en pixels."""

    def __init__(self, points, miroir=False):
        P = np.asarray(points, float)
        if len(P) < 2:
            raise ValueError("Il faut au moins deux points.")
        self.miroir = miroir
        z = P[:, 0] + 1j * P[:, 1]
        self.z0 = z.mean()
        w = P[:, 2] - 1j * P[:, 3]
        z = z - self.z0
        if miroir:
            z = z.conj()
        n = float((abs(z) ** 2).sum())
        if n < 1e-6:
            raise ValueError("Ces points sont tous au même endroit.")
        # moindres carrés complexes : w = a z + b
        self.b = w.mean()
        self.a = complex((z.conj() * (w - self.b)).sum() / n)
        if abs(self.a) < 1e-9:
            raise ValueError("Ces points ne donnent pas d'échelle.")
        #: écart de chaque point, en mètres sur le terrain
        self.ecarts = abs(self.a * z + self.b - w) / abs(self.a)

    @property
    def pixels_par_metre(self):
        return abs(self.a)

    @property
    def rotation(self):
        """Angle du nord sur l'image, en degrés, sens horaire."""
        return -math.degrees(math.atan2(self.a.imag, self.a.real)) + 0.0

    @property
    def moyen(self):
        return float(np.sqrt((self.ecarts ** 2).mean()))

    def similitude(self):
        """La même transformation, pour `topo_ancienne_core` : pixels vers
        terrain."""
        from .topo_ancienne_core import Similarity
        if self.miroir:
            raise ValueError("Ce plan est vu à l'envers : retournez l'image "
                             "avec « Tourner… ».")
        t = complex(self.z0 - self.b / self.a)
        a = 1.0 / self.a
        return Similarity(a.real, a.imag, t.real, t.imag)

    def vers_image(self, XY):
        """Terrain vers pixels, tableau (n, 2)."""
        P = np.asarray(XY, float).reshape(-1, 2)
        z = P[:, 0] + 1j * P[:, 1] - self.z0
        w = self.a * (z.conj() if self.miroir else z) + self.b
        return np.column_stack([w.real, -w.imag])

    def vers_terrain(self, xy):
        P = np.asarray(xy, float).reshape(-1, 2)
        z = (P[:, 0] - 1j * P[:, 1] - self.b) / self.a
        z = (z.conj() if self.miroir else z) + self.z0
        return np.column_stack([z.real, z.imag])


def suspect(points):
    """Rang du point qui, retiré, remet les autres d'accord, ou None.

    Il faut quatre points : avec trois, on ne sait pas lequel a tort.
    """
    n = len(points)
    if n < 4:
        return None
    tout = Calage(points).moyen
    essais = []
    for i in range(n):
        try:
            c = Calage(points[:i] + points[i + 1:])
        except ValueError:
            continue
        X, Y, x, y = points[i]
        q = c.vers_image([(X, Y)])[0]
        essais.append((c.moyen, i, math.hypot(q[0] - x, q[1] - y)
                       / c.pixels_par_metre))
    reste, i, ecart = min(essais)
    return i if ecart > 2.0 and tout > 2.5 * max(reste, .1) and \
        ecart > 4 * reste else None


def retourne(points):
    """Le scan est-il vu à l'envers, comme par transparence ?"""
    if len(points) < 3:
        return False
    a = Calage(points).moyen
    return a > 1.0 and Calage(points, True).moyen < .3 * a


def coordonnees(texte):
    """« 700123,4 6500456,7 » : (x, y), ou None si ce n'est pas un couple."""
    q = re.match(r"^\s*(-?\d+(?:[.,]\d+)?)\s*[;/\s]\s*(-?\d+(?:[.,]\d+)?)"
                 r"\s*$", texte)
    return tuple(float(x.replace(",", ".")) for x in q.groups()) if q else None


# ── fichier de calage : « station@survey ; x ; y » ──────────────────────

def lire(chemin):
    """[(station, x, y)] ; [] sans fichier."""
    R = []
    if not os.path.isfile(chemin):
        return R
    with open(chemin, encoding="utf-8-sig") as f:
        for l in f:
            q = [x.strip() for x in re.split(r"[;\t]", l.split("#")[0])]
            try:
                R.append((q[0], float(q[1].replace(",", ".")),
                          float(q[2].replace(",", "."))))
            except (IndexError, ValueError):
                continue
    return [r for r in R if r[0]]


def ecrire(chemin, points):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8-sig") as f:
        f.write("# station ; x ; y (pixels depuis le coin haut-gauche)\n")
        for s, x, y in points:
            f.write("%s ; %.1f ; %.1f\n" % (s, x, y))


# ── le scan sur la carte ────────────────────────────────────────────────

def placer(source, sortie, calage, epsg=None):
    """Écrit le scan, tourné et mis à l'échelle, en GeoTIFF."""
    import uuid

    from osgeo import gdal, osr

    from .topo_image import _en_octets
    o, dx, dy = calage.vers_terrain([(0, 0), (1, 0), (0, 1)])
    memoire = "/vsimem/%s.vrt" % uuid.uuid4().hex
    ds = r = None
    try:
        ds = _en_octets(gdal, source, memoire)
        ds.SetGCPs([], "")
        ds.SetGeoTransform((o[0], dx[0] - o[0], dy[0] - o[0],
                            o[1], dx[1] - o[1], dy[1] - o[1]))
        srs = ""
        if epsg:
            s = osr.SpatialReference()
            s.ImportFromEPSG(epsg)
            srs = s.ExportToWkt()
        ds.SetProjection(srs)
        ds.FlushCache()
        pas = 1.0 / calage.pixels_par_metre
        r = gdal.Warp(sortie, ds, format="GTiff", xRes=pas, yRes=pas,
                      resampleAlg="cubic", dstAlpha=True, errorThreshold=0,
                      creationOptions=["COMPRESS=DEFLATE", "TILED=YES"])
        if r is None:
            raise OSError("Le scan n'a pas pu être écrit : %s"
                          % gdal.GetLastErrorMsg())
    finally:
        ds = r = None
        gdal.Unlink(memoire)
    return sortie
