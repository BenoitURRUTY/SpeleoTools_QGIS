# -*- coding: utf-8 -*-
"""Fichiers calculés : .3d (Survex) et .plt (Compass).

Ils ne contiennent plus les mesures, seulement des coordonnées. Therion sait
les lire lui-même (« import ») : on lui laisse ce travail.
"""
import os

from .modele import Cavite, Releve, nom_survey


def lire(chemin, **_):
    e = os.path.splitext(chemin)[1].lower()
    r = Releve("Survex calculé (.3d)" if e == ".3d"
               else "Compass calculé (.plt)", chemin)
    base = os.path.splitext(os.path.basename(chemin))[0]
    c = Cavite(base)
    c.imports.append(nom_survey(base) + e)
    r.cavites.append(c)
    r.avertir("Ce fichier contient des coordonnées calculées, pas les "
              "mesures : ni déclinaison, ni compensation à refaire. "
              "Cherchez plutôt le fichier source (.svx, .dat, .mak).")
    return r
