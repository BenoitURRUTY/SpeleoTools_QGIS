# -*- coding: utf-8 -*-
"""Développement, dénivelé, années et équipes par cavité, et trois graphiques.
"""
import collections
import csv
import math
import os
import re

ENTETE = ("niveau", "nom", "développement m", "dont approximatif m",
          "doublons non comptés m", "visées", "dénivelé m",
          "profondeur sous l'entrée haute m", "altitude max", "altitude min",
          "entrée la plus haute", "années de levé", "topographes")


def ecrire_csv(chemin, entete, lignes):
    """Un tableau qu'Excel en français ouvre d'un double-clic."""
    def v(x):
        if isinstance(x, float):
            return ("%.2f" % x).replace(".", ",")
        return "" if x is None else x
    with open(chemin, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(entete)
        w.writerows([v(x) for x in l] for l in lignes)


def tableau(projet, M):
    """Une ligne par cavité, par réseau, puis le total, selon `ENTETE`."""
    L = projet.lu
    A = {}

    def ligne(k):
        return A.setdefault(k, dict(L=0., approx=0., double=0., z=[], n=0,
                                    annees=set(), equipe=collections.Counter(),
                                    entrees=[]))

    def cles(survey):
        k = [("total", projet.nom), ("cavité", projet.cavite(survey))]
        if projet.reseau(survey):
            k.append(("réseau", projet.reseau(survey)))
        return k
    for v, t in M.paires:
        if t.surface or v.v is None:
            continue
        B = L.blocs[v.bloc]
        for k in cles(v.survey):
            x = ligne(k)
            if t.double:
                x["double"] += v.L
            else:
                x["L"] += v.L
                x["n"] += 1
                x["approx"] += v.L if t.approx else 0
            x["z"] += [t.a[2], t.b[2]]
            x["annees"] |= {int(q) for q in re.findall(
                r"\b(1[89]\d\d|20\d\d)\b", B.date or "")}
            for e in B.equipe:
                x["equipe"][e] += v.L
    c = L.classes()
    levees = {c(s) for v, _t in M.paires for s in (v.de, v.vers)}
    for s in L.entrees:
        if s in M.positions and c(s) in levees:
            for k in cles(s.partition("@")[2]):
                if k in A:
                    A[k]["entrees"].append(M.positions[s][2])
    ordre = ("cavité", "réseau", "total")
    R = []
    for (g, n), x in sorted(A.items(), key=lambda q: (ordre.index(q[0][0]),
                                                      -q[1]["L"])):
        z, d, e = x["z"], sorted(x["annees"]), x["entrees"]
        haut = max(e) if e else None
        R.append((g, n, x["L"], x["approx"], x["double"], x["n"],
                  max(z) - min(z), haut - min(z) if e else None, max(z),
                  min(z), haut, "" if not d else str(d[0]) if len(d) == 1
                  else "%d–%d" % (d[0], d[-1]),
                  ", ".join(q for q, _ in x["equipe"].most_common())))
    return R


def graphiques(projet, M, dossier, lignes):
    """Rose des directions, étagement, développement par cavité. Rend les
    fichiers écrits ; [] si matplotlib manque."""
    try:
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
    except ImportError:
        return []
    import numpy as np
    bleu, clair, gris = "#2f5d8a", "#b9cbdc", "#777777"

    def propre(ax):
        for c in ("top", "right"):
            ax.spines[c].set_visible(False)
        for c in ("left", "bottom"):
            ax.spines[c].set_color(gris)

    def garder(fig, nom):
        FigureCanvasAgg(fig)
        fig.tight_layout()
        f = os.path.join(dossier, nom)
        fig.savefig(f, dpi=200)
        sortie.append(f)
    sortie = []
    az, w, zz, wz = [], [], [], []
    for _v, t in M.paires:
        if t.double or t.surface:
            continue
        d = [b - a for a, b in zip(t.a, t.b)]
        h, l = math.hypot(*d[:2]), math.sqrt(sum(x * x for x in d))
        p = abs(math.degrees(math.atan2(d[2], h)))
        if p < 45 and h > 1:
            az.append(math.degrees(math.atan2(d[0], d[1])) % 180)
            w.append(h)
        if p < 30 and l:
            zz.append((t.a[2] + t.b[2]) / 2)
            wz.append(l)
    fig = Figure(figsize=(9, 4.4))
    if az:
        ax = fig.add_subplot(121, projection="polar")
        H, E = np.histogram(az, 18, (0, 180), weights=w)
        a = np.radians(E[:-1] + 5)
        ax.bar(np.r_[a, a + np.pi], np.r_[H, H] / sum(H) * 100,
               np.radians(9.4), color=bleu)
        ax.set_theta_zero_location("N")
        ax.set_theta_direction(-1)
        ax.set_thetagrids(range(0, 360, 45), ["N", "NE", "E", "SE", "S", "SO",
                                              "O", "NO"])
        ax.tick_params(labelsize=8)
        ax.set_title("Direction des galeries\n(% de la longueur, pente < 45°)",
                     fontsize=9.5)
    if zz:
        ax = fig.add_subplot(122)
        pas = 5 if max(zz) - min(zz) < 100 else 10 \
            if max(zz) - min(zz) < 600 else 20
        b = np.arange(math.floor(min(zz) / pas) * pas, max(zz) + pas, pas)
        H, E = np.histogram(zz, b, weights=wz)
        ax.barh(E[:-1] + pas / 2, H, pas * .88, color=bleu)
        ax.set_ylabel("altitude (m)")
        ax.set_xlabel("longueur de galerie par tranche de %d m (m)" % pas)
        ax.set_title("Étagement des galeries (pente < 30°)", fontsize=9.5)
        propre(ax)
    garder(fig, "directions_et_etages.png")
    Q = [r for r in lignes if r[0] == "cavité" and r[2] > 0][:30][::-1]
    if len(Q) > 1:
        fig = Figure(figsize=(7, .9 + .26 * len(Q)))
        ax = fig.add_subplot(111)
        y = range(len(Q))
        ax.barh(y, [r[2] - r[3] for r in Q], color=bleu, label="levé")
        if any(r[3] > 1 for r in Q):
            ax.barh(y, [r[3] for r in Q], left=[r[2] - r[3] for r in Q],
                    color=clair, label="approximatif")
            ax.legend(frameon=False, loc="lower right")
        for i, r in enumerate(Q):
            ax.text(r[2], i, "  " + "{:,.0f} m".format(r[2]).replace(
                ",", "\u202f"), va="center", fontsize=8)
        ax.set_yticks(list(y))
        ax.set_yticklabels([r[1] for r in Q])
        ax.set_xticks([])
        propre(ax)
        ax.spines["bottom"].set_visible(False)
        ax.set_xlim(0, Q[-1][2] * 1.15)
        ax.set_title("Développement par cavité", fontsize=9.5, loc="left")
        garder(fig, "developpement.png")
    return sortie
