from qgis.core import (
    QgsProject, QgsVectorLayer, QgsFields, QgsField, QgsFeature,
    QgsGeometry, QgsPointXY, QgsPoint, QgsDistanceArea, QgsMessageLog, Qgis,QgsWkbTypes,QgsVectorFileWriter,QgsApplication,QgsRasterLayer,
    QgsCoordinateTransform,
    QgsCoordinateReferenceSystem)
from .speleo_compat import TYPE_INT, TYPE_DOUBLE, field as _field, nom_crs

import processing
from processing.core.Processing import Processing
import os
import tempfile

# ensure processing is initialized
Processing.initialize()


import math
# ---------- UTILITAIRES ----------
def sample_raster_at_point(raster_layer, qgs_point, source_crs=None):
    """Valeur du raster au point donné.

    source_crs : SCR dans lequel qgs_point est exprimé (celui de la couche
    d'origine).  Par défaut, le point est supposé déjà dans le SCR du raster.
    """
    from qgis.core import QgsPointXY, QgsCoordinateTransform, QgsProject

    # convert 3D point en 2D
    point_xy = QgsPointXY(qgs_point.x(), qgs_point.y())

    # transformation CRS si nécessaire
    if source_crs is not None and source_crs.isValid() and source_crs != raster_layer.crs():
        transform = QgsCoordinateTransform(source_crs, raster_layer.crs(),
                                           QgsProject.instance())
        point_xy = transform.transform(point_xy)

    val, ok = raster_layer.dataProvider().sample(point_xy, 1)
    if ok and val is not None and not math.isnan(float(val)):
        return float(val)
    return None


def layer_feature_elevation(feat):
    """
    Retourne une altitude pour une feature vectorielle :
    - si géométrie Z : retourne la Z minimale des sommets (ou moyenne)
    - sinon cherche un champ commun ('elev','z','alt','altitude')
    - si rien, retourne None
    """
    geom = feat.geometry()
    # si géométrie avec Z
    if geom.isMultipart():
        parts = geom.asMultiPolyline() if geom.type() == QgsWkbTypes.LineGeometry else None
    # On essaye d'extraire z depuis les vertices
    try:
        # récupère tous les vertices z si présents
        zs = []
        for p in geom.vertices():
            if p.z() is not None:
                zs.append(p.z())
        if zs:
            return float(min(zs))  # on prend min (profondeur)
    except Exception:
        pass

    # sinon check champs usuels
    for fld in ('elev', 'z', 'alt', 'altitude', 'depth'):
        if fld in [f.name().lower() for f in feat.fields()]:
            try:
                return float(feat.attribute(fld))
            except Exception:
                pass

    return None

def iter_thickness_points(dem_layer, cave_layer, dedup=True, feedback=None):
    """Parcourt les sommets de cave_layer et renvoie, pour chacun,
    (QgsPointXY, altitude surface, altitude cavité, épaisseur, id source).

    Les points sont reprojetés dans le SCR du MNT pour l'échantillonnage ;
    la géométrie renvoyée reste dans le SCR de la couche cavité.

    `dedup` ne garde qu'un point par case de 10 cm : le plus HAUT de la
    cavité. Dans un puits, c'est lui qui donne l'épaisseur de roche ; prendre
    le premier rencontré pouvait rendre la profondeur du fond.
    Les entités marquées `_SURFACE` par Therion sont écartées : une visée
    extérieure n'a pas de roche au-dessus d'elle.
    """
    seen = {}
    i_surface = next((i for i, f in enumerate(cave_layer.fields())
                      if f.name().upper() == "_SURFACE"), None)
    xform = None
    if cave_layer.crs().isValid() and cave_layer.crs() != dem_layer.crs():
        xform = QgsCoordinateTransform(cave_layer.crs(), dem_layer.crs(),
                                       QgsProject.instance())
    for feat in cave_layer.getFeatures():
        if feedback is not None and feedback.isCanceled():
            return
        if i_surface is not None and str(feat.attributes()[i_surface]) == "1":
            continue
        geom = feat.geometry()
        if geom is None or geom.isEmpty():
            continue
        geom_type = QgsWkbTypes.geometryType(geom.wkbType())
        if geom_type == QgsWkbTypes.PointGeometry:
            verts = list(geom.vertices())
        elif geom_type == QgsWkbTypes.LineGeometry:
            verts = list(geom.vertices())
        else:
            continue

        for v in verts:
            pt = QgsPointXY(v.x(), v.y())
            # dédoublonnage par grille de 10 cm, dans le SCR du MNT : en
            # degrés, un arrondi à 0,1 confondrait des points distants de km
            pt_dem = xform.transform(pt) if xform is not None else pt
            surf_elev = sample_raster_at_point(dem_layer, pt_dem)
            try:
                cave_elev = float(v.z()) if v.is3D() and not math.isnan(v.z()) else None
            except Exception:
                cave_elev = None
            if cave_elev is None:
                cave_elev = layer_feature_elevation(feat)
            if surf_elev is None or cave_elev is None:
                continue
            ligne = (pt, surf_elev, cave_elev, surf_elev - cave_elev, feat.id())
            if not dedup:
                yield ligne
                continue
            key = (round(pt_dem.x(), 1), round(pt_dem.y(), 1))       # 10 cm
            if key not in seen or cave_elev > seen[key][2]:
                seen[key] = ligne
    for ligne in seen.values():
        yield ligne


