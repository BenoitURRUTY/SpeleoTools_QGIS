# -*- coding: utf-8 -*-
"""
SpeleoTools — Coupe géologique : cœur de calcul.

Module sans dépendance QGIS (Python + numpy), donc testable seul :
voir tests/test_coupe_geol_core.py.

Conventions
-----------
* Azimuts en degrés, sens horaire depuis le nord (convention topographique).
* Un plan est décrit par son **pendage** δ (0 = horizontal, 90 = vertical) et
  son **azimut de pendage** θ (direction vers laquelle le plan plonge).
  La direction (strike) vaut θ − 90°.
* La coupe est un plan vertical. Son repère est (X = distance le long du
  tracé, en mètres ; Z = altitude, en mètres). Le sens de X est celui du
  tracé, du premier au dernier sommet.
* Dans ce repère, une interface est décrite par une pente dz/dx : négative
  quand le plan plonge vers les X croissants.
"""

import math

import numpy as np


# ═══════════════════════════════════════════════════════════════════════
#   1) GÉOMÉTRIE DES PLANS : pendage apparent
# ═══════════════════════════════════════════════════════════════════════

def azimuth(p1, p2):
    """Azimut (°, horaire depuis le nord) du vecteur p1 → p2."""
    return math.degrees(math.atan2(p2[0] - p1[0], p2[1] - p1[1])) % 360.0


def apparent_slope(dip, dip_azimuth, section_azimuth):
    """Pente dz/dx d'un plan vu dans une coupe verticale.

    dip             : pendage réel du plan (°, 0 à 90)
    dip_azimuth     : azimut de pendage (°)
    section_azimuth : azimut du tracé de coupe, dans le sens des X croissants

    Le vecteur de plus grande pente du plan vaut tan(δ) dans la direction θ ;
    sa composante le long de la coupe est tan(δ)·cos(θ − α). L'altitude
    diminuant dans cette direction :

        dz/dx = − tan(δ) · cos(θ − α)

    Un plan perpendiculaire à la coupe (θ − α = 90°) apparaît horizontal :
    c'est le cas où la coupe est parallèle à la direction du plan.
    """
    d = max(0.0, min(89.9, float(dip)))        # 90° exact = pente infinie
    beta = math.radians(float(dip_azimuth) - float(section_azimuth))
    return -math.tan(math.radians(d)) * math.cos(beta)


def apparent_dip(dip, dip_azimuth, section_azimuth):
    """Pendage apparent (°, signé) : positif si l'interface monte vers les X
    croissants, négatif si elle descend."""
    return math.degrees(math.atan(apparent_slope(dip, dip_azimuth, section_azimuth)))


def slope_to_dip(slope, section_azimuth):
    """Réciproque approchée : pendage et azimut d'un plan dont la trace dans
    la coupe a la pente donnée, **en supposant le plan perpendiculaire à la
    coupe** (pendage apparent = pendage réel). Sert à réinjecter une valeur
    saisie à la main dans la coupe."""
    dip = abs(math.degrees(math.atan(slope)))
    az = (section_azimuth if slope < 0 else section_azimuth + 180.0) % 360.0
    return dip, az


def dip_from_apparent(slope, dip_azimuth, section_azimuth):
    """Pendage réel d'un plan dont on a corrigé la pente dans la coupe, en
    gardant sa direction.

    Si la coupe est presque dans la direction des couches, un pendage
    apparent ne dit plus rien du pendage réel : le plan est alors supposé
    perpendiculaire à la coupe. Rend `(pendage, azimut)`.
    """
    c = math.cos(math.radians(dip_azimuth - section_azimuth))
    if abs(c) < 0.2:
        return slope_to_dip(slope, section_azimuth)
    dip = math.degrees(math.atan(-slope / c))
    if dip < 0:
        return -dip, (dip_azimuth + 180.0) % 360.0
    return dip, dip_azimuth % 360.0


def dip_azimuth_from_field(valeur, champ):
    """Azimut de pendage lu dans un champ de la couche.

    « direction » ou « strike » donne la ligne horizontale du plan, à 90° de
    l'azimut de pendage ; le plan est supposé plonger à droite, selon la
    règle de la main droite.
    """
    v = float(valeur)
    if est_une_direction(champ):
        v += 90.0
    return v % 360.0


def est_une_direction(champ):
    return str(champ or "").strip().lower() in (
        "direction", "strike", "dir", "dir_plan", "dir_couche")


# ═══════════════════════════════════════════════════════════════════════
#   2) ESTIMATION D'UN PLAN SUR UNE TRACE DE CONTACT DRAPÉE SUR LE MNT
# ═══════════════════════════════════════════════════════════════════════

def fit_plane(points, min_points=4, max_dip=89.0):
    """Ajuste un plan sur des points 3D (méthode des 3 points généralisée).

    points : [(x, y, z)] — les sommets d'un contact géologique cartographié,
             auxquels on a donné l'altitude du MNT.

    Le plan est celui qui minimise la somme des carrés des distances : la
    normale est le vecteur propre associé à la plus petite valeur propre de
    la matrice de covariance des points centrés (analyse en composantes
    principales).

    Retourne un dict :
        dip, dip_azimuth : orientation du plan (°)
        rms              : écart quadratique moyen des points au plan (m)
        etendue          : longueur horizontale des points utilisés (m)
        denivele         : amplitude d'altitude des points (m)
        n                : nombre de points
        fiable           : False si le résultat ne doit pas être pris au mot
        raison           : explication quand fiable est False
    ou None si le calcul est impossible.

    Deux cas rendent l'estimation illusoire et sont signalés :
      - les points sont presque alignés en plan (une seule direction : une
        infinité de plans les contient) ;
      - le dénivelé est faible devant l'étendue : la trace suit une courbe de
        niveau, le pendage calculé est alors très sensible au bruit du MNT.
    """
    pts = np.asarray([p for p in points if p is not None and
                      all(v is not None and not math.isnan(float(v)) for v in p)],
                     dtype=float)
    if len(pts) < max(3, min_points):
        return None

    centre = pts.mean(axis=0)
    centres = pts - centre
    try:
        cov = np.cov(centres.T)
        vals, vecs = np.linalg.eigh(cov)
    except np.linalg.LinAlgError:
        return None

    normal = vecs[:, 0]                      # plus petite valeur propre
    if normal[2] < 0:
        normal = -normal
    nz = float(normal[2])
    nh = math.hypot(float(normal[0]), float(normal[1]))
    dip = math.degrees(math.atan2(nh, nz))
    dip_az = math.degrees(math.atan2(float(normal[0]), float(normal[1]))) % 360.0

    rms = float(np.sqrt(np.mean((centres @ normal) ** 2)))
    etendue = float(np.hypot(*(pts[:, :2].max(axis=0) - pts[:, :2].min(axis=0))))
    denivele = float(pts[:, 2].max() - pts[:, 2].min())

    # étalement horizontal dans les deux directions : les deux plus grandes
    # valeurs propres de la covariance des seuls X, Y
    try:
        vals_xy = np.linalg.eigvalsh(np.cov(centres[:, :2].T))
        lineaire = math.sqrt(max(vals_xy[0], 0.0)) < 0.02 * math.sqrt(max(vals_xy[1], 1e-12))
    except np.linalg.LinAlgError:
        lineaire = False

    fiable, raison = True, ""
    if lineaire:
        fiable = False
        raison = ("contact rectiligne en plan : une infinité de plans le "
                  "contiennent, le pendage estimé est arbitraire")
    elif etendue > 0 and denivele < 0.05 * etendue:
        fiable = False
        raison = ("contact presque horizontal (%.0f m de dénivelé pour %.0f m "
                  "d'étendue) : pendage très sensible au bruit du MNT"
                  % (denivele, etendue))
    elif dip > max_dip:
        fiable = False
        raison = "plan quasi vertical, orientation mal contrainte"

    return dict(dip=dip, dip_azimuth=dip_az, rms=rms, etendue=etendue,
                denivele=denivele, n=int(len(pts)), fiable=fiable, raison=raison)


# ═══════════════════════════════════════════════════════════════════════
#   3) CONSTRUCTION DES INTERFACES DANS LA COUPE
# ═══════════════════════════════════════════════════════════════════════

