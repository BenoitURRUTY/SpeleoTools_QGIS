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
    QgsCoordinateTransform, QgsFeature, QgsFields, QgsGeometry, QgsPointXY,
    QgsProcessingException, QgsProject,
)

from . import coupe_speleo_core as cs
from .speleo_compat import TYPE_DOUBLE, TYPE_INT, TYPE_STRING, field as _field


# Noms de champs rencontrés dans les exports (Therion, Survex, saisies maison).
CHAMPS_DE = ("from", "de", "st_from", "from_st", "depart", "début", "debut",
             "start", "station_de", "fromstation")
CHAMPS_VERS = ("to", "vers", "st_to", "to_st", "arrivee", "arrivée", "end",
               "station_vers", "tostation")
CHAMPS_DRAPEAUX = ("flags", "flag", "drapeaux", "type")
CHAMPS_NOM = ("name", "nom", "station", "st", "label", "id")

# Therion n'écrit pas ses drapeaux en toutes lettres : un champ par drapeau, à
# 0 ou 1 (`thexpshp.cxx`). Les noms sont coupés à dix caractères par le DBF.
DRAPEAUX_THERION_VISEE = (("_SPLAY", "spl"), ("_SURFACE", "srf"),
                          ("_DUPLICATE", "dpl"), ("_APPROXIM", "apx"),
                          ("_ARTIF", "art"))
DRAPEAUX_THERION_STATION = (("_ENTRANCE", "ent"), ("_CONTINUA", "con"),
                            ("_FIXED", "fix"))


# Les trois couches du repère de la coupe portent toutes `exageration` et
# `z_origine_m`. C'est voulu : une ordonnée exagérée est une mesure fausse si
# l'on ignore le facteur, et une cote comptée depuis l'entrée n'est pas une
# altitude. Les planches anciennes l'écrivaient à la main dans un coin —
# « échelle horizontale 1/5 000, échelle verticale 1/2 500, niveau de
# l'entrée ± 0 m » ; ici, l'information voyage avec chaque entité.
CHAMPS_GALERIE = [
    ("visee", TYPE_INT, 0), ("brin", TYPE_INT, 0),
    ("de", TYPE_STRING, 64), ("vers", TYPE_STRING, 64),
    ("drapeaux", TYPE_STRING, 64),
    ("longueur_m", TYPE_DOUBLE, 0), ("denivele_m", TYPE_DOUBLE, 0),
    ("pente_deg", TYPE_DOUBLE, 0),
    ("exageration", TYPE_DOUBLE, 0), ("z_origine_m", TYPE_DOUBLE, 0),
]

CHAMPS_TERRAIN = [
    ("brin", TYPE_INT, 0), ("niveau", TYPE_STRING, 12),
    ("rayon_m", TYPE_DOUBLE, 0),
    ("exageration", TYPE_DOUBLE, 0), ("z_origine_m", TYPE_DOUBLE, 0),
    ("trajet", TYPE_STRING, 12),
]

CHAMPS_BANDE = [
    ("brin", TYPE_INT, 0), ("rayon_m", TYPE_DOUBLE, 0),
    ("exageration", TYPE_DOUBLE, 0), ("z_origine_m", TYPE_DOUBLE, 0),
]

CHAMPS_LIAISON = [
    ("station", TYPE_STRING, 64),
    ("exageration", TYPE_DOUBLE, 0), ("z_origine_m", TYPE_DOUBLE, 0),
]

CHAMPS_STATION = [
    ("nom", TYPE_STRING, 64), ("abscisse_m", TYPE_DOUBLE, 0),
    ("z_m", TYPE_DOUBLE, 0), ("brin", TYPE_INT, 0),
    ("exemplaire", TYPE_INT, 0), ("drapeaux", TYPE_STRING, 64),
    ("z_terrain_m", TYPE_DOUBLE, 0), ("epaisseur_m", TYPE_DOUBLE, 0),
    ("epaisseur_min_m", TYPE_DOUBLE, 0), ("relief_m", TYPE_DOUBLE, 0),
    ("ecart_m", TYPE_DOUBLE, 0),
    ("z_relatif_m", TYPE_DOUBLE, 0), ("depart", TYPE_STRING, 3),
]


def _champs(definition):
    f = QgsFields()
    for nom, type_, longueur in definition:
        f.append(_field(nom, type_, longueur))
    return f


def champs_galerie():
    return _champs(CHAMPS_GALERIE)


def champs_bande():
    return _champs(CHAMPS_BANDE)