# ---------- 1) ÉPAISSEUR ----------
def compute_thickness(dem_layer, cave_layer, out_path=None, layer_name="Thickness"):
    """
    Échantillonne le DEM pour chaque sommet de la couche cave_layer,
    récupère l'altitude de la cavité (géométrie z ou champ), calcule
    surface_elev - cave_elev et renvoie une couche mémoire contenant
    des points avec l'attribut 'thickness'.
    Si out_path (chemin .gpkg) fourni, sauvegarde la couche.
    """
    # Préparation couche sortie (points)
    fields = QgsFields()
    fields.append(_field("src_elev", TYPE_DOUBLE))
    fields.append(_field("cave_elev", TYPE_DOUBLE))
    fields.append(_field("thickness", TYPE_DOUBLE))
    fields.append(_field("fid_src", TYPE_INT))

    mem_layer = QgsVectorLayer("Point?crs=" + (cave_layer.crs().authid() or dem_layer.crs().authid()),
                               "thickness_points", "memory")
    # un système sans code EPSG serait perdu dans l'adresse ci-dessus
    mem_layer.setCrs(cave_layer.crs() if cave_layer.crs().isValid()
                     else dem_layer.crs())
    mem_dp = mem_layer.dataProvider()
    mem_dp.addAttributes(fields)
    mem_layer.updateFields()

    if cave_layer.crs() != dem_layer.crs():
        QgsMessageLog.logMessage(
            "Épaisseur : couche cavité en %s, MNT en %s — reprojection des points."
            % (nom_crs(cave_layer.crs()), nom_crs(dem_layer.crs())),
            "SpeleoTools", Qgis.Info)

    da = QgsDistanceArea()
    features_added = 0

    for pt, surf_elev, cave_elev, thickness, fid in iter_thickness_points(dem_layer, cave_layer):
        new_feat = QgsFeature()
        new_feat.setGeometry(QgsGeometry.fromPointXY(pt))
        new_feat.setFields(mem_layer.fields())
        new_feat['src_elev'] = surf_elev
        new_feat['cave_elev'] = cave_elev
        new_feat['thickness'] = thickness
        new_feat['fid_src'] = fid
        mem_dp.addFeatures([new_feat])
        features_added += 1

    mem_layer.updateExtents()

    # Sauvegarde si demandé
    if out_path:
        try:
            options = QgsVectorFileWriter.SaveVectorOptions()
            options.driverName = "GPKG"
            options.layerName = layer_name
            options.fileEncoding = "UTF-8"
            options.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteLayer
            options.sourceCrs = mem_layer.crs()

            error = QgsVectorFileWriter.writeAsVectorFormatV3(
                mem_layer,
                out_path,
                QgsProject.instance().transformContext(),
                options
            )

            if error[0] == QgsVectorFileWriter.NoError:
                QgsMessageLog.logMessage(
                    f"Couche sauvegardée avec succès : {out_path}",
                    "SpeleoTools",
                    Qgis.Info
                )

                saved_layer = QgsVectorLayer(
                    out_path,
                    f"{layer_name}_saved",
                    "ogr"
                )

                if saved_layer.isValid():
                    QgsProject.instance().addMapLayer(saved_layer)
                    QgsMessageLog.logMessage(
                        "Couche sauvegardée chargée dans le projet QGIS.",
                        "SpeleoTools",
                        Qgis.Info
                    )
                else:
                    QgsMessageLog.logMessage(
                        f"Erreur : Impossible de charger la couche sauvegardée depuis {out_path}.",
                        "SpeleoTools",
                        Qgis.Critical
                    )
            else:
                QgsMessageLog.logMessage(
                    f"Erreur lors de la sauvegarde : {error[1]}",
                    "SpeleoTools",
                    Qgis.Critical
                )

        except Exception as e:
            QgsMessageLog.logMessage(
                f"Exception lors de la sauvegarde : {str(e)}",
                "SpeleoTools",
                Qgis.Critical
            )
    else:
        QgsProject.instance().addMapLayer(mem_layer)
        QgsMessageLog.logMessage(
            "Couche mémoire ajoutée au projet (non sauvegardée).",
            "SpeleoTools",
            Qgis.Info
        )
    return mem_layer


