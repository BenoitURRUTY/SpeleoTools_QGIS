# -*- coding: utf-8 -*-
"""Le terrain sous le plan : ombrage et courbes de niveau, depuis un MNT."""
import math

import numpy as np
from osgeo import gdal, ogr

from qgis.PyQt import QtGui

from .papier import QRectF, Qt

#: Plus grand côté de la grille lue ; au-delà, on sous-échantillonne.
COTE_MAX = 2600


class Relief:
    """Un MNT ramené au système et à l'emprise de la cavité."""

    def __init__(self, source, emprise, epsg=None, marge=0.0):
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
        pas = max(pas, max(x1 - x0, y1 - y0) / COTE_MAX)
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
        self._gris = self._ombrer() if self.part > 0 else None
        self._courbes = {}

    def _ombrer(self):
        z = np.where(self.vide, np.nanmin(self.z), self.z)
        gy, gx = np.gradient(z, self.pas)
        gy = -gy                                    # la ligne 0 est au nord
        n = np.sqrt(1 + gx ** 2 + gy ** 2)
        s = np.zeros_like(z)
        h = math.radians(48)
        for az, poids in ((315, .5), (270, .25), (0, .25)):
            a = math.radians(az)
            s += poids * (math.sin(h) - (gx * math.sin(a) + gy * math.cos(a))
                          * math.cos(h)) / n
        g = 205 + 50 * np.clip((s - .15) / .85, 0, 1) ** .8
        g = np.minimum(g, 254)
        g[self.vide] = 255
        return g.astype(np.uint8)

    @staticmethod
    def pas_courbes(den):
        """(courbes, courbes maîtresses) lisibles à cette échelle."""
        for limite, pas in ((700, 2), (1600, 5), (3200, 10), (8000, 20),
                            (16000, 50)):
            if den <= limite:
                return pas, 5 * pas
        return 100, 500

    def courbes(self, pas):
        if pas not in self._courbes:
            ny, nx = self.z.shape
            d = gdal.GetDriverByName("MEM").Create("", nx, ny, 1,
                                                   gdal.GDT_Float32)
            d.SetGeoTransform((self.x0, self.pas, 0, self.y1, 0, -self.pas))
            b = d.GetRasterBand(1)
            b.SetNoDataValue(-99999.0)
            z = np.where(self.vide, -99999.0, self.z).astype(np.float32)
            if not self.vide.any():                 # lissage 3 x 3
                q = np.pad(z, 1, mode="edge")
                z = sum(q[i:i + ny, j:j + nx] for i in range(3)
                        for j in range(3)) / 9.0
            b.WriteArray(z)
            pilote = ogr.GetDriverByName("Memory") or \
                ogr.GetDriverByName("MEM")
            v = pilote.CreateDataSource("")
            l = v.CreateLayer("c", None, ogr.wkbLineString)
            l.CreateField(ogr.FieldDefn("z", ogr.OFTReal))
            gdal.ContourGenerate(b, pas, 0, [], 1, -99999.0, l, -1, 0)
            sortie = []
            for f in l:
                p = np.array(f.GetGeometryRef().GetPoints())[:, :2]
                if len(p) > 12:
                    sortie.append((f.GetField(0), p))
            self._courbes[pas] = sortie
        return self._courbes[pas]

    def dessiner(self, F, v, numeros=True, pas=None):
        """Pose le terrain dans une vue."""
        if self._gris is None:
            return
        F.p.save()
        F.restreindre(v.ox, v.oy, v.w, v.h)
        ny, nx = self._gris.shape
        i0 = max(0, int((v.b[0] - self.x0) / self.pas) - 2)
        i1 = min(nx, int((v.b[2] - self.x0) / self.pas) + 3)
        j0 = max(0, int((self.y1 - v.b[3]) / self.pas) - 2)
        j1 = min(ny, int((self.y1 - v.b[1]) / self.pas) + 3)
        if i1 > i0 and j1 > j0:
            g = np.ascontiguousarray(self._gris[j0:j1, i0:i1])
            rgb = np.empty(g.shape + (4,), np.uint8)
            rgb[..., 0] = np.where(g == 255, 255, g - 3)     # à peine chaud
            rgb[..., 1] = rgb[..., 2] = g
            rgb[..., 3] = 255
            image = QtGui.QImage(rgb.tobytes(), i1 - i0, j1 - j0,
                                 4 * (i1 - i0), QtGui.QImage.Format_RGB32)
            # trois fois plus fin : les lecteurs de PDF n'interpolent pas tous
            f = 3 if max(i1 - i0, j1 - j0) * 3 <= 5000 else 1
            if f > 1:
                image = image.scaled((i1 - i0) * f, (j1 - j0) * f,
                                     Qt.IgnoreAspectRatio,
                                     Qt.SmoothTransformation)
            a = v.P((self.x0 + i0 * self.pas, self.y1 - j0 * self.pas))
            b = v.P((self.x0 + i1 * self.pas, self.y1 - j1 * self.pas))
            u = F.u
            F.p.drawImage(QRectF(a[0] * u, a[1] * u, (b[0] - a[0]) * u,
                                 (b[1] - a[1]) * u), image)
        fin, gros = self.pas_courbes(v.den)
        if pas:
            fin, gros = pas, 5 * pas
        for z, p in self.courbes(fin):
            if not v.touche((*p.min(0), *p.max(0))):
                continue
            maitresse = z % gros == 0
            F.trait(.22 if maitresse else .10, (.62, .47, .32),
                    alpha=.75 if maitresse else .38)
            F.ligne(v.alleger(p, .12))
            if maitresse and numeros:
                self._numeroter(F, v, z, p)
        F.p.restore()

    @staticmethod
    def _numeroter(F, v, z, p):
        q = v.P(p)
        d = np.r_[0, np.cumsum(np.hypot(*np.diff(q, axis=0).T))]
        for s in np.arange(60, d[-1] - 20, 260):
            j = int(np.searchsorted(d, s))
            a, b = q[max(0, j - 3)], q[min(len(q) - 1, j + 3)]
            if not (v.ox + 8 < q[j][0] < v.ox + v.w - 8
                    and v.oy + 8 < q[j][1] < v.oy + v.h - 8):
                continue
            t = math.atan2(a[1] - b[1], b[0] - a[0])
            t = (t + math.pi / 2) % math.pi - math.pi / 2
            F.ecrire("%d" % z, q[j][0] + .7 * math.sin(t),
                     q[j][1] + .7 * math.cos(t), 6.2, (.50, .36, .22),
                     cale="c", halo=.4, angle=t)
