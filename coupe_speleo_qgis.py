# -*- coding: utf-8 -*-
"""
SpeleoTools — coupes de cavité : liaison QGIS.

Enveloppe `coupe_speleo_core` : lecture des couches de visées, échantillonnage
du MNT, écriture des couches de sortie. Tout le calcul est dans le cœur, sans
QGIS, pour rester testable seul ; ce fichier ne fait que traduire.

Deux modes, qui n'ont pas le même statut géométrique :

* **développée** — l'abscisse est une longueur de ruban déroulé, sans aucune
  signification géographique ; le terrain au-dessus est l'altitude du MNT à
  l'aplomb de chaque station, rendue en bande (minimum, médiane, maximum dans
  un rayon donné) ;
* **projetée** — l'abscisse est la distance le long d'une trace dessinée dans
  QGIS, qui peut être brisée ; le terrain est le profil du MNT le long de
  cette même trace.

Sorties :
  * galeries — les visées, dans le repère de la coupe ;
  * terrain  — le profil, une ligne par brin et par niveau ;
  * liaisons — les traits qui relient les exemplaires d'une même station
               dupliquée par le déroulement ;
  * stations — en **coordonnées réelles**, avec leur abscisse, l'épaisseur de
               roche au-dessus d'elles et l'amplitude du relief alentour.
               C'est la seule couche cartographiable des quatre.

Le repère de la coupe n'est pas un système de coordonnées : x est une
abscisse en mètres, y une altitude en mètres. Les trois premières couches
sortent donc **sans CRS**, et c'est volontaire — leur en attribuer un
laisserait croire qu'elles se superposent à une carte.
"""

import math

from qgis.core import (
    QgsFeature, QgsFields, QgsGeometry, QgsPointXY,
    QgsProcessingException,
)

from . import coupe_speleo_core as cs
from .speleo_compat import TYPE_DOUBLE, TYPE_INT, TYPE_STRING, field as _field


# Noms de champs rencontrés dans les exports (Therion, Survex, saisies maison).
CHAMPS_DE = ("from", "de", "st_from", "from_st", "depart", "début", "debut",
             "start", "station_de", "fromstation")
CHAMPS_VERS = ("to", "vers", "st_to", "to_st", "arrivee", "arrivée", "end",
               "station_vers", "tostation")
CHAMPS_DRAPEAUX = ("flags", "flag", "drapeaux", "type")
CHAMPS_NOM = ("name", "nom", "station", "st", "id", "label")


CHAMPS_GALERIE = [
    ("visee", TYPE_INT, 0), ("brin", TYPE_INT, 0),
    ("de", TYPE_STRING, 64), ("vers", TYPE_STRING, 64),
    ("drapeaux", TYPE_STRING, 64),
    ("longueur_m", TYPE_DOUBLE, 0), ("denivele_m", TYPE_DOUBLE, 0),
    ("pente_deg", TYPE_DOUBLE, 0),
]

CHAMPS_TERRAIN = [
    ("brin", TYPE_INT, 0), ("niveau", TYPE_STRING, 12),
    ("rayon_m", TYPE_DOUBLE, 0),
]

CHAMPS_LIAISON = [("station", TYPE_STRING, 64)]

CHAMPS_STATION = [
    ("nom", TYPE_STRING, 64), ("abscisse_m", TYPE_DOUBLE, 0),
    ("z_m", TYPE_DOUBLE, 0), ("brin", TYPE_INT, 0),
    ("exemplaire", TYPE_INT, 0), ("drapeaux", TYPE_STRING, 64),
    ("z_terrain_m", TYPE_DOUBLE, 0), ("epaisseur_m", TYPE_DOUBLE, 0),
    ("epaisseur_min_m", TYPE_DOUBLE, 0), ("relief_m", TYPE_DOUBLE, 0),
    ("depart", TYPE_STRING, 3),
]


def _champs(definition):
    f = QgsFields()
    for nom, type_, longueur in definition:
        f.append(_field(nom, type_, longueur))
    return f


def champs_galerie():
    return _champs(CHAMPS_GALERIE)


def champs_terrain():
    return _champs(CHAMPS_TERRAIN)


def champs_liaison():
    return _champs(CHAMPS_LIAISON)


def champs_station():
    return _champs(CHAMPS_STATION)


# ═══════════════════════════════════════════════════════════════════════
#   1) LECTURE DES VISÉES
# ═══════════════════════════════════════════════════════════════════════