# ---------- 2) PROFIL (version améliorée) ----------

def sample_dem_at_point(dem_layer, point_xy):
    """Échantillonne le MNT au point donné.
    ATTENTION : point_xy doit être dans le CRS du DEM (QgsPointXY)."""
    dp = dem_layer.dataProvider()
    # Convertir en point adapté
    sample_point = QgsPointXY(point_xy.x(), point_xy.y())
    # Essayer dataProvider.sample (si disponible)
    try:
        samp = dp.sample(sample_point, 1)
    except Exception:
        samp = None

    # si sample a renvoyé quelque chose d'utilisable
    if samp is not None:
        # dp.sample peut renvoyer tuple (val, ok) ou simplement la valeur
        if isinstance(samp, (tuple, list)):
            val = samp[0] if samp else None
            ok = samp[1] if len(samp) > 1 else True
            try:
                return float(val) if ok and val is not None and not math.isnan(float(val)) else None
            except Exception:
                return None
        else:
            try:
                return float(samp) if samp is not None and not math.isnan(float(samp)) else None
            except Exception:
                return None

    # fallback : utiliser identify (plus lent mais parfois nécessaire)
    try:
        ident = dp.identify(sample_point, dp.IdentifyFormatValue)
        if ident.isValid():
            results = list(ident.results().values())
            if results:
                val = results[0]
                try:
                    return float(val) if val is not None and not math.isnan(float(val)) else None
                except Exception:
                    return None
    except Exception:
        pass

    return None


def create_profile_from_line(dem_layer, line_layer, spacing=None, output_path=None, interp=True, max_gap_distance=None, add_to_project=True):
    """Crée un profil 3D (LineStringZ) à partir d'une polyligne 2D/3D."""
    proj = QgsProject.instance()
    dem_crs = dem_layer.crs()
    line_crs = line_layer.crs()
    need_transform = (dem_crs != line_crs)

    # on met la couche de sortie dans le CRS du DEM pour garder cohérence Z+XY
    crs_authid = dem_crs.authid()
    geom_type = f"LineStringZ?crs={crs_authid}"
    out_layer = QgsVectorLayer(geom_type, "profiles", "memory")
    out_layer.setCrs(dem_crs)           # même s'il n'a pas de code EPSG
    pr = out_layer.dataProvider()
    fields = QgsFields()
    fields.append(_field("orig_id", TYPE_INT))
    fields.append(_field("length_m", TYPE_DOUBLE))

    pr.addAttributes(fields)
    out_layer.updateFields()
    # distance calculator (utile si spacing non fourni)
    d_area = QgsDistanceArea()
    if hasattr(proj, "transformContext"):
        d_area.setSourceCrs(dem_crs, proj.transformContext())
    else:
        d_area.setSourceCrs(dem_crs)
    # itérer features
    for feat in line_layer.getFeatures():
        geom = feat.geometry()
        if geom is None or geom.isEmpty():
            continue

        # si besoin, on travaille sur une copie transformée dans le CRS du DEM
        geom_dem = QgsGeometry(geom)  # copie
        if need_transform:
            try:
                xform = QgsCoordinateTransform(line_crs, dem_crs, proj)
                geom_dem.transform(xform)
            except Exception as e:
                print(f"Erreur de transformation pour feature {feat.id()}: {e}")
                continue

        # gérer multipart ou singlepart
        if geom_dem.isMultipart():
            raw_parts = geom_dem.asMultiPolyline()
        else:
            raw_parts = [geom_dem.asPolyline()]

        # pour chaque partie
        for raw_part in raw_parts:
            if not raw_part:
                continue

            # Normaliser tous les points en QgsPointXY (dans le CRS du DEM maintenant)
            part_xy = [QgsPointXY(p.x(), p.y()) for p in raw_part]

            # construire une geometry 2D pour interpolation (fromPolylineXY)
            line_geom = QgsGeometry.fromPolylineXY(part_xy)

            # longueur de la partie
            length = line_geom.length()

            # déterminer points d'échantillonnage (liste de QgsPointXY)
            sample_points = []
            if spacing is None or spacing <= 0:
                # utiliser les sommets
                sample_points = part_xy[:]
            else:
                # échantillonnage régulier le long de la ligne (0..length)
                dist = 0.0
                while dist <= length + 1e-9:
                    interp_geom = line_geom.interpolate(dist)
                    if interp_geom is None or interp_geom.isEmpty():
                        break
                    p = interp_geom.asPoint()
                    sample_points.append(QgsPointXY(p.x(), p.y()))
                    dist += spacing
                # s'assurer d'avoir le dernier point exact
                end_p = line_geom.interpolate(length).asPoint()
                lastxy = QgsPointXY(end_p.x(), end_p.y())
                if (not sample_points) or (not math.isclose(sample_points[-1].x(), lastxy.x(), abs_tol=1e-6) or
                                           not math.isclose(sample_points[-1].y(), lastxy.y(), abs_tol=1e-6)):
                    sample_points.append(lastxy)

            if not sample_points:
                continue

            # échantillonner DEM pour chaque sample point (point déjà en CRS DEM)
            z_list = []
            for pxy in sample_points:
                z = sample_dem_at_point(dem_layer, pxy)
                z_list.append(z)

            points_3d_segments = []
            cur_seg = []
            for idx, z in enumerate(z_list):
                if z is None:
                    if len(cur_seg) >= 2:
                        points_3d_segments.append(cur_seg)
                    cur_seg = []
                else:
                    cur_seg.append(QgsPoint(sample_points[idx].x(), sample_points[idx].y(), z))
            if len(cur_seg) >= 2:
                points_3d_segments.append(cur_seg)

            # créer features de sortie pour chaque segment
            feats_to_add = []
            for seg in points_3d_segments:
                if len(seg) < 2:
                    continue
                feat_out = QgsFeature(out_layer.fields())
                # seg est une liste de QgsPoint (avec Z) -> fromPolyline crée LineStringZ si points ont Z
                feat_geom = QgsGeometry.fromPolyline(seg)
                feat_out.setGeometry(feat_geom)
                feat_out.setAttribute("orig_id", int(feat.id()))
                feat_out.setAttribute("length_m", float(feat_geom.length()))
                feats_to_add.append(feat_out)

            if feats_to_add:
                pr.addFeatures(feats_to_add)

    out_layer.updateExtents()

    # sauvegarder si demandé (ex: shapefile)
    if output_path:
        options = QgsVectorFileWriter.SaveVectorOptions()
        options.driverName = "ESRI Shapefile"
        options.fileEncoding = "UTF-8"
        error = QgsVectorFileWriter.writeAsVectorFormatV3(
            out_layer, output_path,
            QgsProject.instance().transformContext(),
            options
        )
        if error[0] == QgsVectorFileWriter.NoError:
            disk_layer = QgsVectorLayer(output_path, "profiles_saved", "ogr")
            if disk_layer.isValid():
                out_layer = disk_layer

    if add_to_project:
        QgsProject.instance().addMapLayer(out_layer)

    return out_layer

