# -*- coding: utf-8 -*-
"""
SpeleoTools — prospection karstique : liaison QGIS.

Enveloppe `karst_core` : lecture du MNT, vectorisation des résultats, écriture
des couches. Tout le calcul est dans le cœur, sans QGIS, pour rester testable
seul ; ce fichier ne fait que traduire.

Sorties :
  * candidats  — un point par cuvette, au point bas, avec ses mesures, son
                 type, sa note de prospection et le détail de cette note ;
  * emprises   — le contour exact de chaque cuvette ;
  * bassins    — le bassin d'alimentation effectif des cuvettes qui drainent
                 assez pour mériter le nom de perte.
"""

import os

import numpy as np

from qgis.core import (
    QgsCoordinateReferenceSystem, QgsFeature, QgsFields, QgsGeometry,
    QgsPointXY, QgsProcessingException,
)

from . import karst_core as kc
from .speleo_compat import TYPE_DOUBLE, TYPE_INT, TYPE_STRING, field as _field


CHAMPS = [
    ("id", TYPE_INT, 0), ("type", TYPE_STRING, 20), ("perte", TYPE_STRING, 3),
    ("note", TYPE_DOUBLE, 0), ("raisons", TYPE_STRING, 254),
    ("profondeur_max_m", TYPE_DOUBLE, 0), ("profondeur_moy_m", TYPE_DOUBLE, 0),
    ("surface_m2", TYPE_DOUBLE, 0), ("perimetre_m", TYPE_DOUBLE, 0),
    ("diametre_m", TYPE_DOUBLE, 0), ("volume_m3", TYPE_DOUBLE, 0),
    ("rapport_pd", TYPE_DOUBLE, 0), ("circularite", TYPE_DOUBLE, 0),
    ("allongement", TYPE_DOUBLE, 0), ("azimut_axe", TYPE_DOUBLE, 0),
    ("pente_interne", TYPE_DOUBLE, 0), ("alt_fond_m", TYPE_DOUBLE, 0),
    ("alt_deversoir_m", TYPE_DOUBLE, 0), ("bv_effectif_m2", TYPE_DOUBLE, 0),
    ("bv_topo_m2", TYPE_DOUBLE, 0), ("n_pixels", TYPE_INT, 0),
    ("inclinaison", TYPE_DOUBLE, 0),
    ("profil", TYPE_STRING, 80), ("profil_version", TYPE_STRING, 20),
]


def champs():
    f = QgsFields()
    for nom, type_, longueur in CHAMPS:
        f.append(_field(nom, type_, longueur))
    return f


def champs_bassin():
    f = QgsFields()
    for nom, type_, longueur in (("id", TYPE_INT, 0), ("type", TYPE_STRING, 20),
                                 ("surface_m2", TYPE_DOUBLE, 0),
                                 ("note", TYPE_DOUBLE, 0)):
        f.append(_field(nom, type_, longueur))
    return f


# ═══════════════════════════════════════════════════════════════════════
#   Lecture du MNT
# ═══════════════════════════════════════════════════════════════════════

def lire_mnt(couche):
    """Lit un raster QGIS en tableau numpy, avec sa géoréférence.

    Passe par GDAL sur la source du fichier : c'est le chemin le plus direct
    et le seul qui reste raisonnable sur une dalle d'un million de cellules.
    Une source qui n'est pas un fichier (flux, mémoire) est refusée avec un
    message explicite plutôt qu'avec une lecture silencieusement tronquée.
    """
    from osgeo import gdal

    source = couche.source().split("|")[0]
    jeu = gdal.Open(source)
    if jeu is None:
        raise QgsProcessingException(
            "MNT illisible par GDAL : « %s ». Utilisez un fichier "
            "(GeoTIFF, VRT…) plutôt qu'une couche en mémoire ou un flux."
            % source)
    bande = jeu.GetRasterBand(1)
    tableau = bande.ReadAsArray().astype(float)
    nodata = bande.GetNoDataValue()
    if nodata is not None:
        tableau[tableau == nodata] = np.nan
    gt = jeu.GetGeoTransform()
    projection = jeu.GetProjection()
    jeu = None

    taille_x, taille_y = abs(gt[1]), abs(gt[5])
    if abs(taille_x - taille_y) > 1e-6 * max(taille_x, taille_y):
        raise QgsProcessingException(
            "Pixels non carrés (%.3f × %.3f m) : ré-échantillonnez le MNT."
            % (taille_x, taille_y))
    return tableau, gt, projection, taille_x


