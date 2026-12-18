"""Fabrique un petit nuage de points EPT pour les tests QGIS.

    python3 tests/fabriquer_ept.py <dossier>

EPT (Entwine Point Tile) est l'un des trois formats de nuage que QGIS lit
sans PDAL (avec COPC et VPC). Un jeu minimal tient en trois fichiers :
`ept.json`, une tuile `ept-data/0-0-0-0.laz` et une hiérarchie d'un nœud.
C'est assez pour vérifier toute la chaîne de lecture du plugin.

La scène imite un levé aéroporté : semis sol régulier à 32 cm (10 pts/m²) sur
un versant, deux ouvertures percées dans le sol — une de 2,4 m avec des échos
au fond, une de 1,2 m sans écho — un bâtiment, et quelques retours sous la
surface du sol pour figurer un porche. Elle est inventée : elle sert à
prouver que la lecture et les critères fonctionnent, pas qu'on trouve des
cavités.

Nécessite laspy et lazrs (`pip install laspy lazrs`), qui ne servent qu'ici :
le plugin, lui, lit les nuages par QGIS.
"""
import json
import math
import os
import sys

import numpy as np


PAS = 0.32
COTE = 40.0
ORIGINE = (900000.0, 6500000.0)          # Lambert-93, quelque part en Savoie
Z0 = 1200.0


def scene(graine=3):
    """Rend (x, y, z, classification) de la scène complète."""
    rng = np.random.default_rng(graine)
    gx, gy = np.meshgrid(np.arange(0.0, COTE, PAS), np.arange(0.0, COTE, PAS))
    x = (gx + rng.normal(0, 0.25 * PAS, gx.shape)).ravel()
    y = (gy + rng.normal(0, 0.25 * PAS, gy.shape)).ravel()
    z = Z0 + 0.10 * x + rng.normal(0, 0.03, x.size)

    # deux ouvertures : on retire les points sol
    for centre, rayon in (((30.0, 30.0), 1.2), ((12.0, 20.0), 0.6)):
        garde = np.hypot(x - centre[0], y - centre[1]) > rayon
        x, y, z = x[garde], y[garde], z[garde]
    classification = np.full(x.size, 2, dtype=np.uint8)

    def ajouter(nx, ny, nz, classe):
        nonlocal x, y, z, classification
        x = np.r_[x, nx]
        y = np.r_[y, ny]
        z = np.r_[z, nz]
        classification = np.r_[classification,
                               np.full(len(nx), classe, dtype=np.uint8)]

    # échos au fond du premier puits, douze mètres sous la lèvre
    a = rng.uniform(0, 2 * math.pi, 14)
    r = rng.uniform(0, 0.7, 14)
    ajouter(30.0 + r * np.cos(a), 30.0 + r * np.sin(a),
            np.full(14, Z0 + 0.10 * 30.0 - 12.0), 1)

    # un bâtiment : trou de sol + toit quatre mètres plus haut
    garde = ~((np.abs(x - 6.0) < 2.0) & (np.abs(y - 34.0) < 2.0)
              & (classification == 2))
    x, y, z, classification = x[garde], y[garde], z[garde], classification[garde]
    tx = 6.0 + rng.uniform(-2.0, 2.0, 120)
    ty = 34.0 + rng.uniform(-2.0, 2.0, 120)
    ajouter(tx, ty, Z0 + 0.10 * tx + 4.0, 6)

    # un porche : des retours sous la surface du sol
    px = 22.0 + rng.uniform(-1.0, 1.0, 25)
    py = 8.0 + rng.uniform(-1.0, 1.0, 25)
    ajouter(px, py, Z0 + 0.10 * px - rng.uniform(1.0, 3.0, 25), 1)

    # de la végétation, qui ne doit expliquer aucun trou
    vx = rng.uniform(0, COTE, 400)
    vy = rng.uniform(0, COTE, 400)
    ajouter(vx, vy, Z0 + 0.10 * vx + rng.uniform(2.0, 12.0, 400), 5)

    return (x + ORIGINE[0], y + ORIGINE[1], z, classification)


