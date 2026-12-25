# -*- coding: utf-8 -*-
"""Lire un MNT quelconque autour d'une cavité (GDAL et NumPy)."""
import math

import numpy as np
from osgeo import gdal

#: Plus grand côté de la grille lue ; au-delà, on sous-échantillonne.
COTE_MAX = 2600


class Grille:
    """Un MNT ramené au système et à l'emprise de la cavité.

    `z[0]` est la ligne du nord ; (x0, y1) est le coin nord-ouest.
    """

    def __init__(self, source, emprise, epsg=None, marge=0.0,
                 cote_max=COTE_MAX):
        x0, y0, x1, y1 = emprise
        x0, y0, x1, y1 = x0 - marge, y0 - marge, x1 + marge, y1 + marge
        ds = gdal.Open(source) if isinstance(source, str) else source
        if ds is None:
            raise OSError("Ce MNT ne s'ouvre pas.")
        g = ds.GetGeoTransform()
        pas = abs(g[1])
        srs = ds.GetSpatialRef()
        if srs is not None and srs.IsGeographic():
            pas *= 111000.0
        pas = max(pas, max(x1 - x0, y1 - y0) / cote_max)
        o = dict(format="MEM", outputBounds=(x0, y0, x1, y1), xRes=pas,
                 yRes=pas, resampleAlg="average" if pas > abs(g[1])
                 else "bilinear", dstNodata=-99999.0,
                 outputType=gdal.GDT_Float32)
        if epsg and srs is not None:
            o["dstSRS"] = "EPSG:%d" % epsg
        r = gdal.Warp("", ds, **o)
        if r is None:
            raise OSError("Ce MNT ne se lit pas : %s" % gdal.GetLastErrorMsg())
        z = r.GetRasterBand(1).ReadAsArray().astype(float)
        self.vide = (z <= -9999) | ~np.isfinite(z)
        self.part = 1.0 - self.vide.mean()
        self.x0, self.y1, self.pas = x0, y1, pas
        self.z = np.where(self.vide, np.nan, z)

    def altitude(self, x, y):
        """Altitude du sol, entre les quatre mailles voisines, ou None."""
        i = (self.y1 - y) / self.pas - .5
        j = (x - self.x0) / self.pas - .5
        a, b = int(math.floor(i)), int(math.floor(j))
        if not (0 <= a < self.z.shape[0] - 1 and 0 <= b < self.z.shape[1] - 1):
            return None
        f, g = i - a, j - b
        q = self.z[a:a + 2, b:b + 2]
        z = float((q * np.outer((1 - f, f), (1 - g, g))).sum())
        return None if math.isnan(z) else z
