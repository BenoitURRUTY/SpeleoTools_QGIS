# -*- coding: utf-8 -*-
"""
SpeleoTools — prospection sur nuage de points : liaison QGIS.

Enveloppe `karst_nuage` : lecture d'une couche de nuage, découpe en blocs,
écriture des couches et du MNT fin. Tout le calcul est dans le cœur, sans
QGIS, pour rester testable seul ; ce fichier ne fait que traduire.

Lecture
-------
QGIS n'expose pas son index de nuage à Python avant la 3.40, mais il expose
`QgsPointCloudLayerExporter` depuis la 3.26 : on lui demande les points d'une
emprise sous forme de couche mémoire, et on les reprend en tableaux numpy.
C'est le seul chemin disponible partout, et il impose sa contrainte — chaque
point devient une entité le temps de la lecture, donc on travaille par blocs
et on relâche chaque bloc avant le suivant.

Sorties
-------
  * trous     — les ouvertures du semis sol : un polygone par trou, avec sa
                forme, sa lèvre, les échos tombés dedans et ce que la
                classification en dit (toit, eau, pont, pylône) ;
  * minima    — les points du semis plus bas que tous leurs voisins, c'est-à-
                dire les cuvettes plus petites que n'importe quelle maille ;
  * surplombs — les retours situés sous la surface du sol interpolée, seule
                trace d'un porche dans un nuage aéroporté ;
  * MNT fin   — facultatif : le TIN échantillonné à la résolution que la
                densité autorise, **sans combler les trous**.
"""

import math
import os

import numpy as np

from qgis.core import (
    QgsFeature, QgsFields, QgsGeometry, QgsPointXY, QgsProcessingException,
    QgsRectangle,
)

from . import karst_nuage as kn
from .speleo_compat import TYPE_DOUBLE, TYPE_INT, TYPE_STRING, field as _field


CHAMPS_TROU = [
    ("id", TYPE_INT, 0), ("type", TYPE_STRING, 20),
    ("surface_m2", TYPE_DOUBLE, 0), ("diametre_m", TYPE_DOUBLE, 0),
    ("perimetre_m", TYPE_DOUBLE, 0), ("circularite", TYPE_DOUBLE, 0),
    ("z_levre_m", TYPE_DOUBLE, 0), ("denivele_levre_m", TYPE_DOUBLE, 0),
    ("n_echos", TYPE_INT, 0), ("z_echo_min_m", TYPE_DOUBLE, 0),
    ("profondeur_echo_m", TYPE_DOUBLE, 0),
    ("classe_masquante", TYPE_STRING, 80), ("part_masquante", TYPE_DOUBLE, 0),
    ("part_douteuse", TYPE_DOUBLE, 0), ("n_sommets", TYPE_INT, 0),
    ("espacement_m", TYPE_DOUBLE, 0), ("bloc", TYPE_INT, 0),
]

CHAMPS_MINIMUM = [
    ("id", TYPE_INT, 0), ("profondeur_m", TYPE_DOUBLE, 0),
    ("z_m", TYPE_DOUBLE, 0), ("bloc", TYPE_INT, 0),
]

CHAMPS_SURPLOMB = [
    ("id", TYPE_INT, 0), ("sous_le_sol_m", TYPE_DOUBLE, 0),
    ("z_m", TYPE_DOUBLE, 0), ("classe", TYPE_STRING, 80), ("bloc", TYPE_INT, 0),
]


def _champs(definition):
    f = QgsFields()
    for nom, type_, longueur in definition:
        f.append(_field(nom, type_, longueur))
    return f


def champs_trou():
    return _champs(CHAMPS_TROU)


def champs_minimum():
    return _champs(CHAMPS_MINIMUM)


def champs_surplomb():
    return _champs(CHAMPS_SURPLOMB)


# ═══════════════════════════════════════════════════════════════════════
#   1) LECTURE DU NUAGE
# ═══════════════════════════════════════════════════════════════════════

ATTRIBUTS_VOULUS = ("Classification", "Intensity", "GpsTime",
                    "NumberOfReturns")


def attributs_disponibles(couche):
    """Noms des attributs que porte la couche, parmi ceux qui nous servent."""
    presents = {a.name() for a in couche.attributes().attributes()}
    return [nom for nom in ATTRIBUTS_VOULUS if nom in presents]


