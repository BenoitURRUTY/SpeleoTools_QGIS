# -*- coding: utf-8 -*-
"""Un réseau inventé, dessiné, pour essayer le plan et l'atlas.

Deux réseaux de deux cavités chacun, plus deux petites grottes à l'écart. Les
scraps portent des symboles, des noms, des puits, de l'eau. Un scrap sur deux
est dessiné tourné, comme on scanne une feuille de travers : ses symboles
doivent ressortir dans la bonne direction.
"""
import math
import os
import random

ORIGINE = (500000.0, 6500000.0)

#: survey : (titre, départ, cap, visées, pente, scrap tourné de)
CAVITES = {
    "Haut": ("Réseau du Haut", {
        "Merle": ("Gouffre du Merle", (0, 0, 1500), 20, 26, -12),
        "Pinson": ("Grotte du Pinson", (160, -40, 1460), 75, 18, -6)}),
    "Bas": ("Réseau du Bas", {
        "Loutre": ("Rivière de la Loutre", (60, 330, 1230), 350, 30, 3),
        "Castor": ("Perte du Castor", (-120, 420, 1290), 120, 14, -15)}),
    "Dehors": ("Hors réseau", {
        "Mulot": ("Trou du Mulot", (900, 100, 1400), 45, 4, -10),
        "Lerot": ("Trou du Lérot", (950, 500, 1380), 200, 4, -20)}),
}
#: Direction, sur le terrain, de tous les symboles orientés : plein est.
CAP_SYMBOLES = 90.0


