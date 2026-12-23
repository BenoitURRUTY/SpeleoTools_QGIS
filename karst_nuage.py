# -*- coding: utf-8 -*-
"""
SpeleoTools — prospection karstique : lecture du nuage de points.

Module sans dépendance QGIS (numpy + scipy), donc testable seul : voir
`tests/test_karst_nuage.py`.

Pourquoi ce module existe
-------------------------
Le MNT raster est commode — les algorithmes de remplissage et d'écoulement
sont des algorithmes de grille — mais il impose un plancher de détection que
le nuage, lui, n'a pas. Avec la règle tenue dans `karst_core.limite_detection`
(trois pixels en travers du fond pour qu'une cuvette existe), un MNT à 1 m ne
montre rien sous ~3 m de diamètre. Or une entrée de gouffre fait souvent moins
d'un mètre de large : à 1 m de pixel elle occupe une cellule, et une cellule
n'est pas une forme.

Le LiDAR HD de l'IGN vise 10 points/m², soit un espacement moyen de ~32 cm au
sol découvert. L'information est donc là ; c'est la grille qui la jette.

Ce module travaille **sur les points**, avant toute grille :

* il calcule la résolution que la densité locale autorise réellement, au lieu
  de la fixer à 1 m par habitude ;
* il triangule tous les points sol (TIN de Delaunay) et cherche les **trous**
  de ce TIN — les triangles anormalement grands à l'intérieur du maillage.
  Un puits ne renvoie pas d'écho sol : son ouverture apparaît comme un trou
  dans le semis, que le TIN enjambe par un grand triangle. C'est une signature
  géométrique, avec une surface et une forme, là où une grille ne donnerait
  qu'un compte de pixels sans donnée ;
* il repère les **minima locaux** du semis, c'est-à-dire les cuvettes plus
  petites que n'importe quelle maille ;
* il repère les **échos sous la surface du sol** : sous un porche ou un
  surplomb, le dernier retour est plus bas que le TIN du sol, ce qu'aucun MNT
  ne peut montrer puisqu'un MNT est une fonction de (x, y).

Conventions
-----------
* Les coordonnées sont en mètres dans un CRS projeté (x vers l'est, y vers le
  nord) ; les altitudes en mètres.
* « sol » désigne les points de la classe sol (classe 2 en LAS 1.4) ;
  « tous » désigne l'ensemble des retours, classification comprise.
* Les fonctions rendent des indices dans les tableaux reçus, jamais des
  objets géographiques : la conversion appartient à l'appelant.
"""

import math

import numpy as np

try:                                    # scipy est présent dans QGIS
    from scipy.spatial import Delaunay as _Delaunay
except ImportError:                     # pragma: no cover - secours
    _Delaunay = None


# ═══════════════════════════════════════════════════════════════════════
#   0) CLASSIFICATION — CE QU'ON LIT, CE QU'ON JETTE
# ═══════════════════════════════════════════════════════════════════════
#
# Source : IGN, « LiDAR HD version 1.0 — Descriptif de contenu », révision
# juillet 2026, § 2.2.8. Onze classes : huit aux valeurs prévues par LAS 1.4,
# trois créées pour le LiDAR HD (64, 66, 67).
#
# **Il n'existe aucune classe pour les points situés sous le terrain.** Le
# § 2.3.1.2 est explicite : « les points issus de fautes de mesures, appelés
# "artéfacts" sont retirés », et il en cite « au-dessus et au-dessous du
# terrain ». Ils sont donc supprimés à la production, pas classés : ni la
# classe 7 de LAS 1.4 (point bas) ni la classe 65 « artefact » — présente
# dans les spécifications de 2023, retirée en septembre 2024 — n'existent dans
# le produit courant. Conséquence directe pour nous : sur un nuage classé, un
# écho venu du fond d'un puits a de bonnes chances d'avoir été effacé comme
# faute de mesure. Le sondage des trous reste écrit, parce qu'il vaut sur un
# nuage brut ou sur un levé maison, mais sur le LiDAR HD classé, il faut
# s'attendre à ne rien trouver dedans : la trace d'un puits y est l'**absence**
# de points, pas leur présence.

CLASSES = {
    1: "non classé",
    2: "sol",
    3: "végétation basse (0-50 cm)",
    4: "végétation moyenne (50 cm-1,50 m)",
    5: "végétation haute (+1,50 m)",
    6: "bâtiment",
    9: "eau",
    17: "tablier de pont",
    64: "sursol pérenne",
    66: "points virtuels",
    67: "divers - bâtis",
    # Classe des livraisons antérieures à septembre 2024, encore présente dans
    # d'anciennes dalles ; traitée comme fausse par sécurité.
    65: "artefact (spécification retirée en 2024)",
}

#: Ce qui fait la surface du sol, donc le TIN. Attention à ce que la classe
#: contient aussi (§ 2.2.8.2) : herbe, dépôts agricoles, tas de terre,
#: carrières et zones de travaux sont du « sol ». Une cuvette de chantier a
#: donc exactement la signature d'une doline.
CLASSES_SOL = (2,)

#: Ce qui n'existe pas sur le terrain et ne doit jamais entrer dans un calcul.
#: Les « points virtuels » (66) sont **fabriqués** par l'IGN : points de
#: rupture de pente saisis sous les ponts, et grille de 50 cm sur les cours
#: d'eau de la BD TOPO larges de plus de 5 m, dont l'altitude est interpolée
#: depuis les points sol des berges. Les laisser passer, c'est accepter un
#: fond de puits inventé ou un cours d'eau transformé en plateau parfaitement
#: plat. Ils se reconnaissent même si la classe est fausse : écho, nombre
#: d'échos, intensité et temps GPS sont tous à zéro (§ 2.2.2, 2.2.3, 2.2.12).
CLASSES_FAUSSES = (65, 66)