#: Côté en dessous duquel on renonce à redécouper une lecture trop pleine.
COTE_MINIMAL = 2.0


def lire_points(couche, emprise=None, limite=0, journal=None):
    """Lit **tous** les points d'une emprise, en plusieurs fois s'il le faut.

    `limite` est le nombre de points lus d'un coup, pas un plafond : quand une
    lecture l'atteint, l'emprise est coupée en quatre et relue. Tronquer
    donnerait un semis troué au hasard, donc des candidats faux ou manquants,
    sans que rien ne le montre dans les couches.
    """
    if not limite or _points_attendus(couche, emprise) < int(limite):
        donnees = _lire_une_fois(couche, emprise, limite)
        if not limite or donnees["x"].size < int(limite):
            return donnees
    if emprise is None or emprise.isEmpty():
        # l'emprise déclarée peut être arrondie en deçà des derniers points
        emprise = couche.extent().buffered(1.0)
    if max(emprise.width(), emprise.height()) < COTE_MINIMAL:
        raise QgsProcessingException(
            "Plus de %d points sur %.1f m de côté : augmentez la limite de "
            "points lus d'un coup." % (int(limite), emprise.width()))
    if journal is not None:
        journal("Plus de %d points : l'emprise est relue en quatre parts."
                % int(limite))
    cx, cy = emprise.center().x(), emprise.center().y()
    x0, x1 = emprise.xMinimum(), emprise.xMaximum()
    y0, y1 = emprise.yMinimum(), emprise.yMaximum()
    morceaux = []
    for gauche, droite in ((x0, cx), (cx, x1)):
        for bas, haut in ((y0, cy), (cy, y1)):
            # On lit un peu large, puis on tranche nous-mêmes : un point posé
            # sur la ligne de coupe compte une fois, ni zéro ni deux.
            part = lire_points(
                couche, QgsRectangle(gauche - 0.05, bas - 0.05,
                                     droite + 0.05, haut + 0.05),
                limite, None)
            garde = (part["x"] < cx) if droite == cx else (part["x"] >= cx)
            garde &= (part["y"] < cy) if haut == cy else (part["y"] >= cy)
            garde &= ((part["x"] >= x0) & (part["x"] <= x1)
                      & (part["y"] >= y0) & (part["y"] <= y1))
            morceaux.append({k: None if v is None else v[garde]
                             for k, v in part.items()})
    return {k: None if morceaux[0][k] is None
            else np.concatenate([m[k] for m in morceaux])
            for k in morceaux[0]}


def _points_attendus(couche, emprise):
    """Nombre de points à attendre dans une emprise, à densité moyenne.

    Évite de lire trois millions de points pour découvrir qu'il fallait
    couper : sur une dalle dense, c'était la moitié du temps.
    """
    if emprise is None:
        return couche.pointCount()
    tout = couche.extent()
    commun = tout.intersect(emprise)
    if tout.isEmpty() or commun.isEmpty():
        return 0
    return (couche.pointCount() * commun.width() * commun.height()
            / (tout.width() * tout.height()))


