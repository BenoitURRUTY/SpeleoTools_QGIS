# -*- coding: utf-8 -*-
"""Figure d'illustration de la coupe géologique (construite avec le cœur de calcul)."""
import math, sys
sys.path.insert(0, "/home/claude/work/SpeleoTools")
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import coupe_geol_core as cg

X_MAX, Z_MIN, Z_MAX = 1600.0, 400.0, 1200.0

# topographie : deux croupes séparées par un vallon
topo = []
for i in range(0, int(X_MAX) + 1, 5):
    x = float(i)
    z = (870 + 230 * math.exp(-((x - 700) / 430.0) ** 2)
         + 25 * math.sin(x / 120.0) - 40 * math.exp(-((x - 1500) / 150.0) ** 2))
    topo.append((x, z))

def z_topo(x):
    return min(topo, key=lambda p: abs(p[0] - x))[1]

# un anticlinal : chaque contact affleure deux fois, de part et d'autre
# de la charnière, avec des pendages opposés → raccord par arcs de Busk
contacts = [
    ("Marnes / Calcaires urgoniens", 300.0, 1120.0, "#F6D97A"),
    ("Calcaires urgoniens / Marnes de Narbonne", 215.0, 1230.0, "#BFD7A0"),
    ("Marnes de Narbonne / Calcaires du Fontanil", 120.0, 1340.0, "#9EC6E8"),
]
pendage_g, pendage_d = 17.0, 15.0
faille = dict(x0=980.0, z0=z_topo(1420.0), pente=math.tan(math.radians(68.0)),
              rejet=-110.0, sens="droite")       # normale : abaisse le compartiment est

fig, ax = plt.subplots(figsize=(12, 4.6))
courbes = []
for nom, x_g, x_d, couleur in contacts:
    controles = [(x_g, z_topo(x_g), math.tan(math.radians(pendage_g))),
                 (x_d, z_topo(x_d), -math.tan(math.radians(pendage_d)))]
    courbe = cg.busk_curve(controles, 0.0, X_MAX, Z_MIN, Z_MAX)
    morceaux = []
    for m in cg.apply_fault(courbe, faille):
        morceaux.extend(cg.clip_below_topography(m, topo, marge=0.5))
    courbes.append((nom, couleur, morceaux))

# remplissage : entre deux interfaces successives
for i in range(len(courbes) - 1):
    _n1, couleur, haut = courbes[i]
    _n2, _c2, bas = courbes[i + 1]
    for mh in haut:
        x1, x2 = min(p[0] for p in mh), max(p[0] for p in mh)
        for mb in bas:
            xb1, xb2 = min(p[0] for p in mb), max(p[0] for p in mb)
            g, d = max(x1, xb1), min(x2, xb2)
            if d - g < 1.0:
                continue
            h = [p for p in mh if g <= p[0] <= d]
            b = [p for p in mb if g <= p[0] <= d]
            if len(h) < 2 or len(b) < 2:
                continue
            poly = h + list(reversed(b))
            ax.fill([p[0] for p in poly], [p[1] for p in poly], color=couleur,
                    alpha=0.9, linewidth=0)
for nom, couleur, morceaux in courbes:
    for m in morceaux:
        ax.plot([p[0] for p in m], [p[1] for p in m], "-", color="#333333", lw=1.0)

ax.plot([p[0] for p in topo], [p[1] for p in topo], "-k", lw=1.6)
trace_faille = cg.fault_line(faille["x0"], faille["z0"], faille["pente"], Z_MIN, Z_MAX)
for m in cg.clip_below_topography(trace_faille, topo, marge=0.5):
    ax.plot([p[0] for p in m], [p[1] for p in m], "-", color="#C62828", lw=2.0)
ax.annotate("faille normale : le compartiment\nest est abaissé de 110 m", xy=(1060, 760), xytext=(1160, 560),
            color="#C62828", fontsize=9,
            arrowprops=dict(arrowstyle="->", color="#C62828"))
ax.annotate("charnière d'anticlinal\n(raccord en arcs de Busk)", xy=(650, 985),
            xytext=(300, 560), fontsize=9,
            arrowprops=dict(arrowstyle="->", color="#333333"))
ax.set_xlim(0, X_MAX); ax.set_ylim(Z_MIN, Z_MAX)
ax.set_xlabel("Distance le long du tracé (m)")
ax.set_ylabel("Altitude (m)")
ax.set_title("Coupe géologique construite par SpeleoTools")
ax.grid(True, linestyle="--", alpha=0.3)
fig.tight_layout()
fig.savefig("/home/claude/work/SpeleoTools/docs/images/coupe_exemple.png", dpi=160)
print("figure écrite")

garde = sum(len(m) for _n, _c, ms in courbes for m in ms)
print("points conservés :", garde)