def planar_interface(x0, z0, slope, x_min, x_max, z_min, z_max=None):
    """Interface plane : droite de pente donnée passant par (x0, z0),
    limitée à la boîte de la coupe."""
    pts = []
    for x in (x_min, x_max):
        pts.append((x, z0 + slope * (x - x0)))
    return _clip_to_box(pts, x_min, x_max, z_min, z_max)


def _clip_to_box(pts, x_min, x_max, z_min, z_max=None, n_sub=200):
    """Rogne une polyligne sur la boîte de la coupe, en densifiant d'abord
    pour que la découpe suive la courbe."""
    if z_max is None:
        z_max = float("inf")
    dense = []
    for (x1, z1), (x2, z2) in zip(pts[:-1], pts[1:]):
        for k in range(n_sub):
            t = k / float(n_sub)
            dense.append((x1 + t * (x2 - x1), z1 + t * (z2 - z1)))
    dense.append(pts[-1])
    out = [(x, z) for x, z in dense
           if x_min - 1e-6 <= x <= x_max + 1e-6 and z_min - 1e-6 <= z <= z_max + 1e-6]
    return out


def busk_curve(controls, x_min, x_max, z_min, z_max=None, step=None):
    """Interface construite par arcs concentriques (méthode de Busk).

    controls : [(x, z, pente)] — au moins un point ; triés par x.

    Entre deux points de contrôle voisins, le raccord est un arc de cercle :
    c'est la construction de Busk, qui suppose un pli concentrique (épaisseur
    conservée). Quand un seul cercle ne peut pas passer par les deux points
    avec les deux pendages, il en faut deux, tangents l'un à l'autre : la
    courbe passe exactement par les points et respecte les deux pendages.

    Au-delà des points extrêmes, la courbe
    est prolongée par sa tangente, choix volontairement prudent : prolonger
    l'arc refermerait le pli sans aucune donnée pour le justifier.
    """
    controls = sorted(controls, key=lambda c: c[0])
    if not controls:
        return []
    if step is None:
        step = max((x_max - x_min) / 500.0, 0.1)

    if len(controls) == 1:
        x0, z0, s0 = controls[0]
        return planar_interface(x0, z0, s0, x_min, x_max, z_min, z_max)

    pts = []
    # prolongement amont par la tangente
    x0, z0, s0 = controls[0]
    if x0 > x_min:
        pts.append((x_min, z0 + s0 * (x_min - x0)))

    for (xa, za, sa), (xb, zb, sb) in zip(controls[:-1], controls[1:]):
        pts.extend(_busk_segment((xa, za, sa), (xb, zb, sb), step))

    # prolongement aval
    xn, zn, sn = controls[-1]
    if xn < x_max:
        pts.append((x_max, zn + sn * (x_max - xn)))

    # dédoublonnage des points consécutifs identiques
    clean = [pts[0]]
    for p in pts[1:]:
        if abs(p[0] - clean[-1][0]) > 1e-9 or abs(p[1] - clean[-1][1]) > 1e-9:
            clean.append(p)
    return _clip_to_box(clean, x_min, x_max, z_min, z_max, n_sub=1)


def _busk_segment(a, b, step):
    """Raccord entre deux points de contrôle (x, z, pente) : un arc de cercle,
    ou deux arcs tangents l'un à l'autre."""
    p, q = np.array(a[:2], float), np.array(b[:2], float)
    t1, t2 = (np.array([1.0, s]) / math.hypot(1.0, s) for s in (a[2], b[2]))
    v = q - p
    vv, vt, k = float(v @ v), float(v @ (t1 + t2)), 2 * (1 - float(t1 @ t2))
    if vv < 1e-12:
        return [tuple(p), tuple(q)]
    if k > 1e-12:
        d = (-vt + math.sqrt(vt * vt + k * vv)) / k
    elif abs(vt) > 1e-9:
        d = vv / (2 * vt)
    else:
        return [tuple(p), tuple(q)]
    milieu = 0.5 * (p + q + d * (t1 - t2))
    aller = _arc(p, t1, milieu, step)
    retour = _arc(q, -t2, milieu, step)
    return aller[:-1] + retour[::-1]


def _arc(p, t, q, step):
    """Points de l'arc de cercle qui part de p dans la direction t et va à q."""
    v = q - p
    n = np.array([-t[1], t[0]])
    h = float(n @ v)
    if abs(h) < 1e-9 * max(1.0, float(np.hypot(*v))):
        return [tuple(p), tuple(q)]                    # tout droit
    r = float(v @ v) / (2 * h)                         # signé : centre à gauche
    centre = p + r * n
    a0 = math.atan2(*(p - centre)[::-1])
    angle = math.atan2(*(q - centre)[::-1]) - a0
    angle = angle % (2 * math.pi) if r > 0 else -((-angle) % (2 * math.pi))
    m = int(min(2000, max(8, abs(angle * r) / max(step, 1e-6))))
    A = a0 + angle * np.arange(m + 1) / m
    P = np.column_stack([centre[0] + abs(r) * np.cos(A),
                         centre[1] + abs(r) * np.sin(A)])
    P[0], P[-1] = p, q
    return [tuple(x) for x in P.tolist()]


def z_topo(topo, x):
    """Altitude du profil topographique à l'abscisse x (interpolation linéaire)."""
    if not topo:
        return float("inf")
    if x <= topo[0][0]:
        return topo[0][1]
    if x >= topo[-1][0]:
        return topo[-1][1]
    for (x1, z1), (x2, z2) in zip(topo[:-1], topo[1:]):
        if x1 <= x <= x2:
            t = (x - x1) / (x2 - x1) if x2 > x1 else 0.0
            return z1 + t * (z2 - z1)
    return topo[-1][1]


def clip_below_topography(points, topo, marge=0.0):
    """Ne garde que les portions d'une courbe situées sous le terrain.

    Une interface prolongée au-dessus du relief n'a aucun sens : la roche y a
    été enlevée par l'érosion. La courbe est donc coupée à chaque traversée
    de la topographie, avec interpolation du point d'intersection, et rendue
    sous forme de tronçons.
    """
    if not topo:
        return [list(points)]
    morceaux, courant = [], []
    precedent = None
    for x, z in points:
        dessous = z <= z_topo(topo, x) + marge
        if precedent is not None:
            x0, z0, dessous0 = precedent
            if dessous != dessous0:
                # recherche du point de traversée par dichotomie
                a, b = 0.0, 1.0
                for _ in range(30):
                    m = 0.5 * (a + b)
                    xm = x0 + m * (x - x0)
                    zm = z0 + m * (z - z0)
                    if (zm <= z_topo(topo, xm) + marge) == dessous0:
                        a = m
                    else:
                        b = m
                xm = x0 + a * (x - x0)
                zm = z0 + a * (z - z0)
                if dessous0:
                    courant.append((xm, zm))
                    if len(courant) >= 2:
                        morceaux.append(courant)
                    courant = []
                else:
                    courant = [(xm, zm)]
        if dessous:
            courant.append((x, z))
        precedent = (x, z, dessous)
    if len(courant) >= 2:
        morceaux.append(courant)
    return morceaux


# ═══════════════════════════════════════════════════════════════════════
#   4) FAILLES : découpe et rejet des interfaces
# ═══════════════════════════════════════════════════════════════════════

def fault_line(x0, z0, slope, z_min, z_max):
    """Trace d'une faille dans la coupe, entre deux altitudes."""
    if abs(slope) < 1e-9:
        return [(x0, z0)]
    pts = []
    for z in (z_max, z_min):
        pts.append((x0 + (z - z0) / slope, z))
    return pts


def _side_of_fault(x, z, x0, z0, slope):
    """+1 si le point est du côté des X croissants de la faille, −1 sinon."""
    if abs(slope) < 1e-9:
        return 1.0 if z > z0 else -1.0
    x_f = x0 + (z - z0) / slope
    return 1.0 if x > x_f else -1.0