# ---------- 3) Traitement MNT ----------
"""
Module contenant fonctions de traitement des MNT pour le plugin QGIS.
Fonctions exposées :
- hillshade(dem_layer, out_path=None, params..., context=None, feedback=None)
- multidirectional_hillshade(dem_layer, out_path=None, azimuths=None, context=None, feedback=None)
- slope(dem_layer, out_path=None, params..., context=None, feedback=None)
- vat(dem_layer, out_path=None, window_size=5, context=None, feedback=None)

Chaque fonction tente de choisir automatiquement un algorithme de processing disponible
(GDAL / SAGA / GRASS) et renvoie le chemin du raster de sortie (ou None en cas d'erreur).
"""



def _available_algorithms():
    """Renvoie l'ensemble des ids d'algorithmes disponibles."""
    return {alg.id() for alg in QgsApplication.processingRegistry().algorithms()}


def _choose_alg(possible_ids):
    """Choisit le premier algorithme disponible dans possible_ids."""
    avail = _available_algorithms()
    for pid in possible_ids:
        if pid in avail:
            return pid
    return None


class SafeFeedback:
    """Wrapper pour feedback afin d'éviter les erreurs si feedback=None"""
    def __init__(self, fb=None):
        self.fb = fb

    def pushInfo(self, msg):
        if self.fb:
            self.fb.pushInfo(str(msg))
        else:
            print("[INFO]", msg)

    def reportError(self, msg):
        if self.fb and hasattr(self.fb, "reportError"):
            self.fb.reportError(str(msg))
        else:
            print("[ERROR]", msg)

# ═══════════════════════════════════════════════════════════════════════
#   VISUALISATIONS MNT — rvt.vis en priorité, fallback GDAL/processing
# ═══════════════════════════════════════════════════════════════════════

def _rvt_available():
    """True si le package rvt-py est importable."""
    try:
        import rvt.vis
        return True
    except ImportError:
        return False


def _read_dem_as_array(dem_layer):
    """Lit un QgsRasterLayer → (arr_2d, res_x, res_y, no_data) via GDAL."""
    from osgeo import gdal
    import numpy as np
    src = dem_layer.dataProvider().dataSourceUri()
    ds = gdal.Open(src, gdal.GA_ReadOnly)
    if ds is None:
        raise IOError(f"GDAL ne peut pas ouvrir : {src}")
    band = ds.GetRasterBand(1)
    arr  = band.ReadAsArray().astype(float)
    nd   = band.GetNoDataValue()
    gt   = ds.GetGeoTransform()
    rx, ry = abs(gt[1]), abs(gt[5])
    ds = None
    if nd is not None:
        import numpy as np
        arr[arr == nd] = float('nan')
    return arr, rx, ry, nd