def bandes_de(terrain):
    """Surfaces entre le sol le plus bas et le plus haut, trajet principal."""
    champs = champs_bande()
    paires, sorties = {}, []
    for f in terrain:
        if f["trajet"] == "principal":
            points = [(p.x(), p.y()) for p in f.geometry().vertices()]
            paires.setdefault((f["brin"], points[0][0]), {})[f["niveau"]] = (
                f, points)
    for paire in paires.values():
        if "min" not in paire or "max" not in paire:
            continue
        f, bas = paire["min"]
        haut = paire["max"][1]
        # Une bande par pas : un puits ou un retour en arrière ne croise rien.
        pas = [QgsGeometry.fromPolygonXY([[
            QgsPointXY(*bas[k]), QgsPointXY(*bas[k + 1]),
            QgsPointXY(*haut[k + 1]), QgsPointXY(*haut[k]),
            QgsPointXY(*bas[k])]]) for k in range(len(bas) - 1)
            if abs(bas[k + 1][0] - bas[k][0]) > 1e-6]
        if not pas:
            continue
        g = QgsGeometry.unaryUnion(pas)
        g.convertToMultiType()
        b = QgsFeature(champs)
        b.setGeometry(g)
        b.setAttributes([f["brin"], f["rayon_m"], f["exageration"],
                         f["z_origine_m"]])
        sorties.append(b)
    return sorties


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

    # L'ordre des candidats prime sur celui des champs : dans `stations3d`,
    # le numéro interne `_ID` précède le vrai nom `_NAME`.
    presents = {}
    for champ in source.fields():
        presents.setdefault(simplifier(champ.name()), champ.name())
    for candidat in candidats:
        if simplifier(candidat) in presents:
            return presents[simplifier(candidat)]
    return None


def _drapeaux_therion(source, table):
    """Champs de drapeaux présents : `[(rang du champ, code)]`."""
    sortie = []
    for i, champ in enumerate(source.fields()):
        for debut, code in table:
            if champ.name().upper().startswith(debut[:10]):
                sortie.append((i, code))
    return sortie


def _vrai(valeur):
    try:
        return int(valeur) != 0
    except (TypeError, ValueError):
        return False


def est_export_therion(source):
    """Vrai pour `shots3d` : `_FROM` et `_TO` y sont des numéros internes."""
    noms = {c.name().upper() for c in source.fields()}
    return {"_FROM", "_TO"} <= noms


def _texte(valeur):
    return "" if valeur is None or str(valeur) == "NULL" else str(valeur).strip()


