# -*- coding: utf-8 -*-
"""Quatre structures géologiques inventées, dont on connaît la réponse."""
import numpy as np

LIMITES = np.array([0, 300, 550, 730, 1080, 1480])
EPAISSEURS = [300, 250, 180, 350, 400, 0]


def colline(x):
    return 700 + 600 * np.exp(-((x - 2200) / 1200) ** 2) \
        + 220 * np.exp(-((x - 4800) / 700) ** 2) \
        + 25 * np.sin(2 * np.pi * x / 850)


def vallee(x):
    return 1600 - 900 * np.exp(-((x - 3000) / 900) ** 2) + 60 * np.sin(x / 300)


#: profondeur dans la série, relief, longueur, erreur admise à moins de 500 m
STRUCTURES = {
    "synclinal": (lambda x, z: np.hypot(x - 2200, z - 3200) - 1950, colline,
                  5700, .02),
    "anticlinal": (lambda x, z: 3300 - np.hypot(x - 2500, z + 1300), colline,
                   5700, .06),
    "monoclinal": (lambda x, z: (1700 - z) * np.cos(.12)
                   - (x - 3000) * np.sin(.12), vallee, 5900, .02),
    "horizontal": (lambda x, z: 1750. - z + 0 * x, vallee, 5900, .02)}