def verifier_crs(couche, taille_pixel):
    """Refuse un MNT en coordonnées géographiques.

    En degrés, la « taille de pixel » ne vaut pas la même longueur selon la
    latitude et selon la direction : toutes les surfaces, pentes et distances
    qui suivent seraient fausses, sans que rien ne le signale.
    """
    crs = couche.crs()
    if crs.isValid() and crs.isGeographic():
        raise QgsProcessingException(
            "Le MNT est en coordonnées géographiques (%s) : la taille de "
            "pixel est en degrés et toutes les mesures seraient fausses. "
            "Reprojetez-le dans un système métrique (Lambert-93, UTM…)."
            % crs.authid())
    if taille_pixel <= 0:
        raise QgsProcessingException("Taille de pixel nulle ou négative.")


def _xy(gt, ligne, colonne):
    """Centre d'un pixel, en coordonnées terrain."""
    x = gt[0] + (colonne + 0.5) * gt[1] + (ligne + 0.5) * gt[2]
    y = gt[3] + (colonne + 0.5) * gt[4] + (ligne + 0.5) * gt[5]
    return x, y


def polygoniser(etiquettes, gt, projection):
    """Contour de chaque étiquette d'un tableau, en géométries QGIS."""
    from osgeo import gdal, ogr, osr

    etiquettes = np.asarray(etiquettes, dtype=np.int32)
    lignes, colonnes = etiquettes.shape
    pilote = gdal.GetDriverByName("MEM")
    jeu = pilote.Create("", colonnes, lignes, 1, gdal.GDT_Int32)
    jeu.SetGeoTransform(gt)
    if projection:
        jeu.SetProjection(projection)
    bande = jeu.GetRasterBand(1)
    bande.WriteArray(etiquettes)
    bande.SetNoDataValue(0)

    pilote_v = ogr.GetDriverByName("Memory")
    source = pilote_v.CreateDataSource("polygones")
    srs = None
    if projection:
        srs = osr.SpatialReference()
        srs.ImportFromWkt(projection)
    couche = source.CreateLayer("polygones", srs=srs, geom_type=ogr.wkbPolygon)
    couche.CreateField(ogr.FieldDefn("etiquette", ogr.OFTInteger))
    gdal.Polygonize(bande, bande.GetMaskBand(), couche, 0, [])

    geometries = {}
    for entite in couche:
        etiquette = int(entite.GetField("etiquette"))
        if etiquette <= 0:
            continue
        geom = QgsGeometry()
        geom.fromWkb(bytes(entite.GetGeometryRef().ExportToWkb()))
        if etiquette in geometries:
            geometries[etiquette] = geometries[etiquette].combine(geom)
        else:
            geometries[etiquette] = geom
    jeu = None
    source = None
    return geometries


# ═══════════════════════════════════════════════════════════════════════
#   Chaîne complète
# ═══════════════════════════════════════════════════════════════════════

