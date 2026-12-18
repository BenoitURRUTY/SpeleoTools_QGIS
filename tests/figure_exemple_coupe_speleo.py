"""Figure d'exemple : coupe développée d'une cavité + bande de terrain.

    python3 tests/figure_exemple_coupe_speleo.py

Fabrique une cavité synthétique sur un versant — entrée en doline, puits de
30 m, galerie qui s'enfonce sous la crête, une diffluence — et dessine la
coupe développée avec, au-dessus, la bande min/médiane/max du terrain.

La scène est inventée : la figure prouve que le tracé est juste, pas qu'une
cavité ressemble à ça.
"""
import math
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import coupe_speleo_core as cs


def terrain(x, y):
    """Versant à 25 % vers l'est, avec une croupe et une combe."""
    return (1450.0 - 0.25 * x
            + 18.0 * math.exp(-((x - 180.0) ** 2 + (y - 40.0) ** 2) / 4000.0)
            - 12.0 * math.exp(-((x - 90.0) ** 2 + (y + 30.0) ** 2) / 2500.0))


def cavite():
    """Entrée, puits, méandre, diffluence : de quoi exercer le déroulement."""
    stations = [("E1", 20.0, 0.0)]
    visees = []

    def ajouter(nom_de, nom_vers, dx, dy, dz, drapeaux=None):
        visees.append((nom_de, nom_vers, dx, dy, dz, drapeaux or set()))

    # puits d'entrée : 30 m sans aucun déport horizontal
    ajouter("E1", "P1", 0.0, 0.0, -30.0)
    # méandre vers l'est, sous le versant
    noms = ["P1"] + ["M%d" % k for k in range(1, 9)]
    for k in range(8):
        ajouter(noms[k], noms[k + 1], 18.0, 6.0 * math.sin(k), -3.0)
    # diffluence : une branche courte plonge au nord
    ajouter("M4", "N1", 4.0, 14.0, -8.0)
    ajouter("N1", "N2", 2.0, 16.0, -12.0)
    # et une antenne, qui ne doit pas dérouler
    ajouter("M6", "ant", 3.0, 3.0, 1.0, {"spl"})

    coord = {"E1": (20.0, 0.0, terrain(20.0, 0.0) - 2.0)}
    lignes = []
    for nom_de, nom_vers, dx, dy, dz, drapeaux in visees:
        x, y, z = coord[nom_de]
        coord[nom_vers] = (x + dx, y + dy, z + dz)
        lignes.append((nom_de, coord[nom_de], nom_vers, coord[nom_vers],
                       drapeaux))
    r = cs.reseau_depuis_visees(lignes)
    cs.marquer_stations(r, {"E1": {"ent", "dol"}})
    return r


def dessiner(chemin_png):
    r = cavite()
    res = cs.abscisse_developpee(r)
    brins = cs.profil_bande(res, terrain, rayon=15.0, n=12)
    ep = cs.epaisseurs(brins)

    fig, (ax, bx) = plt.subplots(
        2, 1, figsize=(13.5, 8.2), sharex=True, dpi=130,
        gridspec_kw=dict(height_ratios=[3.0, 1.0], hspace=0.08))

    for points in brins:
        xs = [p[0] for p in points]
        ax.fill_between(xs, [p[1] for p in points], [p[3] for p in points],
                        color="#c8b89a", alpha=0.55, lw=0, zorder=1)
        ax.plot(xs, [p[2] for p in points], color="#6b5a3e", lw=1.6, zorder=2)

    for seg in res["segments"]:
        a = res["instances"][seg["de"]]
        b = res["instances"][seg["vers"]]
        ax.plot([a["x"], b["x"]], [a["z"], b["z"]],
                color="#1b3a5c", lw=2.4, solid_capstyle="round", zorder=4)

    for rupture in res["ruptures"]:
        a, b = (res["instances"][k] for k in rupture["instances"])
        ax.plot([a["x"], b["x"]], [a["z"], b["z"]], color="#1b3a5c",
                lw=0.9, ls=(0, (2, 3)), zorder=3)

    for inst in res["instances"]:
        entree = "ent" in inst["drapeaux"]
        ax.plot([inst["x"]], [inst["z"]], "o", ms=5.0 if entree else 2.6,
                color="#b03030" if entree else "#1b3a5c", zorder=5)
        if entree or inst["nom"] in ("N2", "M8"):
            ax.annotate(inst["nom"], (inst["x"], inst["z"]),
                        textcoords="offset points", xytext=(5, -10),
                        fontsize=8, color="#333333")

    depart = r["stations"][res["depart"]]
    ax.set_title(
        "Coupe développée — départ : %s (%s) — %d brins, %d station(s) "
        "dupliquée(s)" % (depart["nom"], res["raison_depart"],
                          len([b for b in res["brins"] if b]),
                          len(res["ruptures"])),
        fontsize=11, loc="left")
    ax.set_ylabel("altitude (m)")
    ax.grid(True, color="#dddddd", lw=0.5)
    ax.legend(handles=[
        Line2D([], [], color="#6b5a3e", lw=1.6, label="terrain (médiane)"),
        Line2D([], [], color="#c8b89a", lw=8, alpha=0.55,
               label="terrain (min–max dans 15 m)"),
        Line2D([], [], color="#1b3a5c", lw=2.4, label="galerie"),
        Line2D([], [], color="#1b3a5c", lw=0.9, ls=(0, (2, 3)),
               label="liaison (même station)"),
    ], fontsize=8, loc="lower left", framealpha=0.9)

    for points in ep:
        bx.plot([p[0] for p in points], [p[1] for p in points],
                color="#6b5a3e", lw=1.4)
        bx.plot([p[0] for p in points], [p[2] for p in points],
                color="#b03030", lw=1.0, ls="--")
    bx.set_ylabel("épaisseur (m)")
    bx.set_xlabel("abscisse développée (m) — longueur de ruban, pas une "
                  "coordonnée")
    bx.grid(True, color="#dddddd", lw=0.5)
    bx.legend(handles=[
        Line2D([], [], color="#6b5a3e", lw=1.4, label="épaisseur médiane"),
        Line2D([], [], color="#b03030", lw=1.0, ls="--",
               label="épaisseur minimale (point de terrain le plus bas)"),
    ], fontsize=8, loc="upper right", framealpha=0.9)

    fig.savefig(chemin_png, bbox_inches="tight", facecolor="white")
    mini = min(min(p[2] for p in points) for points in ep if points)
    print("%s écrit ; épaisseur minimale rencontrée : %.1f m" %
          (chemin_png, mini))


if __name__ == "__main__":
    sortie = sys.argv[1] if len(sys.argv) > 1 else "coupe_speleo_exemple.png"
    dessiner(sortie)