def hanging_wall_side(slope):
    """Côté du compartiment supérieur (toit) d'une faille, dans la coupe.

    Au-dessus d'un plan de pente dz/dx, les points situés du côté vers lequel
    le plan plonge sont dans le compartiment supérieur : une faille qui
    plonge vers les X croissants (pente < 0) a son toit à droite.
    """
    return 1.0 if slope < 0 else -1.0


def fault_slip_vector(slope, deplacement):
    """Vecteur de déplacement d'un chevauchement, le long du plan de faille.

    Le compartiment supérieur est transporté vers le haut du plan — c'est le
    sens du raccourcissement : il remonte la pente de la faille et vient
    recouvrir le compartiment inférieur, ce qui redouble la série. Le vecteur
    rendu est le déplacement (m) porté par la trace de la faille dans la
    coupe, orienté vers le haut.
    """
    n = math.hypot(1.0, slope)
    sens = 1.0 if slope > 0 else -1.0          # composante verticale > 0
    d = float(deplacement)
    return (sens * d / n, sens * d * slope / n)


def apply_fault(curve, fault, cut_only=False, ancre=None):
    """Découpe une interface par une faille et décale le compartiment mobile.

    curve : [(x, z)] interface continue
    fault : dict x0, z0, pente, et selon le mode
            mode 'vertical' (défaut) : rejet (m, positif vers le haut)
                appliqué au compartiment `sens` ('droite' ou 'gauche'). Un
                rejet négatif sur le compartiment abaissé décrit une faille
                normale ; positif, une faille inverse.
            mode 'chevauchement' : deplacement (m) le long du plan de faille,
                appliqué au compartiment supérieur — déterminé par le pendage,
                ou forcé par `sens` si `sens_auto` est faux. Le bloc est
                translaté suivant le plan, pas verticalement : c'est ce qui
                fait réapparaître la série du compartiment chevauchant
                au-dessus de celle du compartiment chevauché.

    ancre : le point où l'interface a été observée. Là, elle est en place : si
    ce point est du côté mobile, c'est l'autre côté que l'on décale, en sens
    inverse.

    Retourne une liste de tronçons : l'interface n'est pas tracée à travers
    la faille, et chaque tronçon porte le déplacement de son compartiment.
    """
    x0, z0, slope = fault["x0"], fault["z0"], fault["pente"]
    mode = str(fault.get("mode", "vertical"))

    if mode.startswith("chev"):
        if fault.get("sens_auto", True):
            cote = hanging_wall_side(slope)
        else:
            cote = 1.0 if str(fault.get("sens", "droite")).startswith("d") else -1.0
        dep = 0.0 if cut_only else float(fault.get("deplacement", 0.0))
        vecteur = fault_slip_vector(slope, dep)
    else:
        cote = 1.0 if str(fault.get("sens", "droite")).startswith("d") else -1.0
        rejet = 0.0 if cut_only else float(fault.get("rejet", 0.0))
        vecteur = (0.0, rejet)

    morceaux, courant, signe_courant = [], [], None
    for x, z in curve:
        signe = _side_of_fault(x, z, x0, z0, slope)
        if signe_courant is None:
            signe_courant = signe
        if signe != signe_courant:
            if len(courant) >= 2:
                morceaux.append((signe_courant, courant))
            courant, signe_courant = [], signe
        courant.append((x, z))
    if len(courant) >= 2:
        morceaux.append((signe_courant, courant))

    if ancre is not None and _side_of_fault(*ancre, x0, z0, slope) == cote:
        cote, vecteur = -cote, (-vecteur[0], -vecteur[1])
    out = []
    for signe, pts in morceaux:
        dx, dz = vecteur if signe == cote else (0.0, 0.0)
        out.append([(x + dx, z + dz) for x, z in pts])
    return out


# ═══════════════════════════════════════════════════════════════════════
#   5) CARTE RASTER OU WMS : bandes de couleur le long du tracé
# ═══════════════════════════════════════════════════════════════════════

def color_key(rgb, quantize=16):
    """Clé de regroupement d'une couleur : quantification par pas de
    `quantize` niveaux, pour absorber le bruit de compression (JPEG, WMS).
    La valeur est bornée à 255 : sans cela, un canal à 250 quantifié par pas
    de 16 donnerait 256, hors de l'intervalle d'une couleur."""
    return tuple(min(255, int(round(c / float(quantize))) * quantize)
                 for c in rgb[:3])


def color_bands(samples, quantize=16, min_length=0.0):
    """Regroupe des couleurs échantillonnées le long du tracé en bandes.

    samples : [(x, (r, g, b))] triés par x, couleurs en 0–255.
    Retourne [{x_debut, x_fin, couleur, n}] : chaque bande est une plage de
    couleur constante, c'est-à-dire une formation telle que la carte la
    dessine. Les bandes plus courtes que min_length sont fusionnées avec la
    voisine la plus longue : ce sont les traits de contact et les figurés du
    dessin, pas des formations.
    """
    bandes = []
    for x, rgb in samples:
        if rgb is None:
            continue
        cle = color_key(rgb, quantize)
        if bandes and bandes[-1]["couleur"] == cle:
            bandes[-1]["x_fin"] = x
            bandes[-1]["n"] += 1
        else:
            bandes.append(dict(x_debut=x, x_fin=x, couleur=cle, n=1))

    if min_length > 0:
        change = True
        while change and len(bandes) > 1:
            change = False
            for i, b in enumerate(bandes):
                if b["x_fin"] - b["x_debut"] >= min_length:
                    continue
                gauche = bandes[i - 1] if i > 0 else None
                droite = bandes[i + 1] if i < len(bandes) - 1 else None
                cible = gauche
                if cible is None or (droite is not None and
                                     (droite["x_fin"] - droite["x_debut"]) >
                                     (gauche["x_fin"] - gauche["x_debut"])):
                    cible = droite
                cible["x_debut"] = min(cible["x_debut"], b["x_debut"])
                cible["x_fin"] = max(cible["x_fin"], b["x_fin"])
                cible["n"] += b["n"]
                bandes.pop(i)
                change = True
                break
    return bandes


# ═══════════════════════════════════════════════════════════════════════
#   6) OUTILS DE PROFIL
# ═══════════════════════════════════════════════════════════════════════

def cumulative_lengths(points):
    """Distances cumulées le long d'une polyligne 2D."""
    out = [0.0]
    for (x1, y1), (x2, y2) in zip(points[:-1], points[1:]):
        out.append(out[-1] + math.hypot(x2 - x1, y2 - y1))
    return out


def point_at_distance(points, distance):
    """Point (x, y) et azimut du segment à la distance donnée le long d'une
    polyligne."""
    cum = cumulative_lengths(points)
    if distance <= 0:
        return points[0], azimuth(points[0], points[1])
    if distance >= cum[-1]:
        return points[-1], azimuth(points[-2], points[-1])
    for i in range(len(cum) - 1):
        if cum[i] <= distance <= cum[i + 1]:
            t = ((distance - cum[i]) / (cum[i + 1] - cum[i])
                 if cum[i + 1] > cum[i] else 0.0)
            p1, p2 = points[i], points[i + 1]
            return ((p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1])),
                    azimuth(p1, p2))
    return points[-1], azimuth(points[-2], points[-1])


def distance_of_point(points, xy, tolerance=None):
    """Distance le long de la polyligne du point le plus proche de xy."""
    s, ecart = project_on_trace(points, xy)
    if s is None:
        return None
    if tolerance is not None and abs(ecart) > tolerance:
        return None
    return s