#: Ce qui fabrique de faux vides dans le semis sol : un toit, un plan d'eau,
#: un tablier de pont ou un pylône laissent un trou de sol de forme très
#: convaincante. C'est ce que KarstPro filtre avec la BD Topo ; la
#: classification du nuage permet de le faire sans donnée extérieure, et sur
#: le terrain réel plutôt que sur un millésime de base de données.
CLASSES_MASQUANTES = (6, 9, 17, 64)

#: Classe 67 à part, et c'est important en karst : « divers - bâtis » contient
#: des points bâtis « avec un degré de certitude inférieur » (§ 2.2.8.9), mais
#: la spécification y range aussi explicitement **rochers et zones de ruptures
#: de pente**, c'est-à-dire un lapiaz. En faire une classe masquante
#: reviendrait à effacer le karst au motif qu'il ressemble à une cabane. Elle
#: n'explique donc pas un trou : elle le rend douteux, rien de plus.
CLASSES_DOUTEUSES = (67,)

#: Là où tombent les retours venus de l'intérieur d'un puits, quand ils
#: survivent : aucune des autres classes ne leur convient. C'est une bonne
#: nouvelle — on sait où regarder — et une mauvaise : l'article FRACTAL de
#: l'IGN relève que « non classé » est mal défini et se confond avec sol,
#: bâtiment et végétation.
CLASSES_ECHO = (1,)

#: REMQZ du produit (§ 2.3.1.4) : 10 cm. C'est le bruit vertical sous lequel
#: rien ne doit être cru, et il fixe la marge des minima locaux.
ERREUR_VERTICALE_M = 0.10


def libelle(classe):
    """Nom de la classe, ou son numéro si elle est inconnue au tableau."""
    return CLASSES.get(int(classe), "classe %d" % int(classe))


def trier_classes(classes, classes_sol=CLASSES_SOL):
    """Masques booléens utiles à partir du tableau de classification.

    Rend `(sol, echos, fausses)` : les points de sol, les retours exploitables
    qui ne sont pas du sol, et ceux qu'il faut jeter d'office.
    """
    classes = np.asarray(classes)
    fausses = np.isin(classes, list(CLASSES_FAUSSES))
    sol = np.isin(classes, list(classes_sol)) & ~fausses
    echos = ~sol & ~fausses
    return sol, echos, fausses


def points_fabriques(classes=None, intensite=None, temps_gps=None,
                     nombre_echos=None):
    """Repère les points virtuels même quand la classe ne le dit pas.

    La spécification impose aux points virtuels un écho, un nombre d'échos,
    une intensité et un temps GPS **tous à zéro** : aucune mesure réelle n'a
    ces quatre valeurs à la fois. C'est un garde-fou utile, parce qu'un point
    fabriqué qui passerait pour une mesure fait bien plus de dégâts qu'un
    point manquant — il invente un fond de puits ou aplanit une vasque.
    """
    taille = None
    for tableau in (classes, intensite, temps_gps, nombre_echos):
        if tableau is not None:
            taille = np.asarray(tableau).size
            break
    if taille is None:
        return np.empty(0, dtype=bool)
    faux = np.zeros(taille, dtype=bool)
    if classes is not None:
        faux |= np.isin(np.asarray(classes), list(CLASSES_FAUSSES))
    # Le nombre d'échos est le seul des quatre qu'une vraie mesure ne puisse
    # pas avoir à zéro. Beaucoup de fichiers laissent l'intensité ou le temps
    # GPS vides : sans lui — absent, ou jamais rempli —, l'indice ne dit rien
    # et condamnerait le nuage entier. On s'en tient alors à la classe.
    if nombre_echos is not None and np.any(np.asarray(nombre_echos) != 0):
        nuls = np.asarray(nombre_echos) == 0
        for t in (intensite, temps_gps):
            if t is not None:
                nuls = nuls & (np.asarray(t) == 0)
        faux |= nuls
    return faux


class ScipyAbsent(RuntimeError):
    """scipy.spatial manque : la triangulation est impossible."""


def _exige_scipy():
    if _Delaunay is None:               # pragma: no cover - secours
        raise ScipyAbsent(
            "scipy.spatial.Delaunay est nécessaire pour trianguler le nuage ; "
            "il est livré avec QGIS, vérifiez l'installation.")


# ═══════════════════════════════════════════════════════════════════════
#   1) DENSITÉ ET RÉSOLUTION UTILE
# ═══════════════════════════════════════════════════════════════════════

def emprise(x, y, marge=0.0):
    """(x_min, y_min, x_max, y_max) du semis, élargie de `marge`."""
    return (float(np.min(x)) - marge, float(np.min(y)) - marge,
            float(np.max(x)) + marge, float(np.max(y)) + marge)


def densite(x, y, taille_cellule, emprise_=None):
    """Nombre de points par cellule, et la géoréférence de la grille.

    Rend `(compte, (x0, y0), taille_cellule)` où `compte` est un tableau 2D
    de lignes nord→sud, comme les MNT du reste du plugin, et `(x0, y0)` le
    coin **nord-ouest** de la cellule (0, 0).
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    if emprise_ is None:
        emprise_ = emprise(x, y)
    x_min, y_min, x_max, y_max = emprise_
    n_col = max(1, int(math.ceil((x_max - x_min) / taille_cellule)))
    n_lig = max(1, int(math.ceil((y_max - y_min) / taille_cellule)))
    col = np.clip(((x - x_min) / taille_cellule).astype(int), 0, n_col - 1)
    lig = np.clip(((y_max - y) / taille_cellule).astype(int), 0, n_lig - 1)
    compte = np.zeros((n_lig, n_col), dtype=np.int32)
    np.add.at(compte, (lig, col), 1)
    return compte, (x_min, y_max), float(taille_cellule)


def densite_moyenne(x, y, emprise_=None):
    """Points par m² sur l'emprise du semis (grossier mais sans paramètre)."""
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    if x.size == 0:
        return 0.0
    if emprise_ is None:
        emprise_ = emprise(x, y)
    x_min, y_min, x_max, y_max = emprise_
    surface = max(1e-9, (x_max - x_min) * (y_max - y_min))
    return float(x.size) / surface