def _save_array_as_geotiff(arr, dem_layer, out_path, nodata_val=None):
    """Sauvegarde numpy 2D en GeoTIFF calqué sur le DEM source."""
    from osgeo import gdal
    import numpy as np
    src = dem_layer.dataProvider().dataSourceUri()
    src_ds = gdal.Open(src, gdal.GA_ReadOnly)
    rows, cols = arr.shape
    drv = gdal.GetDriverByName("GTiff")
    out_ds = drv.Create(out_path, cols, rows, 1, gdal.GDT_Float32,
                        options=["COMPRESS=LZW", "TILED=YES"])
    out_ds.SetGeoTransform(src_ds.GetGeoTransform())
    out_ds.SetProjection(src_ds.GetProjection())
    nd_val = float(nodata_val) if nodata_val is not None else -9999.0
    b = out_ds.GetRasterBand(1)
    b.SetNoDataValue(nd_val)
    b.WriteArray(np.where(np.isnan(arr), nd_val, arr).astype(np.float32))
    b.FlushCache()
    out_ds = None
    src_ds = None
    return out_path



def _src_name(dem_layer):
    """Retourne un nom de fichier sûr basé sur le dataSourceUri du DEM."""
    import unicodedata, re
    raw = os.path.splitext(
        os.path.basename(dem_layer.dataProvider().dataSourceUri()))[0]
    # Normaliser accents → ASCII
    raw = unicodedata.normalize('NFKD', raw).encode('ascii', 'ignore').decode('ascii')
    # Remplacer tout caractère non alphanumérique par underscore
    safe = re.sub(r'[^A-Za-z0-9\-]', '_', raw)
    # Réduire les underscores consécutifs
    safe = re.sub(r'_+', '_', safe).strip('_')
    return safe or "dem"


def _layer_name_from_path(out_path):
    """Extrait un nom d'affichage propre depuis un chemin de fichier."""
    return os.path.splitext(os.path.basename(out_path))[0]


def _groupe_sur_les_rasters(nom):
    """Groupe posé juste au-dessus du premier raster : les images se voient,
    et ne cachent ni le plan ni les points déjà affichés."""
    racine = QgsProject.instance().layerTreeRoot()
    groupe = racine.findGroup(nom)
    if groupe is not None:
        return groupe
    enfants = racine.children()
    for i, enfant in enumerate(enfants):
        noeuds = [enfant] if hasattr(enfant, "layer") else enfant.findLayers()
        if any(isinstance(n.layer(), QgsRasterLayer) for n in noeuds):
            return racine.insertGroup(i, nom)
    return racine.addGroup(nom)


def _add_to_mnt_group(path, name, dem_crs, add_to_project=True):
    """Charge un GeoTIFF dans QGIS sous le groupe 'Traitement MNT'.
    'name' est utilisé comme nom d'affichage dans le panneau des couches."""
    if not path or not os.path.exists(path):
        return None
    if not add_to_project:
        return None          # le fichier est écrit ; rien à cacher au projet
    rl = QgsRasterLayer(path, name, "gdal")
    if not rl.isValid():
        return None
    rl.setCrs(dem_crs)
    QgsProject.instance().addMapLayer(rl, False)
    if add_to_project:
        _groupe_sur_les_rasters("Traitement MNT").addLayer(rl)
    return rl


# ── Hillshade ────────────────────────────────────────────────────────
def hillshade(dem_layer, out_path=None, zfactor=1.0, azimuth=315.0, altitude=35.0,
              context=None, feedback=None, addProject=True):
    """Ombrage solaire simple. Priorité : rvt.vis → GDAL."""
    fb = SafeFeedback(feedback)
    if not dem_layer or not dem_layer.isValid():
        fb.reportError("MNT invalide."); return None

    dem_crs  = dem_layer.crs()
    name     = _src_name(dem_layer)
    out_path = out_path or os.path.join(tempfile.gettempdir(), f"hs_{name}.tif")

    if _rvt_available():
        try:
            import rvt.vis
            arr, rx, ry, nd = _read_dem_as_array(dem_layer)
            result = rvt.vis.hillshade(dem=arr, resolution_x=rx, resolution_y=ry,
                sun_azimuth=float(azimuth), sun_elevation=float(altitude),
                ve_factor=float(zfactor), no_data=nd)
            _save_array_as_geotiff(result, dem_layer, out_path)
            _add_to_mnt_group(out_path, _layer_name_from_path(out_path), dem_crs, addProject)
            fb.pushInfo(f"Hillshade RVT → {out_path}")
            return out_path
        except Exception as e:
            fb.reportError(f"rvt.vis.hillshade : {e} — fallback GDAL")

    alg = _choose_alg(["gdal:hillshade"])
    if alg:
        try:
            processing.run(alg, {
                "INPUT": dem_layer.dataProvider().dataSourceUri(), "BAND": 1,
                "Z_FACTOR": float(zfactor), "AZIMUTH": float(azimuth),
                "ALTITUDE": float(altitude), "COMPUTE_EDGES": True,
                "OUTPUT": out_path}, context=context, feedback=feedback)
            _add_to_mnt_group(out_path, _layer_name_from_path(out_path), dem_crs, addProject)
            return out_path
        except Exception as e:
            fb.reportError(f"GDAL hillshade : {e}")
    return None