def trouver_champ(source, candidats):
    """Premier champ de la couche dont le nom figure dans `candidats`.

    La comparaison ignore la casse et les caractères non alphabétiques, parce
    que les exports écrivent aussi bien `FROM` que `from_st` ou `Station de`.
    """
    def simplifier(nom):
        return "".join(c for c in nom.lower() if c.isalnum())

    voulus = [simplifier(c) for c in candidats]
    for champ in source.fields():
        if simplifier(champ.name()) in voulus:
            return champ.name()
    return None


def _sommets(geometrie):
    """Premier et dernier sommet 3D d'une géométrie de ligne."""
    if geometrie is None or geometrie.isEmpty():
        return None, None
    sommets = list(geometrie.vertices())
    if len(sommets) < 2:
        return None, None
    a, b = sommets[0], sommets[-1]
    return ((a.x(), a.y(), a.z()), (b.x(), b.y(), b.z()))


def lire_visees(source, champ_de=None, champ_vers=None, champ_drapeaux=None,
                tolerance=0.01, journal=None):
    """Construit un réseau depuis une couche de visées 3D.

    Les noms de stations sont lus dans les champs indiqués — ou devinés parmi
    les noms habituels. **S'il n'y en a pas**, ils sont fabriqués en
    rapprochant les extrémités qui coïncident à `tolerance` près : une couche
    de visées porte toujours sa topologie dans sa géométrie, et la perdre
    faute d'un champ nommé comme il faut serait absurde. On perd alors les
    vrais noms, et avec eux le drapeau d'entrée ; la station de départ se
    désigne dans ce cas par un point.

    Rend `(reseau, informations)`.
    """
    def dire(texte):
        if journal is not None:
            journal(texte)

    champ_de = champ_de or trouver_champ(source, CHAMPS_DE)
    champ_vers = champ_vers or trouver_champ(source, CHAMPS_VERS)
    champ_drapeaux = champ_drapeaux or trouver_champ(source, CHAMPS_DRAPEAUX)
    nommees = bool(champ_de and champ_vers)
    if nommees:
        dire("Stations nommées par les champs « %s » et « %s »."
             % (champ_de, champ_vers))
    else:
        dire("Aucun champ de station reconnu : la topologie est reconstruite "
             "sur les extrémités qui coïncident à %.3f m près." % tolerance)

    lignes = []
    sans_z = 0
    trop_courtes = 0
    noms_par_place = {}

    def nom_de_place(xyz):
        if tolerance > 0:
            cle = (round(xyz[0] / tolerance), round(xyz[1] / tolerance),
                   round(xyz[2] / tolerance))
        else:
            cle = xyz
        if cle not in noms_par_place:
            noms_par_place[cle] = "S%04d" % (len(noms_par_place) + 1)
        return noms_par_place[cle]

    for entite in source.getFeatures():
        a, b = _sommets(entite.geometry())
        if a is None:
            trop_courtes += 1
            continue
        if any(v is None or (isinstance(v, float) and math.isnan(v))
               for v in (a[2], b[2])):
            sans_z += 1
            continue
        if nommees:
            nom_a = entite[champ_de]
            nom_b = entite[champ_vers]
            nom_a = "" if nom_a is None else str(nom_a).strip()
            nom_b = "" if nom_b is None else str(nom_b).strip()
            if not nom_a or not nom_b:
                nom_a, nom_b = nom_de_place(a), nom_de_place(b)
        else:
            nom_a, nom_b = nom_de_place(a), nom_de_place(b)
        drapeaux = set()
        if champ_drapeaux:
            brut = entite[champ_drapeaux]
            if brut:
                drapeaux = {m.strip().lower()
                            for m in str(brut).replace(";", ",").split(",")
                            if m.strip()}
        lignes.append((nom_a, a, nom_b, b, drapeaux))

    if not lignes:
        raise QgsProcessingException(
            "Aucune visée exploitable : la couche doit contenir des lignes "
            "**3D** (avec altitude). %d géométrie(s) sans Z, %d trop courte(s)."
            % (sans_z, trop_courtes))
    if sans_z:
        dire("⚠ %d visée(s) sans altitude ignorée(s)." % sans_z)

    reseau = cs.reseau_depuis_visees(lignes)
    if reseau.get("incoherences"):
        dire("⚠ %d station(s) vue(s) à deux endroits différents (la première "
             "position est conservée) : %s"
             % (len(reseau["incoherences"]),
                ", ".join(sorted(set(reseau["incoherences"]))[:8])))
    dire("Réseau : %d stations, %d visées."
         % (len(reseau["stations"]), len(reseau["visees"])))
    return reseau, dict(nommees=nommees, champ_de=champ_de,
                        champ_vers=champ_vers, sans_z=sans_z)