def project_on_trace(points, xy):
    """Projette un point sur une polyligne : (s, ecart).

    s     : distance le long de la polyligne du point projeté (m) ;
    ecart : distance au tracé, **signée** — positive à droite du sens de
            parcours, négative à gauche.

    C'est la projection orthogonale au plan de coupe : un objet situé à
    200 m du tracé est reporté à l'abscisse de son pied de perpendiculaire,
    sans correction d'obliquité. Les longueurs projetées sont donc
    raccourcies pour tout objet qui n'est pas dans le plan de coupe ; l'écart
    est conservé pour que ce raccourcissement reste visible et chiffrable.
    """
    cum = cumulative_lengths(points)
    best = (None, float("inf"), 0.0)
    for i, (p1, p2) in enumerate(zip(points[:-1], points[1:])):
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        long2 = dx * dx + dy * dy
        if long2 < 1e-18:
            continue
        t = ((xy[0] - p1[0]) * dx + (xy[1] - p1[1]) * dy) / long2
        t = max(0.0, min(1.0, t))
        px, py = p1[0] + t * dx, p1[1] + t * dy
        d = math.hypot(xy[0] - px, xy[1] - py)
        if d < best[1]:
            # produit vectoriel : > 0 à gauche du sens de parcours
            cote = dx * (xy[1] - p1[1]) - dy * (xy[0] - p1[0])
            signe = -1.0 if cote > 0 else 1.0
            best = (cum[i] + t * math.sqrt(long2), d, signe * d)
    if best[0] is None:
        return None, 0.0
    return best[0], best[2]


# ═══════════════════════════════════════════════════════════════════════
#   7) PROJECTION D'OBJETS 3D SUR LE PLAN DE COUPE
# ═══════════════════════════════════════════════════════════════════════

def project_3d_points(points3d, trace, demi_largeur=None):
    """Reporte des points 3D dans le repère de la coupe.

    points3d     : [(x, y, z)] dans le CRS du tracé
    demi_largeur : largeur de projection, comptée de part et d'autre du
                   tracé (m). None = tout prendre.

    Retourne [{i, x, z, ecart}] : i est l'indice dans points3d, ce qui permet
    de retrouver les attributs de l'objet d'origine.
    """
    out = []
    for i, p in enumerate(points3d):
        if p is None or p[2] is None:
            continue
        s, ecart = project_on_trace(trace, (p[0], p[1]))
        if s is None:
            continue
        if demi_largeur is not None and abs(ecart) > float(demi_largeur):
            continue
        out.append(dict(i=i, x=s, z=float(p[2]), ecart=ecart))
    return out


def project_3d_polyline(points3d, trace, demi_largeur=None, pas=None,
                        max_points=20000):
    """Reporte une polyligne 3D dans le repère de la coupe.

    La ligne est densifiée avant projection : sans cela, un long segment
    oblique serait reporté par une corde, alors que son abscisse varie de
    façon non linéaire dès que le tracé n'est pas rectiligne.

    Les portions qui sortent du couloir de projection sont retirées, et la
    ligne est rendue en tronçons, avec interpolation du point de sortie :
    une galerie qui s'éloigne puis revient donne deux tronçons et non un
    trait continu passant par un point qu'elle n'a jamais occupé.

    Retourne [[(x, z, ecart)]].
    """
    pts = [p for p in points3d if p is not None and p[2] is not None]
    if len(pts) < 2:
        return []
    if pas is None:
        pas = 10.0 if demi_largeur is None else max(1.0, float(demi_largeur) / 10.0)
    pas = max(float(pas), 0.01)

    total = 0.0
    for a, b in zip(pts[:-1], pts[1:]):
        total += math.hypot(b[0] - a[0], b[1] - a[1])
    if total / pas > max_points:
        pas = total / max_points

    echantillons = []
    for a, b in zip(pts[:-1], pts[1:]):
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        n = max(1, int(math.ceil(d / pas)))
        for k in range(n):
            t = k / float(n)
            echantillons.append((a[0] + t * (b[0] - a[0]),
                                 a[1] + t * (b[1] - a[1]),
                                 a[2] + t * (b[2] - a[2])))
    echantillons.append(pts[-1])

    projetes = []
    for x, y, z in echantillons:
        s, ecart = project_on_trace(trace, (x, y))
        projetes.append(None if s is None else (s, float(z), ecart))

    limite = None if demi_largeur is None else float(demi_largeur)
    morceaux, courant = [], []
    precedent = None
    for p in projetes:
        dedans = p is not None and (limite is None or abs(p[2]) <= limite)
        if precedent is not None and limite is not None:
            avant, dedans_avant = precedent
            if (dedans != dedans_avant) and avant is not None and p is not None:
                # point de sortie (ou d'entrée) du couloir, interpolé
                e1, e2 = abs(avant[2]), abs(p[2])
                t = 0.5 if abs(e2 - e1) < 1e-12 else (limite - e1) / (e2 - e1)
                t = max(0.0, min(1.0, t))
                bord = (avant[0] + t * (p[0] - avant[0]),
                        avant[1] + t * (p[1] - avant[1]),
                        limite if (p[2] if dedans_avant else avant[2]) > 0 else -limite)
                if dedans_avant:
                    courant.append(bord)
                    if len(courant) >= 2:
                        morceaux.append(courant)
                    courant = []
                else:
                    courant = [bord]
        if dedans:
            courant.append(p)
        elif len(courant) >= 2:
            morceaux.append(courant)
            courant = []
        else:
            courant = []
        precedent = (p, dedans)
    if len(courant) >= 2:
        morceaux.append(courant)
    return morceaux


# ═══════════════════════════════════════════════════════════════════════
#   8) COURBES PARALLÈLES : PROPAGATION D'UNE COLONNE STRATIGRAPHIQUE
# ═══════════════════════════════════════════════════════════════════════

def _distances_to_polyline(points, reference):
    """Distance de chaque point à une polyligne (vectorisé)."""
    p = np.asarray(points, dtype=float)
    r = np.asarray(reference, dtype=float)
    a, b = r[:-1], r[1:]
    ab = b - a
    long2 = (ab ** 2).sum(axis=1)
    long2[long2 < 1e-18] = 1e-18
    # p[:, None, :] - a[None, :, :] → (n_points, n_segments, 2)
    ap = p[:, None, :] - a[None, :, :]
    t = (ap * ab[None, :, :]).sum(axis=2) / long2[None, :]
    t = np.clip(t, 0.0, 1.0)
    proj = a[None, :, :] + t[:, :, None] * ab[None, :, :]
    d = np.sqrt(((p[:, None, :] - proj) ** 2).sum(axis=2))
    return d.min(axis=1)


def resample_curve(points, max_points=1200):
    """Allège une courbe en gardant ses extrémités (pas de lissage)."""
    if len(points) <= max_points:
        return list(points)
    pas = int(math.ceil(len(points) / float(max_points)))
    out = list(points[::pas])
    if out[-1] != tuple(points[-1]) and out[-1] != points[-1]:
        out.append(points[-1])
    return out


def curvature_radii(points, signed=True):
    """Rayon de courbure en chaque sommet d'une polyligne.

    Le rayon est celui du cercle circonscrit aux trois sommets voisins. Quand
    `signed` est vrai, il est **signé** : positif si le centre de courbure est
    du côté de la normale gauche — c'est-à-dire du côté vers lequel
    `parallel_curve` décale pour une distance positive. None aux sommets où
    les trois points sont alignés (courbure nulle, rayon infini).
    """
    n = len(points)
    if n < 3:
        return [None] * n
    out = [None] * n
    for i in range(1, n - 1):
        a, b, c = points[i - 1], points[i], points[i + 1]
        ab = math.hypot(b[0] - a[0], b[1] - a[1])
        bc = math.hypot(c[0] - b[0], c[1] - b[1])
        ca = math.hypot(a[0] - c[0], a[1] - c[1])
        croix = ((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]))
        if abs(croix) < 1e-12 or ab * bc * ca < 1e-12:
            continue
        r = ab * bc * ca / (2.0 * abs(croix))
        out[i] = (r if croix > 0 else -r) if signed else r
    out[0] = out[1]
    out[-1] = out[-2]
    return out


def extend_curve(points, x_min, x_max):
    """Prolonge une courbe par ses tangentes d'extrémité jusqu'aux bords.

    Une interface n'est tracée qu'entre les bords de la boîte de la coupe ;
    si elle en sort par le haut, la portion manquante empêche de propager les
    limites profondes sur toute la largeur. Le prolongement rectiligne est le
    choix le plus sobre : il n'invente pas de courbure, et la partie prolongée
    sera de toute façon rognée par la topographie là où elle passe au-dessus
    du relief.
    """
    pts = [tuple(p) for p in points]
    if len(pts) < 2:
        return pts
    out = []
    (x1, z1), (x2, z2) = pts[0], pts[1]
    if x1 > x_min and abs(x2 - x1) > 1e-12:
        pente = (z2 - z1) / (x2 - x1)
        out.append((x_min, z1 + pente * (x_min - x1)))
    out.extend(pts)
    (xa, za), (xb, zb) = pts[-2], pts[-1]
    if xb < x_max and abs(xb - xa) > 1e-12:
        pente = (zb - za) / (xb - xa)
        out.append((x_max, zb + pente * (x_max - xb)))
    return out


