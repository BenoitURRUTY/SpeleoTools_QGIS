# -*- coding: utf-8 -*-
"""
SpeleoTools — fournisseur Processing.

Expose les traitements du plugin dans la boîte à outils QGIS : ils deviennent
utilisables en traitement par lot, dans les modèles graphiques, depuis la
console et en ligne de commande (qgis_process), et s'exécutent en tâche de
fond avec une barre de progression et un bouton Annuler.
"""

import os

from qgis.PyQt.QtGui import QIcon
from qgis.core import (
    QgsApplication, QgsProcessingProvider, QgsProcessingAlgorithm,
    QgsProcessingException, QgsProcessingParameterRasterLayer,
    QgsProcessingParameterVectorLayer, QgsProcessingParameterFeatureSource,
    QgsProcessingParameterFeatureSink, QgsProcessingParameterNumber,
    QgsProcessingParameterBoolean, QgsProcessingParameterEnum,
    QgsProcessingParameterFile, QgsProcessingParameterField,
    QgsProcessingParameterString, QgsProcessingParameterExtent,
    QgsProcessingParameterRasterDestination,
    QgsProcessingParameterMultipleLayers, QgsProcessingParameterPoint,
    QgsProcessingParameterFolderDestination, QgsProcessingParameterFileDestination,
    QgsProcessing, QgsFields, QgsFeature, QgsGeometry, QgsPoint, QgsPointXY,
    QgsWkbTypes, QgsCoordinateReferenceSystem, QgsRectangle,
)

# Les nuages de points sont arrivés en cours de série 3 : sur un QGIS trop
# ancien, seul l'outil qui s'en sert disparaît, pas le plugin entier.
try:
    from qgis.core import (                                   # noqa: F401
        QgsPointCloudLayerExporter, QgsProcessingParameterPointCloudLayer)
    NUAGE_DISPONIBLE = True
except ImportError:
    NUAGE_DISPONIBLE = False

from . import speleo_utils as su
from .speleo_compat import TYPE_INT, TYPE_DOUBLE, field as _field, nom_crs

PLUGIN_DIR = os.path.dirname(__file__)


def _icon():
    p = os.path.join(PLUGIN_DIR, "icon.png")
    return QIcon(p) if os.path.isfile(p) else QIcon()


# ═══════════════════════════════════════════════════════════════════════
#   1) Épaisseur de roche
# ═══════════════════════════════════════════════════════════════════════

class EpaisseurRocheAlgorithm(QgsProcessingAlgorithm):
    DEM = "DEM"
    CAVITE = "CAVITE"
    DEDUP = "DEDUP"
    OUTPUT = "OUTPUT"

    def name(self):
        return "epaisseurroche"

    def displayName(self):
        return "Épaisseur de roche"

    def group(self):
        return "Cavités"

    def groupId(self):
        return "cavites"

    def shortHelpString(self):
        return ("Différence entre l'altitude de surface (MNT) et l'altitude de la cavité "
                "pour chaque sommet de la couche d'entrée.\n\n"
                "La couche cavité peut être dans un autre SCR que le MNT : les points "
                "sont reprojetés avant échantillonnage. L'altitude de la cavité est lue "
                "dans la coordonnée Z des sommets, à défaut dans un champ "
                "elev / z / alt / altitude / depth.")

    def createInstance(self):
        return EpaisseurRocheAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterRasterLayer(self.DEM, "MNT (surface)"))
        self.addParameter(QgsProcessingParameterVectorLayer(
            self.CAVITE, "Couche cavité (points ou lignes 3D)",
            [QgsProcessing.TypeVectorPoint, QgsProcessing.TypeVectorLine]))
        self.addParameter(QgsProcessingParameterBoolean(
            self.DEDUP, "Ignorer les sommets superposés (10 cm)", defaultValue=True))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUTPUT, "Épaisseur", QgsProcessing.TypeVectorPoint))

    def processAlgorithm(self, parameters, context, feedback):
        dem = self.parameterAsRasterLayer(parameters, self.DEM, context)
        cave = self.parameterAsVectorLayer(parameters, self.CAVITE, context)
        dedup = self.parameterAsBool(parameters, self.DEDUP, context)
        if dem is None or cave is None:
            raise QgsProcessingException("MNT ou couche cavité invalide.")

        fields = QgsFields()
        for n in ("src_elev", "cave_elev", "thickness"):
            fields.append(_field(n, TYPE_DOUBLE))
        fields.append(_field("fid_src", TYPE_INT))

        sink, dest = self.parameterAsSink(
            parameters, self.OUTPUT, context, fields,
            QgsWkbTypes.Point, cave.crs() if cave.crs().isValid() else dem.crs())

        total = cave.featureCount() or 1
        n = 0
        for i, (pt, src_elev, cave_elev, thickness, fid) in enumerate(
                su.iter_thickness_points(dem, cave, dedup=dedup, feedback=feedback)):
            if feedback.isCanceled():
                break
            f = QgsFeature(fields)
            f.setGeometry(QgsGeometry.fromPointXY(pt))
            f.setAttributes([src_elev, cave_elev, thickness, fid])
            sink.addFeature(f)
            n += 1
            if i % 200 == 0:
                feedback.setProgress(min(99, 100.0 * fid / total))
        feedback.pushInfo("%d point(s) calculé(s)." % n)
        return {self.OUTPUT: dest}


# ═══════════════════════════════════════════════════════════════════════
#   2) Visualisations MNT
# ═══════════════════════════════════════════════════════════════════════

VISUS = [
    ("Ombrage (hillshade)", "hillshade"),
    ("Ombrage multidirectionnel", "multidh"),
    ("Pente", "slope"),
    ("Sky-View Factor", "svf"),
    ("Ouverture positive", "opns"),
    ("Ouverture négative", "opns_neg"),
    ("SLRM (relief local)", "slrm"),
    ("VAT (SVF + ombrage + pente)", "vat"),
]