def marquer_depuis_stations(reseau, source, champ_nom=None,
                            champ_drapeaux=None, tolerance=0.5, journal=None):
    """Reporte les drapeaux d'une couche de stations sur le réseau.

    Le rapprochement se fait par le nom quand il correspond, sinon par la
    distance : une couche de stations exportée séparément ne porte pas
    toujours les mêmes noms que les visées.
    """
    champ_nom = champ_nom or trouver_champ(source, CHAMPS_NOM)
    champ_drapeaux = champ_drapeaux or trouver_champ(source, CHAMPS_DRAPEAUX)
    if not champ_drapeaux:
        if journal:
            journal("Couche de stations sans champ de drapeaux : ignorée.")
        return 0
    places = [(st["x"], st["y"], idv) for idv, st in reseau["stations"].items()]
    marquees = 0
    for entite in source.getFeatures():
        brut = entite[champ_drapeaux]
        if not brut:
            continue
        drapeaux = {m.strip().lower()
                    for m in str(brut).replace(";", ",").split(",")
                    if m.strip()}
        if not drapeaux:
            continue
        cible = None
        if champ_nom and entite[champ_nom]:
            cible = reseau["noms"].get(str(entite[champ_nom]).strip())
        if cible is None:
            geom = entite.geometry()
            if geom is None or geom.isEmpty():
                continue
            p = geom.vertexAt(0)
            meilleure = tolerance
            for x, y, idv in places:
                d = math.hypot(x - p.x(), y - p.y())
                if d <= meilleure:
                    meilleure, cible = d, idv
        if cible is not None:
            reseau["stations"][cible]["drapeaux"].update(drapeaux)
            marquees += 1
    if journal:
        journal("Drapeaux reportés sur %d station(s)." % marquees)
    return marquees


def station_la_plus_proche(reseau, point):
    """Nom de la station la plus proche d'un point (x, y)."""
    meilleur, nom = float("inf"), None
    for st in reseau["stations"].values():
        d = math.hypot(st["x"] - point[0], st["y"] - point[1])
        if d < meilleur:
            meilleur, nom = d, st["nom"]
    return nom, meilleur


# ═══════════════════════════════════════════════════════════════════════
#   2) ÉCHANTILLONNAGE DU MNT
# ═══════════════════════════════════════════════════════════════════════

def echantillonneur(couche_mnt):
    """Rend `(altitude, taille_pixel)` pour un raster QGIS.

    `altitude(x, y)` interpole bilinéairement et rend None hors emprise ou sur
    un trou de données. Le MNT est lu une fois pour toutes en mémoire : une
    coupe interroge le terrain des milliers de fois, et passer par le
    fournisseur à chaque point serait inutilement lent.
    """
    import numpy as np

    from .karst_prospection import lire_mnt

    tableau, gt, _projection, taille_pixel = lire_mnt(couche_mnt)
    lignes, colonnes = tableau.shape
    x0, dx, _, y0, _, dy = gt

    def altitude(x, y):
        # position en pixels, centres à +0,5
        c = (x - x0) / dx - 0.5
        l = (y - y0) / dy - 0.5
        if not (0 <= c <= colonnes - 1 and 0 <= l <= lignes - 1):
            return None
        c0, l0 = int(math.floor(c)), int(math.floor(l))
        c1, l1 = min(c0 + 1, colonnes - 1), min(l0 + 1, lignes - 1)
        fc, fl = c - c0, l - l0
        coins = (tableau[l0, c0], tableau[l0, c1],
                 tableau[l1, c0], tableau[l1, c1])
        if any(np.isnan(v) for v in coins):
            v = tableau[int(round(l)), int(round(c))]
            return None if np.isnan(v) else float(v)
        haut = coins[0] * (1 - fc) + coins[1] * fc
        bas = coins[2] * (1 - fc) + coins[3] * fc
        return float(haut * (1 - fl) + bas * fl)

    return altitude, taille_pixel


# ═══════════════════════════════════════════════════════════════════════
#   3) COUPE DÉVELOPPÉE
# ═══════════════════════════════════════════════════════════════════════

def _ligne_coupe(points):
    return QgsGeometry.fromPolylineXY([QgsPointXY(x, z) for x, z in points])