# ── Hillshade multidirectionnel ──────────────────────────────────────
def multidirectional_hillshade(dem_layer, out_path=None, nr_directions=16,
                                sun_elevation=35, zfactor=1.0,
                                context=None, feedback=None, addProject=True):
    """Hillshade multidirectionnel (moyenne sur N directions). rvt.vis → GDAL."""
    fb = SafeFeedback(feedback)
    if not dem_layer or not dem_layer.isValid():
        fb.reportError("MNT invalide."); return None

    dem_crs  = dem_layer.crs()
    name     = _src_name(dem_layer)
    out_path = out_path or os.path.join(tempfile.gettempdir(), f"mhs_{name}.tif")

    if _rvt_available():
        try:
            import rvt.vis, numpy as np
            arr, rx, ry, nd = _read_dem_as_array(dem_layer)
            mhs = rvt.vis.multi_hillshade(dem=arr, resolution_x=rx, resolution_y=ry,
                nr_directions=int(nr_directions), sun_elevation=float(sun_elevation),
                ve_factor=float(zfactor), no_data=nd)
            mean = np.nanmean(mhs, axis=0) if mhs.ndim == 3 else mhs
            _save_array_as_geotiff(mean, dem_layer, out_path)
            _add_to_mnt_group(out_path, _layer_name_from_path(out_path), dem_crs, addProject)
            fb.pushInfo(f"Multi-hillshade RVT ({nr_directions} dir.) → {out_path}")
            return out_path
        except Exception as e:
            fb.reportError(f"rvt.vis.multi_hillshade : {e} — fallback GDAL")

    alg = _choose_alg(["gdal:hillshade"])
    if alg:
        try:
            processing.run(alg, {
                "INPUT": dem_layer.dataProvider().dataSourceUri(), "BAND": 1,
                "Z_FACTOR": float(zfactor), "COMPUTE_EDGES": True,
                "MULTIDIRECTIONAL": True, "OUTPUT": out_path},
                context=context, feedback=feedback)
            _add_to_mnt_group(out_path, _layer_name_from_path(out_path), dem_crs, addProject)
            return out_path
        except Exception as e:
            fb.reportError(f"GDAL multi-hillshade : {e}")
    return None


# ── Pente ────────────────────────────────────────────────────────────
def slope(dem_layer, out_path=None, zfactor=1.0, output_units="degree",
          context=None, feedback=None, addProject=True):
    """Pente. Priorité : rvt.vis → GDAL."""
    fb = SafeFeedback(feedback)
    if not dem_layer or not dem_layer.isValid():
        fb.reportError("MNT invalide."); return None

    dem_crs  = dem_layer.crs()
    name     = _src_name(dem_layer)
    out_path = out_path or os.path.join(tempfile.gettempdir(), f"slope_{name}.tif")
    units    = output_units if output_units in ("degree", "percent", "radian") else "degree"

    if _rvt_available():
        try:
            import rvt.vis
            arr, rx, ry, nd = _read_dem_as_array(dem_layer)
            d = rvt.vis.slope_aspect(dem=arr, resolution_x=rx, resolution_y=ry,
                output_units=units, ve_factor=float(zfactor), no_data=nd)
            _save_array_as_geotiff(d["slope"], dem_layer, out_path)
            _add_to_mnt_group(out_path, _layer_name_from_path(out_path), dem_crs, addProject)
            fb.pushInfo(f"Pente RVT ({units}) → {out_path}")
            return out_path
        except Exception as e:
            fb.reportError(f"rvt.vis.slope_aspect : {e} — fallback GDAL")

    alg = _choose_alg(["gdal:slope"])
    if alg:
        try:
            processing.run(alg, {
                "INPUT": dem_layer.dataProvider().dataSourceUri(), "BAND": 1,
                "SCALE": float(zfactor), "AS_PERCENT": (units == "percent"),
                "COMPUTE_EDGES": True, "OUTPUT": out_path},
                context=context, feedback=feedback)
            _add_to_mnt_group(out_path, _layer_name_from_path(out_path), dem_crs, addProject)
            return out_path
        except Exception as e:
            fb.reportError(f"GDAL slope : {e}")
    return None