class VisualisationsMNTAlgorithm(QgsProcessingAlgorithm):
    DEM = "DEM"
    VISUS = "VISUS"
    AZIMUT = "AZIMUT"
    ELEVATION = "ELEVATION"
    RAYON = "RAYON"
    DIRECTIONS = "DIRECTIONS"
    ZFACTOR = "ZFACTOR"
    DOSSIER = "DOSSIER"

    def name(self):
        return "visualisationsmnt"

    def displayName(self):
        return "Visualisations MNT (prospection)"

    def group(self):
        return "MNT"

    def groupId(self):
        return "mnt"

    def shortHelpString(self):
        return ("Produits dérivés du MNT pour la prospection karstique : ombrage, "
                "ombrage multidirectionnel, pente, Sky-View Factor, ouverture "
                "positive et négative, SLRM, VAT.\n\n"
                "Utilise rvt-py si le paquet est installé, sinon GDAL quand un "
                "équivalent existe. Les fichiers sont écrits dans le dossier choisi.")

    def createInstance(self):
        return VisualisationsMNTAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterRasterLayer(self.DEM, "MNT"))
        self.addParameter(QgsProcessingParameterEnum(
            self.VISUS, "Visualisations", options=[v[0] for v in VISUS],
            allowMultiple=True, defaultValue=[0, 7]))
        self.addParameter(QgsProcessingParameterNumber(
            self.AZIMUT, "Azimut du soleil (°)", QgsProcessingParameterNumber.Double,
            defaultValue=315.0))
        self.addParameter(QgsProcessingParameterNumber(
            self.ELEVATION, "Élévation du soleil (°)", QgsProcessingParameterNumber.Double,
            defaultValue=35.0))
        self.addParameter(QgsProcessingParameterNumber(
            self.RAYON, "Rayon SVF / ouverture (pixels)",
            QgsProcessingParameterNumber.Integer, defaultValue=10, minValue=1))
        self.addParameter(QgsProcessingParameterNumber(
            self.DIRECTIONS, "Nombre de directions",
            QgsProcessingParameterNumber.Integer, defaultValue=16, minValue=4))
        self.addParameter(QgsProcessingParameterNumber(
            self.ZFACTOR, "Facteur Z", QgsProcessingParameterNumber.Double,
            defaultValue=1.0))
        self.addParameter(QgsProcessingParameterFolderDestination(
            self.DOSSIER, "Dossier de sortie"))

    def processAlgorithm(self, parameters, context, feedback):
        dem = self.parameterAsRasterLayer(parameters, self.DEM, context)
        choix = self.parameterAsEnums(parameters, self.VISUS, context)
        out_dir = self.parameterAsString(parameters, self.DOSSIER, context)
        az = self.parameterAsDouble(parameters, self.AZIMUT, context)
        el = self.parameterAsDouble(parameters, self.ELEVATION, context)
        r = self.parameterAsInt(parameters, self.RAYON, context)
        nd = self.parameterAsInt(parameters, self.DIRECTIONS, context)
        zf = self.parameterAsDouble(parameters, self.ZFACTOR, context)
        if dem is None:
            raise QgsProcessingException("MNT invalide.")
        os.makedirs(out_dir, exist_ok=True)
        base = su._src_name(dem)

        def path(suffix):
            return os.path.join(out_dir, "%s_%s.tif" % (base, suffix))

        produced = []
        for i, idx in enumerate(choix):
            if feedback.isCanceled():
                break
            key = VISUS[idx][1]
            feedback.pushInfo("→ %s" % VISUS[idx][0])
            if key == "hillshade":
                produced.append(su.hillshade(dem, path("hillshade"), zf, az, el,
                                             feedback=feedback, addProject=False))
            elif key == "multidh":
                produced.append(su.multidirectional_hillshade(
                    dem, path("multidh"), nd, el, zf, feedback=feedback, addProject=False))
            elif key == "slope":
                produced.append(su.slope(dem, path("slope"), zf, feedback=feedback,
                                         addProject=False))
            elif key in ("svf", "opns"):
                res = su.sky_view_factor(dem, out_dir, nd, r, zf,
                                         compute_svf=(key == "svf"),
                                         compute_opns=(key == "opns"),
                                         feedback=feedback, addProject=False)
                produced += [v for v in res.values() if v]
            elif key == "opns_neg":
                produced.append(su.openness_negative(dem, path("opns_neg"), nd, r, zf,
                                                     feedback=feedback, addProject=False))
            elif key == "slrm":
                produced.append(su.slrm(dem, path("slrm"), radius_cell=20, zfactor=zf,
                                        feedback=feedback, addProject=False))
            elif key == "vat":
                produced.append(su.VAT(dem, path("vat"), zfactor=zf, feedback=feedback,
                                       addProject=False))
            feedback.setProgress(100.0 * (i + 1) / max(len(choix), 1))

        produced = [p for p in produced if p]
        if not produced:
            raise QgsProcessingException(
                "Aucune visualisation produite : installez rvt-py (pip install rvt-py) "
                "ou choisissez un produit disponible via GDAL (ombrage, pente).")
        for p in produced:
            feedback.pushInfo(p)
        return {self.DOSSIER: out_dir}


# ═══════════════════════════════════════════════════════════════════════
#   3) Détection de dolines
# ═══════════════════════════════════════════════════════════════════════

class DolinesAlgorithm(QgsProcessingAlgorithm):
    DEM = "DEM"
    MINSLOPE = "MINSLOPE"
    SEUIL = "SEUIL"
    EPS = "EPS"
    MINPTS = "MINPTS"
    POLYGONES = "POLYGONES"
    CENTROIDES = "CENTROIDES"

    def name(self):
        return "dolines"

    def displayName(self):
        return "Détection de dolines"

    def group(self):
        return "MNT"

    def groupId(self):
        return "mnt"

    def shortHelpString(self):
        return ("Détecte les dépressions fermées : comblement des cuvettes, "
                "différence avec le MNT, vectorisation au-delà du seuil, "
                "regroupement DBSCAN, emprises minimales et statistiques.\n\n"
                "Nécessite un algorithme de comblement : SAGA "
                "(sagang:fillsinksxxlwangliu) ou, à défaut, native:fillsinks / "
                "GRASS r.fill.dir.")

    def createInstance(self):
        return DolinesAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterRasterLayer(self.DEM, "MNT"))
        self.addParameter(QgsProcessingParameterNumber(
            self.MINSLOPE, "Pente minimale du comblement",
            QgsProcessingParameterNumber.Double, defaultValue=0.1))
        self.addParameter(QgsProcessingParameterNumber(
            self.SEUIL, "Profondeur minimale (m)",
            QgsProcessingParameterNumber.Double, defaultValue=1.0))
        self.addParameter(QgsProcessingParameterNumber(
            self.EPS, "Distance de regroupement DBSCAN (m)",
            QgsProcessingParameterNumber.Double, defaultValue=5.0))
        self.addParameter(QgsProcessingParameterNumber(
            self.MINPTS, "Nombre minimal de pixels par doline",
            QgsProcessingParameterNumber.Integer, defaultValue=5, minValue=1))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.POLYGONES, "Dolines (emprises)", QgsProcessing.TypeVectorPolygon))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.CENTROIDES, "Dolines (centroïdes)", QgsProcessing.TypeVectorPoint,
            optional=True))

    def processAlgorithm(self, parameters, context, feedback):
        import processing
        dem = self.parameterAsRasterLayer(parameters, self.DEM, context)
        if dem is None:
            raise QgsProcessingException("MNT invalide.")
        alg = su.fill_sinks_algorithm()
        if alg is None:
            raise QgsProcessingException(su.FILL_SINKS_MISSING)
        feedback.pushInfo("Comblement des dépressions : %s" % alg)

        filled = su.fill_sinks(dem, self.parameterAsDouble(parameters, self.MINSLOPE, context))
        feedback.setProgress(25)
        sink_raster = su.compute_sink_raster(
            dem, filled, threshold=self.parameterAsDouble(parameters, self.SEUIL, context))
        feedback.setProgress(45)
        points = su.vectorize_sinks(sink_raster)
        feedback.setProgress(60)
        clustered = su.dbscan_partition(
            points, eps=self.parameterAsDouble(parameters, self.EPS, context),
            min_size=self.parameterAsInt(parameters, self.MINPTS, context))
        feedback.setProgress(75)
        mbg = su.minimum_bounding_geometry(clustered, field="CLUSTER_ID", keep_largest=False)
        stats = su.zonal_statistics(mbg, sink_raster, stats_prefix="Profondeur_")
        feedback.setProgress(90)

        poly_layer = su.as_layer(stats, "dolines")
        sink, dest = self.parameterAsSink(
            parameters, self.POLYGONES, context, poly_layer.fields(),
            QgsWkbTypes.Polygon, poly_layer.crs())
        for f in poly_layer.getFeatures():
            sink.addFeature(f)

        results = {self.POLYGONES: dest}
        if parameters.get(self.CENTROIDES) is not None:
            cents = su.as_layer(su.extract_centroids_with_stats(stats), "centroides")
            csink, cdest = self.parameterAsSink(
                parameters, self.CENTROIDES, context, cents.fields(),
                QgsWkbTypes.Point, cents.crs())
            for f in cents.getFeatures():
                csink.addFeature(f)
            results[self.CENTROIDES] = cdest
        feedback.setProgress(100)
        return results