def noms_de_stations(source):
    """Noms lisibles d'une couche `stations3d` : `{(x, y, z) arrondi: [noms]}`.

    Une station reliée par `equate` figure plusieurs fois, sous plusieurs
    noms, au même endroit : on les garde tous. Le survey n'est accolé que s'il
    y en a plusieurs, sinon il n'apprend rien.
    """
    champ_nom = trouver_champ(source, CHAMPS_NOM)
    champ_survey = trouver_champ(source, ("survey",))
    if champ_nom is None:
        return {}
    lues, surveys = [], set()
    for entite in source.getFeatures():
        geom = entite.geometry()
        nom = _texte(entite[champ_nom])
        if nom in (".", "-", "") or geom is None or geom.isEmpty():
            continue
        survey = _texte(entite[champ_survey]) if champ_survey else ""
        surveys.add(survey)
        v = next(geom.vertices())
        lues.append(((round(v.x(), 2), round(v.y(), 2), round(v.z(), 2)),
                     nom, survey))
    sortie = {}
    for place, nom, survey in lues:
        if len(surveys) > 1 and survey:
            nom = "%s@%s" % (nom, survey.split(".")[0])
        if nom not in sortie.setdefault(place, []):
            sortie[place].append(nom)
    return sortie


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
                tolerance=0.01, journal=None, stations=None):
    """Construit un réseau depuis une couche de visées 3D.

    Les noms de stations sont lus dans les champs indiqués — ou devinés parmi
    les noms habituels. **S'il n'y en a pas**, ils sont fabriqués en
    rapprochant les extrémités qui coïncident à `tolerance` près : une couche
    de visées porte toujours sa topologie dans sa géométrie, et la perdre
    faute d'un champ nommé comme il faut serait absurde. On perd alors les
    vrais noms, et avec eux le drapeau d'entrée ; la station de départ se
    désigne dans ce cas par un point.

    Un export `shots3d` de Therion est reconnu : ses champs `_FROM` et `_TO`
    sont des numéros qui changent d'un survey à l'autre pour une même station
    reliée par `equate`. La topologie est donc prise dans la géométrie, et les
    noms dans la couche `stations3d` passée en `stations`.

    Rend `(reseau, informations)`.
    """
    def dire(texte):
        if journal is not None:
            journal(texte)

    champ_de = champ_de or trouver_champ(source, CHAMPS_DE)
    champ_vers = champ_vers or trouver_champ(source, CHAMPS_VERS)
    champ_drapeaux = champ_drapeaux or trouver_champ(source, CHAMPS_DRAPEAUX)
    therion = est_export_therion(source)
    drapeaux_therion = _drapeaux_therion(source, DRAPEAUX_THERION_VISEE)
    nommees = bool(champ_de and champ_vers) and not therion
    if therion:
        champ_drapeaux = None
        dire("Export 3D de Therion reconnu : topologie lue dans la géométrie, "
             "antennes, surface et doublons lus dans leurs champs.")
    elif nommees:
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
        attributs = entite.attributes()
        drapeaux = {code for i, code in drapeaux_therion
                    if _vrai(attributs[i])}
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
    if stations is not None and not nommees:
        places = noms_de_stations(stations)
        noms = {}
        for idv, st in reseau["stations"].items():
            alias = places.get((round(st["x"], 2), round(st["y"], 2),
                                round(st["z"], 2)))
            if alias:
                st["nom"], st["alias"] = alias[0], alias
            for nom in alias or [st["nom"]]:
                noms.setdefault(nom, idv)
        reseau["noms"] = noms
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

    Deux écritures sont lues : un champ de drapeaux en toutes lettres, ou les
    champs `_ENTRANCE`, `_CONTINUATION`, `_FIXED` de Therion. Le rapprochement
    se fait par le nom quand il correspond, sinon par la distance : une couche
    de stations exportée séparément ne porte pas toujours les mêmes noms que
    les visées.
    """
    champ_nom = champ_nom or trouver_champ(source, CHAMPS_NOM)
    champ_drapeaux = champ_drapeaux or trouver_champ(source, CHAMPS_DRAPEAUX)
    therion = _drapeaux_therion(source, DRAPEAUX_THERION_STATION)
    if not champ_drapeaux and not therion:
        if journal:
            journal("⚠ Couche de stations sans champ de drapeaux : ignorée.")
        return 0
    marquees = 0
    for entite in source.getFeatures():
        attributs = entite.attributes()
        drapeaux = {code for i, code in therion if _vrai(attributs[i])}
        if champ_drapeaux:
            drapeaux |= {m.strip().lower() for m in
                         _texte(entite[champ_drapeaux]).replace(
                             ";", ",").split(",") if m.strip()}
        if not drapeaux:
            continue
        cible = None
        if champ_nom and not therion:       # un nom seul est ambigu ailleurs
            cible = reseau["noms"].get(_texte(entite[champ_nom]))
        geom = entite.geometry()
        if cible is None and geom is not None and not geom.isEmpty():
            p = next(geom.vertices())
            z = p.z() if p.is3D() and not math.isnan(p.z()) else None
            meilleure = tolerance
            for idv, st in reseau["stations"].items():
                d = math.hypot(st["x"] - p.x(), st["y"] - p.y())
                if z is not None:
                    d = math.hypot(d, st["z"] - z)
                if d <= meilleure:
                    meilleure, cible = d, idv
        if cible is not None:
            reseau["stations"][cible]["drapeaux"].update(drapeaux)
            marquees += 1
    if journal:
        entrees = [st["nom"] for st in reseau["stations"].values()
                   if "ent" in st["drapeaux"]]
        journal("Drapeaux reportés sur %d station(s) ; entrée(s) : %s."
                % (marquees, ", ".join(entrees[:6]) or "aucune"))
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

def echantillonneur(couche_mnt, crs=None):
    """Rend `(altitude, taille_pixel)` pour un raster QGIS.

    `crs` est le système des points qu'on demandera : s'il diffère de celui du
    MNT, chaque point est reprojeté avant lecture.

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

    transformation = None
    if (crs is not None and crs.isValid() and couche_mnt.crs().isValid()
            and crs != couche_mnt.crs()):
        transformation = QgsCoordinateTransform(crs, couche_mnt.crs(),
                                                QgsProject.instance())

    def altitude(x, y):
        if transformation is not None:
            p = transformation.transform(QgsPointXY(x, y))
            x, y = p.x(), p.y()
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


def origine_altitudes(reseau, resultat=None, mode="reelles"):
    """Altitude du zéro des ordonnées, selon la convention choisie.

    `reelles` garde les altitudes telles quelles. `entree` place le zéro à
    l'entrée — la station portant le drapeau `ent`, la plus haute s'il y en a
    plusieurs, à défaut la station de départ du déroulement, à défaut la plus
    haute du réseau. C'est la convention des planches de club : « niveau de
    l'entrée ± 0 m », et des cotes lues directement en +35, +70, +122.
    """
    if mode != "entree":
        return 0.0, "altitudes réelles"
    entrees = [st for st in reseau["stations"].values()
               if "ent" in st["drapeaux"]]
    if entrees:
        st = max(entrees, key=lambda s: s["z"])
        return float(st["z"]), "zéro à l'entrée %s (%.1f m)" % (st["nom"],
                                                                st["z"])
    if resultat is not None and resultat.get("depart") is not None:
        st = reseau["stations"][resultat["depart"]]
        return float(st["z"]), ("zéro à la station de départ %s (%.1f m) — "
                                "aucune entrée déclarée" % (st["nom"], st["z"]))
    st = max(reseau["stations"].values(), key=lambda s: s["z"])
    return float(st["z"]), ("zéro à la station la plus haute %s (%.1f m) — "
                            "aucune entrée déclarée" % (st["nom"], st["z"]))


