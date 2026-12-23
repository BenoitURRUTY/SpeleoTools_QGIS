# -*- coding: utf-8 -*-
"""
SpeleoTools — réorienter un dessin : liaison QGIS.

Tourne et retourne un jeu de couches — un plan de cavité, une coupe, n'importe
quel dessin — autour d'un centre commun, et écrit le tout dans un GeoPackage.

Le calcul est dans `coupe_speleo_core` (rotation, miroir, angle d'alignement),
sans QGIS, pour rester testable seul ; ce fichier ne fait que l'appliquer aux
géométries et écrire les couches.

Deux partis pris, pour que le dessin ne mente pas :

* toutes les couches tournent **ensemble**, autour du même centre — sans quoi
  un plan et ses étiquettes se désolidarisent ;
* la sortie est **sans système de coordonnées**. Un dessin tourné n'est plus
  géoréférencé : les longueurs et les surfaces restent justes, mais plus rien
  ne se superpose à une carte. Mieux vaut une couche sans CRS qu'une couche
  qui prétend en avoir un.
"""

import math

from qgis.PyQt.QtGui import QTransform
from qgis.core import (
    QgsCoordinateReferenceSystem, QgsCoordinateTransformContext, QgsFeature,
    QgsFeatureSink, QgsField, QgsFields, QgsGeometry, QgsPointXY, QgsProcessingException,
    QgsVectorFileWriter, QgsWkbTypes,
)

from . import coupe_speleo_core as cs
from .speleo_compat import TYPE_DOUBLE, TYPE_STRING, field as _field


CHAMPS_AJOUTES = [
    ("rot_deg", TYPE_DOUBLE, 0), ("miroir", TYPE_STRING, 12),
    ("centre_x", TYPE_DOUBLE, 0), ("centre_y", TYPE_DOUBLE, 0),
]


def matrice(angle=0.0, centre=(0.0, 0.0), miroir=None):
    """Transformation affine équivalente à `coupe_speleo_core.transformer`.

    Qt compose ses transformations dans un ordre qui se discute ; on écrit
    donc la matrice à la main, à partir de la formule déjà éprouvée par les
    tests du cœur, plutôt que d'enchaîner des `translate().rotate()` dont
    l'ordre se vérifie mal.

    Un point (x, y) devient (m11·x + m21·y + dx, m12·x + m22·y + dy).
    """
    cx, cy = float(centre[0]), float(centre[1])
    a = math.radians(float(angle))
    cosa, sina = math.cos(a), math.sin(a)
    sx = -1.0 if miroir == "horizontal" else 1.0
    sy = -1.0 if miroir == "vertical" else 1.0
    m11, m21 = sx * cosa, sy * sina
    m12, m22 = -sx * sina, sy * cosa
    dx = cx - m11 * cx - m21 * cy
    dy = cy - m12 * cx - m22 * cy
    return QTransform(m11, m12, m21, m22, dx, dy)


def champs_avec_reperes(champs):
    """Champs de la couche, plus ceux qui disent comment elle a tourné."""
    sortie = QgsFields()
    noms = set()
    for champ in champs:
        if champ.name().lower() == "fid":
            continue            # clé du GeoPackage : elle sera refaite
        sortie.append(champ)
        noms.add(champ.name().lower())
    for nom, type_, longueur in CHAMPS_AJOUTES:
        if nom not in noms:
            sortie.append(_field(nom, type_, longueur))
    return sortie


def cumuler(angle, miroir, angle_avant, miroir_avant):
    """Rotation et miroir équivalents à deux passages de suite.

    Un miroir inverse le sens des rotations déjà faites ; deux miroirs
    identiques s'annulent, un horizontal et un vertical font un demi-tour.
    """
    total = float(angle) + (-1.0 if miroir else 1.0) * float(angle_avant or 0)
    miroirs = [m for m in (miroir, miroir_avant) if m]
    if len(miroirs) == 2:
        if miroirs[0] != miroirs[1]:
            total += 180.0
        return total % 360.0, None
    return total % 360.0, (miroirs[0] if miroirs else None)


def _ecrire(couche_nom, champs, type_geom, entites, chemin, premier):
    """Écrit une couche dans le GeoPackage, sans système de coordonnées."""
    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = "GPKG"
    options.layerName = couche_nom
    options.fileEncoding = "UTF-8"
    options.actionOnExistingFile = (
        QgsVectorFileWriter.CreateOrOverwriteFile if premier
        else QgsVectorFileWriter.CreateOrOverwriteLayer)
    ecrivain = QgsVectorFileWriter.create(
        chemin, champs, type_geom, QgsCoordinateReferenceSystem(),
        QgsCoordinateTransformContext(), options)
    if ecrivain.hasError() != QgsVectorFileWriter.NoError:
        raise QgsProcessingException(
            "Écriture impossible dans « %s » : %s"
            % (chemin, ecrivain.errorMessage()))
    refusees = sum(not ecrivain.addFeature(e, QgsFeatureSink.FastInsert)
                   for e in entites)
    motif = ecrivain.errorMessage()
    del ecrivain
    if refusees:
        raise QgsProcessingException(
            "« %s » : %d entité(s) sur %d refusée(s) à l'écriture. %s"
            % (couche_nom, refusees, len(entites), motif))