# ═══════════════════════════════════════════════════════════════════════
#   4) Profil développé (CSV)
# ═══════════════════════════════════════════════════════════════════════

class ProfilDeveloppeAlgorithm(QgsProcessingAlgorithm):
    DEM = "DEM"
    LIGNE = "LIGNE"
    PAS = "PAS"
    INTERP = "INTERP"
    CSV = "CSV"

    def name(self):
        return "profildeveloppe"

    def displayName(self):
        return "Profil développé le long d'une polyligne"

    def group(self):
        return "MNT"

    def groupId(self):
        return "mnt"

    def shortHelpString(self):
        return ("Échantillonne le MNT le long d'une polyligne et écrit un CSV "
                "X = distance cumulée (m), Y = altitude (m).\n\n"
                "La polyligne est reprojetée dans le SCR du MNT si nécessaire.")

    def createInstance(self):
        return ProfilDeveloppeAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterRasterLayer(self.DEM, "MNT"))
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.LIGNE, "Polyligne", [QgsProcessing.TypeVectorLine]))
        self.addParameter(QgsProcessingParameterNumber(
            self.PAS, "Espacement des points (m)",
            QgsProcessingParameterNumber.Double, defaultValue=1.0, minValue=0.01))
        self.addParameter(QgsProcessingParameterBoolean(
            self.INTERP, "Interpoler les trous (NoData)", defaultValue=True))
        self.addParameter(QgsProcessingParameterFileDestination(
            self.CSV, "Profil (CSV)", fileFilter="CSV (*.csv)"))

    def processAlgorithm(self, parameters, context, feedback):
        import csv
        import math
        from qgis.core import QgsCoordinateTransform, QgsProject
        dem = self.parameterAsRasterLayer(parameters, self.DEM, context)
        source = self.parameterAsSource(parameters, self.LIGNE, context)
        pas = self.parameterAsDouble(parameters, self.PAS, context)
        interp = self.parameterAsBool(parameters, self.INTERP, context)
        out = self.parameterAsFileOutput(parameters, self.CSV, context)
        if dem is None or source is None:
            raise QgsProcessingException("MNT ou polyligne invalide.")

        xform = None
        if source.sourceCrs() != dem.crs():
            xform = QgsCoordinateTransform(source.sourceCrs(), dem.crs(),
                                           QgsProject.instance())
            feedback.pushInfo("Reprojection %s → %s" % (
                nom_crs(source.sourceCrs()), nom_crs(dem.crs())))
        distances, elevations = [], []
        cum, prev = 0.0, None
        total = source.featureCount() or 1
        for i, feat in enumerate(source.getFeatures()):
            if feedback.isCanceled():
                break
            geom = QgsGeometry(feat.geometry())
            if geom.isEmpty():
                continue
            if xform:
                geom.transform(xform)
            parts = geom.asMultiPolyline() if geom.isMultipart() else [geom.asPolyline()]
            for part in parts:
                for a, b in zip(part[:-1], part[1:]):
                    seg = math.hypot(b.x() - a.x(), b.y() - a.y())
                    n = max(1, int(seg / pas))
                    for k in range(n):
                        t = k / float(n)
                        p = QgsPointXY(a.x() + t * (b.x() - a.x()), a.y() + t * (b.y() - a.y()))
                        cum += 0.0 if prev is None else math.hypot(p.x() - prev.x(), p.y() - prev.y())
                        prev = p
                        z = su.sample_dem_at_point(dem, p)
                        distances.append(cum)
                        elevations.append(z)
                if part:
                    p = QgsPointXY(part[-1])
                    cum += 0.0 if prev is None else math.hypot(p.x() - prev.x(), p.y() - prev.y())
                    prev = p
                    distances.append(cum)
                    elevations.append(su.sample_dem_at_point(dem, p))
            feedback.setProgress(100.0 * (i + 1) / total)

        if not distances:
            raise QgsProcessingException("Aucun point échantillonné.")
        if interp:
            elevations = su.fill_gaps_linear(distances, elevations)
        valides = sum(1 for z in elevations if z is not None)
        feedback.pushInfo("%d points, %d valides." % (len(distances), valides))
        with open(out, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            w.writerow(["X_distance_m", "Y_altitude_m"])
            for d, z in zip(distances, elevations):
                w.writerow([round(d, 3), "" if z is None else round(z, 3)])
        return {self.CSV: out}


# ═══════════════════════════════════════════════════════════════════════
#   5) Drapage d'une polyligne sur le MNT
# ═══════════════════════════════════════════════════════════════════════

class DrapageAlgorithm(QgsProcessingAlgorithm):
    DEM = "DEM"
    LIGNE = "LIGNE"
    PAS = "PAS"
    OUTPUT = "OUTPUT"

    def name(self):
        return "drapagemnt"

    def displayName(self):
        return "Draper une polyligne sur le MNT (3D)"

    def group(self):
        return "MNT"

    def groupId(self):
        return "mnt"

    def shortHelpString(self):
        return ("Densifie la polyligne et lui donne l'altitude du MNT : sortie "
                "LineStringZ, utilisable pour l'épaisseur de roche ou la 3D.\n\n"
                "Les tronçons sans donnée (NoData) sont coupés.")

    def createInstance(self):
        return DrapageAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterRasterLayer(self.DEM, "MNT"))
        self.addParameter(QgsProcessingParameterVectorLayer(
            self.LIGNE, "Polyligne", [QgsProcessing.TypeVectorLine]))
        self.addParameter(QgsProcessingParameterNumber(
            self.PAS, "Espacement des points (m, 0 = sommets seuls)",
            QgsProcessingParameterNumber.Double, defaultValue=0.0, minValue=0.0))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUTPUT, "Polyligne 3D", QgsProcessing.TypeVectorLine))

    def processAlgorithm(self, parameters, context, feedback):
        dem = self.parameterAsRasterLayer(parameters, self.DEM, context)
        ligne = self.parameterAsVectorLayer(parameters, self.LIGNE, context)
        pas = self.parameterAsDouble(parameters, self.PAS, context)
        if dem is None or ligne is None:
            raise QgsProcessingException("MNT ou polyligne invalide.")
        tmp = su.create_profile_from_line(dem, ligne, spacing=pas or None,
                                          add_to_project=False)
        sink, dest = self.parameterAsSink(parameters, self.OUTPUT, context,
                                          tmp.fields(), QgsWkbTypes.LineStringZ,
                                          dem.crs())
        n = 0
        for f in tmp.getFeatures():
            sink.addFeature(f)
            n += 1
        feedback.pushInfo("%d tronçon(s) 3D." % n)
        return {self.OUTPUT: dest}



# ═══════════════════════════════════════════════════════════════════════
#   6) Prospection karstique
# ═══════════════════════════════════════════════════════════════════════