def _survey(nom, titre, depart, cap, n, pente, tourne, hasard):
    """Un .th et son .th2 ; rend `(th, th2, longueur)`."""
    x, y, z = depart
    S, L = [(x, y, z)], []
    a = cap
    for i in range(n):
        a += hasard.uniform(-38, 38)
        a += 0.25 * ((cap - a + 180) % 360 - 180)
        l = hasard.uniform(6, 17)
        p = pente + hasard.uniform(-9, 9)
        if i % 9 == 7:
            l, p = 14, -88
        h = l * math.cos(math.radians(p))
        L.append((i, i + 1, l, a % 360, p))
        S.append((S[-1][0] + h * math.sin(math.radians(a)),
                  S[-1][1] + h * math.cos(math.radians(a)),
                  S[-1][2] + l * math.sin(math.radians(p))))
    th = ["encoding utf-8", 'survey %s -title "%s"' % (nom, titre),
          "input %s.th2" % nom,
          "map MP-%s-plan" % nom]
    th += ["  SP-%s-%d" % (nom, k) for k in range((n + 7) // 8)]
    th += ["endmap", "centreline", "cs EPSG:2154", "date 2024.05.12",
           'team "Alice Martin" notes', 'team "Bruno Petit" instruments',
           'explo-team "Chloé Durand"', "explo-date 1998",
           "fix 0 %.2f %.2f %.2f" % (ORIGINE[0] + x, ORIGINE[1] + y, z),
           'station 0 "" entrance',
           "data normal from to length compass clino"]
    th += ["%d %d %.2f %.2f %.2f" % (d, e, l, az, pe) for d, e, l, az, pe in L]
    # deux visées sans dessin
    d = n // 2
    th += ["%d x1 21.0 %.1f -3" % (d, (cap + 90) % 360),
           "x1 x2 18.0 %.1f 2" % ((cap + 100) % 360)]
    th += ["endcentreline", "endsurvey"]
    th2 = ["encoding utf-8"]
    for k in range((n + 7) // 8):
        rang = list(range(8 * k, min(8 * k + 8, n) + 1))
        P = [S[i] for i in rang]
        rot = math.radians(tourne if k % 2 else 0.0)

        def F(u, v, o=P[0], r=rot):
            du, dv = (u - o[0]) * 10, (v - o[1]) * 10
            return "%.2f %.2f" % (du * math.cos(r) - dv * math.sin(r),
                                  du * math.sin(r) + dv * math.cos(r))
        orient = (CAP_SYMBOLES - math.degrees(rot)) % 360
        gauche, droite = [], []
        for j, (u, v, _) in enumerate(P):
            q = P[min(j + 1, len(P) - 1)]
            o = P[max(j - 1, 0)]
            t = math.atan2(q[1] - o[1], q[0] - o[0])
            w = 1.6 + 1.4 * abs(math.sin(3.1 * (8 * k + j)))
            gauche.append((u - w * math.sin(t), v + w * math.cos(t)))
            droite.append((u + w * math.sin(t), v - w * math.cos(t)))
        th2.append("scrap SP-%s-%d -projection plan -scale [0 0 10 0 0 0 1 0 m]"
                   % (nom, k))
        for j, i in enumerate(rang):
            th2.append("point %s station -name %d" % (F(*P[j][:2]), i))
        th2 += ["line wall -reverse on"] + [F(*q) for q in gauche] + ["endline"]
        th2 += ["line wall"] + [F(*q) for q in droite] + ["endline"]
        m = P[len(P) // 2]
        e = P[1]
        pt = lambda q, dx, dy, t: th2.append(
            "point %s %s" % (F(q[0] + dx, q[1] + dy), t))
        if k == 0:
            pt(P[0], 0, 1, "entrance -orientation %.1f" % orient)
            pt(P[0], -9, 5, 'label -text "<center><bf>%s"' % titre)
        pt(m, .8, 0, "air-draught:%s -orientation %.1f -scale %s" % (
            "winter" if k % 2 else "summer", orient,
            ["xs", "m", "l", "xl"][k % 4]))
        pt(m, -.8, .3, "water-flow -orientation %.1f" % orient)
        pt(e, .3, .2, "blocks")
        pt(e, -.3, .4, ["stalactite", "stalagmite", "pillar"][k % 3])
        pt(P[-2], 0, .3, "height -value [-%d m]" % (12 + k))
        pt(P[-2], .5, .3, "altitude -value 0")
        pt(m, 0, -1, 'label -text "%s"' % [
            "Salle du Thé", "Galerie des Noisettes", "Méandre tordu",
            "Grand Collecteur"][k % 4])
        if k % 2:
            pt(P[-1], .2, 0, "continuation")
            pt(P[-1], .2, .5, "narrow-end -orientation %.1f" % orient)
        u, v = P[-2][:2]
        th2 += ["line pit -close on"] + [
            F(u + 1.1 * math.cos(-b), v + .8 * math.sin(-b))
            for b in [2 * math.pi * i / 10 for i in range(11)]] + ["endline"]
        if nom in ("Loutre", "Castor"):
            c, f = P[2], P[3]
            th2 += ["line border:invisible -id eau-%s-%d -close on" % (nom, k)]
            th2 += [F(c[0] + .9 * math.cos(b), c[1] + .7 * math.sin(b))
                    for b in [2 * math.pi * i / 12 for i in range(13)]]
            th2 += ["endline", "area water", "eau-%s-%d" % (nom, k),
                    "endarea", "line water-flow", F(*c[:2]), F(*f[:2]),
                    "endline"]
        th2.append("endscrap")
    # la coupe développée, en un seul dessin
    E = [(0.0, S[0][2])]
    for d, e, l, az, p in L:
        E.append((E[-1][0] + l * math.cos(math.radians(p)), S[e][2]))
    bas = E[-1][1]
    G = lambda u, v: "%.2f %.2f" % (10 * u, 10 * (v - bas))
    th2.append("scrap SC-%s -projection extended -scale [0 0 10 0 0 0 1 0 m]"
               % nom)
    th2 += ["point %s station -name %d" % (G(*q), i) for i, q in enumerate(E)]
    th2 += ["line wall -reverse on"] + [G(u, v + 1.5) for u, v in E]
    th2 += ["endline", "line wall"] + [G(u, v - 1) for u, v in E]
    th2 += ["endline", 'point %s label -text "Fond du %s"' % (
        G(E[-1][0] - 5, E[-1][1] + 4), nom), "endscrap"]
    return "\n".join(th) + "\n", "\n".join(th2) + "\n"


def ecrire(dossier, graine=7):
    """Écrit le projet et rend le chemin de son thconfig."""
    hasard = random.Random(graine)
    os.makedirs(dossier, exist_ok=True)

    def poser(nom, texte):
        with open(os.path.join(dossier, nom), "w", encoding="utf-8") as f:
            f.write(texte)
    tot = ["encoding utf-8", 'survey reseau -title "Réseau des Bestioles"']
    for r, (titre, cavites) in CAVITES.items():
        t = ["encoding utf-8", 'survey %s -title "%s"' % (r, titre)]
        for nom, (tc, depart, cap, n, pente) in cavites.items():
            a, b = _survey(nom, tc, depart, cap, n, pente, 50.0, hasard)
            poser(nom + ".th", a)
            poser(nom + ".th2", b)
            t.append("input %s.th" % nom)
        t += ["map MP-%s" % r] + ["  MP-%s-plan@%s" % (n, n) for n in cavites]
        poser(r + ".th", "\n".join(t + ["endmap", "endsurvey"]) + "\n")
        tot.append("input %s.th" % r)
    tot += ["map MP-tout"] + ["  MP-%s@%s" % (r, r) for r in CAVITES]
    poser("reseau.th", "\n".join(tot + ["endmap", "endsurvey"]) + "\n")
    chemin = os.path.join(dossier, "reseau.thconfig")
    poser("reseau.thconfig", "encoding utf-8\ncs EPSG:2154\nsource reseau.th\n"
          "select MP-tout@reseau\n"
          "export map -projection plan -o Outputs/plan.pdf\n")
    return chemin


if __name__ == "__main__":
    import sys
    print(ecrire(sys.argv[1]))