def fleche_nord(angle, emprise_tournee, part=0.08):
    """Segment qui montre où est passé le nord, et son azimut.

    Le dessin tourne, pas le monde : après une rotation horaire de `r`, le
    nord pointe à l'azimut `r` sur la feuille. La flèche part du coin haut
    droit du dessin et mesure quelques pour cent de sa diagonale.
    """
    azimut = cs.nord_apres_rotation(angle)
    a = math.radians(azimut)
    longueur = part * math.hypot(emprise_tournee.width(),
                                 emprise_tournee.height())
    if longueur <= 0:
        longueur = 1.0
    x = emprise_tournee.xMaximum()
    y = emprise_tournee.yMaximum()
    return ([(x, y), (x + longueur * math.sin(a), y + longueur * math.cos(a))],
            azimut)


def marquer_sans_georeference(chemin):
    """Déclare les couches du GeoPackage en système cartésien indéfini.

    Sans système de coordonnées, GDAL écrit `srs_id = 0`, qui veut dire
    « géographique indéfini » : QGIS croit alors lire des degrés, et ses
    mesures de distance passent par un calcul ellipsoïdal. On force donc
    `srs_id = -1`, « Undefined Cartesian SRS », déjà présent dans tout
    GeoPackage. Le dessin reste sans géoréférencement, mais il est au moins
    déclaré plan — ce qu'il est.
    """
    try:
        from osgeo import ogr
    except ImportError:                     # pragma: no cover - secours
        return False
    jeu = ogr.Open(chemin, 1)
    if jeu is None:
        return False
    jeu.ExecuteSQL("UPDATE gpkg_contents SET srs_id = -1")
    jeu.ExecuteSQL("UPDATE gpkg_geometry_columns SET srs_id = -1")
    jeu = None
    return True


def reorienter(couches, chemin, angle=0.0, centre=(0.0, 0.0), miroir=None,
               flecher_nord=True, emprise=None, journal=None, annule=None):
    """Tourne toutes les couches ensemble et écrit le GeoPackage.

    Rend la liste des noms de couches écrites.
    """
    def dire(texte):
        if journal is not None:
            journal(texte)

    transformation = matrice(angle, centre, miroir)
    ecrites = []
    premier = True
    x_min = y_min = float("inf")
    x_max = y_max = float("-inf")

    for couche in couches:
        if annule is not None and annule():
            raise QgsProcessingException("Traitement annulé.")
        champs = champs_avec_reperes(couche.fields())
        entites = []
        ignorees = 0
        origines = [couche.fields().indexOf(c.name()) for c in champs]
        i_rot = couche.fields().indexOf("rot_deg")
        i_mir = couche.fields().indexOf("miroir")
        for source in couche.getFeatures():
            geom = QgsGeometry(source.geometry())
            if geom is None or geom.isEmpty():
                ignorees += 1
                continue
            geom.transform(transformation)
            boite = geom.boundingBox()
            x_min = min(x_min, boite.xMinimum())
            y_min = min(y_min, boite.yMinimum())
            x_max = max(x_max, boite.xMaximum())
            y_max = max(y_max, boite.yMaximum())
            f = QgsFeature(champs)
            f.setGeometry(geom)
            avant = source.attributes()
            f.setAttributes([avant[i] if i >= 0 else None for i in origines])
            r0, m0 = 0.0, None
            if i_rot >= 0:              # dessin déjà tourné : on cumule
                try:
                    r0 = float(avant[i_rot])
                except (TypeError, ValueError):
                    r0 = 0.0
                m0 = (str(avant[i_mir]) if i_mir >= 0 else "") or None
                m0 = m0 if m0 in ("horizontal", "vertical") else None
            total, retourne = cumuler(angle, miroir, r0, m0)
            f["rot_deg"] = round(total, 4)
            f["miroir"] = retourne or ""
            f["centre_x"] = round(float(centre[0]), 3)
            f["centre_y"] = round(float(centre[1]), 3)
            entites.append(f)
        nom = base = couche.name().replace(" ", "_") or "couche"
        n = 2
        while nom.lower() in {e.lower() for e in ecrites} or (
                flecher_nord and nom.lower() == "nord"):
            nom, n = "%s_%d" % (base, n), n + 1
        _ecrire(nom, champs, couche.wkbType(), entites, chemin, premier)
        premier = False
        ecrites.append(nom)
        dire("« %s » : %d entité(s) réorientée(s)%s."
             % (couche.name(), len(entites),
                "" if not ignorees else ", %d sans géométrie" % ignorees))

    if flecher_nord and ecrites:
        from qgis.core import QgsRectangle
        tournee = QgsRectangle(x_min, y_min, x_max, y_max)
        points, azimut = fleche_nord(angle, tournee)
        champs = QgsFields()
        champs.append(_field("azimut_deg", TYPE_DOUBLE, 0))
        champs.append(_field("rot_deg", TYPE_DOUBLE, 0))
        f = QgsFeature(champs)
        f.setGeometry(QgsGeometry.fromPolylineXY(
            [QgsPointXY(x, y) for x, y in points]))
        f.setAttributes([round(azimut, 2), round(float(angle), 4)])
        _ecrire("nord", champs, QgsWkbTypes.LineString, [f], chemin, False)
        ecrites.append("nord")
        dire("Flèche de nord : azimut %.1f° sur la feuille." % azimut)

    if ecrites:
        marquer_sans_georeference(chemin)
    return ecrites