def _controler_entrees(reseau, altitude, rayon, dire):
    """Compare l'altitude des entrées et des points fixes à celle du MNT.

    Une entrée plus haute ou plus basse que tout le terrain alentour trahit
    une coordonnée fausse : altitude de téléphone, ellipsoïde pris pour IGN69,
    point mal cliqué. En falaise, l'écart au sol n'a rien d'anormal ; c'est
    pourquoi on compare à tout ce qui se trouve dans le rayon. Un point fixe
    qui n'est pas une entrée peut être sous terre, positionné depuis un autre
    levé : à plus de 20 m sous le sol, on ne dit rien.
    """
    for st in reseau["stations"].values():
        if not st["drapeaux"] & {"ent", "fix"}:
            continue
        sols = [z for z in (altitude(x, y) for x, y in
                            cs.couronne(st["x"], st["y"], rayon, 16)
                            + cs.couronne(st["x"], st["y"], rayon / 2, 8))
                if z is not None]
        if not sols:
            dire("⚠ %s est hors du MNT." % st["nom"])
        elif "ent" not in st["drapeaux"] and st["z"] < min(sols) - 20.0:
            continue
        elif st["z"] < min(sols) - 1.0 or st["z"] > max(sols) + 1.0:
            dire("⚠ %s est à %.1f m, le terrain alentour va de %.1f à %.1f m : "
                 "vérifiez ses coordonnées."
                 % (st["nom"], st["z"], min(sols), max(sols)))