def developpee(reseau, altitude=None, depart=None, rayon=15.0, n_couronne=12,
               sens=None, ratios=None, journal=None):
    """Déroule le réseau et prépare toutes les entités.

    Rend un dict : `galeries`, `terrain`, `liaisons`, `stations`, `resultat`,
    `depart`, `raison`.
    """
    def dire(texte):
        if journal is not None:
            journal(texte)

    resultat = cs.abscisse_developpee(reseau, depart=depart, sens=sens,
                                      ratios=ratios)
    if resultat["depart"] is None:
        raise QgsProcessingException(
            "Aucune visée à dérouler : toutes ont été écartées (antennes, "
            "visées de surface) ou la couche est vide.")
    nom_depart = reseau["stations"][resultat["depart"]]["nom"]
    dire("Départ : %s (%s)." % (nom_depart, resultat["raison_depart"]))
    brins = [b for b in resultat["brins"] if b]
    dire("Déroulé : %d brin(s), %d station(s) dupliquée(s)."
         % (len(brins), len(resultat["ruptures"])))

    # ── galeries ────────────────────────────────────────────────────
    champs_g = champs_galerie()
    galeries = []
    for seg in resultat["segments"]:
        a = resultat["instances"][seg["de"]]
        b = resultat["instances"][seg["vers"]]
        visee = reseau["visees"][seg["visee"]]
        longueur = cs.longueur_horizontale(reseau, visee)
        denivele = b["z"] - a["z"]
        f = QgsFeature(champs_g)
        f.setGeometry(_ligne_coupe([(a["x"], a["z"]), (b["x"], b["z"])]))
        f.setAttributes([
            int(seg["visee"]), int(seg["brin"]), a["nom"], b["nom"],
            ",".join(sorted(seg["drapeaux"])),
            round(math.hypot(longueur, denivele), 3), round(denivele, 3),
            round(math.degrees(math.atan2(denivele, longueur)), 2)
            if longueur or denivele else 0.0,
        ])
        galeries.append(f)

    # ── liaisons ────────────────────────────────────────────────────
    champs_l = champs_liaison()
    liaisons = []
    for rupture in resultat["ruptures"]:
        a, b = (resultat["instances"][k] for k in rupture["instances"])
        f = QgsFeature(champs_l)
        f.setGeometry(_ligne_coupe([(a["x"], a["z"]), (b["x"], b["z"])]))
        f.setAttributes([rupture["nom"]])
        liaisons.append(f)

    # ── terrain ─────────────────────────────────────────────────────
    champs_t = champs_terrain()
    terrain = []
    profils = []
    if altitude is not None:
        profils = cs.profil_bande(resultat, altitude, rayon=rayon,
                                  n=n_couronne)
        for brin, points in enumerate(profils):
            if len(points) < 2:
                continue
            for niveau, rang in (("min", 1), ("mediane", 2), ("max", 3)):
                f = QgsFeature(champs_t)
                f.setGeometry(_ligne_coupe([(p[0], p[rang]) for p in points]))
                f.setAttributes([int(brin), niveau, float(rayon)])
                terrain.append(f)
        if profils:
            epaisseurs = [e for points in cs.epaisseurs(profils)
                          for _, _, e in points]
            if epaisseurs:
                dire("Épaisseur de roche minimale rencontrée : %.1f m."
                     % min(epaisseurs))
    else:
        dire("Pas de MNT fourni : la coupe sort sans profil de terrain.")

    # ── stations, en coordonnées réelles ────────────────────────────
    champs_s = champs_station()
    stations = []
    vus = {}
    for inst in resultat["instances"]:
        vus[inst["station"]] = vus.get(inst["station"], 0) + 1
        z_terrain = epaisseur = epaisseur_min = relief = None
        if altitude is not None:
            valeurs = [altitude(px, py) for px, py
                       in cs.couronne(inst["X"], inst["Y"], rayon, n_couronne)]
            valeurs = [v for v in valeurs if v is not None]
            if valeurs:
                valeurs.sort()
                milieu = len(valeurs) // 2
                z_terrain = (valeurs[milieu] if len(valeurs) % 2
                             else 0.5 * (valeurs[milieu - 1] + valeurs[milieu]))
                epaisseur = z_terrain - inst["z"]
                epaisseur_min = valeurs[0] - inst["z"]
                relief = valeurs[-1] - valeurs[0]
        f = QgsFeature(champs_s)
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(inst["X"], inst["Y"])))
        f.setAttributes([
            inst["nom"], round(inst["x"], 3), round(inst["z"], 3),
            int(inst["brin"]), int(vus[inst["station"]]),
            ",".join(sorted(inst["drapeaux"])),
            None if z_terrain is None else round(z_terrain, 2),
            None if epaisseur is None else round(epaisseur, 2),
            None if epaisseur_min is None else round(epaisseur_min, 2),
            None if relief is None else round(relief, 2),
            "oui" if inst["station"] == resultat["depart"] else "non",
        ])
        stations.append(f)

    return dict(galeries=galeries, terrain=terrain, liaisons=liaisons,
                stations=stations, resultat=resultat, profils=profils,
                depart=nom_depart, raison=resultat["raison_depart"])


