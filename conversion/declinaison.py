# -*- coding: utf-8 -*-
"""Déclinaison magnétique d'un lieu à une date, hors ligne.

`declinaison.bin` est une table du modèle IGRF calculée avec `cavern`
(Survex 1.4.4) : tous les 5 degrés et tous les 5 ans, de 1900 à 2025, en
centièmes de degré. Après 2025, la dernière variation est prolongée.
"""
import datetime
import os
import zlib

import numpy as np

_TABLE = None


def _table():
    global _TABLE
    if _TABLE is None:
        with open(os.path.join(os.path.dirname(__file__),
                               "declinaison.bin"), "rb") as f:
            d = np.frombuffer(zlib.decompress(f.read()), "<i2")
        # int16 qui déborde à la différence : le cumul en int16 le défait
        _TABLE = np.cumsum(d.reshape(26, 35, 72), axis=0, dtype="<i2")
    return _TABLE


def declinaison(lon, lat, date):
    """Degrés, positive vers l'est ; None avant 1900 ou près des pôles."""
    if date is None or not -80 <= lat <= 80 or date.year < 1900:
        return None
    a = date.year + (date - datetime.date(date.year, 1, 1)).days / 365.25
    t = (a - 1900.0) / 5.0
    k = min(int(t), 24)
    x, y = ((lon + 180.0) % 360.0) / 5.0, (lat + 85.0) / 5.0
    i, j = int(x) % 72, int(y)
    T = _table()
    ref = T[k, j, i] / 100.0
    s = 0.0
    for dk, pk in ((0, 1 - (t - k)), (1, t - k)):
        for dj, pj in ((0, 1 - (y - j)), (1, y - j)):
            for di, pi in ((0, 1 - (x - int(x))), (1, x - int(x))):
                v = T[k + dk, j + dj, (i + di) % 72] / 100.0 - ref
                s += pk * pj * pi * ((v + 180.0) % 360.0 - 180.0)
    return (ref + s + 180.0) % 360.0 - 180.0