def prospecter(couche_mnt, profil=None, bassins=True, seuil_bv_m2=2000.0,
               journal=None, progression=None, annule=None):
    """Chaîne complète : du MNT aux candidats notés.

    Retourne un dict : mesures, geometries, geometries_bassins, avertissements,
    taille_pixel, gt, projection.
    """
    def dire(texte):
        if journal is not None:
            journal(texte)

    def avancer(part):
        if progression is not None:
            progression(float(part))

    def arrete():
        return bool(annule and annule())

    profil = profil or kc.profil_defaut()
    kc.valider_profil(profil)
    reglages = profil.get("detection", {})

    mnt, gt, projection, taille_pixel = lire_mnt(couche_mnt)
    verifier_crs(couche_mnt, taille_pixel)
    avertissements = kc.domaine_respecte(profil, taille_pixel)
    limite = kc.limite_detection(taille_pixel)
    dire("MNT : %d × %d pixels de %.2f m." % (mnt.shape[1], mnt.shape[0],
                                              taille_pixel))
    dire(limite["texte"])
    for mot in avertissements:
        dire("⚠ " + mot)
    if mnt.size > 40e6:
        dire("⚠ %.0f millions de cellules : le calcul se compte en minutes. "
             "Découpez le MNT si c'est trop long." % (mnt.size / 1e6))

    avancer(0.05)
    dire("Comblement des dépressions…")
    rempli = kc.remplir_depressions(mnt, progression=lambda p: avancer(0.05 + 0.25 * p))
    if arrete():
        return None
    prof = kc.profondeur(mnt, rempli)
    avancer(0.32)

    labels, gardees = kc.depressions(
        prof,
        profondeur_min=float(reglages.get("profondeur_min_m", 1.0)),
        taille_pixel=taille_pixel,
        surface_min_m2=float(reglages.get("surface_min_m2", 0.0)),
        surface_max_m2=reglages.get("surface_max_m2"),
        exclure_bord=bool(reglages.get("exclure_bord", True)),
        trous=np.isnan(mnt))
    dire("Cuvettes retenues : %d (profondeur ≥ %.1f m, surface %.0f à %.0f m²)."
         % (len(gardees), reglages.get("profondeur_min_m", 1.0),
            reglages.get("surface_min_m2", 0.0),
            reglages.get("surface_max_m2", 0.0) or 0.0))
    if not gardees:
        return dict(mesures=[], geometries={}, geometries_bassins={},
                    avertissements=avertissements, taille_pixel=taille_pixel,
                    gt=gt, projection=projection, limite=limite)
    avancer(0.40)

    mesures = kc.mesurer_depressions(labels, gardees, prof, mnt,
                                     taille_pixel=taille_pixel)
    avancer(0.5)
    if arrete():
        return None

    aire_pixel = taille_pixel ** 2
    if bassins:
        dire("Écoulement et bassins d'alimentation…")
        epsilon = float(reglages.get("epsilon_ecoulement", 1e-4))
        rempli_pente = kc.remplir_depressions(mnt, epsilon=epsilon)
        receveurs = kc.directions_d8(rempli_pente, taille_pixel)
        absorbantes = np.where(np.isin(labels, gardees), labels, 0)
        etiquettes_bv = kc.etiqueter_bassins(receveurs, absorbantes, mnt.shape)
        comptes = np.bincount(etiquettes_bv.ravel(),
                              minlength=int(max(gardees)) + 1)
        avancer(0.75)

        # bassin topographique : on ne le calcule que pour les cuvettes qui
        # drainent déjà quelque chose, le parcours amont coûtant cher
        debuts, indices = kc.donneurs(receveurs, mnt.size)
        for mesure in mesures:
            etiquette = mesure["etiquette"]
            mesure["bassin_effectif_m2"] = float(comptes[etiquette] * aire_pixel)
            mesure["bassin_topo_m2"] = None
            if mesure["bassin_effectif_m2"] >= seuil_bv_m2:
                graines = np.where((labels == etiquette).ravel())[0]
                amont = kc.bassin_versant(debuts, indices, graines)
                mesure["bassin_topo_m2"] = float(len(amont) * aire_pixel)
    else:
        etiquettes_bv = None
        for mesure in mesures:
            mesure["bassin_effectif_m2"] = None
            mesure["bassin_topo_m2"] = None
    avancer(0.82)

    for mesure in mesures:
        mesure["type"] = kc.typer(mesure, profil)
        # Une perte n'est pas une forme mais une fonction : c'est une cuvette,
        # de n'importe quelle allure, qui avale un bassin. Les deux attributs
        # restent donc séparés.
        mesure["perte"] = ((mesure.get("bassin_effectif_m2") or 0.0)
                           >= float(seuil_bv_m2))
        mesure["rapport_pd"] = kc.rapport_profondeur_diametre(mesure)
        resultat = kc.noter(mesure, profil)
        mesure["note"] = resultat["note"]
        mesure["raisons"] = kc.raisons_courtes(resultat)
        mesure["detail_note"] = resultat["detail"]
        if mesure["type"] == "falaise":     # gardée, mais en fin de liste
            mesure["note"] *= 0.1
            mesure["raisons"] = (
                "terrain alentour incliné de %.0f° : sans doute une marche de "
                "falaise du MNT, pas un creux" % mesure["inclinaison_deg"])
    mesures.sort(key=lambda m: -m["note"])

    dire("Candidats notés : %d. Types : %s."
         % (len(mesures), ", ".join(
             "%s=%d" % (t, sum(1 for m in mesures if m["type"] == t))
             for t in sorted({m["type"] for m in mesures}))))

    falaises = sum(m["type"] == "falaise" for m in mesures)
    if falaises:
        dire("%d sont des marches de falaise : gardées en fin de classement."
             % falaises)

    geometries = polygoniser(np.where(np.isin(labels, gardees), labels, 0),
                             gt, projection)
    geometries_bassins = {}
    if bassins and etiquettes_bv is not None:
        retenus = [m["etiquette"] for m in mesures
                   if (m.get("bassin_effectif_m2") or 0.0) >= seuil_bv_m2]
        if retenus:
            masque = np.where(np.isin(etiquettes_bv, retenus), etiquettes_bv, 0)
            geometries_bassins = polygoniser(masque, gt, projection)
            dire("Pertes (bassin ≥ %.0f m²) : %d." % (seuil_bv_m2, len(retenus)))
    avancer(1.0)

    return dict(mesures=mesures, geometries=geometries,
                geometries_bassins=geometries_bassins,
                avertissements=avertissements, taille_pixel=taille_pixel,
                gt=gt, projection=projection, limite=limite, labels=labels)