# ── Sky-View Factor + Openness ───────────────────────────────────────
def sky_view_factor(dem_layer, out_path=None, svf_n_dir=16, svf_r_max=10,
                    zfactor=1.0, compute_svf=True, compute_opns=True,
                    compute_asvf=False, context=None, feedback=None, addProject=True):
    """SVF + Openness positive via rvt.vis. Nécessite rvt-py."""
    fb = SafeFeedback(feedback)
    if not dem_layer or not dem_layer.isValid():
        fb.reportError("MNT invalide."); return {}
    if not _rvt_available():
        fb.reportError("rvt-py non installé (pip install rvt-py)."); return {}

    import rvt.vis
    dem_crs  = dem_layer.crs()
    name     = _src_name(dem_layer)
    base_dir = out_path if (out_path and os.path.isdir(out_path)) else (
               os.path.dirname(out_path) if out_path else tempfile.gettempdir())

    try:
        arr, rx, ry, nd = _read_dem_as_array(dem_layer)
        res = (rx + ry) / 2.0
        d = rvt.vis.sky_view_factor(dem=arr, resolution=res,
            compute_svf=compute_svf, compute_opns=compute_opns,
            compute_asvf=compute_asvf, svf_n_dir=int(svf_n_dir),
            svf_r_max=int(svf_r_max), ve_factor=float(zfactor), no_data=nd)
        results = {}
        if compute_svf and d.get("svf") is not None:
            p = os.path.join(base_dir, f"SVF_{name}.tif")
            _save_array_as_geotiff(d["svf"], dem_layer, p)
            _add_to_mnt_group(p, _layer_name_from_path(p), dem_crs, addProject)
            results["svf"] = p
        if compute_opns and d.get("opns") is not None:
            p = os.path.join(base_dir, f"OpenPos_{name}.tif")
            _save_array_as_geotiff(d["opns"], dem_layer, p)
            _add_to_mnt_group(p, _layer_name_from_path(p), dem_crs, addProject)
            results["opns"] = p
        if compute_asvf and d.get("asvf") is not None:
            p = os.path.join(base_dir, f"ASVF_{name}.tif")
            _save_array_as_geotiff(d["asvf"], dem_layer, p)
            _add_to_mnt_group(p, _layer_name_from_path(p), dem_crs, addProject)
            results["asvf"] = p
        return results
    except Exception as e:
        fb.reportError(f"SVF : {e}"); return {}


# ── Ouverture négative ───────────────────────────────────────────────
def openness_negative(dem_layer, out_path=None, svf_n_dir=16, svf_r_max=10,
                       zfactor=1.0, context=None, feedback=None, addProject=True):
    """Ouverture négative (DEM inversé) via rvt.vis."""
    fb = SafeFeedback(feedback)
    if not dem_layer or not dem_layer.isValid():
        fb.reportError("MNT invalide."); return None
    if not _rvt_available():
        fb.reportError("rvt-py non installé."); return None

    import rvt.vis
    dem_crs  = dem_layer.crs()
    name     = _src_name(dem_layer)
    out_path = out_path or os.path.join(tempfile.gettempdir(), f"OpenNeg_{name}.tif")

    try:
        arr, rx, ry, nd = _read_dem_as_array(dem_layer)
        d = rvt.vis.sky_view_factor(dem=-arr, resolution=(rx+ry)/2.0,
            compute_svf=False, compute_opns=True,
            svf_n_dir=int(svf_n_dir), svf_r_max=int(svf_r_max),
            ve_factor=float(zfactor), no_data=nd)
        if d.get("opns") is None:
            fb.reportError("Ouverture négative : résultat vide."); return None
        _save_array_as_geotiff(d["opns"], dem_layer, out_path)
        _add_to_mnt_group(out_path, _layer_name_from_path(out_path), dem_crs, addProject)
        return out_path
    except Exception as e:
        fb.reportError(f"Ouverture négative : {e}"); return None


# ── SLRM ─────────────────────────────────────────────────────────────
def slrm(dem_layer, out_path=None, radius_cell=20, zfactor=1.0,
         context=None, feedback=None, addProject=True):
    """Simple Local Relief Model via rvt.vis.slrm."""
    fb = SafeFeedback(feedback)
    if not dem_layer or not dem_layer.isValid():
        fb.reportError("MNT invalide."); return None
    if not _rvt_available():
        fb.reportError("rvt-py non installé."); return None

    import rvt.vis
    dem_crs  = dem_layer.crs()
    name     = _src_name(dem_layer)
    out_path = out_path or os.path.join(tempfile.gettempdir(), f"SLRM_{name}.tif")

    try:
        arr, rx, ry, nd = _read_dem_as_array(dem_layer)
        result = rvt.vis.slrm(dem=arr, radius_cell=int(radius_cell),
                               ve_factor=float(zfactor), no_data=nd)
        _save_array_as_geotiff(result, dem_layer, out_path)
        _add_to_mnt_group(out_path, _layer_name_from_path(out_path), dem_crs, addProject)
        return out_path
    except Exception as e:
        fb.reportError(f"SLRM : {e}"); return None