def _lire_une_fois(couche, emprise=None, limite=0):
    """Lit les points d'une emprise en tableaux numpy.

    Rend un dict `x, y, z, classification, intensite, gps, n_retours`, les
    attributs absents valant None. `limite` à 0 ne borne rien.

    L'export mémoire crée une entité par point : c'est le prix du seul chemin
    que PyQGIS offre partout. D'où la lecture par blocs.
    """
    from qgis.core import QgsPointCloudLayerExporter

    exporteur = QgsPointCloudLayerExporter(couche)
    exporteur.setFormat(QgsPointCloudLayerExporter.ExportFormat.Memory)
    attributs = attributs_disponibles(couche)
    if attributs:
        exporteur.setAttributes(attributs)
    else:
        exporteur.setNoAttributes()
    if emprise is not None:
        exporteur.setFilterExtent(emprise)
    if limite:
        exporteur.setPointsLimit(int(limite))
    exporteur.prepareExport()
    exporteur.doExport()
    sortie = exporteur.takeExportedLayer()
    if sortie is None or not sortie.isValid():
        raise QgsProcessingException(
            "Lecture du nuage impossible : %s" % (exporteur.lastError() or
                                                  "cause inconnue"))

    n = sortie.featureCount()
    x = np.empty(n); y = np.empty(n); z = np.empty(n)
    colonnes = {nom: np.zeros(n) for nom in attributs}
    rangs = {nom: sortie.fields().indexOf(nom) for nom in attributs}
    i = 0
    for entite in sortie.getFeatures():
        point = entite.geometry().constGet()
        x[i] = point.x(); y[i] = point.y(); z[i] = point.z()
        valeurs = entite.attributes()
        for nom, rang in rangs.items():
            valeur = valeurs[rang] if rang >= 0 else None
            colonnes[nom][i] = 0.0 if valeur is None else float(valeur)
        i += 1
    if i < n:                               # entités sans géométrie exploitable
        x, y, z = x[:i], y[:i], z[:i]
        colonnes = {k: v[:i] for k, v in colonnes.items()}
    return dict(
        x=x, y=y, z=z,
        classification=colonnes.get("Classification"),
        intensite=colonnes.get("Intensity"),
        gps=colonnes.get("GpsTime"),
        n_retours=colonnes.get("NumberOfReturns"))


def blocs_emprise(emprise, cote=250.0, recouvrement=10.0):
    """Découpe une emprise en blocs carrés qui se recouvrent.

    Rend `[(QgsRectangle lu, QgsRectangle cœur)]`. Un trou n'est retenu que si
    son centre tombe dans le cœur : sans cela, une ouverture à cheval sur deux
    blocs sortirait deux fois, coupée en deux.
    """
    sortie = []
    n_x = max(1, int(math.ceil(emprise.width() / cote)))
    n_y = max(1, int(math.ceil(emprise.height() / cote)))
    for i in range(n_x):
        for j in range(n_y):
            x0 = emprise.xMinimum() + i * cote
            y0 = emprise.yMinimum() + j * cote
            x1 = min(x0 + cote, emprise.xMaximum())
            y1 = min(y0 + cote, emprise.yMaximum())
            coeur = QgsRectangle(x0, y0, x1, y1)
            lu = QgsRectangle(x0 - recouvrement, y0 - recouvrement,
                              x1 + recouvrement, y1 + recouvrement)
            sortie.append((lu, coeur))
    return sortie


# ═══════════════════════════════════════════════════════════════════════
#   2) GÉOMÉTRIES
# ═══════════════════════════════════════════════════════════════════════

def polygone_trou(tri, mesure, x, y):
    """Contour d'un trou, assemblé depuis ses triangles.

    L'union des triangles donne le contour exact, y compris concave. Si
    l'union échoue — géométries dégénérées, triangles en lame — on retombe
    sur l'enveloppe convexe des sommets de la lèvre, qui est plus large mais
    jamais fausse.
    """
    triangles = []
    for t in mesure["triangles"]:
        s = tri.simplices[t]
        anneau = [QgsPointXY(float(x[k]), float(y[k])) for k in s]
        anneau.append(anneau[0])
        geom = QgsGeometry.fromPolygonXY([anneau])
        if geom is not None and not geom.isEmpty():
            triangles.append(geom)
    if triangles:
        union = QgsGeometry.unaryUnion(triangles)
        if union is not None and not union.isEmpty() and union.isGeosValid():
            return union
    sommets = [QgsPointXY(float(x[k]), float(y[k])) for k in mesure["sommets"]]
    if len(sommets) >= 3:
        return QgsGeometry.fromMultiPointXY(sommets).convexHull()
    return None


def _valeur(valeur, n=3):
    if valeur is None:
        return None
    valeur = float(valeur)
    return None if math.isnan(valeur) else round(valeur, n)