class ProspectionKarstAlgorithm(QgsProcessingAlgorithm):
    DEM = "DEM"
    PROFIL = "PROFIL"
    PROFONDEUR = "PROFONDEUR"
    SURFACE_MIN = "SURFACE_MIN"
    SURFACE_MAX = "SURFACE_MAX"
    BASSINS = "BASSINS"
    SEUIL_BV = "SEUIL_BV"
    CANDIDATS = "CANDIDATS"
    EMPRISES = "EMPRISES"
    BASSINS_OUT = "BASSINS_OUT"

    def name(self):
        return "prospectionkarst"

    def displayName(self):
        return "Prospection karstique (candidats)"

    def group(self):
        return "MNT"

    def groupId(self):
        return "mnt"

    def shortHelpString(self):
        return (
            "Repère les cuvettes fermées d'un MNT, les mesure, les type "
            "(gouffre, doline, effondrement, uvala), calcule leur bassin "
            "d'alimentation et les classe par une note de prospection.\n\n"
            "La note vient d'un <b>profil de recherche</b> — un fichier JSON "
            "qui dit ce qu'on cherche. Sans fichier, un profil « karst de "
            "montagne » à poids posés à la main est utilisé.\n\n"
            "Deux bassins sont calculés : l'<b>effectif</b>, où chaque cuvette "
            "amont prélève sa part, et le <b>topographique</b>, qui compte "
            "tout l'amont. Ce sont des bassins de surface : en karst, "
            "l'alimentation réelle franchit les crêtes, et seul un traçage "
            "tranche.\n\n"
            "Aucun comblement SAGA ou GRASS n'est nécessaire : le calcul est "
            "interne (priority-flood).\n\n"
            "<b>La sortie est un classement, pas un verdict.</b> Les notes se "
            "comparent entre elles et n'ont pas été calibrées sur des entrées "
            "connues."
        )

    def createInstance(self):
        return ProspectionKarstAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterRasterLayer(self.DEM, "MNT"))
        self.addParameter(QgsProcessingParameterFile(
            self.PROFIL, "Profil de recherche (JSON)", optional=True,
            extension="json"))
        self.addParameter(QgsProcessingParameterNumber(
            self.PROFONDEUR, "Profondeur minimale (m)",
            QgsProcessingParameterNumber.Double, defaultValue=0.5))
        self.addParameter(QgsProcessingParameterNumber(
            self.SURFACE_MIN, "Surface minimale (m²)",
            QgsProcessingParameterNumber.Double, defaultValue=4.0))
        self.addParameter(QgsProcessingParameterNumber(
            self.SURFACE_MAX, "Surface maximale (m²)",
            QgsProcessingParameterNumber.Double, defaultValue=200000.0))
        self.addParameter(QgsProcessingParameterBoolean(
            self.BASSINS, "Calculer les bassins d'alimentation",
            defaultValue=True))
        self.addParameter(QgsProcessingParameterNumber(
            self.SEUIL_BV, "Bassin minimal pour parler de perte (m²)",
            QgsProcessingParameterNumber.Double, defaultValue=2000.0))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.CANDIDATS, "Candidats", QgsProcessing.TypeVectorPoint))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.EMPRISES, "Emprises des cuvettes", QgsProcessing.TypeVectorPolygon))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.BASSINS_OUT, "Bassins d'alimentation",
            QgsProcessing.TypeVectorPolygon, optional=True))

    def processAlgorithm(self, parameters, context, feedback):
        from . import karst_core as kc
        from . import karst_prospection as kp

        dem = self.parameterAsRasterLayer(parameters, self.DEM, context)
        if dem is None or not dem.isValid():
            raise QgsProcessingException("MNT invalide.")

        chemin_profil = self.parameterAsFile(parameters, self.PROFIL, context)
        if chemin_profil:
            profil = kc.lire_profil(chemin_profil)
            feedback.pushInfo("Profil : %s (version %s)"
                              % (profil.get("nom"), profil.get("version")))
        else:
            profil = kc.profil_defaut()
            feedback.pushInfo("Profil par défaut : %s" % profil.get("nom"))

        reglages = profil.setdefault("detection", {})
        reglages["profondeur_min_m"] = self.parameterAsDouble(
            parameters, self.PROFONDEUR, context)
        reglages["surface_min_m2"] = self.parameterAsDouble(
            parameters, self.SURFACE_MIN, context)
        surface_max = self.parameterAsDouble(parameters, self.SURFACE_MAX, context)
        reglages["surface_max_m2"] = surface_max if surface_max > 0 else None
        bassins = self.parameterAsBool(parameters, self.BASSINS, context)
        seuil_bv = self.parameterAsDouble(parameters, self.SEUIL_BV, context)

        resultat = kp.prospecter(
            dem, profil=profil, bassins=bassins, seuil_bv_m2=seuil_bv,
            journal=feedback.pushInfo,
            progression=lambda p: feedback.setProgress(int(100 * p)),
            annule=feedback.isCanceled)
        if resultat is None:
            raise QgsProcessingException("Traitement annulé.")

        champs = kp.champs()
        crs = dem.crs()
        points, id_points = self.parameterAsSink(
            parameters, self.CANDIDATS, context, champs,
            QgsWkbTypes.Point, crs)
        emprises, id_emprises = self.parameterAsSink(
            parameters, self.EMPRISES, context, champs,
            QgsWkbTypes.Polygon, crs)
        bassins_sink, id_bassins = self.parameterAsSink(
            parameters, self.BASSINS_OUT, context, kp.champs_bassin(),
            QgsWkbTypes.Polygon, crs)

        gt = resultat["gt"]
        for mesure in resultat["mesures"]:
            points.addFeature(kp.entite_point(mesure, profil, gt, champs))
            geom = resultat["geometries"].get(mesure["etiquette"])
            if geom is not None:
                emprises.addFeature(
                    kp.entite_emprise(mesure, profil, geom, champs))
            geom_bv = resultat["geometries_bassins"].get(mesure["etiquette"])
            if geom_bv is not None and bassins_sink is not None:
                f = QgsFeature(kp.champs_bassin())
                f.setGeometry(geom_bv)
                f.setAttributes([int(mesure["etiquette"]), mesure.get("type", ""),
                                 round(float(mesure.get("bassin_effectif_m2") or 0.0), 1),
                                 round(float(mesure.get("note") or 0.0), 4)])
                bassins_sink.addFeature(f)

        if resultat["mesures"]:
            meilleurs = resultat["mesures"][:5]
            feedback.pushInfo("Cinq premiers candidats :")
            for m in meilleurs:
                feedback.pushInfo(
                    "  note %.2f — %s de %.1f m de profondeur, %.0f m² — %s"
                    % (m["note"], m["type"], m["profondeur_max_m"],
                       m["surface_m2"], m.get("raisons", "")))
        feedback.pushInfo(
            "Rappel : ces notes classent les candidats entre eux. Elles ne "
            "disent pas une probabilité, et rien n'a encore été calibré sur "
            "des entrées connues.")

        return {self.CANDIDATS: id_points, self.EMPRISES: id_emprises,
                self.BASSINS_OUT: id_bassins}


# ═══════════════════════════════════════════════════════════════════════
#   7) Coupe de cavité
# ═══════════════════════════════════════════════════════════════════════