def attributs(mesure, profil):
    """Valeurs des champs, dans l'ordre de CHAMPS."""
    def arrondi(valeur, n=2):
        return None if valeur is None else round(float(valeur), n)

    return [
        int(mesure["etiquette"]), mesure.get("type", ""),
        "oui" if mesure.get("perte") else "non",
        arrondi(mesure.get("note"), 4), mesure.get("raisons", ""),
        arrondi(mesure["profondeur_max_m"]), arrondi(mesure["profondeur_moy_m"]),
        arrondi(mesure["surface_m2"], 1), arrondi(mesure["perimetre_m"], 1),
        arrondi(mesure["diametre_equiv_m"], 1), arrondi(mesure["volume_m3"], 1),
        arrondi(mesure.get("rapport_pd"), 3), arrondi(mesure["circularite"], 3),
        arrondi(mesure["allongement"], 2), arrondi(mesure["azimut_grand_axe"], 1),
        arrondi(mesure["pente_interne_deg"], 1), arrondi(mesure["altitude_fond_m"]),
        arrondi(mesure["altitude_deversoir_m"]),
        arrondi(mesure.get("bassin_effectif_m2"), 1),
        arrondi(mesure.get("bassin_topo_m2"), 1),
        int(mesure["n_pixels"]), arrondi(mesure.get("inclinaison_deg"), 1),
        profil.get("nom", ""),
        str(profil.get("version", "")),
    ]


def entite_point(mesure, profil, gt, fields):
    x, y = _xy(gt, mesure["ligne_fond"], mesure["colonne_fond"])
    f = QgsFeature(fields)
    f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
    f.setAttributes(attributs(mesure, profil))
    return f


def entite_emprise(mesure, profil, geometrie, fields):
    f = QgsFeature(fields)
    f.setGeometry(geometrie)
    f.setAttributes(attributs(mesure, profil))
    return f