def entites_trous(tri, mesures, x, y, champs, bloc, espacement_median,
                  premier_id=1):
    sortie = []
    identifiant = premier_id
    for mesure in mesures:
        geom = polygone_trou(tri, mesure, x, y)
        if geom is None:
            continue
        f = QgsFeature(champs)
        f.setGeometry(geom)
        classe = mesure.get("classe_masquante")
        f.setAttributes([
            identifiant, mesure.get("type", ""),
            _valeur(mesure["surface_m2"], 2),
            _valeur(mesure["diametre_equivalent_m"], 2),
            _valeur(mesure["perimetre_m"], 2),
            _valeur(mesure["circularite"], 3),
            _valeur(mesure["z_levre_mediane"], 2),
            _valeur(mesure["denivele_levre_m"], 2),
            int(mesure.get("n_echos", 0)),
            _valeur(mesure.get("z_echo_min"), 2),
            _valeur(mesure.get("profondeur_echo_m"), 2),
            "" if classe is None else kn.libelle(classe),
            _valeur(mesure.get("part_masquante", 0.0), 3),
            _valeur(mesure.get("part_douteuse", 0.0), 3),
            int(mesure["n_sommets"]), _valeur(espacement_median, 3), int(bloc),
        ])
        sortie.append(f)
        identifiant += 1
    return sortie


# ═══════════════════════════════════════════════════════════════════════
#   3) CHAÎNE COMPLÈTE
# ═══════════════════════════════════════════════════════════════════════

def prospecter_nuage(couche, emprise=None, cote_bloc=250.0, recouvrement=10.0,
                     facteur_vide=1.5, surface_min=0.5, profondeur_min=1.0,
                     marge_minima=0.15, limite_points=3000000,
                     classes_sol=(2,), journal=None, progression=None,
                     annule=None):
    """Du nuage aux candidats, bloc par bloc.

    Rend un dict : `trous`, `minima`, `surplombs` (mesures brutes et
    géométries), `resolution_conseillee`, `densite`, `espacement`.
    """
    def dire(texte):
        if journal is not None:
            journal(texte)

    def avancer(part):
        if progression is not None:
            progression(float(part))

    def arrete():
        return bool(annule and annule())

    if emprise is None or emprise.isEmpty():
        emprise = couche.extent()
    crs = couche.crs()
    if crs.isValid() and crs.isGeographic():
        raise QgsProcessingException(
            "Le nuage est en coordonnées géographiques (%s) : les distances "
            "seraient en degrés et tous les critères de forme faux. "
            "Reprojetez-le dans un système métrique." % crs.authid())

    blocs = blocs_emprise(emprise, cote_bloc, recouvrement)
    dire("Emprise : %.0f × %.0f m, %d bloc(s) de %.0f m."
         % (emprise.width(), emprise.height(), len(blocs), cote_bloc))

    trous = []
    minima = []
    surplombs = []
    espacements = []
    champs_t = champs_trou()
    champs_m = champs_minimum()
    champs_s = champs_surplomb()
    id_trou = id_min = id_sur = 1

    for rang, (lu, coeur) in enumerate(blocs):
        if arrete():
            return None
        avancer(rang / float(len(blocs)))
        donnees = lire_points(couche, lu, limite=limite_points, journal=journal)
        classification = donnees["classification"]
        if classification is None:
            dire("⚠ bloc %d : pas d'attribut Classification, tous les points "
                 "sont pris pour du sol." % (rang + 1))
            sol = np.ones(donnees["x"].size, dtype=bool)
            autres = np.zeros(donnees["x"].size, dtype=bool)
        else:
            fabriques = kn.points_fabriques(
                classification, donnees["intensite"], donnees["gps"],
                donnees["n_retours"])
            sol = np.isin(classification, list(classes_sol)) & ~fabriques
            autres = ~sol & ~fabriques
        n_sol = int(np.count_nonzero(sol))
        if n_sol < 50:
            dire("Bloc %d/%d : %d point(s) sol, ignoré."
                 % (rang + 1, len(blocs), n_sol))
            continue
        dire("Bloc %d/%d : %d points dont %d sol."
             % (rang + 1, len(blocs), donnees["x"].size, n_sol))

        resultat = kn.analyser_sol(
            donnees["x"][sol], donnees["y"][sol], donnees["z"][sol],
            x_tous=donnees["x"][autres], y_tous=donnees["y"][autres],
            z_tous=donnees["z"][autres],
            classes=(classification[autres] if classification is not None
                     else None),
            facteur_vide=facteur_vide, surface_min=surface_min,
            profondeur_min=profondeur_min, marge_minima=marge_minima)
        espacements.append(resultat["espacement_median"])

        retenus = [m for m in resultat["trous"]
                   if coeur.contains(QgsPointXY(m["x"], m["y"]))]
        nouveaux = entites_trous(resultat["tin"], retenus,
                                 donnees["x"][sol], donnees["y"][sol],
                                 champs_t, rang + 1,
                                 resultat["espacement_median"], id_trou)
        id_trou += len(nouveaux)
        trous.extend(nouveaux)

        xs, ys, zs = (donnees["x"][sol], donnees["y"][sol], donnees["z"][sol])
        for k, profondeur in zip(resultat["minima"],
                                 resultat["profondeur_minima"]):
            if not coeur.contains(QgsPointXY(xs[k], ys[k])):
                continue
            f = QgsFeature(champs_m)
            f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(xs[k], ys[k])))
            f.setAttributes([id_min, _valeur(profondeur, 2),
                             _valeur(zs[k], 2), rang + 1])
            minima.append(f)
            id_min += 1

        xa, ya, za = (donnees["x"][autres], donnees["y"][autres],
                      donnees["z"][autres])
        for k, ecart in zip(resultat["surplombs"], resultat["ecart_surplombs"]):
            if not coeur.contains(QgsPointXY(xa[k], ya[k])):
                continue
            f = QgsFeature(champs_s)
            f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(xa[k], ya[k])))
            classe = (int(classification[autres][k])
                      if classification is not None else None)
            f.setAttributes([id_sur, _valeur(ecart, 2), _valeur(za[k], 2),
                             "" if classe is None else kn.libelle(classe),
                             rang + 1])
            surplombs.append(f)
            id_sur += 1

    avancer(1.0)
    espacement = (float(np.median([e for e in espacements if e]))
                  if any(espacements) else None)
    densite = (kn.densite_depuis_espacement(np.array([espacement]))
               if espacement else None)
    resolution = kn.resolution_conseillee(densite) if densite else None
    if espacement:
        dire("Espacement médian du semis sol : %.2f m — résolution utile "
             "%.2f m (le mètre en jetterait l'essentiel)."
             % (espacement, resolution))
    dire("Trous : %d. Minima sous la maille : %d. Échos sous le sol : %d."
         % (len(trous), len(minima), len(surplombs)))
    familles = {}
    for f in trous:
        familles[f["type"]] = familles.get(f["type"], 0) + 1
    if familles:
        dire("Types : %s." % ", ".join("%s=%d" % kv
                                       for kv in sorted(familles.items())))
    return dict(trous=trous, minima=minima, surplombs=surplombs,
                espacement=espacement, densite=densite,
                resolution_conseillee=resolution, crs=crs)