def parallel_curve(points, distance, tolerance=0.01, x_min=None, x_max=None):
    """Courbe parallèle à une interface, à distance constante.

    distance : décalage perpendiculaire, **positif vers le haut** (vers les
    terrains sus-jacents), négatif vers le bas.

    C'est la construction de la coupe « par épaisseurs constantes » : on
    suppose le pli concentrique, donc l'épaisseur mesurée perpendiculairement
    à la stratification conservée. Cette hypothèse a une conséquence
    géométrique inévitable, et c'est elle qui limite la profondeur d'une
    coupe : à l'intérieur d'un pli, la parallèle à distance supérieure au
    rayon de courbure se referme sur elle-même. Ces boucles n'ont aucun sens
    physique — le pli ne peut pas se prolonger ainsi — elles sont donc
    supprimées : un point de la parallèle dont la distance à la courbe
    d'origine est inférieure au décalage demandé est à l'intérieur d'une
    boucle. La courbe est rendue en tronçons, et son interruption marque la
    profondeur à laquelle le pli doit changer de style (plis disharmoniques,
    décollement).

    Retourne [[(x, z)]].
    """
    pts = [tuple(p) for p in points if p is not None]
    if len(pts) < 2:
        return []
    if abs(distance) < 1e-9:
        return [list(pts)]
    pts = resample_curve(pts)

    decales = []
    for i, p in enumerate(pts):
        avant = pts[i - 1] if i > 0 else pts[i]
        apres = pts[i + 1] if i < len(pts) - 1 else pts[i]
        dx, dz = apres[0] - avant[0], apres[1] - avant[1]
        n = math.hypot(dx, dz)
        if n < 1e-12:
            nx, nz = 0.0, 1.0
        else:
            nx, nz = -dz / n, dx / n          # normale « vers le haut »
        decales.append((p[0] + distance * nx, p[1] + distance * nz))

    seuil = abs(distance) * (1.0 - tolerance) - 1e-9
    d = _distances_to_polyline(decales, pts)
    rayons = curvature_radii(pts, signed=True)

    morceaux, courant = [], []
    for i, (q, dist, r) in enumerate(zip(decales, d, rayons)):
        # au-delà du centre de courbure, du côté concave, la parallèle
        # n'existe plus : le pli s'y referme sur lui-même
        vers_concave = (r is not None) and (r * distance > 0)
        garde = not (vers_concave and abs(distance) >= abs(r) * (1.0 - tolerance)) \
            and dist >= seuil
        if garde:
            courant.append((i, q))
        elif len(courant) >= 2:
            morceaux.append(courant)
            courant = []
        else:
            courant = []
    if len(courant) >= 2:
        morceaux.append(courant)

    dernier = len(decales) - 1
    sortie = []
    for morceau in morceaux:
        pts_m = [q for _i, q in morceau]
        # Le décalage perpendiculaire déplace aussi la courbe en x : une
        # parallèle profonde ne couvre plus toute la largeur de la coupe. On la
        # prolonge par sa tangente, mais seulement du côté où elle hérite d'une
        # extrémité de la courbe d'origine — jamais du côté d'une interruption,
        # qui marque la fermeture du pli.
        if x_min is not None and morceau[0][0] == 0:
            pts_m = extend_curve(pts_m, min(x_min, pts_m[0][0]), pts_m[-1][0])
        if x_max is not None and morceau[-1][0] == dernier:
            pts_m = extend_curve(pts_m, pts_m[0][0], max(x_max, pts_m[-1][0]))
        sortie.append(pts_m)
    return sortie


def translate_curve(points, dx, dz):
    """Translation d'une courbe (déplacement d'un compartiment)."""
    return [(p[0] + dx, p[1] + dz) for p in points]


def column_levels(epaisseurs):
    """Profondeurs cumulées des limites d'une colonne stratigraphique.

    epaisseurs : [e0, e1, …] du haut (le plus récent) vers le bas.
    Retourne [0, e0, e0+e1, …] : la profondeur de chaque limite sous le
    sommet de la colonne. Pour n formations, il y a n+1 limites.
    """
    niveaux = [0.0]
    for e in epaisseurs:
        niveaux.append(niveaux[-1] + max(0.0, float(e)))
    return niveaux


def boundary_index(formations, a, b):
    """Indice de la limite entre deux formations d'une colonne ordonnée.

    formations : noms du haut vers le bas.
    La limite d'indice k est le toit de la formation k. Entre deux formations
    non contiguës — série incomplète, lacune, contact anormal — c'est la
    limite la plus haute des deux qui est retenue : faute de mieux, le contact
    est rattaché au sommet du terme le plus bas.
    """
    try:
        ia, ib = formations.index(a), formations.index(b)
    except ValueError:
        return None
    return max(ia, ib)


def isolines(X, Z, T, v):
    """Courbes de niveau T = v sur une grille régulière : [[(x, z)]].

    `T[i, j]` est la valeur en (X[j], Z[i]). Chaque maille coupée donne un ou
    deux segments ; ils sont ensuite mis bout à bout.
    """
    D = np.where(T == v, 1e-9 * (np.ptp(T) or 1.0), T - v)
    S = D > 0
    suite = {}
    code = (S[:-1, :-1] * 1 + S[:-1, 1:] * 2 + S[1:, 1:] * 4 + S[1:, :-1] * 8)

    def sur(i, j, horizontal):
        """Le point où la courbe coupe une arête."""
        if horizontal:
            a, b = D[i, j], D[i, j + 1]
            return X[j] + (X[j + 1] - X[j]) * a / (a - b), Z[i]
        a, b = D[i, j], D[i + 1, j]
        return X[j], Z[i] + (Z[i + 1] - Z[i]) * a / (a - b)
    #: arêtes : 0 bas, 1 droite, 2 haut, 3 gauche
    CAS = {1: ((3, 0),), 2: ((0, 1),), 3: ((3, 1),), 4: ((1, 2),),
           5: ((3, 0), (1, 2)), 6: ((0, 2),), 7: ((3, 2),), 8: ((2, 3),),
           9: ((0, 2),), 10: ((0, 1), (2, 3)), 11: ((1, 2),), 12: ((1, 3),),
           13: ((0, 1),), 14: ((0, 3),)}
    for i, j in zip(*np.nonzero((code > 0) & (code < 15))):
        E = ((i, j, True), (i, j + 1, False), (i + 1, j, True), (i, j, False))
        for a, b in CAS[int(code[i, j])]:
            suite.setdefault(E[a], []).append(E[b])
            suite.setdefault(E[b], []).append(E[a])
    courbes = []
    # d'abord les courbes ouvertes, par un bout ; puis les fermées
    for depart in [e for e, q in suite.items() if len(q) == 1] + list(suite):
        if not suite.get(depart):
            continue
        P, e = [depart], depart
        while suite.get(e):
            f = suite[e].pop()
            suite[f].remove(e)
            P.append(f)
            e = f
        courbes.append([tuple(map(float, sur(*q))) for q in P])
    return courbes


def palette_formations(noms, saturation=(0.45, 0.30), valeur=(0.92, 0.78)):
    """Couleurs distinctes et stables pour une liste de formations.

    Sert quand la carte ne porte aucune couleur exploitable. Les teintes sont
    réparties régulièrement sur le cercle chromatique **dans l'ordre donné** —
    donc, si la liste est la colonne stratigraphique, deux termes voisins ne
    peuvent pas se ressembler. Saturation et valeur alternent pour séparer
    encore les termes consécutifs, en restant dans des tons pastel lisibles
    sous des traits noirs.

    L'ordre d'entrée fixe le résultat : la même colonne redonne toujours les
    mêmes couleurs.
    """
    import colorsys
    noms = [n for n in noms]
    total = max(1, len(noms))
    sortie = {}
    for i, nom in enumerate(noms):
        # pas doré : les teintes successives s'éloignent au maximum
        teinte = (0.07 + i * 0.618034) % 1.0 if total > 12 else (i / float(total))
        s = saturation[i % len(saturation)]
        v = valeur[i % len(valeur)]
        r, g, b = colorsys.hsv_to_rgb(teinte, s, v)
        sortie[nom] = "#%02X%02X%02X" % (int(round(r * 255)),
                                         int(round(g * 255)),
                                         int(round(b * 255)))
    return sortie