def densite_utile(x, y, taille_cellule=10.0, quantile=0.25, emprise_=None):
    """Densité du **quart le plus pauvre** des cellules occupées, en pts/m².

    La moyenne ment sous forêt : quelques clairières très denses masquent des
    secteurs à 1 pt/m². Pour choisir une résolution de travail, c'est la
    densité basse qui compte, pas la moyenne — d'où un quantile bas, calculé
    sur les seules cellules qui portent au moins un point (les lacs et les
    trous de données ne doivent pas tirer la statistique vers le bas).
    """
    compte, _, _ = densite(x, y, taille_cellule, emprise_)
    occupees = compte[compte > 0]
    if occupees.size == 0:
        return 0.0
    # Les cellules de bordure ne sont que des tranches de cellule : elles ne
    # portent que quelques points et feraient croire à un semis vide. On ne
    # garde que les cellules réellement couvertes.
    pleines = occupees[occupees >= 0.25 * np.median(occupees)]
    if pleines.size == 0:
        pleines = occupees
    seuil = float(np.quantile(pleines, quantile))
    return seuil / (taille_cellule * taille_cellule)


def densite_depuis_espacement(espacement, quantile=0.75):
    """Densité (pts/m²) déduite du pas d'échantillonnage local du TIN.

    Plus fiable que le comptage par cellules, qui souffre des bordures de
    dalle : ici la mesure est portée par les points eux-mêmes. On prend un
    quantile **haut** de l'espacement, donc le côté pauvre du semis, pour les
    mêmes raisons que `densite_utile`.
    """
    espacement = np.asarray(espacement, dtype=float)
    espacement = espacement[np.isfinite(espacement) & (espacement > 0)]
    if espacement.size == 0:
        return 0.0
    s = float(np.quantile(espacement, quantile))
    return 1.0 / (s * s)


def resolution_conseillee(densite_pts_m2, points_par_cellule=2.0,
                          mini=0.20, maxi=2.00, arrondi=0.05):
    """Taille de pixel que la densité autorise, en mètres.

    Une cellule qui ne reçoit qu'un point en moyenne donne un MNT troué et
    bruité ; on en demande donc deux ou trois. D'où `taille = sqrt(n / d)`.

    À 10 pts/m² (LiDAR HD au sol découvert) et deux points par cellule, cela
    donne 45 cm — contre 1 m par convention, soit un plancher de détection
    divisé par deux. À 1 pt/m² (sous couvert dense), cela donne 1,4 m : la
    résolution suit le terrain au lieu de le flatter.
    """
    if densite_pts_m2 <= 0:
        return maxi
    brut = math.sqrt(float(points_par_cellule) / float(densite_pts_m2))
    brut = min(max(brut, mini), maxi)
    if arrondi:
        brut = round(brut / arrondi) * arrondi
    return float(round(brut, 4))


def blocs(x, y, cote=250.0, recouvrement=10.0, emprise_=None):
    """Découpe le semis en blocs carrés qui se recouvrent.

    Trianguler dix millions de points d'un coup demande plusieurs gigaoctets
    et de longues minutes. On travaille donc par blocs — 250 m de côté, soit
    environ 600 000 points à 10 pts/m² — avec un recouvrement qui évite qu'un
    vide à cheval sur deux blocs soit coupé en deux : seuls les trous dont le
    centre tombe dans le cœur du bloc sont conservés par l'appelant.

    Rend une liste de `(indices, coeur)` : les indices des points du bloc,
    recouvrement compris, et l'emprise du cœur `(x_min, y_min, x_max, y_max)`.
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    if emprise_ is None:
        emprise_ = emprise(x, y)
    x_min, y_min, x_max, y_max = emprise_
    sortie = []
    n_x = max(1, int(math.ceil((x_max - x_min) / cote)))
    n_y = max(1, int(math.ceil((y_max - y_min) / cote)))
    for i in range(n_x):
        for j in range(n_y):
            cx0 = x_min + i * cote
            cy0 = y_min + j * cote
            cx1 = min(cx0 + cote, x_max)
            cy1 = min(cy0 + cote, y_max)
            dedans = ((x >= cx0 - recouvrement) & (x <= cx1 + recouvrement)
                      & (y >= cy0 - recouvrement) & (y <= cy1 + recouvrement))
            indices = np.nonzero(dedans)[0]
            if indices.size >= 10:
                sortie.append((indices, (cx0, cy0, cx1, cy1)))
    return sortie


def dans_le_coeur(mesure, coeur):
    """Vrai si le centre d'un trou tombe dans le cœur de son bloc."""
    x_min, y_min, x_max, y_max = coeur
    return (x_min <= mesure["x"] <= x_max) and (y_min <= mesure["y"] <= y_max)


# ═══════════════════════════════════════════════════════════════════════
#   2) TRIANGULATION DU SOL
# ═══════════════════════════════════════════════════════════════════════

def tin(x, y):
    """Triangulation de Delaunay 2D des points sol.

    Les coordonnées sont **recentrées** avant d'être triangulées, et l'origine
    est conservée sur l'objet rendu (`tri.origine`). Ce n'est pas un détail :
    en Lambert-93, un semis à 30 cm vit autour de 6 500 000 m, soit une
    précision relative de 5·10⁻⁸ — à la limite de ce que Qhull peut tenir en
    double. Sans recentrage, la triangulation dégénère en silence : les
    voisinages deviennent faux, l'espacement local se fige à une valeur
    unique, et plus aucun trou n'est détecté. Le symptôme est discret, la
    cause ne l'est pas.

    Rend l'objet scipy : ses attributs `simplices`, `neighbors` et sa méthode
    `find_simplex` servent partout ensuite. Les fonctions qui interrogent la
    triangulation par des coordonnées terrain appliquent l'origine
    elles-mêmes ; celles qui ne font que de la géométrie sur les tableaux
    `x, y` n'en ont pas besoin, une translation ne changeant ni une distance
    ni un rayon.
    """
    _exige_scipy()
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    origine = (float(np.mean(x)), float(np.mean(y))) if x.size else (0.0, 0.0)
    tri = _Delaunay(np.column_stack((x - origine[0], y - origine[1])))
    tri.origine = origine
    return tri