class CoupeCaviteAlgorithm(QgsProcessingAlgorithm):
    VISEES = "VISEES"
    STATIONS = "STATIONS"
    MNT = "MNT"
    MODE = "MODE"
    TRACE = "TRACE"
    AZIMUT = "AZIMUT"
    COUPE_LIGNES = "COUPE_LIGNES"
    COUPE_POINTS = "COUPE_POINTS"
    COUPE_XVI = "COUPE_XVI"
    LARGEUR = "LARGEUR"
    DEPART = "DEPART"
    RAYON = "RAYON"
    EXAGERATION = "EXAGERATION"
    ORIGINE_Z = "ORIGINE_Z"
    CHAMP_DE = "CHAMP_DE"
    CHAMP_VERS = "CHAMP_VERS"
    GALERIES = "GALERIES"
    TERRAIN = "TERRAIN"
    LIAISONS = "LIAISONS"
    STATIONS_OUT = "STATIONS_OUT"

    def name(self):
        return "coupecavite"

    def displayName(self):
        return "Coupe de cavité (développée ou projetée)"

    def group(self):
        return "Coupes"

    def groupId(self):
        return "coupes"

    def shortHelpString(self):
        return (
            "Dessine la coupe d'une cavité à partir d'une couche de visées "
            "<b>3D</b>, et porte au-dessus le <b>profil du terrain</b> pris "
            "dans le MNT — ce que Therion ne sait pas faire, son manuel "
            "réservant le modèle de terrain à la vue 3D.\n\n"
            "<b>Développée</b> : l'abscisse cumule les longueurs horizontales "
            "des visées, comme l'extended elevation de Therion. La station de "
            "départ suit la même règle que lui — station imposée, puis "
            "entrée, puis cul-de-sac, et à égalité la plus haute. Le terrain "
            "est rendu en <b>bande</b> : minimum, médiane et maximum du MNT "
            "dans le rayon choisi autour de chaque station. Une bande fine "
            "veut dire que l'épaisseur se lit ; une bande large, que la "
            "galerie passe sous un versant et qu'il ne faut rien lire au "
            "mètre près.\n\n"
            "<b>Projetée</b> : l'abscisse court le long d'une trace dessinée "
            "dans QGIS, qui peut être <b>brisée</b> — Therion n'offre qu'un "
            "plan unique. Les visées hors du couloir sont coupées, pas "
            "étirées.\n\n"
            "<b>Avec Therion</b> : donnez les couches <i>shots3d</i> et "
            "<i>stations3d</i>, et si vous l'avez la coupe développée qu'il a "
            "exportée (<i>lines2d</i> et <i>points2d</i> de <i>export map "
            "-projection extended -fmt esri</i>). Son départ et vos "
            "<i>extend</i> sont alors repris tels quels, et le terrain se "
            "superpose à vos dessins. Le mode « selon un azimut » fait de "
            "même pour une projection <i>[elevation α]</i>.\n\n"
            "<b>Échelle verticale</b> : l'exagération étire l'ordonnée, comme "
            "le faisaient les planches de club — « échelle horizontale "
            "1/5 000, échelle verticale 1/2 500 », soit ×2. L'origine des "
            "ordonnées peut aussi être placée à l'entrée, et les cotes se "
            "lisent alors en +35, +70, +122 plutôt qu'en altitudes. Les deux "
            "réglages sont inscrits dans chaque entité, pour qu'aucune mesure "
            "ne se lise sans eux.\n\n"
            "⚠ Les couches galeries, terrain et liaisons sont dans le repère "
            "de la coupe (x = abscisse, y = ordonnée) et sortent <b>sans "
            "système de coordonnées</b> : elles ne se superposent pas à une "
            "carte. Seule la couche des stations est en coordonnées réelles ; "
            "c'est elle qui porte l'épaisseur de roche, et elle est "
            "cartographiable."
        )

    def createInstance(self):
        return CoupeCaviteAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.VISEES, "Visées (lignes 3D)", [QgsProcessing.TypeVectorLine]))
        self.addParameter(QgsProcessingParameterField(
            self.CHAMP_DE, "Champ station de départ", parentLayerParameterName=self.VISEES,
            optional=True))
        self.addParameter(QgsProcessingParameterField(
            self.CHAMP_VERS, "Champ station d'arrivée", parentLayerParameterName=self.VISEES,
            optional=True))
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.STATIONS, "Stations (pour les drapeaux : entrée, perte…)",
            [QgsProcessing.TypeVectorPoint], optional=True))
        self.addParameter(QgsProcessingParameterRasterLayer(
            self.MNT, "MNT (profil du terrain)", optional=True))
        self.addParameter(QgsProcessingParameterEnum(
            self.MODE, "Mode",
            options=["Développée", "Projetée sur une trace",
                     "Projetée selon un azimut (elevation de Therion)"],
            defaultValue=0))
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.COUPE_LIGNES, "Coupe développée de Therion : lignes "
            "(lines2d)", [QgsProcessing.TypeVectorLine], optional=True))
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.COUPE_POINTS, "Coupe développée de Therion : points "
            "(points2d)", [QgsProcessing.TypeVectorPoint], optional=True))
        self.addParameter(QgsProcessingParameterFile(
            self.COUPE_XVI, "Fond XVI de la coupe développée (toute la "
            "polygonale, même non dessinée)", extension="xvi", optional=True))
        self.addParameter(QgsProcessingParameterNumber(
            self.AZIMUT, "Direction de visée (°, mode azimut)",
            QgsProcessingParameterNumber.Double, defaultValue=0.0,
            minValue=0.0, maxValue=360.0))
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.TRACE, "Trace de la coupe projetée",
            [QgsProcessing.TypeVectorLine], optional=True))
        self.addParameter(QgsProcessingParameterNumber(
            self.LARGEUR, "Demi-largeur du couloir de projection (m, 0 = tout)",
            QgsProcessingParameterNumber.Double, defaultValue=0.0))
        self.addParameter(QgsProcessingParameterString(
            self.DEPART, "Station de départ (développée)", optional=True))
        self.addParameter(QgsProcessingParameterNumber(
            self.RAYON, "Rayon d'échantillonnage du terrain (m)",
            QgsProcessingParameterNumber.Double, defaultValue=15.0))
        self.addParameter(QgsProcessingParameterNumber(
            self.EXAGERATION, "Exagération verticale (×)",
            QgsProcessingParameterNumber.Double, defaultValue=1.0,
            minValue=0.1, maxValue=20.0))
        self.addParameter(QgsProcessingParameterEnum(
            self.ORIGINE_Z, "Origine des ordonnées",
            options=["Altitudes réelles",
                     "Zéro à l'entrée (ou à la station de départ)"],
            defaultValue=0))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.GALERIES, "Galeries (repère de la coupe)",
            QgsProcessing.TypeVectorLine))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.TERRAIN, "Terrain (repère de la coupe)",
            QgsProcessing.TypeVectorLine))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.LIAISONS, "Liaisons entre exemplaires d'une station",
            QgsProcessing.TypeVectorLine, optional=True))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.STATIONS_OUT, "Stations (coordonnées réelles)",
            QgsProcessing.TypeVectorPoint))

    def processAlgorithm(self, parameters, context, feedback):
        from qgis.core import QgsCoordinateTransform, QgsProject
        from . import coupe_speleo_core as cs
        from . import coupe_speleo_qgis as csq

        source = self.parameterAsSource(parameters, self.VISEES, context)
        if source is None:
            raise QgsProcessingException("Couche de visées invalide.")
        champ_de = self.parameterAsString(parameters, self.CHAMP_DE, context)
        champ_vers = self.parameterAsString(parameters, self.CHAMP_VERS, context)
        stations_src = self.parameterAsSource(parameters, self.STATIONS, context)
        reseau, infos = csq.lire_visees(
            source, champ_de or None, champ_vers or None,
            journal=feedback.pushInfo, stations=stations_src)
        if stations_src is not None:
            csq.marquer_depuis_stations(reseau, stations_src,
                                        journal=feedback.pushInfo)

        mnt = self.parameterAsRasterLayer(parameters, self.MNT, context)
        altitude = None
        if mnt is not None and mnt.isValid():
            if not source.sourceCrs().isValid():
                feedback.pushWarning(
                    "Les visées n'ont pas de système de coordonnées : on "
                    "suppose celui du MNT (%s)." % nom_crs(mnt.crs()))
            elif mnt.crs() != source.sourceCrs():
                feedback.pushInfo(
                    "Le MNT est en %s, les visées en %s : reprojection."
                    % (nom_crs(mnt.crs()), nom_crs(source.sourceCrs())))
            altitude, _taille = csq.echantillonneur(mnt, source.sourceCrs())

        mode = self.parameterAsEnum(parameters, self.MODE, context)
        rayon = self.parameterAsDouble(parameters, self.RAYON, context)
        largeur = self.parameterAsDouble(parameters, self.LARGEUR, context)
        exageration = self.parameterAsDouble(parameters, self.EXAGERATION,
                                             context)
        origine = ("entree"
                   if self.parameterAsEnum(parameters, self.ORIGINE_Z,
                                           context) == 1 else "reelles")

        if mode == 0:
            depart = self.parameterAsString(parameters, self.DEPART, context)
            lignes = self.parameterAsSource(parameters, self.COUPE_LIGNES,
                                            context)
            points = self.parameterAsSource(parameters, self.COUPE_POINTS,
                                            context)
            xvi = self.parameterAsFile(parameters, self.COUPE_XVI, context)
            if xvi:
                deroule = csq.lire_coupe_xvi(reseau, xvi, points,
                                             journal=feedback.pushInfo)
            elif lignes is not None:
                deroule = csq.lire_coupe_therion(reseau, lignes, points,
                                                 journal=feedback.pushInfo)
            else:
                deroule = cs.abscisse_developpee(reseau, depart=depart or None)
            z_origine, mot = csq.origine_altitudes(reseau, deroule, origine)
            feedback.pushInfo("Ordonnées : %s%s." % (
                mot, "" if abs(exageration - 1.0) < 1e-9
                else ", exagération verticale ×%.2g" % exageration))
            resultat = csq.developpee(reseau, altitude=altitude, rayon=rayon,
                                      exageration=exageration,
                                      z_origine=z_origine, resultat=deroule,
                                      journal=feedback.pushInfo)
        elif mode == 2:
            z_origine, mot = csq.origine_altitudes(reseau, None, origine)
            feedback.pushInfo("Ordonnées : %s." % mot)
            resultat = csq.projetee_therion(
                reseau, self.parameterAsDouble(parameters, self.AZIMUT,
                                               context),
                altitude=altitude, exageration=exageration,
                z_origine=z_origine, journal=feedback.pushInfo)
        else:
            trace_src = self.parameterAsSource(parameters, self.TRACE, context)
            if trace_src is None:
                raise QgsProcessingException(
                    "Mode projeté : il faut une trace de coupe.")
            trace = []
            for entite in trace_src.getFeatures():
                geom = entite.geometry()
                if geom is None or geom.isEmpty():
                    continue
                if (trace_src.sourceCrs().isValid()
                        and source.sourceCrs().isValid()
                        and trace_src.sourceCrs() != source.sourceCrs()):
                    geom = QgsGeometry(geom)
                    geom.transform(QgsCoordinateTransform(
                        trace_src.sourceCrs(), source.sourceCrs(),
                        QgsProject.instance()))
                    feedback.pushInfo("Trace reprojetée en %s."
                                      % source.sourceCrs().authid())
                trace = [(p.x(), p.y()) for p in geom.vertices()]
                break
            z_origine, mot = csq.origine_altitudes(reseau, None, origine)
            feedback.pushInfo("Ordonnées : %s%s." % (
                mot, "" if abs(exageration - 1.0) < 1e-9
                else ", exagération verticale ×%.2g" % exageration))
            resultat = csq.projetee(reseau, trace, altitude=altitude,
                                    demi_largeur=largeur or None,
                                    exageration=exageration,
                                    z_origine=z_origine,
                                    journal=feedback.pushInfo)

        vide = QgsCoordinateReferenceSystem()
        galeries, id_g = self.parameterAsSink(
            parameters, self.GALERIES, context, csq.champs_galerie(),
            QgsWkbTypes.LineString, vide)
        terrain, id_t = self.parameterAsSink(
            parameters, self.TERRAIN, context, csq.champs_terrain(),
            QgsWkbTypes.LineString, vide)
        liaisons, id_l = self.parameterAsSink(
            parameters, self.LIAISONS, context, csq.champs_liaison(),
            QgsWkbTypes.LineString, vide)
        stations, id_s = self.parameterAsSink(
            parameters, self.STATIONS_OUT, context, csq.champs_station(),
            QgsWkbTypes.Point, source.sourceCrs())

        for f in resultat["galeries"]:
            galeries.addFeature(f)
        for f in resultat["terrain"]:
            terrain.addFeature(f)
        if liaisons is not None:
            for f in resultat["liaisons"]:
                liaisons.addFeature(f)
        for f in resultat["stations"]:
            stations.addFeature(f)

        feedback.pushInfo(
            "Les couches de coupe sont en mètres d'abscisse et d'ordonnée, "
            "sans système de coordonnées : ne les superposez pas à une carte. "
            "Chaque entité porte l'exagération et l'origine des ordonnées, "
            "pour qu'aucune mesure ne se lise sans elles.")
        return {self.GALERIES: id_g, self.TERRAIN: id_t, self.LIAISONS: id_l,
                self.STATIONS_OUT: id_s}


