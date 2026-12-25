# -*- coding: utf-8 -*-
"""Lire un shapefile de Therion, avec NumPy seul.

OGR refuse les anneaux non fermés que Therion écrit quand un contour de scrap
est défectueux ; pour dessiner, ils conviennent très bien.
"""
import os
import struct

import numpy as np


def _table(chemin, encodage, textes=()):
    with open(chemin, "rb") as f:
        brut = f.read()
    n, entete, taille = struct.unpack("<IHH", brut[4:12])
    champs, p, depart = [], 32, 1
    while brut[p] != 0x0D:
        nom = brut[p:p + 11].split(b"\0")[0].decode("ascii", "replace")
        champs.append((nom, chr(brut[p + 11]), depart, brut[p + 16]))
        depart += brut[p + 16]
        p += 32
    lignes = []
    for i in range(n):
        ligne = brut[entete + i * taille:entete + (i + 1) * taille]
        q = {}
        for nom, genre, a, t in champs:
            v = ligne[a:a + t].strip(b" \0")
            if genre in "NF" and nom not in textes:
                try:
                    q[nom] = float(v)
                except ValueError:
                    q[nom] = None
            else:
                q[nom] = v.decode(encodage, "replace")
        lignes.append(q)
    return lignes


def _formes(chemin):
    with open(chemin, "rb") as f:
        brut = f.read()
    p, sortie = 100, []
    while p + 12 <= len(brut):
        longueur = 2 * struct.unpack(">i", brut[p + 4:p + 8])[0]
        q = p + 8
        genre = struct.unpack("<i", brut[q:q + 4])[0]
        plat = genre % 10
        parts = []
        if plat == 1:                                # point
            k = 3 if genre == 11 else 2
            c = np.frombuffer(brut, "<f8", k, q + 4)
            parts = [c.reshape(1, k)]
        elif plat in (3, 5):                         # ligne, polygone
            np_, n = struct.unpack("<ii", brut[q + 36:q + 44])
            bornes = list(np.frombuffer(brut, "<i4", np_, q + 44)) + [n]
            a = q + 44 + 4 * np_
            c = np.frombuffer(brut, "<f8", 2 * n, a).reshape(n, 2)
            if genre > 10:
                z = np.frombuffer(brut, "<f8", n, a + 16 * n + 16)
                c = np.column_stack([c, z])
            parts = [c[i:j] for i, j in zip(bornes, bornes[1:])]
        sortie.append(parts)
        p = q + longueur
    return sortie


def lire(chemin, encodage="utf-8", textes=()):
    """`[(attributs, [tableau de points par partie])]`, ou [] sans fichier.

    `textes` : champs à rendre tels qu'ils sont écrits, même numériques.
    """
    base = os.path.splitext(chemin)[0]
    if not os.path.isfile(base + ".shp") or not os.path.isfile(base + ".dbf"):
        return []
    return list(zip(_table(base + ".dbf", encodage, textes), _formes(base + ".shp")))