def _origine(tri):
    return getattr(tri, "origine", (0.0, 0.0))


def _recentrer(tri, x, y):
    """Points terrain ramenés dans le repère de la triangulation."""
    x0, y0 = _origine(tri)
    return (np.asarray(x, dtype=float) - x0, np.asarray(y, dtype=float) - y0)


def trouver_triangles(tri, x, y, cellule=2.0):
    """Triangle qui contient chaque point (-1 hors du semis).

    `find_simplex` marche de triangle en triangle depuis le point précédent :
    sur des points en vrac, il traverse la dalle à chaque fois. On lui donne
    donc les points rangés en boustrophédon par cellules de `cellule` mètres,
    puis on remet les réponses dans l'ordre d'origine. Même résultat, en
    quelques secondes au lieu de plusieurs minutes sur un bloc dense.
    """
    px, py = _recentrer(tri, x, y)
    if px.size == 0:
        return np.empty(0, dtype=int)
    colonne = np.floor((px - px.min()) / cellule).astype(np.int64)
    ligne = np.floor((py - py.min()) / cellule).astype(np.int64)
    ligne = np.where(colonne % 2, ligne.max() - ligne, ligne)
    ordre = np.lexsort((ligne, colonne))
    sortie = np.empty(px.size, dtype=int)
    sortie[ordre] = tri.find_simplex(np.column_stack((px, py))[ordre])
    return sortie


def _cotes(tri, x, y):
    """Longueurs des trois côtés de chaque triangle."""
    s = tri.simplices
    px = np.asarray(x, dtype=float)[s]
    py = np.asarray(y, dtype=float)[s]
    a = np.hypot(px[:, 1] - px[:, 0], py[:, 1] - py[:, 0])
    b = np.hypot(px[:, 2] - px[:, 1], py[:, 2] - py[:, 1])
    c = np.hypot(px[:, 0] - px[:, 2], py[:, 0] - py[:, 2])
    return a, b, c


def surfaces(tri, x, y):
    """Surface planimétrique de chaque triangle (m²)."""
    s = tri.simplices
    px = np.asarray(x, dtype=float)[s]
    py = np.asarray(y, dtype=float)[s]
    return 0.5 * np.abs((px[:, 1] - px[:, 0]) * (py[:, 2] - py[:, 0])
                        - (px[:, 2] - px[:, 0]) * (py[:, 1] - py[:, 0]))


def rayons_circonscrits(tri, x, y):
    """Rayon du cercle circonscrit de chaque triangle (m).

    C'est la bonne mesure de « taille » d'un triangle : un triangle allongé
    mais fin — ceux que Delaunay fabrique le long d'une rupture de pente —
    a un grand côté mais garde un rayon modéré, alors qu'un triangle qui
    enjambe un vide circulaire a un grand rayon quelle que soit sa forme.
    """
    a, b, c = _cotes(tri, x, y)
    aire = surfaces(tri, x, y)
    with np.errstate(divide='ignore', invalid='ignore'):
        r = (a * b * c) / (4.0 * aire)
    r[~np.isfinite(r)] = np.inf
    return r


def voisinage(tri):
    """Listes d'adjacence des points dans le TIN, au format CSR de scipy."""
    debuts, voisins = tri.vertex_neighbor_vertices
    return debuts, voisins