def order_formations(noms, votes, cle=None):
    """Ordonne des formations du plus récent au plus ancien, par tri topologique.

    votes : {(jeune, vieux): poids} — chaque contact vote pour la formation
    qui le surmonte, déduite du sens de son pendage.

    Le classement ne peut pas se faire sur un score global : dans un pli, une
    même formation est tantôt à gauche tantôt à droite, et seule la relation
    de superposition, contact par contact, est transitive. On enlève donc à
    chaque tour les termes que rien ne surmonte (ordre topologique). Si les
    votes se contredisent — contacts anormaux, erreurs de pendage — le cycle
    est rompu en retirant la relation la moins étayée, et l'ordre rendu reste
    une proposition à vérifier.

    cle : valeur de départage pour les termes non ordonnés entre eux.
    """
    poids = {}
    for (a, b), w in votes.items():
        if a == b:
            continue
        net = w - votes.get((b, a), 0)
        if net > 0:
            poids[(a, b)] = net
    restants = list(noms)
    cle = cle or {}
    sortie = []
    while restants:
        entrants = dict((n, 0) for n in restants)
        for (a, b), w in poids.items():
            if a in entrants and b in entrants:
                entrants[b] += w
        libres = [n for n in restants if entrants[n] == 0]
        if not libres:
            internes = [(kv, w) for kv, w in poids.items()
                        if kv[0] in restants and kv[1] in restants]
            if not internes:
                libres = list(restants)
            else:
                faible = min(internes, key=lambda item: item[1])[0]
                del poids[faible]
                continue
        libres.sort(key=lambda n: cle.get(n, 0.0))
        choisi = libres[0]
        sortie.append(choisi)
        restants.remove(choisi)
    return sortie


def ground_slope(topo, x, portee):
    """Pente du terrain autour de x, sur `portee` mètres de chaque côté."""
    a = max(topo[0][0], x - portee)
    b = min(topo[-1][0], x + portee)
    return (z_topo(topo, b) - z_topo(topo, a)) / max(b - a, 1e-6)


def upper_side(pente, pente_sol):
    """De quel côté d'un contact est la formation du dessus ?

    Ce n'est pas le pendage seul qui le dit, mais le pendage comparé à la
    pente du terrain : des couches horizontales montrent les plus récentes en
    haut du versant, de quelque côté qu'il soit. Rend `(côté, netteté)` :
    côté > 0 pour la formation de droite ; netteté, le sinus de l'angle entre
    la couche et le sol, presque nul quand on ne peut pas trancher.
    """
    n = (pente_sol - pente) / (math.hypot(1.0, pente)
                               * math.hypot(1.0, pente_sol))
    return (1.0 if n > 0 else -1.0), abs(n)


def thickness_between(x_a, z_a, x_b, z_b, pente):
    """Épaisseur perpendiculaire entre deux contacts parallèles.

    Deux contacts de même pente, passant par (x_a, z_a) et (x_b, z_b), sont
    deux droites parallèles ; leur distance est

        e = |(z_b − z_a) − pente·(x_b − x_a)| / √(1 + pente²)

    C'est l'épaisseur vraie de la formation comprise entre les deux, déduite
    de leurs seules positions d'affleurement et du pendage apparent — avec
    l'effet du relief inclus, puisque z_a et z_b sont les altitudes réelles
    des points d'affleurement.
    """
    return (abs((z_b - z_a) - pente * (x_b - x_a))
            / math.sqrt(1.0 + pente * pente))


def slope_between(p1, p2):
    """Pente dz/dx entre deux points de la coupe, None si ils sont superposés."""
    dx = float(p2[0]) - float(p1[0])
    if abs(dx) < 1e-9:
        return None
    return (float(p2[1]) - float(p1[1])) / dx


# ═══════════════════════════════════════════════════════════════════════
#   9) CANEVAS SVG : LE DESSIN DE DÉPART, À COMPLÉTER À LA MAIN
# ═══════════════════════════════════════════════════════════════════════

ECHELLES = [500, 1000, 2000, 2500, 5000, 10000, 20000, 25000, 50000, 100000]


def echelle_ronde(longueur, largeur_utile_mm=400.0):
    """Dénominateur d'échelle rond pour tenir dans une largeur donnée."""
    besoin = longueur * 1000.0 / max(largeur_utile_mm, 1.0)
    for e in ECHELLES:
        if e >= besoin:
            return e
    return int(math.ceil(besoin / 100000.0) * 100000)