# ═══════════════════════════════════════════════════════════════════════
#   8) Prospection sur nuage de points
# ═══════════════════════════════════════════════════════════════════════

class ProspectionNuageAlgorithm(QgsProcessingAlgorithm):
    NUAGE = "NUAGE"
    EMPRISE = "EMPRISE"
    BLOC = "BLOC"
    FACTEUR = "FACTEUR"
    SURFACE_MIN = "SURFACE_MIN"
    PROFONDEUR = "PROFONDEUR"
    MARGE = "MARGE"
    LIMITE = "LIMITE"
    TROUS = "TROUS"
    MINIMA = "MINIMA"
    SURPLOMBS = "SURPLOMBS"
    MNT_SORTIE = "MNT_SORTIE"
    RESOLUTION = "RESOLUTION"

    def name(self):
        return "prospectionnuage"

    def displayName(self):
        return "Prospection karstique sur nuage de points"

    def group(self):
        return "MNT"

    def groupId(self):
        return "mnt"

    def shortHelpString(self):
        return (
            "Cherche les ouvertures directement dans le <b>nuage de points</b>, "
            "sans passer par une grille à 1 m qui jette l'essentiel.\n\n"
            "Un puits ne renvoie pas d'écho de sol : son ouverture est un "
            "<b>trou</b> dans le semis, que la triangulation enjambe par de "
            "grands triangles. Chaque trou ressort avec sa surface, sa "
            "circularité, le dénivelé de sa lèvre et les échos tombés dedans "
            "— ce qui sépare un vide réel d'une simple non-mesure.\n\n"
            "Sortent aussi les <b>minima</b> du semis, c'est-à-dire les "
            "cuvettes plus petites que n'importe quelle maille, et les "
            "<b>échos sous la surface du sol</b>, seule trace d'un porche "
            "dans un nuage aéroporté.\n\n"
            "La classification fait le ménage sans BD Topo : un toit, un plan "
            "d'eau, un tablier de pont ou un pylône expliquent un trou. Les "
            "<b>points virtuels</b> de l'IGN, qui sont fabriqués, sont écartés "
            "— y compris quand leur classe ment, car leur écho, leur "
            "intensité et leur temps GPS sont tous à zéro.\n\n"
            "⚠ Sur le LiDAR HD classé, les points sous le terrain sont "
            "<b>supprimés à la production</b> (« les artéfacts sont retirés »). "
            "La trace d'un puits y est donc l'absence de points, pas un écho "
            "au fond : attendez-vous à des trous sans écho.\n\n"
            "⚠ La méthode suppose un semis régulier. Sur un semis irrégulier, "
            "les amas du hasard fabriquent des trous d'un à trois mètres "
            "carrés qu'aucun critère géométrique ne distingue d'une ouverture."
        )

    def createInstance(self):
        return ProspectionNuageAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterPointCloudLayer(
            self.NUAGE, "Nuage de points (COPC, EPT, VPC, LAZ)"))
        self.addParameter(QgsProcessingParameterExtent(
            self.EMPRISE, "Emprise à traiter", optional=True))
        self.addParameter(QgsProcessingParameterNumber(
            self.BLOC, "Côté des blocs de traitement (m)",
            QgsProcessingParameterNumber.Double, defaultValue=250.0))
        self.addParameter(QgsProcessingParameterNumber(
            self.FACTEUR, "Taille d'un vide, en multiples de l'espacement",
            QgsProcessingParameterNumber.Double, defaultValue=1.5))
        self.addParameter(QgsProcessingParameterNumber(
            self.SURFACE_MIN, "Surface minimale d'un trou (m²)",
            QgsProcessingParameterNumber.Double, defaultValue=0.5))
        self.addParameter(QgsProcessingParameterNumber(
            self.PROFONDEUR, "Profondeur d'écho pour parler de vide (m)",
            QgsProcessingParameterNumber.Double, defaultValue=1.0))
        self.addParameter(QgsProcessingParameterNumber(
            self.MARGE, "Creux minimal d'un minimum local (m)",
            QgsProcessingParameterNumber.Double, defaultValue=0.15))
        self.addParameter(QgsProcessingParameterNumber(
            self.LIMITE, "Points lus d'un coup (au-delà, lecture en plusieurs parts)",
            QgsProcessingParameterNumber.Integer, defaultValue=3000000))
        self.addParameter(QgsProcessingParameterNumber(
            self.RESOLUTION, "Résolution du MNT fin (m, 0 = déduite)",
            QgsProcessingParameterNumber.Double, defaultValue=0.0))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.TROUS, "Trous du semis", QgsProcessing.TypeVectorPolygon))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.MINIMA, "Minima sous la maille", QgsProcessing.TypeVectorPoint,
            optional=True))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.SURPLOMBS, "Échos sous le sol", QgsProcessing.TypeVectorPoint,
            optional=True))
        self.addParameter(QgsProcessingParameterRasterDestination(
            self.MNT_SORTIE, "MNT fin (facultatif)", optional=True,
            createByDefault=False))

    def processAlgorithm(self, parameters, context, feedback):
        from . import karst_nuage_qgis as knq

        couche = self.parameterAsPointCloudLayer(parameters, self.NUAGE, context)
        if couche is None or not couche.isValid():
            raise QgsProcessingException("Nuage de points invalide.")
        emprise = self.parameterAsExtent(parameters, self.EMPRISE, context,
                                         couche.crs())
        resultat = knq.prospecter_nuage(
            couche,
            emprise=emprise if not emprise.isEmpty() else None,
            cote_bloc=self.parameterAsDouble(parameters, self.BLOC, context),
            facteur_vide=self.parameterAsDouble(parameters, self.FACTEUR, context),
            surface_min=self.parameterAsDouble(parameters, self.SURFACE_MIN, context),
            profondeur_min=self.parameterAsDouble(parameters, self.PROFONDEUR, context),
            marge_minima=self.parameterAsDouble(parameters, self.MARGE, context),
            limite_points=self.parameterAsInt(parameters, self.LIMITE, context),
            journal=feedback.pushInfo,
            progression=lambda p: feedback.setProgress(int(100 * p)),
            annule=feedback.isCanceled)
        if resultat is None:
            raise QgsProcessingException("Traitement annulé.")

        crs = couche.crs()
        trous, id_trous = self.parameterAsSink(
            parameters, self.TROUS, context, knq.champs_trou(),
            QgsWkbTypes.Polygon, crs)
        minima, id_minima = self.parameterAsSink(
            parameters, self.MINIMA, context, knq.champs_minimum(),
            QgsWkbTypes.Point, crs)
        surplombs, id_surplombs = self.parameterAsSink(
            parameters, self.SURPLOMBS, context, knq.champs_surplomb(),
            QgsWkbTypes.Point, crs)
        for f in resultat["trous"]:
            trous.addFeature(f)
        if minima is not None:
            for f in resultat["minima"]:
                minima.addFeature(f)
        if surplombs is not None:
            for f in resultat["surplombs"]:
                surplombs.addFeature(f)

        sortie = {self.TROUS: id_trous, self.MINIMA: id_minima,
                  self.SURPLOMBS: id_surplombs}
        chemin_mnt = self.parameterAsOutputLayer(parameters, self.MNT_SORTIE,
                                                 context)
        if chemin_mnt:
            resolution = self.parameterAsDouble(parameters, self.RESOLUTION,
                                                context)
            knq.ecrire_mnt(
                couche, chemin_mnt,
                emprise=emprise if not emprise.isEmpty() else None,
                taille_pixel=resolution or None,
                limite_points=self.parameterAsInt(parameters, self.LIMITE,
                                                  context),
                journal=feedback.pushInfo,
                progression=lambda p: feedback.setProgress(int(100 * p)),
                annule=feedback.isCanceled)
            sortie[self.MNT_SORTIE] = chemin_mnt

        feedback.pushInfo(
            "Rappel : ce sont des candidats géométriques. Un trou sans écho "
            "peut être une ouverture comme une absence de mesure, et rien "
            "n'est calibré sur des entrées connues.")
        return sortie