def espacement_local(tri, x, y, quantile=0.3):
    """Pas d'échantillonnage local, mesuré sur le TIN (m).

    Mesure locale de la densité, qui suit le couvert végétal : sous forêt
    l'espacement grimpe, et les seuils qui en dépendent grimpent avec lui.

    On prend un **quantile bas** des distances aux voisins, pas la médiane :
    un point posé sur la lèvre d'un trou a la moitié de ses voisins de l'autre
    côté du trou, donc loin. Sa médiane est tirée vers le haut par le trou
    lui-même, ce qui relève le seuil de détection juste là où il ne faut pas,
    et le trou se cache tout seul. Les distances basses, elles, restent celles
    du semis : c'est la grandeur qu'on cherche.
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    debuts, voisins = voisinage(tri)
    comptes = np.diff(debuts)
    source = np.repeat(np.arange(x.size), comptes)
    d = np.hypot(x[voisins] - x[source], y[voisins] - y[source])
    # Tri des distances à l'intérieur de chaque paquet de voisins, puis
    # lecture du rang voulu : un quantile par point, sans boucle Python.
    ordre = np.lexsort((d, source))
    d_triees = d[ordre]
    position = quantile * np.maximum(comptes - 1, 0)
    bas = np.floor(position).astype(np.int64)
    haut = np.minimum(bas + 1, np.maximum(comptes - 1, 0))
    fraction = position - bas
    esp = np.full(x.size, np.nan)
    a_des_voisins = comptes > 0
    debut = debuts[:-1][a_des_voisins]
    esp[a_des_voisins] = (
        d_triees[debut + bas[a_des_voisins]] * (1.0 - fraction[a_des_voisins])
        + d_triees[debut + haut[a_des_voisins]] * fraction[a_des_voisins])
    moyen = np.nanmedian(esp) if np.isfinite(esp).any() else 1.0
    esp[~np.isfinite(esp)] = moyen
    return esp


def interieurs(tri):
    """Masque des triangles qui ne touchent pas le bord du maillage.

    Un triangle du pourtour enjambe le vide extérieur au semis, pas un vide
    du terrain : il ne doit jamais compter comme un trou.
    """
    return np.all(tri.neighbors >= 0, axis=1)


# ═══════════════════════════════════════════════════════════════════════
#   3) TROUS DU SEMIS SOL — SIGNATURE DE VIDE
# ═══════════════════════════════════════════════════════════════════════

def obtus(tri, x, y, tolerance=1.0):
    """Masque des triangles dont le plus grand angle dépasse 90°.

    Delaunay fabrique partout des triangles en lame de couteau : trois points
    presque alignés, dont le cercle circonscrit est énorme alors qu'il n'y a
    aucun vide. Leur centre circonscrit tombe hors du triangle, et c'est ce
    qui les distingue d'un triangle qui enjambe vraiment une ouverture.
    Les écarter est le filtre le plus efficace du module : sur un semis
    régulier il supprime la totalité des faux trous.
    """
    a, b, c = _cotes(tri, x, y)
    cotes = np.sort(np.column_stack((a, b, c)), axis=1)
    return (cotes[:, 2] ** 2
            > tolerance * (cotes[:, 0] ** 2 + cotes[:, 1] ** 2))


def triangles_de_vide(tri, x, y, facteur=1.5, espacement=None,
                      rayon_min=0.0, noyau_aigu=True):
    """Triangles anormalement grands à l'intérieur du TIN.

    Le critère est local et sans unité : le rayon circonscrit dépasse
    `facteur` fois l'espacement médian des sommets du triangle. Il s'élargit
    donc tout seul là où le semis est pauvre. À 32 cm d'espacement, un facteur
    de 1,5 répond à partir d'un vide d'environ un mètre de diamètre.

    `rayon_min` impose en plus un rayon absolu, utile pour ne pas sortir des
    milliers de micro-trous sur un semis irrégulier ; `noyau_aigu` écarte les
    triangles en lame de couteau (voir `obtus`).
    """
    if espacement is None:
        espacement = espacement_local(tri, x, y)
    espacement = np.asarray(espacement, dtype=float)
    r = rayons_circonscrits(tri, x, y)
    esp_tri = np.median(espacement[tri.simplices], axis=1)
    grand = r > (facteur * esp_tri)
    if rayon_min > 0:
        grand &= r >= rayon_min
    grand &= interieurs(tri)
    if noyau_aigu:
        grand &= ~obtus(tri, x, y)
    return grand


def etendre_vide(tri, x, y, graines, facteur_bas=0.9, espacement=None):
    """Complète les trous à partir de leurs triangles les plus francs.

    Les triangles qui dépassent le seuil ne couvrent jamais toute l'ouverture :
    au bord du trou, les triangles sont à cheval sur la lèvre et restent sous
    le seuil, si bien qu'un seul vide ressort en plusieurs morceaux dont
    aucun n'a la surface d'un vide. On procède donc comme un seuillage par
    hystérésis : les triangles au-dessus de `facteur` servent de graines, puis
    on avance de proche en proche sur tous ceux qui dépassent `facteur_bas`.

    Rend le masque étendu, graines comprises.
    """
    if espacement is None:
        espacement = espacement_local(tri, x, y)
    espacement = np.asarray(espacement, dtype=float)
    r = rayons_circonscrits(tri, x, y)
    esp_tri = np.median(espacement[tri.simplices], axis=1)
    permis = (r > (facteur_bas * esp_tri)) & interieurs(tri)
    masque = np.asarray(graines, dtype=bool).copy()
    pile = [int(t) for t in np.nonzero(masque)[0]]
    while pile:
        t = pile.pop()
        for v in tri.neighbors[t]:
            v = int(v)
            if v >= 0 and permis[v] and not masque[v]:
                masque[v] = True
                pile.append(v)
    return masque


def grouper_triangles(tri, masque):
    """Regroupe en composantes les triangles voisins retenus par `masque`.

    Rend un tableau d'étiquettes de la taille du nombre de triangles : 0 pour
    les triangles écartés, 1..n pour les groupes.
    """
    masque = np.asarray(masque, dtype=bool)
    etiquettes = np.zeros(masque.size, dtype=np.int32)
    courante = 0
    for depart in np.nonzero(masque)[0]:
        if etiquettes[depart]:
            continue
        courante += 1
        pile = [int(depart)]
        etiquettes[depart] = courante
        while pile:
            t = pile.pop()
            for v in tri.neighbors[t]:
                if v >= 0 and masque[v] and not etiquettes[v]:
                    etiquettes[v] = courante
                    pile.append(int(v))
    return etiquettes


def _contour(tri, triangles):
    """Arêtes du bord d'un groupe de triangles, comme couples de sommets."""
    ensemble = set(int(t) for t in triangles)
    aretes = []
    for t in ensemble:
        s = tri.simplices[t]
        for k, v in enumerate(tri.neighbors[t]):
            if v < 0 or int(v) not in ensemble:
                # Le voisin k est opposé au sommet k : l'arête est faite des
                # deux autres sommets.
                aretes.append((int(s[(k + 1) % 3]), int(s[(k + 2) % 3])))
    return aretes