# ═══════════════════════════════════════════════════════════════════════
#   4) MNT FIN DEPUIS LE TIN
# ═══════════════════════════════════════════════════════════════════════

def _sol(donnees, classes_sol):
    classification = donnees["classification"]
    if classification is None:
        return np.ones(donnees["x"].size, dtype=bool)
    fabriques = kn.points_fabriques(classification, donnees["intensite"],
                                    donnees["gps"], donnees["n_retours"])
    return np.isin(classification, list(classes_sol)) & ~fabriques


def ecrire_mnt(couche, chemin, emprise=None, taille_pixel=None,
               classes_sol=(2,), limite_points=3000000, rayon_max=None,
               journal=None, cote_bloc=250.0, recouvrement=10.0,
               progression=None, annule=None):
    """Échantillonne le TIN du sol sur une grille, sans combler les trous.

    `taille_pixel` à None prend la résolution que la densité autorise.
    `rayon_max` à None la déduit du facteur de vide : au-delà, la cellule
    reste vide plutôt que d'inventer un fond de puits.

    Le travail se fait par blocs qui se recouvrent, chacun écrit à sa place
    dans une grille unique : une dalle entière ne tient pas en mémoire.
    """
    from osgeo import gdal, osr

    def dire(texte):
        if journal is not None:
            journal(texte)

    if emprise is None or emprise.isEmpty():
        emprise = couche.extent()

    # ── maille et rayon : un même réglage pour toute la grille ──────
    if not taille_pixel or taille_pixel <= 0 or rayon_max is None:
        blocs = blocs_emprise(emprise, cote_bloc, 0.0)
        centre = emprise.center()
        blocs.sort(key=lambda b: b[1].center().distance(centre))
        espacement = None
        for _lu, coeur in blocs:
            donnees = lire_points(couche, coeur, limite=limite_points)
            sol = _sol(donnees, classes_sol)
            if np.count_nonzero(sol) < 10:
                continue
            x, y = donnees["x"][sol], donnees["y"][sol]
            espacement = kn.espacement_local(kn.tin(x, y), x, y)
            break
        if espacement is None:
            raise QgsProcessingException("Trop peu de points sol pour un MNT.")
        if not taille_pixel or taille_pixel <= 0:
            taille_pixel = kn.resolution_conseillee(
                kn.densite_depuis_espacement(espacement))
        if rayon_max is None:
            rayon_max = 1.5 * float(np.median(espacement))
    dire("MNT à %.2f m ; les triangles de rayon supérieur à %.2f m ne sont "
         "pas échantillonnés." % (taille_pixel, rayon_max))

    taille = float(taille_pixel)
    x0, y0 = emprise.xMinimum(), emprise.yMaximum()
    n_col = max(1, int(math.ceil(emprise.width() / taille)))
    n_lig = max(1, int(math.ceil(emprise.height() / taille)))
    pilote = gdal.GetDriverByName("GTiff")
    jeu = pilote.Create(chemin, n_col, n_lig, 1, gdal.GDT_Float32,
                        options=["COMPRESS=DEFLATE", "TILED=YES"])
    if jeu is None:
        raise QgsProcessingException("Écriture impossible : %s" % chemin)
    jeu.SetGeoTransform((x0, taille, 0.0, y0, 0.0, -taille))
    crs = couche.crs()
    if crs.isValid():
        srs = osr.SpatialReference()
        srs.ImportFromWkt(crs.toWkt())
        jeu.SetProjection(srs.ExportToWkt())
    bande = jeu.GetRasterBand(1)
    bande.SetNoDataValue(-9999.0)
    bande.Fill(-9999.0)

    pas = max(1, int(round(cote_bloc / taille)))
    fenetres = [(c, l, min(pas, n_col - c), min(pas, n_lig - l))
                for l in range(0, n_lig, pas) for c in range(0, n_col, pas)]
    remplies = 0
    for rang, (c, l, nc, nl) in enumerate(fenetres):
        if annule is not None and annule():
            jeu = None
            raise QgsProcessingException("Traitement annulé.")
        if progression is not None:
            progression(rang / float(len(fenetres)))
        gauche, haut = x0 + c * taille, y0 - l * taille
        droite, bas = gauche + nc * taille, haut - nl * taille
        donnees = lire_points(
            couche, QgsRectangle(gauche - recouvrement, bas - recouvrement,
                                 droite + recouvrement, haut + recouvrement),
            limite=limite_points, journal=journal)
        sol = _sol(donnees, classes_sol)
        if np.count_nonzero(sol) < 10:
            continue
        x, y, z = donnees["x"][sol], donnees["y"][sol], donnees["z"][sol]
        # nc et nl sont imposés : l'emprise est rognée d'un cheveu pour que
        # l'arrondi supérieur de la grille ne crée pas une colonne de plus.
        cheveu = 1e-3 * taille
        mnt, _origine, _taille = kn.mnt_depuis_tin(
            kn.tin(x, y), z, taille, rayon_max=rayon_max, x=x, y=y,
            emprise_=(gauche, bas + cheveu, droite - cheveu, haut))
        remplies += int(np.count_nonzero(~np.isnan(mnt)))
        bande.WriteArray(np.where(np.isnan(mnt), -9999.0, mnt), c, l)
    jeu.FlushCache()
    jeu = None
    if not remplies:
        raise QgsProcessingException("Trop peu de points sol pour un MNT.")
    dire("MNT écrit : %d × %d cellules en %d bloc(s), %d sans donnée (trous "
         "du semis)." % (n_lig, n_col, len(fenetres),
                         n_lig * n_col - remplies))
    return chemin, taille_pixel