# ═══════════════════════════════════════════════════════════════════════
#   9) Réorienter un dessin
# ═══════════════════════════════════════════════════════════════════════

class ReorienterAlgorithm(QgsProcessingAlgorithm):
    COUCHES = "COUCHES"
    MODE = "MODE"
    ANGLE = "ANGLE"
    REFERENCE = "REFERENCE"
    VERS = "VERS"
    MIROIR = "MIROIR"
    CENTRE = "CENTRE"
    NORD = "NORD"
    SORTIE = "SORTIE"

    def name(self):
        return "reorienter"

    def displayName(self):
        return "Réorienter un dessin (plan ou coupe)"

    def group(self):
        return "Coupes"

    def groupId(self):
        return "coupes"

    def shortHelpString(self):
        return (
            "Tourne et retourne un dessin — un plan de cavité, une coupe, "
            "n'importe quel jeu de couches — pour qu'il tienne sur la "
            "planche.\n\n"
            "Un plan de cavité se dessine rarement nord en haut : on le tourne "
            "pour ranger le réseau, et on met une flèche de nord dans un coin. "
            "Une coupe se retourne quand l'entrée tombe du mauvais côté.\n\n"
            "<b>Aligner une ligne de référence</b> est le réglage le plus "
            "commode : désignez la galerie principale ou votre trace de coupe, "
            "et le dessin se range dessus. L'angle est calculé sur la corde de "
            "la ligne, donc sur sa direction générale.\n\n"
            "Toutes les couches sont tournées <b>ensemble</b>, autour du même "
            "centre : le dessin reste cohérent. L'angle, le miroir et le centre "
            "sont inscrits dans chaque entité.\n\n"
            "⚠ Un dessin tourné n'est plus géoréférencé. Les couches sortent "
            "donc <b>sans système de coordonnées</b> — les longueurs et les "
            "surfaces restent justes, mais plus rien ne se superpose à une "
            "carte. La flèche de nord porte l'azimut qu'il faut lui donner."
        )

    def createInstance(self):
        return ReorienterAlgorithm()

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterMultipleLayers(
            self.COUCHES, "Couches à réorienter", QgsProcessing.TypeVector))
        self.addParameter(QgsProcessingParameterEnum(
            self.MODE, "Orientation",
            options=["Angle donné",
                     "Aligner une ligne de référence sur l'horizontale"],
            defaultValue=0))
        self.addParameter(QgsProcessingParameterNumber(
            self.ANGLE, "Angle (degrés, sens horaire)",
            QgsProcessingParameterNumber.Double, defaultValue=0.0,
            minValue=-360.0, maxValue=360.0))
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.REFERENCE, "Ligne de référence",
            [QgsProcessing.TypeVectorLine], optional=True))
        self.addParameter(QgsProcessingParameterEnum(
            self.VERS, "La référence doit partir vers",
            options=["la droite", "la gauche"], defaultValue=0))
        self.addParameter(QgsProcessingParameterEnum(
            self.MIROIR, "Miroir",
            options=["aucun", "horizontal (gauche-droite)",
                     "vertical (haut-bas)"], defaultValue=0))
        self.addParameter(QgsProcessingParameterPoint(
            self.CENTRE, "Centre de rotation (vide = centre du dessin)",
            optional=True))
        self.addParameter(QgsProcessingParameterBoolean(
            self.NORD, "Produire une flèche de nord", defaultValue=True))
        self.addParameter(QgsProcessingParameterFileDestination(
            self.SORTIE, "Dessin réorienté (GeoPackage)",
            fileFilter="GeoPackage (*.gpkg)"))

    def processAlgorithm(self, parameters, context, feedback):
        from . import coupe_speleo_core as cs
        from . import dessin_reorienter as dr

        couches = self.parameterAsLayerList(parameters, self.COUCHES, context)
        if not couches:
            raise QgsProcessingException("Aucune couche à réorienter.")

        emprise = None
        crs = couches[0].crs()
        for couche in couches:
            if couche.crs() != crs:
                feedback.pushWarning(
                    "La couche « %s » est en %s alors que la première est en "
                    "%s : le dessin sera incohérent." %
                    (couche.name(), couche.crs().authid(), crs.authid()))
            # QgsRectangle.combineExtentWith modifie l'objet et ne rend rien :
            # l'affecter donnerait None dès la deuxième couche
            e = couche.extent()
            if emprise is None:
                emprise = QgsRectangle(e)
            else:
                emprise.combineExtentWith(e)

        mode = self.parameterAsEnum(parameters, self.MODE, context)
        if mode == 1:
            reference = self.parameterAsSource(parameters, self.REFERENCE,
                                               context)
            if reference is None:
                raise QgsProcessingException(
                    "Mode « aligner » : il faut une ligne de référence.")
            points = []
            for entite in reference.getFeatures():
                geom = entite.geometry()
                if geom is None or geom.isEmpty():
                    continue
                points = [(p.x(), p.y()) for p in geom.vertices()]
                break
            angle = cs.angle_pour_horizontale(
                points,
                vers=("gauche" if self.parameterAsEnum(parameters, self.VERS,
                                                       context) == 1
                      else "droite"))
            if angle is None:
                raise QgsProcessingException(
                    "La ligne de référence n'a pas de direction exploitable.")
            feedback.pushInfo(
                "Ligne de référence : azimut %.1f° — rotation de %.1f° dans le "
                "sens horaire." % (cs.azimut_de_ligne(points), angle))
        else:
            angle = self.parameterAsDouble(parameters, self.ANGLE, context)

        miroir = (None, "horizontal", "vertical")[
            self.parameterAsEnum(parameters, self.MIROIR, context)]
        point = self.parameterAsPoint(parameters, self.CENTRE, context, crs)
        if point is not None and not (point.x() == 0.0 and point.y() == 0.0):
            centre = (point.x(), point.y())
        else:
            centre = (emprise.center().x(), emprise.center().y())
        feedback.pushInfo(
            "Rotation de %.1f° autour de (%.1f, %.1f)%s. Le nord se retrouve à "
            "l'azimut %.1f° sur la feuille."
            % (angle, centre[0], centre[1],
               "" if miroir is None else ", miroir " + miroir,
               cs.nord_apres_rotation(angle)))

        chemin = self.parameterAsFileOutput(parameters, self.SORTIE, context)
        dr.reorienter(couches, chemin, angle=angle, centre=centre,
                      miroir=miroir, flecher_nord=self.parameterAsBool(
                          parameters, self.NORD, context),
                      emprise=emprise, journal=feedback.pushInfo,
                      annule=feedback.isCanceled)
        feedback.pushInfo(
            "Les couches sortent sans système de coordonnées : les longueurs "
            "restent justes, mais le dessin ne se superpose plus à une carte.")
        return {self.SORTIE: chemin}


# ═══════════════════════════════════════════════════════════════════════
#   Fournisseur
# ═══════════════════════════════════════════════════════════════════════

class SpeleoToolsProvider(QgsProcessingProvider):

    def loadAlgorithms(self):
        for alg in (EpaisseurRocheAlgorithm(), VisualisationsMNTAlgorithm(),
                    DolinesAlgorithm(), ProspectionKarstAlgorithm(),
                    ProspectionNuageAlgorithm(), CoupeCaviteAlgorithm(),
                    ReorienterAlgorithm(),
                    ProfilDeveloppeAlgorithm(), DrapageAlgorithm()):
            if (isinstance(alg, ProspectionNuageAlgorithm)
                    and not NUAGE_DISPONIBLE):
                continue
            self.addAlgorithm(alg)

    def id(self):
        return "speleotools"

    def name(self):
        return "SpeleoTools"

    def longName(self):
        return "SpeleoTools — outils spéléologiques"

    def icon(self):
        return _icon()