# ── VAT ──────────────────────────────────────────────────────────────
def _lisser(image, fenetre):
    """Moyenne glissante qui ignore les pixels vides.

    Le filtre de scipy est une somme courante : un seul pixel vide y contamine
    toute la fin de la ligne puis de la colonne, et l'image sort blanche.
    """
    import numpy as np
    from scipy.ndimage import uniform_filter
    vides = np.isnan(image)
    if not vides.any():
        return uniform_filter(image, size=fenetre)
    somme = uniform_filter(np.where(vides, 0.0, image), size=fenetre)
    poids = uniform_filter((~vides).astype(float), size=fenetre)
    lisse = somme / np.maximum(poids, 1e-9)
    lisse[vides] = np.nan
    return lisse


def VAT(dem_layer, out_path=None, context=None, type_terrain=0,
        vat_window=5, zfactor=1.0, feedback=None, addProject=True):
    """VAT via rvt.vis (SVF 50% + hillshade 25% + pente 25%).
    Fallback automatique vers le plugin QGIS rvt:rvt_blender si rvt-py absent."""
    fb = SafeFeedback(feedback)
    if not dem_layer or not dem_layer.isValid():
        fb.reportError("MNT invalide."); return None

    dem_crs  = dem_layer.crs()
    name     = _src_name(dem_layer)
    out_path = out_path or os.path.join(tempfile.gettempdir(), f"VAT_{name}.tif")

    # ── Priorité 1 : rvt.vis (calcul numpy pur, aucun fichier intermédiaire) ──
    if _rvt_available():
        try:
            import rvt.vis, numpy as np
            arr, rx, ry, nd = _read_dem_as_array(dem_layer)
            res = (rx + ry) / 2.0

            # SVF
            d_svf = rvt.vis.sky_view_factor(dem=arr, resolution=res,
                compute_svf=True, compute_opns=False, compute_asvf=False,
                svf_n_dir=16, svf_r_max=10, ve_factor=float(zfactor), no_data=nd)
            svf_arr = d_svf.get("svf")

            # Hillshade
            hs_arr = rvt.vis.hillshade(dem=arr, resolution_x=rx, resolution_y=ry,
                sun_azimuth=315, sun_elevation=35,
                ve_factor=float(zfactor), no_data=nd)

            # Pente
            d_slp = rvt.vis.slope_aspect(dem=arr, resolution_x=rx, resolution_y=ry,
                output_units="degree", ve_factor=float(zfactor), no_data=nd)
            slp_arr = d_slp.get("slope")

            if svf_arr is None or slp_arr is None:
                raise ValueError("SVF ou pente vides.")

            def _norm(a):
                mn, mx = np.nanmin(a), np.nanmax(a)
                return (a - mn) / (mx - mn + 1e-10) if mx > mn else np.zeros_like(a)

            vat = 0.50 * _norm(svf_arr) + 0.25 * _norm(hs_arr) + 0.25 * _norm(slp_arr)

            if vat_window and int(vat_window) > 1:
                try:
                    vat = _lisser(vat, int(vat_window))
                except ImportError:
                    pass  # scipy absent : pas de lissage

            _save_array_as_geotiff(vat, dem_layer, out_path)
            _add_to_mnt_group(out_path, _layer_name_from_path(out_path), dem_crs, addProject)
            fb.pushInfo(f"VAT RVT → {out_path}")
            return out_path

        except Exception as e:
            fb.reportError(f"rvt VAT : {e} — tentative plugin QGIS RVT")

    # ── Fallback : plugin QGIS rvt:rvt_blender ──────────────────────
    alg = _choose_alg(["rvt:rvt_blender"])
    if alg:
        try:
            processing.run(alg, {
                "INPUT": dem_layer.dataProvider().dataSourceUri(),
                "BLEND_COMBINATION": 0, "TERRAIN_TYPE": int(type_terrain),
                "SAVE_AS_8BIT": False, "OUTPUT": out_path},
                context=context, feedback=feedback)
            _add_to_mnt_group(out_path, _layer_name_from_path(out_path), dem_crs, addProject)
            return out_path
        except Exception as e:
            fb.reportError(f"Plugin RVT blender : {e}")

    fb.reportError("VAT impossible : rvt-py non installé et plugin QGIS RVT absent.")
    return None