def mesurer_trous(tri, x, y, z, etiquettes, surface_min=0.5):
    """Décrit chaque trou du semis : surface, forme, lèvre, pente du bord.

    Pour chaque groupe de triangles de vide :

    * `surface_m2`, `perimetre_m`, `circularite` (4πA/P², 1 = disque) ;
    * `x`, `y` du centre, pondéré par les surfaces ;
    * `diametre_equivalent_m`, diamètre du disque de même surface ;
    * `z_levre_min/mediane/max`, altitudes des points du contour : une lèvre
      franche a un faible écart, un trou de végétation un grand ;
    * `denivele_levre_m`, écart max-min sur la lèvre ;
    * `n_sommets`, nombre de points sol sur le contour.

    `surface_min` écarte les trous plus petits qu'un pas d'échantillonnage,
    qui sont du bruit de triangulation.
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    z = np.asarray(z, dtype=float)
    aires = surfaces(tri, x, y)
    mesures = []
    for etq in range(1, int(etiquettes.max()) + 1 if etiquettes.size else 1):
        triangles = np.nonzero(etiquettes == etq)[0]
        if triangles.size == 0:
            continue
        surface = float(np.sum(aires[triangles]))
        if surface < surface_min:
            continue
        aretes = _contour(tri, triangles)
        perimetre = 0.0
        sommets = set()
        for i, j in aretes:
            perimetre += float(math.hypot(x[j] - x[i], y[j] - y[i]))
            sommets.add(i)
            sommets.add(j)
        sommets = np.array(sorted(sommets), dtype=int)
        poids = aires[triangles]
        centres_x = np.mean(x[tri.simplices[triangles]], axis=1)
        centres_y = np.mean(y[tri.simplices[triangles]], axis=1)
        total = float(np.sum(poids)) or 1.0
        zc = z[sommets]
        circ = (4.0 * math.pi * surface / (perimetre * perimetre)
                if perimetre > 0 else 0.0)
        mesures.append(dict(
            etiquette=int(etq),
            triangles=triangles,
            sommets=sommets,
            surface_m2=surface,
            perimetre_m=perimetre,
            circularite=float(min(1.0, circ)),
            diametre_equivalent_m=2.0 * math.sqrt(surface / math.pi),
            x=float(np.sum(centres_x * poids) / total),
            y=float(np.sum(centres_y * poids) / total),
            z_levre_min=float(np.min(zc)),
            z_levre_mediane=float(np.median(zc)),
            z_levre_max=float(np.max(zc)),
            denivele_levre_m=float(np.max(zc) - np.min(zc)),
            n_sommets=int(sommets.size),
        ))
    return mesures


#: Au-dessus de la lèvre de plus que cela, un écho vient du couvert végétal.
HAUTEUR_COUVERT = 0.5


def sonder_trous(tri, mesures, x_tous, y_tous, z_tous, classes=None,
                 classes_sol=(2,)):
    """Cherche, dans chaque trou, les échos que le sol n'a pas rendus.

    Un trou du semis sol peut venir d'un vide réel (puits, porche) ou d'une
    absence de retour (eau, toit, surface absorbante). On les distingue par
    les **autres retours** tombés dans le trou : si le laser a atteint quelque
    chose dix mètres sous la lèvre, c'est un vide ; s'il n'a rien renvoyé du
    tout, c'est une non-mesure.

    Ajoute à chaque mesure :

    * `n_echos`, nombre de retours non-sol dans le trou ;
    * `n_echos_bas`, ceux qui ne sont pas nettement au-dessus de la lèvre ;
    * `z_echo_min`, altitude du plus bas ;
    * `profondeur_echo_m`, écart entre la lèvre médiane et ce plus bas écho ;
    * `vide`, vrai quand cet écart dépasse `profondeur_min` (voir plus bas).

    Le test d'appartenance n'utilise aucun polygone : `find_simplex` rend le
    triangle qui contient chaque point, et il suffit de regarder s'il fait
    partie du trou.
    """
    x_tous = np.asarray(x_tous, dtype=float)
    y_tous = np.asarray(y_tous, dtype=float)
    z_tous = np.asarray(z_tous, dtype=float)
    cl = np.asarray(classes) if classes is not None else None
    if cl is not None:
        # On écarte le sol — il est déjà dans le TIN — et les points qui
        # n'existent pas : un point virtuel posé sur un plan d'eau ou sous un
        # pont donnerait un « fond » de puits parfaitement faux.
        garde = ~np.isin(cl, list(classes_sol)) & ~np.isin(
            cl, list(CLASSES_FAUSSES))
        x_tous, y_tous, z_tous, cl = (x_tous[garde], y_tous[garde],
                                      z_tous[garde], cl[garde])
    simplexe = trouver_triangles(tri, x_tous, y_tous)
    # Un numéro de trou par triangle, puis les points groupés par trou : une
    # seule passe, quel que soit le nombre de trous.
    trou = np.full(len(tri.simplices) + 1, -1, dtype=int)   # dernier = dehors
    for rang, m in enumerate(mesures):
        trou[np.asarray(m["triangles"], dtype=int)] = rang
    du_point = trou[simplexe]
    ordre = np.argsort(du_point, kind="stable")
    bornes = np.searchsorted(du_point[ordre], np.arange(len(mesures) + 1))
    for rang, m in enumerate(mesures):
        dedans = ordre[bornes[rang]:bornes[rang + 1]]
        m["n_echos"] = int(dedans.size)
        # Un écho de feuillage au-dessus de l'ouverture n'explique pas le trou.
        m["n_echos_bas"] = int(np.count_nonzero(
            z_tous[dedans] <= m["z_levre_mediane"] + HAUTEUR_COUVERT))
        if m["n_echos"]:
            z_min = float(np.min(z_tous[dedans]))
            m["z_echo_min"] = z_min
            m["profondeur_echo_m"] = float(m["z_levre_mediane"] - z_min)
        else:
            m["z_echo_min"] = None
            m["profondeur_echo_m"] = 0.0
        if cl is not None and m["n_echos"]:
            valeurs, comptes = np.unique(cl[dedans], return_counts=True)
            m["classes"] = {int(v): int(c) for v, c in zip(valeurs, comptes)}
            masquantes = sum(c for v, c in m["classes"].items()
                             if v in CLASSES_MASQUANTES)
            m["part_masquante"] = masquantes / float(m["n_echos"])
            m["part_douteuse"] = sum(
                c for v, c in m["classes"].items()
                if v in CLASSES_DOUTEUSES) / float(m["n_echos"])
            if masquantes:
                dominante = max(
                    ((v, c) for v, c in m["classes"].items()
                     if v in CLASSES_MASQUANTES), key=lambda p: p[1])[0]
                m["classe_masquante"] = int(dominante)
            else:
                m["classe_masquante"] = None
        else:
            m.setdefault("classes", {})
            m.setdefault("part_masquante", 0.0)
            m.setdefault("part_douteuse", 0.0)
            m.setdefault("classe_masquante", None)
    return mesures


def typer_trou(mesure, profondeur_min=1.0, circularite_min=0.4,
               denivele_levre_max=2.0, part_masquante_max=0.5):
    """Nomme ce qu'on voit, en restant sur ce que la géométrie permet.

    * `bati`, `eau`, `pont`, `sursol` : le trou est expliqué par la
      classification elle-même — un toit, un plan d'eau, un tablier ou un
      pylône font un trou de sol de forme très convaincante. Ce verdict passe
      avant tous les autres : inutile de discuter la circularité d'un toit ;
    * `vide_profond` : des échos nettement sous la lèvre → ouverture franche,
      le meilleur candidat de puits que le nuage puisse donner ;
    * `vide_net` : pas d'écho du tout, lèvre régulière et contour rond — un
      trou propre dans un semis dense, ce que donne une ouverture étroite ;
    * `vide_sous_couvert` : la même forme, mais avec des échos de feuillage
      **au-dessus** de la lèvre et rien dedans. C'est un puits sous un arbre,
      ou un houppier assez dense pour cacher le sol : à vérifier sur place ;
    * `trou_irregulier` : lèvre en dents de scie ou contour déchiqueté, ce
      que donnent un bosquet, un bloc ou une ombre de vol ;
    * `non_mesure` : grand trou sans écho et sans forme, typiquement une
      surface d'eau ou une zone non couverte.
    """
    if mesure.get("part_masquante", 0.0) >= part_masquante_max:
        return {6: "bati", 9: "eau", 17: "pont",
                64: "sursol"}.get(mesure.get("classe_masquante"), "bati")
    if mesure.get("profondeur_echo_m", 0.0) >= profondeur_min:
        return "vide_profond"
    irreguliere = mesure["denivele_levre_m"] > denivele_levre_max
    ronde = mesure["circularite"] >= circularite_min
    if mesure.get("part_douteuse", 0.0) >= part_masquante_max:
        return "trou_irregulier"
    if (mesure.get("n_echos", 0) > 0 and mesure.get("n_echos_bas") == 0
            and ronde and not irreguliere):
        return "vide_sous_couvert"
    if mesure.get("n_echos", 0) == 0:
        if ronde and not irreguliere:
            return "vide_net"
        if mesure["surface_m2"] > 50.0:
            return "non_mesure"
    return "trou_irregulier"


# ═══════════════════════════════════════════════════════════════════════
#   4) MINIMA LOCAUX DU SEMIS
# ═══════════════════════════════════════════════════════════════════════

def minima_locaux(tri, z, marge=0.10, rangs=1):
    """Points plus bas que tous leurs voisins dans le TIN, de plus de `marge`.

    C'est la cuvette plus petite que la maille : à 32 cm d'espacement, une
    dépression de 80 cm de large compte trois ou quatre points, dont un plus
    bas que les autres. Aucun MNT à 1 m ne la montrera.

    `marge` doit rester au-dessus du bruit vertical du levé (5 à 10 cm pour
    le LiDAR HD) sous peine de sortir un minimum tous les dix mètres.
    `rangs` à 2 élargit la comparaison aux voisins des voisins, ce qui filtre
    les points isolément bas.
    """
    z = np.asarray(z, dtype=float)
    debuts, voisins = voisinage(tri)
    comptes = np.diff(debuts)
    z_voisin_min = np.full(z.size, np.inf)
    pleins = comptes > 0
    # Les voisins sont déjà groupés par point dans le format CSR : un
    # `reduceat` suffit, sans boucle Python — indispensable sur une dalle
    # d'un million de points.
    z_voisin_min[pleins] = np.minimum.reduceat(
        z[voisins], debuts[:-1][pleins])
    ecart = z_voisin_min - z
    retenus = np.nonzero(pleins & (comptes >= 3) & (ecart >= marge))[0]
    if rangs > 1 and retenus.size:
        # Deuxième passe sur les seuls candidats : on élargit aux voisins des
        # voisins, ce qui élimine les points isolément bas.
        garde = []
        profond = []
        for i in retenus:
            j = set(int(k) for k in voisins[debuts[i]:debuts[i + 1]])
            for k in list(j):
                j.update(int(v) for v in voisins[debuts[k]:debuts[k + 1]])
            j.discard(int(i))
            e = float(np.min(z[np.array(sorted(j), dtype=int)]) - z[i])
            if e >= marge:
                garde.append(int(i))
                profond.append(e)
        return np.array(garde, dtype=int), np.array(profond, dtype=float)
    return retenus, ecart[retenus]


# ═══════════════════════════════════════════════════════════════════════
#   5) ÉCHOS SOUS LA SURFACE DU SOL — PORCHES ET SURPLOMBS
# ═══════════════════════════════════════════════════════════════════════

def altitude_tin(tri, z_sol, x, y):
    """Altitude du TIN du sol aux points (x, y) ; NaN hors du maillage.

    Interpolation linéaire par coordonnées barycentriques, calculée depuis la
    transformation affine que scipy conserve pour chaque simplexe : pas de
    second maillage, pas de dépendance supplémentaire.
    """
    z_sol = np.asarray(z_sol, dtype=float)
    points = np.column_stack(_recentrer(tri, x, y))
    simplexe = trouver_triangles(tri, x, y)
    sortie = np.full(points.shape[0], np.nan)
    dedans = simplexe >= 0
    if not np.any(dedans):
        return sortie
    s = simplexe[dedans]
    transfo = tri.transform[s]
    delta = points[dedans] - transfo[:, 2]
    bary = np.einsum('ijk,ik->ij', transfo[:, :2, :], delta)
    poids = np.column_stack((bary, 1.0 - bary.sum(axis=1)))
    sortie[dedans] = np.sum(z_sol[tri.simplices[s]] * poids, axis=1)
    return sortie


def echos_sous_le_sol(tri, z_sol, x_tous, y_tous, z_tous, ecart_min=0.5):
    """Retours situés sous la surface du sol interpolée.

    Sous un porche, le laser passe sous la ligne de sol reconstruite et rend
    des échos plus bas qu'elle : c'est la seule trace, dans un nuage aéroporté,
    d'un vide que la fonction z = f(x, y) ne peut pas représenter. Les mêmes
    échos apparaissent aussi sous une dalle, un pont ou un couvert d'arbres
    mal classé — d'où le besoin de les grouper et de les regarder.

    Rend `(indices, ecarts)` : les points concernés et de combien ils sont
    sous le sol.
    """
    z_tous = np.asarray(z_tous, dtype=float)
    z_surface = altitude_tin(tri, z_sol, x_tous, y_tous)
    ecart = z_surface - z_tous
    retenus = np.nonzero(np.isfinite(ecart) & (ecart >= ecart_min))[0]
    return retenus, ecart[retenus]


# ═══════════════════════════════════════════════════════════════════════
#   6) MNT DEPUIS LE TIN
# ═══════════════════════════════════════════════════════════════════════

def mnt_depuis_tin(tri, z_sol, taille_pixel, emprise_=None,
                   rayon_max=None, x=None, y=None):
    """Échantillonne le TIN sur une grille, en laissant les trous vides.

    Deux différences avec un MNT interpolé ordinaire, et ce sont elles qui
    comptent :

    * la grille est à la résolution demandée, pas à 1 m ;
    * les triangles trop grands — ceux que `triangles_de_vide` retient — ne
      sont **pas** échantillonnés : la cellule reste en NaN. Combler un puits
      par interpolation avant de chercher des puits n'aurait pas de sens.
      `rayon_max` donne le rayon circonscrit au-delà duquel on refuse de
      remplir ; il faut alors passer `x` et `y`.

    Rend `(mnt, (x0, y0), taille_pixel)`, `(x0, y0)` étant le coin nord-ouest.
    """
    z_sol = np.asarray(z_sol, dtype=float)
    if emprise_ is None:
        x0, y0 = _origine(tri)
        emprise_ = (float(np.min(tri.points[:, 0])) + x0,
                    float(np.min(tri.points[:, 1])) + y0,
                    float(np.max(tri.points[:, 0])) + x0,
                    float(np.max(tri.points[:, 1])) + y0)
    x_min, y_min, x_max, y_max = emprise_
    n_col = max(1, int(math.ceil((x_max - x_min) / taille_pixel)))
    n_lig = max(1, int(math.ceil((y_max - y_min) / taille_pixel)))
    cx = x_min + (np.arange(n_col) + 0.5) * taille_pixel
    cy = y_max - (np.arange(n_lig) + 0.5) * taille_pixel
    gx, gy = np.meshgrid(cx, cy)
    mnt = altitude_tin(tri, z_sol, gx.ravel(), gy.ravel())
    if rayon_max is not None and x is not None and y is not None:
        r = rayons_circonscrits(tri, x, y)
        simplexe = trouver_triangles(tri, gx.ravel(), gy.ravel())
        trop = (simplexe >= 0) & (r[np.maximum(simplexe, 0)] > rayon_max)
        mnt[trop] = np.nan
    return mnt.reshape(n_lig, n_col), (x_min, y_max), float(taille_pixel)


# ═══════════════════════════════════════════════════════════════════════
#   7) SYNTHÈSE
# ═══════════════════════════════════════════════════════════════════════

def analyser_sol(x, y, z, x_tous=None, y_tous=None, z_tous=None,
                 classes=None, facteur_vide=1.5, surface_min=0.5,
                 profondeur_min=1.0, marge_minima=0.10):
    """Enchaîne la lecture du nuage et rend tout ce qu'on peut en dire.

    Rend un dictionnaire : `espacement_median`, `resolution_conseillee`,
    `trous` (liste de mesures typées), `minima` (indices et profondeurs),
    `surplombs` (indices et écarts), plus la triangulation elle-même, que
    l'appelant réutilise pour fabriquer le MNT sans retrianguler.
    """
    tri_sol = tin(x, y)
    esp = espacement_local(tri_sol, x, y)
    graines = triangles_de_vide(tri_sol, x, y, facteur=facteur_vide,
                                espacement=esp)
    masque = etendre_vide(tri_sol, x, y, graines, espacement=esp)
    etiquettes = grouper_triangles(tri_sol, masque)
    trous = mesurer_trous(tri_sol, x, y, z, etiquettes,
                          surface_min=surface_min)
    if x_tous is not None:
        trous = sonder_trous(tri_sol, trous, x_tous, y_tous, z_tous, classes)
    for m in trous:
        m["type"] = typer_trou(m, profondeur_min=profondeur_min)
    minima, prof_minima = minima_locaux(tri_sol, z, marge=marge_minima)
    if x_tous is not None:
        # Pour les surplombs on ne garde que des retours qui existent et que
        # rien d'autre n'explique : un point virtuel de plan d'eau tombe sous
        # la surface interpolée et passerait pour un porche.
        if classes is not None:
            garde = ~np.isin(np.asarray(classes),
                             list(CLASSES_FAUSSES) + list(CLASSES_MASQUANTES))
        else:
            garde = np.ones(np.asarray(x_tous).size, dtype=bool)
        surplombs_locaux, ecarts = echos_sous_le_sol(
            tri_sol, z, np.asarray(x_tous)[garde], np.asarray(y_tous)[garde],
            np.asarray(z_tous)[garde])
        surplombs = np.nonzero(garde)[0][surplombs_locaux]
    else:
        surplombs, ecarts = np.empty(0, dtype=int), np.empty(0, dtype=float)
    d = densite_depuis_espacement(esp)
    return dict(
        tin=tri_sol,
        espacement=esp,
        espacement_median=float(np.median(esp)) if esp.size else None,
        densite_utile=d,
        resolution_conseillee=resolution_conseillee(d),
        trous=trous,
        minima=minima,
        profondeur_minima=prof_minima,
        surplombs=surplombs,
        ecart_surplombs=ecarts,
    )