def developpee(reseau, altitude=None, depart=None, rayon=15.0, n_couronne=12,
               exageration=1.0, z_origine=0.0, journal=None, resultat=None):
    """Déroule le réseau et prépare toutes les entités.

    `exageration` étire l'ordonnée — l'équivalent d'une échelle verticale
    distincte de l'horizontale, comme l'écrivaient les planches anciennes
    (« horizontale 1/5 000, verticale 1/2 500 », soit ×2). `z_origine` place
    le zéro des ordonnées ; les deux sont inscrits dans chaque entité.
    `resultat` permet de fournir un déroulement déjà fait — celui de Therion,
    par `lire_coupe_therion`, ou un premier calcul.

    Rend un dict : `galeries`, `terrain`, `liaisons`, `stations`, `resultat`,
    `depart`, `raison`.
    """
    exageration = float(exageration or 1.0)
    z_origine = float(z_origine or 0.0)

    def y(z):
        return (float(z) - z_origine) * exageration

    def dire(texte):
        if journal is not None:
            journal(texte)

    if resultat is None:
        resultat = cs.abscisse_developpee(reseau, depart=depart)
    if resultat["depart"] is None:
        raise QgsProcessingException(
            "Aucune visée à dérouler : toutes ont été écartées (antennes, "
            "visées de surface) ou la couche est vide.")
    nom_depart = reseau["stations"][resultat["depart"]]["nom"]
    dire("Départ : %s (%s)." % (nom_depart, resultat["raison_depart"]))
    if len(resultat["morceaux"]) > 1:
        dire("⚠ Le réseau est en %d morceaux sans visée commune ; ils sont "
             "dessinés côte à côte : %s."
             % (len(resultat["morceaux"]), " ; ".join(
                 "départ %s (%d stations)" % (m[0], m[2])
                 for m in resultat["morceaux"][:6])))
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
        f.setGeometry(_ligne_coupe([(a["x"], y(a["z"])), (b["x"], y(b["z"]))]))
        f.setAttributes([
            int(seg["visee"]), int(seg["brin"]), a["nom"], b["nom"],
            ",".join(sorted(seg["drapeaux"])),
            round(math.hypot(longueur, denivele), 3), round(denivele, 3),
            round(math.degrees(math.atan2(denivele, longueur)), 2)
            if longueur or denivele else 0.0,
            exageration, z_origine,
        ])
        galeries.append(f)

    # ── liaisons ────────────────────────────────────────────────────
    champs_l = champs_liaison()
    liaisons = []
    for rupture in resultat["ruptures"]:
        a, b = (resultat["instances"][k] for k in rupture["instances"])
        f = QgsFeature(champs_l)
        f.setGeometry(_ligne_coupe([(a["x"], y(a["z"])), (b["x"], y(b["z"]))]))
        f.setAttributes([rupture["nom"], exageration, z_origine])
        liaisons.append(f)

    # ── terrain ─────────────────────────────────────────────────────
    champs_t = champs_terrain()
    terrain = []
    profils = []
    if altitude is not None:
        profils = cs.profil_bande(resultat, altitude, rayon=rayon,
                                  n=n_couronne)
        # une chaîne à la fois : le profil saute ainsi les stations hors MNT
        # sans décaler les suivantes
        for trajet, chaines in zip(("principal", "autre"),
                                   cs.trajets(resultat)):
            for chaine in chaines:
                for points in cs.profil_bande(resultat, altitude, rayon=rayon,
                                              n=n_couronne, chaines=[chaine]):
                    if len(points) < 2:
                        continue
                    brin = min(resultat["instances"][k]["brin"]
                               for k in chaine[1:])
                    for niveau, rang in (("min", 1), ("mediane", 2),
                                         ("max", 3)):
                        f = QgsFeature(champs_t)
                        f.setGeometry(_ligne_coupe([(p[0], y(p[rang]))
                                                    for p in points]))
                        f.setAttributes([int(brin), niveau, float(rayon),
                                         exageration, z_origine, trajet])
                        terrain.append(f)
        _controler_entrees(reseau, altitude, rayon, dire)
        if profils:
            epaisseurs = [e for points in cs.epaisseurs(profils)
                          for _, e, _ in points]
            if epaisseurs:
                dire("Épaisseur de roche au-dessus des stations : de %.1f à "
                     "%.1f m (sol médian dans un rayon de %g m)."
                     % (min(epaisseurs), max(epaisseurs), rayon))
    else:
        dire("Pas de MNT fourni : la coupe sort sans profil de terrain.")

    # ── stations, en coordonnées réelles ────────────────────────────
    if altitude is not None and not profils:
        dire("⚠ Aucune station ne tombe sur le MNT : vérifiez son emprise et "
             "les systèmes de coordonnées.")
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
            None if relief is None else round(relief, 2), None,
            round(inst["z"] - z_origine, 3),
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
             exageration=1.0, z_origine=0.0, journal=None):
    """Projette le réseau sur une trace, brisée si besoin.

    `trace` est la liste des sommets `(x, y)` de la polyligne, dans le CRS des
    visées. Les visées qui sortent du couloir sont coupées, pas étirées, et
    l'écart au plan reste disponible pour juger du raccourcissement.
    """
    from . import coupe_geol_core as cg

    exageration = float(exageration or 1.0)
    z_origine = float(z_origine or 0.0)

    def y(z):
        return (float(z) - z_origine) * exageration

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
            f.setGeometry(_ligne_coupe([(p[0], y(p[1])) for p in morceau]))
            f.setAttributes([
                int(rang), 0, a["nom"], b["nom"],
                ",".join(sorted(visee["drapeaux"])),
                round(math.hypot(longueur, denivele), 3), round(denivele, 3),
                round(math.degrees(math.atan2(denivele, longueur)), 2)
                if longueur or denivele else 0.0,
                exageration, z_origine,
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
            (x, y_), _azimut = cg.point_at_distance(trace, s)
            z_sol = altitude(x, y_)
            if z_sol is not None:
                points.append((s, y(z_sol)))
        if len(points) >= 2:
            f = QgsFeature(champs_t)
            f.setGeometry(_ligne_coupe(points))
            f.setAttributes([0, "mediane", 0.0, exageration, z_origine,
                             "principal"])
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
            None, None, round(abs(report["ecart"]), 2),
            round(st["z"] - z_origine, 3), "non",
        ])
        stations.append(f)

    return dict(galeries=galeries, terrain=terrain, liaisons=[],
                stations=stations, resultat=None, profils=[],
                depart=None, raison="projection")


# ═══════════════════════════════════════════════════════════════════════
#   5) COUPES DESSINÉES PAR THERION
# ═══════════════════════════════════════════════════════════════════════

def _champ(couche, *noms):
    presents = {c.name().upper(): c.name() for c in couche.fields()}
    return next((presents[n] for n in noms if n in presents), None)


def stations_du_dessin(points):
    """Stations d'un `points2d` : `[(nom, survey, x, y, altitude ou None)]`.

    Sans dessin, Therion écrit la polygonale et met le nom dans `_NAME` ; avec
    des scraps il le met dans `_STNAME`, et l'altitude réelle dans la mesure M.
    """
    type_ = _champ(points, "_TYPE")
    nom = _champ(points, "_STNAME")
    survey = _champ(points, "_STSURVEY")
    simple = _champ(points, "_NAME")
    sortie = []
    for f in points.getFeatures():
        if type_ and _texte(f[type_]) != "station":
            continue
        n = (_texte(f[nom]) if nom else "") or \
            (_texte(f[simple]) if simple else "")
        g = f.geometry()
        if g is None or g.isEmpty():
            continue
        v = next(g.vertices())
        m = v.m() if v.isMeasure() and not math.isnan(v.m()) else 0.0
        sortie.append((n.split("@")[0], _texte(f[survey]) if survey else "",
                       v.x(), v.y(), m if abs(m) > 1e-9 else None))
    return sortie