def _xml(texte):
    return (str(texte).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _pas_graduation(etendue, cible=8):
    brut = max(etendue / float(max(cible, 1)), 1e-6)
    exposant = math.floor(math.log10(brut))
    base = brut / (10.0 ** exposant)
    for seuil in (1.0, 2.0, 2.5, 5.0, 10.0):
        if base <= seuil:
            return seuil * (10.0 ** exposant)
    return 10.0 ** (exposant + 1)


def svg_canevas(donnees, echelle=None, exageration=1.0, marge_mm=16.0):
    """Canevas SVG de la coupe : ce qui est observé, rien de plus.

    Le dessin ne porte que ce qui vient du terrain et de la carte — profil
    topographique, traces de failles, position et pendage des contacts à
    l'affleurement, objets projetés — sans aucune interface descendue en
    profondeur ni polygone de formation. C'est volontaire : il est fait pour
    être ouvert dans Inkscape ou Illustrator et complété à la main, et un
    tracé déjà interprété gênerait plus qu'il n'aiderait.

    Le dessin est à l'échelle : un millimètre de page vaut `echelle`
    millimètres de terrain, et les calques sont nommés pour apparaître tels
    quels dans le panneau des calques d'Inkscape — dont un calque
    « interprétation » laissé vide, prêt à recevoir le dessin.

    Au-dessus du profil, un bandeau porte la description de chaque terme
    traversé — code, lithologie, pendage réel et son azimut, pendage apparent
    dans le plan de la coupe — relié à son affleurement par un trait tireté.
    C'est ce qu'il faut avoir sous les yeux pour dessiner : le pendage réel
    dit l'orientation de la couche dans l'espace, le pendage apparent dit
    l'angle à tracer sur la feuille, et l'écart entre les deux se voit d'un
    coup d'œil.

    donnees : dict avec nom, x_min, x_max, z_min, z_max, topo, contacts,
              failles, bandes, annotations, cavites, points, azimut_debut,
              azimut_fin.
    Retourne le SVG sous forme de texte.
    """
    x_min = float(donnees["x_min"])
    x_max = float(donnees["x_max"])
    z_min = float(donnees["z_min"])
    z_max = float(donnees["z_max"])
    largeur_m = max(x_max - x_min, 1.0)
    hauteur_m = max(z_max - z_min, 1.0)
    if echelle is None:
        echelle = echelle_ronde(largeur_m)
    echelle = float(echelle)

    k = 1000.0 / echelle                       # mm de page par mètre de terrain
    largeur_mm = largeur_m * k
    hauteur_mm = hauteur_m * k * exageration

    # ── bandeau de description : un bloc de texte par terme traversé ────
    annotations = sorted(donnees.get("annotations", []),
                         key=lambda a: float(a["x"]))
    police = 2.7
    interligne = 3.3
    largeur_car = 0.52 * police
    vignette_l, vignette_h = 7.0, 4.2        # cartouche de style, en mm
    niveaux = []                                # abscisse de fin, par niveau
    places = []
    for a in annotations:
        lignes = [l for l in a.get("lignes", []) if l]
        if not lignes:
            continue
        ancre = marge_mm + (float(a["x"]) - x_min) * k
        largeur = max(len(l) for l in lignes) * largeur_car + 2.0
        if a.get("vignette") or a.get("couleur"):
            largeur += vignette_l + 1.5
        # un bloc qui déborderait de la feuille bascule à gauche de son trait
        bascule = ancre + largeur > marge_mm + largeur_mm
        gauche = ancre - largeur if bascule else ancre
        niveau = None
        for i, fin in enumerate(niveaux):
            if gauche > fin + 1.5:
                niveau = i
                break
        if niveau is None:
            niveaux.append(0.0)
            niveau = len(niveaux) - 1
        niveaux[niveau] = gauche + largeur
        places.append((a, lignes, niveau, ancre, bascule, largeur))
    hauteur_bloc = (max((len(l) for _a, l, _n, _g, _b, _w in places), default=0)
                    * interligne)
    bandeau = ((len(niveaux) * (hauteur_bloc + 2.5) + 8.0) if places else 0.0)

    # ── légende : une entrée par formation, en pied de page ─────────────
    legende = [e for e in donnees.get("legende", []) if e.get("code")]
    colonnes = max(1, min(4, int(largeur_mm // 85) or 1))
    haut_entree = max((len(e.get("lignes", [])) for e in legende), default=0)
    haut_entree = (haut_entree + 1) * interligne + 1.2
    rangs = int(math.ceil(len(legende) / float(colonnes))) if legende else 0
    hauteur_legende = (rangs * haut_entree + 6.0) if legende else 0.0

    page_l = largeur_mm + 2 * marge_mm
    page_h = (hauteur_mm + bandeau + hauteur_legende
              + 2 * marge_mm + 18.0)                      # + cartouche
    haut_cadre = marge_mm + bandeau

    def px(x):
        return marge_mm + (float(x) - x_min) * k

    def pz(z):
        return haut_cadre + (z_max - float(z)) * k * exageration

    def polyligne(points, classe, extra=""):
        if len(points) < 2:
            return ""
        d = " ".join("%.3f,%.3f" % (px(p[0]), pz(p[1])) for p in points)
        return '<polyline class="%s" points="%s"%s/>' % (classe, d, extra)

    def texte(x, z, contenu, classe="etiquette", ancre="middle", dx=0.0, dy=0.0,
              rotation=None):
        px_, pz_ = px(x) + dx, pz(z) + dy
        rot = (' transform="rotate(%.1f %.3f %.3f)"' % (rotation, px_, pz_)
               if rotation else "")
        return ('<text class="%s" x="%.3f" y="%.3f" text-anchor="%s"%s>%s</text>'
                % (classe, px_, pz_, ancre, rot, _xml(contenu)))

    couches = []

    # ── cadre et graduations ────────────────────────────────────────────
    cadre = ['<rect class="cadre" x="%.3f" y="%.3f" width="%.3f" height="%.3f"/>'
             % (marge_mm, haut_cadre, largeur_mm, hauteur_mm)]
    pas_x = _pas_graduation(largeur_m)
    debut = math.ceil(x_min / pas_x) * pas_x
    valeur = debut
    while valeur <= x_max + 1e-6:
        cadre.append('<line class="graduation" x1="%.3f" y1="%.3f" x2="%.3f" y2="%.3f"/>'
                     % (px(valeur), haut_cadre + hauteur_mm,
                        px(valeur), haut_cadre + hauteur_mm + 2.0))
        cadre.append(texte(valeur, z_min, "%g" % valeur, "graduation-texte",
                           dy=6.0))
        valeur += pas_x
    pas_z = _pas_graduation(hauteur_m)
    valeur = math.ceil(z_min / pas_z) * pas_z
    while valeur <= z_max + 1e-6:
        cadre.append('<line class="graduation" x1="%.3f" y1="%.3f" x2="%.3f" y2="%.3f"/>'
                     % (marge_mm - 2.0, pz(valeur), marge_mm, pz(valeur)))
        cadre.append(texte(x_min, valeur, "%g" % valeur, "graduation-texte",
                           ancre="end", dx=-3.0, dy=1.2))
        valeur += pas_z
    couches.append(("cadre", cadre))

    # ── bandeau de description ──────────────────────────────────────────
    descriptions = []
    for a, lignes, niveau, x_p, bascule, largeur in places:
        bas = (marge_mm + 6.0 + niveau * (hauteur_bloc + 2.5)
               + len(lignes) * interligne)
        z_sol = a.get("z")
        if z_sol is None:
            z_sol = z_topo(donnees.get("topo", []), a["x"])
        y_sol = pz(z_sol)
        descriptions.append('<line class="rappel" x1="%.3f" y1="%.3f" x2="%.3f" '
                            'y2="%.3f"/>' % (x_p, bas, x_p, y_sol))
        ancrage = "end" if bascule else "start"
        # la vignette reprend le figuré de la carte — couleur et symbole —
        # pour que le canevas se lise avec la carte sous les yeux
        style = a.get("vignette") or a.get("couleur")
        decalage = (vignette_l + 1.5) if style else 0.0
        x_texte = (x_p - 1.2 - decalage) if bascule else (x_p + 1.2 + decalage)
        if style:
            haut_v = bas - len(lignes) * interligne + 0.4
            # la vignette ouvre toujours le bloc, du côté où le texte commence
            x_v = (x_p - 1.2 - largeur + 1.0) if bascule else (x_p + 1.2)
            if a.get("vignette"):
                descriptions.append(
                    '<image class="vignette" x="%.3f" y="%.3f" width="%.3f" '
                    'height="%.3f" preserveAspectRatio="none" '
                    'xlink:href="%s"/>'
                    % (x_v, haut_v, vignette_l, vignette_h, a["vignette"]))
            else:
                descriptions.append(
                    '<rect class="vignette" x="%.3f" y="%.3f" width="%.3f" '
                    'height="%.3f" fill="%s"/>'
                    % (x_v, haut_v, vignette_l, vignette_h, a["couleur"]))
        for i, ligne in enumerate(lignes):
            classe = "description-titre" if i == 0 else "description"
            y = bas - (len(lignes) - 1 - i) * interligne - interligne
            descriptions.append('<text class="%s" x="%.3f" y="%.3f" '
                                'text-anchor="%s">%s</text>'
                                % (classe, x_texte, y, ancrage, _xml(ligne)))
    couches.append(("descriptions", descriptions))

    # ── topographie ─────────────────────────────────────────────────────
    couches.append(("topographie", [polyligne(donnees.get("topo", []), "topo")]))

    # ── formations à l'affleurement (noms seulement) ────────────────────
    # une bande trop étroite sur le papier ne peut pas porter son nom sans
    # écraser ses voisines : elle reste muette, le canevas doit rester lisible
    noms_bandes = []
    etage = 0
    for b in (donnees.get("bandes", []) if not places else []):
        if (b["x_fin"] - b["x_debut"]) * k < 9.0:
            continue
        milieu = 0.5 * (b["x_debut"] + b["x_fin"])
        noms_bandes.append(texte(milieu, b.get("z", z_max), b.get("formation", ""),
                                 "formation", dy=-2.5 - 3.6 * etage))
        etage = (etage + 1) % 2
    couches.append(("formations", noms_bandes))

    # ── contacts : position et pendage à l'affleurement ────────────────
    # Le trait porte le pendage apparent, pas le nom du contact : écrit en
    # toutes lettres, il déborderait du cadre et masquerait le dessin. Le nom
    # reste dans le <title> du groupe, lisible au survol et dans Inkscape.
    contacts = []
    demi = 4.0                                  # mm de part et d'autre
    for c in donnees.get("contacts", []):
        pente = float(c.get("pente", 0.0)) * exageration
        x_p, z_p = px(c["x"]), pz(c["z"])
        dx = demi / math.sqrt(1.0 + pente * pente)
        dz = -pente * dx                        # l'axe des y descend
        contacts.append('<g><title>%s</title>'
                        '<line class="contact" x1="%.3f" y1="%.3f" x2="%.3f" y2="%.3f"/>'
                        '<circle class="point-contact" cx="%.3f" cy="%.3f" r="0.7"/>'
                        '<text class="contact-texte" x="%.3f" y="%.3f" '
                        'text-anchor="middle">%+.0f°</text></g>'
                        % (_xml(c.get("nom", "")),
                           x_p - dx, z_p - dz, x_p + dx, z_p + dz,
                           x_p, z_p, x_p, z_p + 4.2,
                           c.get("pendage_apparent", 0.0)))
    couches.append(("contacts", contacts))

    # ── failles ─────────────────────────────────────────────────────────
    failles = []
    for fa in donnees.get("failles", []):
        trace = fa.get("trace") or []
        incertain = fa.get("source") in (None, "", "defaut")
        failles.append(polyligne(trace, "faille-incertaine" if incertain else "faille"))
        if trace:
            haut = max(trace, key=lambda p: p[1])
            failles.append(texte(haut[0], haut[1], fa.get("nom", ""),
                                 "faille-texte", dy=-8.0))
    couches.append(("failles", failles))

    # ── objets projetés ─────────────────────────────────────────────────
    projections = []
    for cav in donnees.get("cavites", []):
        for morceau in cav.get("morceaux", []):
            projections.append(polyligne(morceau, "cavite"))
    etage = 0
    precedent = None
    for p in sorted(donnees.get("points", []), key=lambda q: q["x"]):
        projections.append('<circle class="point" cx="%.3f" cy="%.3f" r="1.0"/>'
                           % (px(p["x"]), pz(p["z"])))
        if not p.get("nom"):
            continue
        if precedent is not None and (p["x"] - precedent) * k < 25.0:
            etage = (etage + 1) % 3
        else:
            etage = 0
        precedent = p["x"]
        projections.append(texte(p["x"], p["z"], p["nom"], "point-texte",
                                 ancre="start", dx=2.0, dy=-1.8 - 3.2 * etage))
    couches.append(("projections", projections))

    # ── habillage ───────────────────────────────────────────────────────
    habillage = []
    y_cartouche = haut_cadre + hauteur_mm + 12.0
    longueur_barre = _pas_graduation(largeur_m, cible=5)
    x0 = marge_mm
    habillage.append('<line class="barre" x1="%.3f" y1="%.3f" x2="%.3f" y2="%.3f"/>'
                     % (x0, y_cartouche, x0 + longueur_barre * k, y_cartouche))
    habillage.append('<text class="cartouche" x="%.3f" y="%.3f" text-anchor="start">'
                     '%s</text>'
                     % (x0, y_cartouche + 5.0,
                        _xml("%g m — échelle 1:%d%s" %
                             (longueur_barre, int(echelle),
                              "" if abs(exageration - 1.0) < 1e-9
                              else " — exagération verticale ×%.1f" % exageration))))
    habillage.append('<text class="cartouche titre" x="%.3f" y="%.3f" '
                     'text-anchor="middle">%s</text>'
                     % (marge_mm + largeur_mm / 2.0,
                        (marge_mm - 5.0) if not places else (marge_mm + 1.0),
                        _xml(donnees.get("nom", "Coupe"))))
    habillage.append('<text class="orientation" x="%.3f" y="%.3f" '
                     'text-anchor="start">%s</text>'
                     % (marge_mm + 2.0, haut_cadre + 6.0,
                        _xml(donnees.get("orientation_gauche", ""))))
    habillage.append('<text class="orientation" x="%.3f" y="%.3f" '
                     'text-anchor="end">%s</text>'
                     % (marge_mm + largeur_mm - 2.0, haut_cadre + 6.0,
                        _xml(donnees.get("orientation_droite", ""))))
    couches.append(("habillage", habillage))

    # ── légende ─────────────────────────────────────────────────────────
    elements_legende = []
    if legende:
        largeur_col = largeur_mm / float(colonnes)
        y0 = y_cartouche + 9.0
        for i, entree in enumerate(legende):
            col, rang = i % colonnes, i // colonnes
            x0 = marge_mm + col * largeur_col
            y = y0 + rang * haut_entree
            style = entree.get("vignette") or entree.get("couleur")
            if entree.get("vignette"):
                elements_legende.append(
                    '<image class="vignette" x="%.3f" y="%.3f" width="%.3f" '
                    'height="%.3f" preserveAspectRatio="none" xlink:href="%s"/>'
                    % (x0, y - vignette_h + 0.8, vignette_l, vignette_h,
                       entree["vignette"]))
            elif style:
                elements_legende.append(
                    '<rect class="vignette" x="%.3f" y="%.3f" width="%.3f" '
                    'height="%.3f" fill="%s"/>'
                    % (x0, y - vignette_h + 0.8, vignette_l, vignette_h,
                       entree["couleur"]))
            x_t = x0 + (vignette_l + 1.5 if style else 0.0)
            elements_legende.append(
                '<text class="description-titre" x="%.3f" y="%.3f">%s</text>'
                % (x_t, y, _xml(entree["code"])))
            for j, ligne in enumerate(entree.get("lignes", [])):
                elements_legende.append(
                    '<text class="description" x="%.3f" y="%.3f">%s</text>'
                    % (x_t, y + (j + 1) * interligne, _xml(ligne)))
    couches.append(("legende", elements_legende))

    # calque vide, prêt pour le dessin
    couches.append(("interpretation", []))

    style = """
    .cadre { fill:none; stroke:#000000; stroke-width:0.25; }
    .graduation { stroke:#000000; stroke-width:0.2; }
    .graduation-texte { font-size:2.6px; fill:#333333; }
    .topo { fill:none; stroke:#000000; stroke-width:0.6;
            stroke-linejoin:round; stroke-linecap:round; }
    .formation { font-size:3px; fill:#1a1a1a; }
    .rappel { stroke:#555555; stroke-width:0.22; stroke-dasharray:1.2,1.0; }
    .description { font-size:2.7px; fill:#1a1a1a; }
    .description-titre { font-size:3.1px; font-weight:bold; fill:#000000; }
    .vignette { stroke:#333333; stroke-width:0.2; }
    .contact { stroke:#000000; stroke-width:0.7; stroke-linecap:round; }
    .point-contact { fill:#000000; }
    .contact-texte { font-size:2.4px; fill:#000000; }
    .contact-texte, .formation, .point-texte { paint-order:stroke;
            stroke:#ffffff; stroke-width:0.6; stroke-linejoin:round; }
    .faille { fill:none; stroke:#C62828; stroke-width:0.7; }
    .faille-incertaine { fill:none; stroke:#C62828; stroke-width:0.7;
                         stroke-dasharray:2,1.2; }
    .faille-texte { font-size:2.6px; fill:#B71C1C; paint-order:stroke;
            stroke:#ffffff; stroke-width:0.7; stroke-linejoin:round; }
    .cavite { fill:none; stroke:#0D47A1; stroke-width:0.6;
              stroke-linecap:round; }
    .point { fill:#0D47A1; }
    .point-texte { font-size:2.4px; fill:#0D47A1; }
    .barre { stroke:#000000; stroke-width:1.2; }
    .cartouche { font-size:3px; fill:#000000; }
    .titre { font-size:4px; }
    .orientation { font-size:4.5px; font-weight:bold; fill:#000000; }
    text { font-family:sans-serif; }
    """

    sortie = ['<?xml version="1.0" encoding="UTF-8" standalone="no"?>',
              '<svg xmlns="http://www.w3.org/2000/svg" '
              'xmlns:xlink="http://www.w3.org/1999/xlink" '
              'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
              'xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/'
              'sodipodi-0.dtd" '
              'width="%.3fmm" height="%.3fmm" viewBox="0 0 %.3f %.3f" '
              'version="1.1">' % (page_l, page_h, page_l, page_h),
              '<sodipodi:namedview inkscape:document-units="mm" '
              'units="mm"/>',
              '<defs><style type="text/css">%s</style></defs>' % style,
              '<rect x="0" y="0" width="%.3f" height="%.3f" fill="#ffffff"/>'
              % (page_l, page_h)]
    for nom, elements in couches:
        sortie.append('<g inkscape:groupmode="layer" inkscape:label="%s" id="%s">'
                      % (nom, nom))
        sortie.extend(e for e in elements if e)
        sortie.append("</g>")
    sortie.append("</svg>")
    return "\n".join(sortie)
