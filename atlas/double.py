# -*- coding: utf-8 -*-
"""Plan et coupe sur une même feuille, à la même échelle.

La feuille se tourne et se partage toute seule : côte à côte ou l'un sous
l'autre, selon ce qui donne la plus grande échelle.
"""
from .lecture import ErreurAtlas
from .pages import DETAIL, ECHELLES
from .papier import COURANTS, PT, Feuille, Vue, dimensions, libelle

ENTRE = 7.0                              # mm entre les deux cadres
#: quelques échelles de plus : la feuille est petite pour deux dessins
ECHELLES = tuple(sorted(ECHELLES + (300, 400, 3000)))
AIR = 1.05                               # le dessin ne touche pas son cadre


def _taille(e):
    return max(e[2] - e[0], 5.0) * AIR, max(e[3] - e[1], 5.0) * AIR


def partager(plan, coupe, W, H, titre):
    """La meilleure façon de ranger deux dessins dans W × H millimètres.

    `plan`, `coupe` : (largeur, hauteur) en mètres ; `titre` : hauteur du nom
    écrit au-dessus de chaque cadre. Rend `(dénominateur, côte à côte)`.
    """
    (a, b), (c, d) = plan, coupe
    cote = 1000 * max((a + c) / (W - ENTRE), max(b, d) / (H - titre))
    pile = 1000 * max(max(a, c) / W, (b + d) / (H - ENTRE - 2 * titre))
    return (cote, True) if cote <= pile else (pile, False)


def cadres(plan, coupe, den, cote, x, y, W, H, titre):
    """[(ox, oy, w, h)] du plan puis de la coupe. La place qui reste va à
    chacun selon sa taille."""
    i = 0 if cote else 1
    u, v = plan[i] * 1000 / den, coupe[i] * 1000 / den
    if cote:
        w = (W - ENTRE) * u / (u + v)
        return [(x, y + titre, w, H - titre),
                (x + w + ENTRE, y + titre, W - ENTRE - w, H - titre)]
    libre = H - ENTRE - 2 * titre
    h = libre * u / (u + v)
    return [(x, y + titre, W, h),
            (x, y + titre + h + ENTRE + titre, W, libre - h)]


def _titre(corps):
    return 2.3 * corps * PT


def _choisir(o, F, plan, coupe):
    """Format, sens de la feuille, rangement et échelle."""
    format_, echelle = o.r["double_format"], o.r["double_echelle"]
    P, C = _taille(plan), _taille(coupe)
    vise = echelle or o.echelle_visee(max(P + C))
    noms = [format_] if dimensions(format_) else COURANTS
    essais = []
    for nom in noms:
        essais = []
        for paysage in (True, False):
            # la légende est plus courte quand les symboles ne se dessinent pas
            for detail in (True, False):
                m = o._essai_plan(F, nom, paysage, detail)
                if m["H"] < 60:
                    continue
                d, cote = partager(P, C, m["W"], m["H"], _titre(m["corps"]))
                den = next((e for e in ECHELLES if e >= d * .999),
                           ECHELLES[-1])
                if (max(den, echelle) <= DETAIL) == detail:
                    essais.append((den, d, not paysage, m, cote, detail))
        if essais and min(q[0] for q in essais) <= vise:
            break
    if not essais:
        raise ErreurAtlas("Cette feuille est trop petite pour le plan et la "
                          "coupe.")
    den, d, _s, m, cote, detail = min(essais, key=lambda q: q[:3])
    if d > ECHELLES[-1]:
        raise ErreurAtlas("Le plan et la coupe ne tiennent pas sur une "
                          "feuille.")
    if echelle and den > echelle:
        raise ErreurAtlas(
            "Au 1/%d, le plan et la coupe ne tiennent pas ensemble sur une "
            "feuille %s. Cela tient au 1/%d." % (
                echelle, libelle(m["nom"]), den))
    m.update(den=echelle or den, cote=cote, detail=detail)
    return m


def plan_et_coupe(o, k, chemin):
    """Écrit la feuille. `o`, `k` : l'ouvrage du plan et celui de la coupe.
    Rend un résumé."""
    o.dire("Plan et coupe sur une feuille…")
    resume = {}
    gardes = o.rendu.presents.copy(), set(o.genres), o.relief, \
        list(o.hors_cadre)
    # une seule légende pour les deux
    for g, n in k.rendu.presents.items():
        o.rendu.presents[g] += n
    o.genres |= k.genres
    o.avec_coupe = " · "                 # la place de la phrase, pour mesurer

    def choisir(F):
        tout = _choisir(o, F, o.c.emprise(), k.c.emprise())
        tout["emprises"] = o.c.emprise(), k.c.emprise()
        emprise, noms = o._sans_les_ecarts()
        if noms:
            # de petites grottes à l'écart ne réduisent pas tout le dessin
            o.hors_cadre = noms
            try:
                e = emprise, k.c.emprise(o.cles_hors)
                m = _choisir(o, F, *e)
                if m["den"] < tout["den"] or \
                        dimensions(m["nom"]) < dimensions(tout["nom"]):
                    m["emprises"] = e
                    return m
            except (ErreurAtlas, ValueError, IndexError):
                pass
            o.hors_cadre = []
        return tout

    def dessiner(F, m):
        den, h = m["den"], _titre(m["corps"])
        P, C = (_taille(e) for e in m["emprises"])
        o._dessiner_tete(F, m, "plan et " + k.c.coupe)
        R = cadres(P, C, den, m["cote"], m["M"], m["haut"] - 1, m["W"],
                   m["H"] + 1, h)
        poses = 0
        for i, (q, nom, e, (x, y, w, z)) in enumerate(zip(
                (o, k), ("Plan", k.c.coupe.capitalize()), m["emprises"], R)):
            o.pause()
            o.avancer(i, 2)
            q._maille_plan = q._maille(den, z)
            v = Vue((e[0] + e[2]) / 2 - w * den / 2000,
                    (e[1] + e[3]) / 2 - z * den / 2000, den, x, y, w, z)
            F.ecrire(nom, x, y - .32 * h, 1.35 * m["corps"], gras=True)
            poses += q._dessiner_vue(F, v, m, m["detail"], [])
        o.avec_coupe = " · coupe : altitudes tous les %d m" % k._maille_plan
        o._bas_de_plan(F, den, m["M"], m["haut"] + m["H"] + 5, m["W"],
                       m["corps"], m["detail"])
        o.avancer(1, 1)
        return dict(format=m["nom"], echelle=den, cote=m["cote"],
                    paysage=m["pw"] > m["ph"], etiquettes=poses,
                    quoi=k.c.coupe)

    def faire(essai):
        brouillon = Feuille.image(20, 20, o.r["police"], 600)
        try:
            m = choisir(brouillon)
        finally:
            brouillon.fin()
        F = Feuille.pdf(essai, m["pw"], m["ph"], o.r["police"],
                        "%s – plan et coupe" % o.r["titre"])
        try:
            resume.update(dessiner(F, m))
        finally:
            F.fin()
    try:
        o.ecrire_pdf(chemin, faire)
    finally:
        o.avec_coupe = ""
        o.rendu.presents, o.genres, o.relief, o.hors_cadre = gardes
    return resume