def recalage_dessin(points, projection="extended", stations=None):
    """Translation `(dx, dy)` qui rend au dessin ses vraies coordonnées.

    Sans scrap, l'ordonnée d'une coupe exportée est l'altitude. **Avec** des
    scraps, Therion y ajoute un décalage qui mêle la coordonnée nord et
    l'altitude maximale (`rshift_y` dans `thdb2d.cxx`) : on lit alors 6 479 067
    au lieu de 1 768 m. L'altitude réelle est écrite à côté, dans la mesure M
    des stations ; il suffit d'en tirer l'écart, constant pour tout le dessin.

    Pour une coupe projetée, l'abscisse est décalée elle aussi : `stations`
    (la couche `stations3d`) permet de la recaler sur `x = cos a·E − sin a·N`.
    """
    from .therion_core import angle_projection
    dessin = stations_du_dessin(points)
    ecarts = sorted(y - m for _n, _s, _x, y, m in dessin if m is not None)
    dy = -ecarts[len(ecarts) // 2] if ecarts else 0.0
    dx = 0.0
    angle = angle_projection(projection)
    if angle is not None and stations is not None:
        places = {}
        nom_c = trouver_champ(stations, CHAMPS_NOM)
        for f in stations.getFeatures():
            v = next(f.geometry().vertices())
            places.setdefault(_texte(f[nom_c]), []).append(
                (cs.projection_absolue(v.x(), v.y(), angle)[0], v.z()))
        ecarts = []
        for nom, _s, x, y, _m in dessin:
            for xa, z in places.get(nom, ()):
                if abs(z - (y + dy)) < 0.06:
                    ecarts.append(xa - x)
        ecarts.sort()
        dx = ecarts[len(ecarts) // 2] if ecarts else 0.0
    return dx, dy


def _mediane(valeurs):
    valeurs = sorted(valeurs)
    return valeurs[len(valeurs) // 2] if valeurs else None


def _signaler_superposition(reseau, journal):
    morceaux = cs.composantes(reseau)
    if journal is not None and len(morceaux) > 1:
        journal("⚠ %d cavités ou morceaux sans lien entre eux : Therion les "
                "dessine l'un sur l'autre dans une coupe développée. Pour une "
                "coupe lisible, choisissez-en un dans « Dessiner », ou partez "
                "de son propre thconfig." % len(morceaux))


def _rendre_les_noms(reseau, stations, candidats, dz):
    """Remet `1.1` et `1.10` là où le shapefile dit deux fois `1.100000`.

    Le fond XVI a les vrais noms ; l'altitude dit de quelle station il s'agit.
    Dans le doute, le nom converti reste.
    """
    vrais = {}
    for n, _x, y in stations:
        proches = [st for st in candidats(n) if abs(st["z"] - y - dz) < 0.1]
        if len(proches) == 1 and cs.nom_abime(proches[0]["nom"]):
            vrais.setdefault(proches[0]["id"], set()).add(n.split("@")[0])
    for identifiant, noms in vrais.items():
        if len(noms) != 1:
            continue
        st = reseau["stations"][identifiant]
        ancien = st["nom"]
        nouveau = noms.copy().pop() + "".join(ancien.partition("@")[1:])
        if nouveau in reseau["noms"]:
            continue
        if reseau["noms"].get(ancien) == identifiant:
            del reseau["noms"][ancien]
        st["nom"] = nouveau
        st["alias"] = [nouveau] + list(st.get("alias") or [ancien])
        reseau["noms"][nouveau] = identifiant


def lire_coupe_xvi(reseau, chemin, points=None, journal=None):
    """Déroulement complet de Therion, depuis le fond XVI de sa coupe.

    Le XVI est calé sur les altitudes du réseau par le nom des stations, puis,
    si `points` (la couche `points2d` de la coupe) est donnée, sur l'abscisse
    du dessin. Un XVI plus vieux que le modèle 3D se trahit par des altitudes
    qui ne tombent plus juste : le journal le dit.
    """
    from .therion_core import lire_texte
    try:
        segments, stations = cs.lire_xvi(lire_texte(chemin)[0])
    except ValueError as e:
        raise QgsProcessingException(str(e))
    places = {}
    for st in reseau["stations"].values():
        for nom in st.get("alias") or [st["nom"]]:
            places.setdefault(cs.nom_exporte(nom.split("@")[0]),
                              []).append(st)
    un_survey = not any("@" in n for n in reseau["noms"])

    def candidats(nom):
        court, _a, survey = nom.partition("@")
        court = cs.nom_exporte(court)
        trouves = places.get(court, [])
        if un_survey or not survey:
            return trouves
        complet = "%s@%s" % (court, survey.split(".")[0])
        return [st for st in trouves
                if complet in (st.get("alias") or [st["nom"]])]

    dz = _mediane([c[0]["z"] - y for n, _x, y in stations
                   for c in [candidats(n)] if len(c) == 1])
    if dz is None:
        raise QgsProcessingException(
            "Le fond XVI et la couche de visées n'ont aucune station en "
            "commun : ils ne viennent pas du même projet.")
    ecarts = [abs(c[0]["z"] - y - dz) for n, _x, y in stations
              for c in [candidats(n)] if len(c) == 1]
    if journal is not None and _mediane(ecarts) > 0.2:
        journal("⚠ Les altitudes du fond XVI ne correspondent pas à celles des "
                "visées (%.1f m d'écart médian) : recompilez le projet."
                % _mediane(ecarts))
    _rendre_les_noms(reseau, stations, candidats, dz)
    dx = None
    if points is not None:
        recale = recalage_dessin(points)[1]
        dessin = {}
        for n, _s, x, y, _m in stations_du_dessin(points):
            dessin.setdefault((cs.nom_exporte(n), round(y + recale, 1)),
                              []).append(x)
        dx = _mediane([dessin[k][0] - x for n, x, y in stations
                       for k in [(cs.nom_exporte(n.split("@")[0]),
                                  round(y + dz, 1))]
                       if len(dessin.get(k, ())) == 1])
    if dx is None:                          # l'entrée à zéro, sinon la gauche
        entrees = [-x for n, x, _y in stations
                   for st in candidats(n) if "ent" in st["drapeaux"]]
        dx = entrees[0] if entrees else -min(x for _n, x, _y in stations)
    segments = [((xa + dx, ya + dz), (xb + dx, yb + dz))
                for (xa, ya), (xb, yb) in segments]
    noms = [(n.split("@")[0], x + dx, y + dz) for n, x, y in stations]
    resultat = cs.coupe_depuis_therion(reseau, segments, noms, tolerance=0.1)
    if not resultat["attendues"]:
        raise QgsProcessingException(
            "Il n'y a pas de coupe à tracer : ce relevé n'a aucune visée de "
            "cheminement, seulement des antennes ou une station.")
    if not resultat["rapprochees"]:
        raise QgsProcessingException(
            "Aucune visée du fond XVI ne correspond à la couche de visées. "
            "Il faut le XVI de la coupe développée, pas celui du plan.")
    if journal is not None:
        journal("Coupe développée de Therion, reprise du fond XVI : %d "
                "visée(s) sur %d, avec son départ et ses « extend »."
                % (resultat["rapprochees"], resultat["attendues"]))
    _signaler_superposition(reseau, journal)
    return resultat


def lire_coupe_therion(reseau, lignes, points=None, journal=None, dy=None):
    """Déroulement de Therion, depuis `lines2d` et `points2d` de sa coupe.

    Voir `coupe_speleo_core.coupe_depuis_therion`. Lève une erreur claire si
    les couches ne sont pas celles d'une coupe de ce réseau.
    """
    if dy is None:
        dy = recalage_dessin(points)[1] if points is not None else 0.0
    type_ = _champ(lignes, "_TYPE")
    segments = []
    for f in lignes.getFeatures():
        if type_ and _texte(f[type_]) != "centerline":
            continue
        g = f.geometry()
        if g is None or g.isEmpty():
            continue
        v = list(g.vertices())
        segments.append(((v[0].x(), v[0].y() + dy), (v[-1].x(), v[-1].y() + dy)))
    if not segments:
        raise QgsProcessingException(
            "La coupe Therion ne contient pas de polygonale : il faut la "
            "couche lines2d d'un « export map -projection extended -fmt "
            "esri ».")
    noms = [(n, x, y + dy) for n, _s, x, y, _m in stations_du_dessin(points)
            if n] if points is not None else []
    resultat = cs.coupe_depuis_therion(reseau, segments, noms)
    trouvees, attendues = resultat["rapprochees"], resultat["attendues"]
    if not trouvees:
        raise QgsProcessingException(
            "Aucune visée de la coupe Therion ne correspond à la couche de "
            "visées : elles ne viennent pas du même projet, ou la coupe n'est "
            "pas une coupe développée.")
    if journal is not None:
        journal("Coupe développée de Therion : %d visée(s) sur %d reprises "
                "avec son départ et ses « extend »." % (trouvees, attendues))
        if trouvees < attendues:
            journal("⚠ %d visée(s) ne figurent pas dans la coupe de Therion. "
                    "Quand il y a des scraps, il n'exporte que les stations "
                    "dessinées : ajoutez le fond XVI de la coupe pour avoir "
                    "toute la polygonale." % (attendues - trouvees))
    _signaler_superposition(reseau, journal)
    return resultat


def projetee_therion(reseau, azimut, altitude=None, pas=5.0, exageration=1.0,
                     z_origine=0.0, journal=None):
    """Coupe projetée selon une direction de visée, dans le repère de Therion.

    L'abscisse est `x = cos a·E − sin a·N`, celle d'un `export map -projection
    [elevation a] -fmt esri` recalé : les deux se superposent. Le terrain est
    une **bande** : pour chaque abscisse, le MNT est lu sur toute la
    profondeur qu'occupe la cavité, et l'on garde minimum, médiane et maximum.
    """
    exageration = float(exageration or 1.0)
    z_origine = float(z_origine or 0.0)

    def y(z):
        return (float(z) - z_origine) * exageration

    places = {i: cs.projection_absolue(st["x"], st["y"], azimut)
              for i, st in reseau["stations"].items()}
    champs_g, champs_t, champs_s = (champs_galerie(), champs_terrain(),
                                    champs_station())
    galeries, utiles = [], set()
    for rang, v in enumerate(reseau["visees"]):
        if set(v["drapeaux"]) & set(cs.VISEES_ECARTEES):
            continue
        a, b = reseau["stations"][v["de"]], reseau["stations"][v["vers"]]
        utiles |= {v["de"], v["vers"]}
        longueur = cs.longueur_horizontale(reseau, v)
        denivele = b["z"] - a["z"]
        f = QgsFeature(champs_g)
        f.setGeometry(_ligne_coupe([(places[v["de"]][0], y(a["z"])),
                                    (places[v["vers"]][0], y(b["z"]))]))
        f.setAttributes([
            int(rang), 0, a["nom"], b["nom"], ",".join(sorted(v["drapeaux"])),
            round(math.hypot(longueur, denivele), 3), round(denivele, 3),
            round(math.degrees(math.atan2(denivele, longueur)), 2)
            if longueur or denivele else 0.0, exageration, z_origine])
        galeries.append(f)
    if not utiles:
        raise QgsProcessingException("Aucune visée à projeter.")

    terrain = []
    xs = [places[i][0] for i in utiles]
    ps = [places[i][1] for i in utiles]
    if altitude is not None:
        marge = 0.05 * max(max(xs) - min(xs), 1.0)
        x0, x1 = min(xs) - marge, max(xs) + marge
        n_x = min(2000, max(2, int((x1 - x0) / max(pas, 0.1)) + 1))
        n_p = min(200, max(1, int((max(ps) - min(ps)) / max(pas, 0.1)) + 1))
        niveaux = {"min": [], "mediane": [], "max": []}
        for k in range(n_x):
            x = x0 + (x1 - x0) * k / (n_x - 1)
            valeurs = []
            for q in range(n_p):
                p = (min(ps) + (max(ps) - min(ps)) * (q + 0.5) / n_p)
                v = altitude(*cs.position_absolue(x, p, azimut))
                if v is not None:
                    valeurs.append(v)
            if valeurs:
                valeurs.sort()
                niveaux["min"].append((x, y(valeurs[0])))
                niveaux["mediane"].append((x, y(valeurs[len(valeurs) // 2])))
                niveaux["max"].append((x, y(valeurs[-1])))
        for niveau, points in niveaux.items():
            if len(points) >= 2:
                f = QgsFeature(champs_t)
                f.setGeometry(_ligne_coupe(points))
                f.setAttributes([0, niveau, round(0.5 * (max(ps) - min(ps)), 1),
                                 exageration, z_origine, "principal"])
                terrain.append(f)

    milieu = 0.5 * (min(ps) + max(ps))
    stations = []
    for i in sorted(utiles):
        st = reseau["stations"][i]
        sol = altitude(st["x"], st["y"]) if altitude is not None else None
        f = QgsFeature(champs_s)
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(st["x"], st["y"])))
        f.setAttributes([
            st["nom"], round(places[i][0], 3), round(st["z"], 3), 0, 1,
            ",".join(sorted(st["drapeaux"])),
            None if sol is None else round(sol, 2),
            None if sol is None else round(sol - st["z"], 2), None, None,
            round(places[i][1] - milieu, 2), round(st["z"] - z_origine, 3),
            "non"])
        stations.append(f)
    if journal is not None:
        journal("Projection à %.1f° (direction de visée) : %d visée(s), "
                "cavité profonde de %.0f m dans cette direction."
                % (azimut, len(galeries), max(ps) - min(ps)))
    return dict(galeries=galeries, terrain=terrain, liaisons=[],
                stations=stations, resultat=None, profils=[], depart=None,
                raison="projection")