# ═══════════════════════════════════════════════════════════════════════
#   4) COUPE PROJETÉE
# ═══════════════════════════════════════════════════════════════════════

def projetee(reseau, trace, altitude=None, demi_largeur=None, pas_terrain=5.0,
             journal=None):
    """Projette le réseau sur une trace, brisée si besoin.

    `trace` est la liste des sommets `(x, y)` de la polyligne, dans le CRS des
    visées. Les visées qui sortent du couloir sont coupées, pas étirées, et
    l'écart au plan reste disponible pour juger du raccourcissement.
    """
    from . import coupe_geol_core as cg

    def dire(texte):
        if journal is not None:
            journal(texte)

    if len(trace) < 2:
        raise QgsProcessingException("La trace doit avoir au moins deux points.")

    champs_g = champs_galerie()
    galeries = []
    hors = 0
    for rang, visee in enumerate(reseau["visees"]):
        if set(visee["drapeaux"]) & set(cs.VISEES_ECARTEES):
            continue
        a = reseau["stations"][visee["de"]]
        b = reseau["stations"][visee["vers"]]
        morceaux = cg.project_3d_polyline(
            [(a["x"], a["y"], a["z"]), (b["x"], b["y"], b["z"])],
            trace, demi_largeur=demi_largeur)
        if not morceaux:
            hors += 1
            continue
        longueur = cs.longueur_horizontale(reseau, visee)
        denivele = b["z"] - a["z"]
        for morceau in morceaux:
            if len(morceau) < 2:
                continue
            f = QgsFeature(champs_g)
            f.setGeometry(_ligne_coupe([(p[0], p[1]) for p in morceau]))
            f.setAttributes([
                int(rang), 0, a["nom"], b["nom"],
                ",".join(sorted(visee["drapeaux"])),
                round(math.hypot(longueur, denivele), 3), round(denivele, 3),
                round(math.degrees(math.atan2(denivele, longueur)), 2)
                if longueur or denivele else 0.0,
            ])
            galeries.append(f)
    dire("Projection : %d tronçon(s) tracé(s), %d visée(s) hors du couloir."
         % (len(galeries), hors))

    # ── terrain le long de la trace ─────────────────────────────────
    champs_t = champs_terrain()
    terrain = []
    if altitude is not None:
        total = cg.cumulative_lengths(trace)[-1]
        pas = max(float(pas_terrain), 0.1)
        n = max(2, int(total / pas) + 1)
        points = []
        for k in range(n):
            s = total * k / (n - 1)
            (x, y), _azimut = cg.point_at_distance(trace, s)
            z = altitude(x, y)
            if z is not None:
                points.append((s, z))
        if len(points) >= 2:
            f = QgsFeature(champs_t)
            f.setGeometry(_ligne_coupe(points))
            f.setAttributes([0, "mediane", 0.0])
            terrain.append(f)
        dire("Profil de terrain : %d point(s) sur %.0f m." % (len(points), total))

    # ── stations ────────────────────────────────────────────────────
    champs_s = champs_station()
    stations = []
    ordonnees = sorted(reseau["stations"].values(), key=lambda s: s["nom"])
    reportes = cg.project_3d_points(
        [(s["x"], s["y"], s["z"]) for s in ordonnees], trace,
        demi_largeur=demi_largeur)
    for report in reportes:
        st = ordonnees[report["i"]]
        z_terrain = altitude(st["x"], st["y"]) if altitude is not None else None
        f = QgsFeature(champs_s)
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(st["x"], st["y"])))
        f.setAttributes([
            st["nom"], round(report["x"], 3), round(st["z"], 3), 0, 1,
            ",".join(sorted(st["drapeaux"])),
            None if z_terrain is None else round(z_terrain, 2),
            None if z_terrain is None else round(z_terrain - st["z"], 2),
            None, round(abs(report["ecart"]), 2),
            "non",
        ])
        stations.append(f)

    return dict(galeries=galeries, terrain=terrain, liaisons=[],
                stations=stations, resultat=None, profils=[],
                depart=None, raison="projection")