def ecrire(dossier):
    import laspy

    x, y, z, classification = scene()
    x_min, x_max = float(x.min()), float(x.max())
    y_min, y_max = float(y.min()), float(y.max())
    z_min, z_max = float(z.min()), float(z.max())
    # EPT impose des bornes cubiques
    centre = ((x_min + x_max) / 2, (y_min + y_max) / 2, (z_min + z_max) / 2)
    cote = max(x_max - x_min, y_max - y_min, z_max - z_min) * 1.05
    demi = cote / 2.0
    bornes = [centre[0] - demi, centre[1] - demi, centre[2] - demi,
              centre[0] + demi, centre[1] + demi, centre[2] + demi]

    os.makedirs(os.path.join(dossier, "ept-data"), exist_ok=True)
    os.makedirs(os.path.join(dossier, "ept-hierarchy"), exist_ok=True)

    entete = laspy.LasHeader(version="1.2", point_format=1)
    entete.offsets = [bornes[0], bornes[1], bornes[2]]
    entete.scales = [0.001, 0.001, 0.001]
    nuage = laspy.LasData(entete)
    nuage.x = x
    nuage.y = y
    nuage.z = z
    nuage.classification = classification
    nuage.intensity = np.full(x.size, 100, dtype=np.uint16)
    nuage.gps_time = np.full(x.size, 1.0)
    nuage.return_number = np.ones(x.size, dtype=np.uint8)
    nuage.number_of_returns = np.ones(x.size, dtype=np.uint8)
    nuage.write(os.path.join(dossier, "ept-data", "0-0-0-0.laz"))

    schema = [
        {"name": "X", "type": "signed", "size": 4,
         "scale": 0.001, "offset": bornes[0]},
        {"name": "Y", "type": "signed", "size": 4,
         "scale": 0.001, "offset": bornes[1]},
        {"name": "Z", "type": "signed", "size": 4,
         "scale": 0.001, "offset": bornes[2]},
        {"name": "Intensity", "type": "unsigned", "size": 2},
        {"name": "ReturnNumber", "type": "unsigned", "size": 1},
        {"name": "NumberOfReturns", "type": "unsigned", "size": 1},
        {"name": "ScanDirectionFlag", "type": "unsigned", "size": 1},
        {"name": "EdgeOfFlightLine", "type": "unsigned", "size": 1},
        {"name": "Classification", "type": "unsigned", "size": 1},
        {"name": "ScanAngleRank", "type": "float", "size": 4},
        {"name": "UserData", "type": "unsigned", "size": 1},
        {"name": "PointSourceId", "type": "unsigned", "size": 2},
        {"name": "GpsTime", "type": "float", "size": 8},
    ]
    ept = {
        "bounds": bornes,
        # clé de la spécification EPT : l'emprise serrée des points, à ne pas
        # confondre avec `bounds`, qui doit être un cube. QGIS refuse le jeu
        # sans elle, et sans un mot d'explication.
        "boundsConforming": [x_min, y_min, z_min, x_max, y_max, z_max],
        "dataType": "laszip",
        "hierarchyType": "json",
        "points": int(x.size),
        "schema": schema,
        "span": 256,
        "srs": {"authority": "EPSG", "horizontal": "2154"},
        "version": "1.0.0",
    }
    with open(os.path.join(dossier, "ept.json"), "w", encoding="utf-8") as f:
        json.dump(ept, f, indent=1)
    with open(os.path.join(dossier, "ept-hierarchy", "0-0-0-0.json"),
              "w", encoding="utf-8") as f:
        json.dump({"0-0-0-0": int(x.size)}, f)
    return os.path.join(dossier, "ept.json"), int(x.size)


if __name__ == "__main__":
    cible = sys.argv[1] if len(sys.argv) > 1 else "ept_test"
    chemin, n = ecrire(cible)
    print("%s écrit : %d points" % (chemin, n))
