# -*- coding: utf-8 -*-
"""
SpeleoTools Plugin for QGIS 3
Auteur : Urruty Benoit
Description : Interface à onglets pour outils spéléo (épaisseur, MNT, import
              Therion, numérisation de topographies anciennes).
"""
import tempfile
import os
import processing
from qgis.PyQt import QtWidgets, uic
from qgis.PyQt.QtCore import Qt
from qgis.core import (
    QgsProject, QgsRasterLayer, QgsVectorLayer, QgsFeature, QgsWkbTypes,
    QgsFeatureRequest, QgsMessageLog, Qgis, QgsVectorFileWriter,
    QgsApplication, QgsCoordinateReferenceSystem,
    QgsExpression, QgsProcessingContext
)
from .speleo_compat import TYPE_DOUBLE, TYPE_STRING, field as _field
from . import speleo_encoding as senc
from .coupe_speleo_core import nom_abime

from .speleo_utils import *
from .topo_ancienne_tab import TopoAncienneMixin, PointCollectorTool
from .coupe_geol_tab import CoupeGeologiqueMixin
from .therion_tab import TherionMixin
from .conversion_tab import ConversionMixin
from .reseau_tab import ReseauMixin
from .atlas_tab import AtlasMixin
from .controle_tab import ControleMixin
from .speleo_provider import SpeleoToolsProvider
from .interface import InterfaceMixin, meilleur_mnt, peut_etre_mnt

# Que faire d'une géométrie invalide pendant un traitement
_GEOM_SANS_CONTROLE = QgsFeatureRequest.GeometryNoCheck
_GEOM_ECARTER = QgsFeatureRequest.GeometrySkipInvalid

# Charger l'interface .ui
FORM_CLASS, _ = uic.loadUiType(os.path.join(os.path.dirname(__file__), 'speleo_dialog.ui'))

class SpeleoToolsDialog(TopoAncienneMixin, CoupeGeologiqueMixin, TherionMixin,
                        ConversionMixin, ReseauMixin, AtlasMixin,
                        ControleMixin, InterfaceMixin,
                        QtWidgets.QDialog, FORM_CLASS):
    def __init__(self, parent=None, iface=None):
        super(SpeleoToolsDialog, self).__init__(parent)
        self.iface = iface
        if self.iface is None:
            from qgis.utils import iface as _iface
            self.iface = _iface
        self.setupUi(self)

        # Remplir les combobox avec les couches existantes
        self.populate_layers()

        # Connexions signaux → slots
        # Onglet 1
        # self.btnImport.clicked.connect(self.import_data)
        # self.btnApplyStyle.clicked.connect(self.apply_style)
        # Onglet 2
        self.btnBrowse.clicked.connect(self.browse_output)
        self.btnRunThickness.clicked.connect(self.run_thickness)
        # Onglet 4
        self.btnRunProspect.clicked.connect(self.run_mnt_analysis)
        self.btnBrowseOutput.clicked.connect(self.selectOutputDir)
        # Onglet 5 — Import Therion
        self.btnBrowseTherionShp.clicked.connect(lambda: self._browse_dir(self.editTherionShpPath))
        self.btnBrowseTherionGpkg.clicked.connect(lambda: self._browse_dir(self.editTherionGpkgPath))
        self.btnStyleAreas2D.clicked.connect(lambda: self._browse_qml(self.editStyleAreas2D))
        self.btnStyleLines2D.clicked.connect(lambda: self._browse_qml(self.editStyleLines2D))
        self.btnStylePoints2D.clicked.connect(lambda: self._browse_qml(self.editStylePoints2D))
        self.btnStyleOutline2D.clicked.connect(lambda: self._browse_qml(self.editStyleOutline2D))
        self.btnStyleShots3D.clicked.connect(lambda: self._browse_qml(self.editStyleShots3D))
        self.btnStyleStations3D.clicked.connect(lambda: self._browse_qml(self.editStyleStations3D))
        self.btnStyleWalls3D.clicked.connect(lambda: self._browse_qml(self.editStyleWalls3D))
        self.btnRunTherion.clicked.connect(self.run_therion_import)
        self.chkGroupLayers.toggled.connect(self.editGroupName.setEnabled)
        # Onglet 6 — Topo ancienne
        self._ta_init()
        # Onglet 7 — Coupe géologique
        self._cg_init()
        self.comboCgMesures.currentIndexChanged.connect(self._cg_remplir_champs_mesures)
        self.comboCgPoints3D.currentIndexChanged.connect(self._cg_remplir_champs_points)
        self.btnCgTableCouleurs.clicked.connect(self._cg_browse_table_couleurs)

        QgsProject.instance().layerWasAdded.connect(self.populate_layers)
        QgsProject.instance().layersRemoved.connect(self.populate_layers)
        self._signals_connected = True

        # Pré-remplir les chemins de styles avec les QML du dossier styles_therion/
        self._prefill_style_paths()

        # Onglet Therion, en tête : c'est par là que commence une cavité
        self._th_init()
        # Page Convertir une topo
        self._cv_init()
        # Page Réunir ou compléter
        self._rs_init()
        # Page Atlas PDF
        self._at_init()
        # Page Contrôler un projet
        self._ct_init()

        # Message d’état initial
        self.textLog.setPlainText("SpeleoTools prêt à l'emploi.\n")

        # Navigation et présentation, une fois tous les outils construits
        self._ui_init()
        self.populate_layers()

    # ======================================================================
    # --- MÉTHODES GÉNÉRALES ---

    def populate_layers(self, *args):
        """Met à jour les listes de couches disponibles dans QGIS.
        Stocke l'ID de la couche comme userData pour éviter les collisions de noms."""
        combos_mnt = [self.comboDEM, self.comboProspectDEM, self.comboCgDEM]
        self._at_mnts()
        self._ct_mnts()
        combos_raster = [self.comboTaPlanLayer, self.comboTaCoupeLayer,
                         self.comboCgRaster]
        combos_vector = [self.comboCave]
        combos_lines  = [self.comboTaPlanLine, self.comboTaCoupeLine]   # lignes + choix par défaut
        combos_points = [self.comboTaRefLayer]                          # points seulement
        combos_lignes_opt = [self.comboCgFailles, self.comboCgCavites]  # lignes, « aucune »
        combos_points_opt = [self.comboCgMesures, self.comboCgPoints3D]  # points, « aucune »
        combos_polygones = [self.comboCgGeol]                           # polygones seulement

        # Mémoriser les sélections courantes (par ID)
        def current_id(combo):
            return combo.currentData(Qt.ItemDataRole.UserRole)

        all_combos = (combos_mnt + combos_raster + combos_vector + combos_lines + combos_points
                      + combos_lignes_opt + combos_points_opt + combos_polygones)
        prev_ids = {c: current_id(c) for c in all_combos}

        for combo in all_combos:
            combo.blockSignals(True)
            combo.clear()
        for combo in combos_lines:
            combo.addItem("— tracé SpeleoTools —", "")
        for combo in combos_points + combos_lignes_opt + combos_points_opt:
            combo.addItem("— aucune —", "")

        couches = sorted(QgsProject.instance().mapLayers().values(),
                         key=lambda c: c.name().lower())
        for layer in couches:
            if peut_etre_mnt(layer):
                for combo in combos_mnt:
                    combo.addItem(layer.name(), layer.id())
            if isinstance(layer, QgsRasterLayer):
                for combo in combos_raster:
                    combo.addItem(layer.name(), layer.id())
            elif isinstance(layer, QgsVectorLayer):
                for combo in combos_vector:
                    combo.addItem(layer.name(), layer.id())
                if layer.geometryType() == QgsWkbTypes.LineGeometry:
                    for combo in combos_lines:
                        combo.addItem(layer.name(), layer.id())
                if layer.geometryType() == QgsWkbTypes.LineGeometry:
                    for combo in combos_lignes_opt:
                        combo.addItem(layer.name(), layer.id())
                if layer.geometryType() == QgsWkbTypes.PointGeometry:
                    for combo in combos_points + combos_points_opt:
                        combo.addItem(layer.name(), layer.id())
                if layer.geometryType() == QgsWkbTypes.PolygonGeometry:
                    for combo in combos_polygones:
                        combo.addItem(layer.name(), layer.id())

        for combos, manque in (
                (combos_mnt, "— ajoutez un MNT à la carte —"),
                (combos_vector, "— ajoutez une couche à la carte —")):
            for combo in combos:
                if not combo.count():
                    combo.addItem(manque, "")

        # Restaurer les sélections précédentes. Tant que rien n'a été choisi,
        # proposer le raster qui ressemble à un MNT, et la polygonale 3D.
        devine = {}
        if not getattr(self, "_mnt_choisi", False):
            mnt = meilleur_mnt(couches)
            devine = {c: mnt.id() for c in combos_mnt} if mnt else {}
        if not prev_ids.get(self.comboCave):
            devine.update({self.comboCave: c.id() for c in couches
                           if c.name().startswith("Cheminements 3D")})
        for combo in all_combos:
            prev = devine.get(combo) or prev_ids.get(combo)
            if prev:
                idx = combo.findData(prev, Qt.ItemDataRole.UserRole)
                if idx >= 0:
                    combo.setCurrentIndex(idx)
            combo.blockSignals(False)

        # Les listes de champs suivent la couche choisie, y compris quand
        # l'index n'a pas changé (une seule couche candidate, par exemple).
        for nom in ("_cg_remplir_champs", "_cg_remplir_champs_mesures",
                    "_cg_remplir_champs_points"):
            fonction = getattr(self, nom, None)
            if fonction is None:
                continue
            try:
                fonction()
            except Exception as e:
                QgsMessageLog.logMessage("populate_layers/%s : %s" % (nom, e),
                                         "SpeleoTools", Qgis.Warning)

    def disconnect_project_signals(self):
        """Débranche les signaux du projet (appelé au déchargement du plugin :
        sans cela, un dialogue détruit continue d'être appelé)."""
        if not getattr(self, "_signals_connected", False):
            return
        for signal in (QgsProject.instance().layerWasAdded,
                       QgsProject.instance().layersRemoved):
            try:
                signal.disconnect(self.populate_layers)
            except (TypeError, RuntimeError):
                pass
        self._signals_connected = False

    def closeEvent(self, event):
        if not self._th_abandonner():
            event.ignore()
            return
        # l'outil de clic éventuellement actif ne doit pas survivre à la fenêtre
        try:
            tool = self.iface.mapCanvas().mapTool()
            from .coupe_geol_tab import LinePickerTool
            if isinstance(tool, (PointCollectorTool, LinePickerTool)):
                self.iface.mapCanvas().unsetMapTool(tool)
        except Exception:
            pass
        self._ui_retenir_fenetre()
        super(SpeleoToolsDialog, self).closeEvent(event)

    def get_layer_by_name(self, name):
        """Retourne une couche par son nom (premier résultat)."""
        layers = QgsProject.instance().mapLayersByName(name)
        return layers[0] if layers else None

    def get_layer_by_combo(self, combo):
        """Retourne la couche sélectionnée dans un combobox via son ID stocké."""
        layer_id = combo.currentData(Qt.ItemDataRole.UserRole)
        if layer_id:
            layer = QgsProject.instance().mapLayer(layer_id)
            if layer:
                return layer
        if layer_id == "":
            return None          # entrée « par défaut » explicite
        # Fallback par nom
        return self.get_layer_by_name(combo.currentText())

    def log(self, message):
        """Ajoute un message dans le journal"""
        self.textLog.append(message)
        print("[SpeleoTools] " + message)

    # ======================================================================
    # --- ONGLET 1 : IMPORT & STYLES ---


    def apply_style(self):
        """Applique un style symbolique de base"""
        style_name = self.comboStyle.currentText()
        self.log(f"Application du style '{style_name}' (non encore implémenté).")
        QtWidgets.QMessageBox.information(self, "Style", f"Le style '{style_name}' sera appliqué prochainement.")

    # ======================================================================
    # --- ONGLET 2 : ÉPAISSEUR DE ROCHE ---

    #a faire conversion dans le crs des données vecteurs
    def browse_output(self):
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Choisir le fichier de sortie", "", "GeoPackage (*.gpkg)")
        if path:
            if not path.endswith(".gpkg"):
                path += ".gpkg"
            self.lineOutput.setText(path)

    def selectOutputDir(self):
        """Dossier de sortie pour l'onglet Traitement MNT."""
        d = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Choisir le dossier de sortie",
            self.editOutputDir.text().strip() or os.path.expanduser("~"))
        if d:
            self.editOutputDir.setText(d)

    def _safe_name(self, name):
        """Génère un nom de fichier sûr : ASCII, alphanum + tirets, sans underscores multiples."""
        import unicodedata, re as _re
        base = os.path.splitext(name)[0]
        base = unicodedata.normalize('NFKD', base).encode('ascii', 'ignore').decode('ascii')
        safe = "".join(c if c.isalnum() or c == '-' else '_' for c in base)
        safe = _re.sub(r'_+', '_', safe).strip('_')
        return safe or "dem"

    def run_thickness(self):
        dem_name = self.comboDEM.currentText()
        cave_name = self.comboCave.currentText()
        out_path = self.lineOutput.text().strip()
        layername = self.LayerName.text()

        if not dem_name or not cave_name:
            QtWidgets.QMessageBox.warning(self, "Erreur", "Sélectionne un DEM et une couche de cavité.")
            return

        raster = self.get_layer_by_combo(self.comboDEM)
        vec = self.get_layer_by_combo(self.comboCave)
        if raster is None or vec is None:
            QtWidgets.QMessageBox.warning(self, "Erreur", "Impossible de trouver les couches sélectionnées.")
            return

        try:
            self.log(f"Début calcul d'épaisseur entre '{cave_name}' et '{dem_name}'...")
            self.progressThickness.setValue(10)
            QtWidgets.QApplication.processEvents()

            out = out_path if out_path else None
            mem = compute_thickness(raster, vec, out_path=out, layer_name=layername)

            self.progressThickness.setValue(80)
            QtWidgets.QApplication.processEvents()
            self.progressThickness.setValue(100)

            if out:
                self.annoncer(f"Épaisseur calculée et enregistrée dans {out}")
            else:
                self.annoncer("Épaisseur calculée : la couche est sur la carte.")
        except Exception as e:
            self.log(f"Erreur run_thickness : {e}")
            QtWidgets.QMessageBox.critical(self, "Erreur", f"Une erreur est survenue :\n{e}")
        finally:
            self.progressThickness.setValue(0)
            
    def run_mnt_analysis(self):
        dem_layer = self.get_layer_by_combo(self.comboProspectDEM)
        if not dem_layer or not dem_layer.isValid():
            QtWidgets.QMessageBox.warning(self, "Erreur", "Sélectionne un MNT valide.")
            return

        add_to_project = self.AddlayerMNT.isChecked()
        zfactor        = float(self.spinZFactor.value())
        vat_window     = int(self.spinVATWindow.value())

        do_hillshade = self.chkHillshade.isChecked()
        hs_azimuth   = float(self.spinHsAzimuth.value())
        hs_elevation = float(self.spinHsElevation.value())

        do_multidh   = self.chkMultiHillshade.isChecked()
        mhs_dirs     = int(self.spinMhsDirections.value())
        mhs_elev     = float(self.spinMhsElevation.value())

        do_slope     = self.chkSlope.isChecked()
        slope_units  = self.comboSlopeUnit.currentText()

        do_svf       = self.chkSVF.isChecked()
        svf_radius   = int(self.spinSvfRadius.value())
        svf_dirs     = int(self.spinSvfDirs.value())

        do_openness  = self.chkOpenness.isChecked()
        do_opns_neg  = self.chkOpennessNeg.isChecked()

        do_slrm      = self.chkSLRM.isChecked()
        slrm_radius  = int(self.spinSlrmRadius.value())

        do_vat       = self.chkVAT.isChecked()

        # Azimuts custom
        custom_azimuths = []
        txt = self.editAzimuths.text().strip()
        if txt:
            try:
                custom_azimuths = [float(a.strip()) for a in txt.split(',') if a.strip()]
            except ValueError:
                self.log("[WARN] Azimuts invalides — ignorés.")

        # Dossier de sortie
        out_dir = self.editOutputDir.text().strip() or tempfile.gettempdir()
        try:
            os.makedirs(out_dir, exist_ok=True)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "Erreur dossier", str(e))
            return

        # Nom de base propre pour les fichiers de sortie
        base = self._safe_name(dem_layer.name())
        def outpath(suffix):
            return os.path.join(out_dir, f"{base}_{suffix}.tif")

        self.textLog.clear()
        tasks = sum([do_hillshade, do_multidh, do_slope, do_svf,
                     do_openness, do_opns_neg, do_slrm, do_vat,
                     bool(custom_azimuths)])
        total = max(tasks, 1)
        step  = 0

        self.log(f"Analyse MNT '{dem_layer.name()}' → {out_dir}")

        try:
            if do_hillshade:
                self.log(f" ☀ Hillshade (az={hs_azimuth}°, élév={hs_elevation}°)…")
                hillshade(dem_layer, out_path=outpath('hillshade'), zfactor=zfactor,
                          azimuth=hs_azimuth, altitude=hs_elevation,
                          addProject=add_to_project)
                step += 1; self.progressProspect.setValue(int(step/total*100))

            if do_multidh:
                self.log(f" 🌐 Multi-hillshade ({mhs_dirs} directions)…")
                multidirectional_hillshade(dem_layer, out_path=outpath('multidh'),
                          nr_directions=mhs_dirs, sun_elevation=mhs_elev,
                          zfactor=zfactor, addProject=add_to_project)
                step += 1; self.progressProspect.setValue(int(step/total*100))

            if do_slope:
                self.log(f" 📐 Pente ({slope_units})…")
                slope(dem_layer, out_path=outpath('slope'), zfactor=zfactor,
                      output_units=slope_units, addProject=add_to_project)
                step += 1; self.progressProspect.setValue(int(step/total*100))

            if do_svf:
                self.log(f" 🌌 SVF (r={svf_radius}px, {svf_dirs} dir.)…")
                sky_view_factor(dem_layer, out_path=out_dir,
                    svf_n_dir=svf_dirs, svf_r_max=svf_radius,
                    zfactor=zfactor, compute_svf=True,
                    compute_opns=do_openness, addProject=add_to_project)
                step += 1; self.progressProspect.setValue(int(step/total*100))
            elif do_openness:
                self.log(f" 🔭 Ouverture positive (r={svf_radius}px)…")
                sky_view_factor(dem_layer, out_path=out_dir,
                    svf_n_dir=svf_dirs, svf_r_max=svf_radius,
                    zfactor=zfactor, compute_svf=False,
                    compute_opns=True, addProject=add_to_project)
                step += 1; self.progressProspect.setValue(int(step/total*100))

            if do_opns_neg:
                self.log(f" 🔭 Ouverture négative…")
                openness_negative(dem_layer, out_path=outpath('opns_neg'),
                    svf_n_dir=svf_dirs, svf_r_max=svf_radius,
                    zfactor=zfactor, addProject=add_to_project)
                step += 1; self.progressProspect.setValue(int(step/total*100))

            if do_slrm:
                self.log(f" 📊 SLRM (rayon={slrm_radius}px)…")
                slrm(dem_layer, out_path=outpath('slrm'),
                     radius_cell=slrm_radius, zfactor=zfactor,
                     addProject=add_to_project)
                step += 1; self.progressProspect.setValue(int(step/total*100))

            if do_vat:
                self.log(f" 🏛 VAT (fenêtre={vat_window})…")
                VAT(dem_layer, out_path=outpath('vat'),
                    vat_window=vat_window, zfactor=zfactor,
                    addProject=add_to_project)
                step += 1; self.progressProspect.setValue(int(step/total*100))

            for az in custom_azimuths:
                self.log(f" ☀ Hillshade azimut {az}°…")
                hillshade(dem_layer, out_path=outpath(f'hs_az{int(az)}'),
                          zfactor=zfactor, azimuth=az, altitude=hs_elevation,
                          addProject=add_to_project)
            if custom_azimuths:
                step += 1; self.progressProspect.setValue(int(step/total*100))

            self.progressProspect.setValue(100)
            self.log("✓ Analyse MNT terminée.")
            self.annoncer(f"Analyse du MNT terminée, fichiers dans {out_dir}")

        except Exception as e:
            self.log(f"[ERROR] {e}")
            QtWidgets.QMessageBox.critical(self, "Erreur", str(e))
            self.progressProspect.setValue(0)

     # ======================================================================
    # --- ONGLET 5 : Import Therion ---

    def _browse_dir(self, line_edit):
        start = line_edit.text().strip() or os.path.expanduser("~")
        d = QtWidgets.QFileDialog.getExistingDirectory(self, "Choisir un dossier", start)
        if d:
            line_edit.setText(d)

    def _browse_qml(self, line_edit):
        start = os.path.dirname(line_edit.text().strip()) or os.path.expanduser("~")
        f, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Choisir un style QML", start, "Fichiers QML (*.qml)")
        if f:
            line_edit.setText(f)

    def _prefill_style_paths(self):
        """Pré-remplit les champs de style avec les QML inclus dans le plugin
        (dossier styles_therion/). L'utilisateur peut les modifier librement.
        Un champ déjà rempli n'est pas écrasé."""
        plugin_dir = os.path.dirname(__file__)
        styles_dir = os.path.join(plugin_dir, "styles_therion")

        # Correspondance widget → nom de fichier QML
        mapping = {
            self.editStyleAreas2D:    "Style_Area2D.qml",
            self.editStyleLines2D:    "Style_Ligne2D.qml",
            self.editStylePoints2D:   "Style_Point2D.qml",
            self.editStyleOutline2D:  "Style_Outline2D.qml",
            self.editStyleShots3D:    "Style_Shots3D.qml",
            self.editStyleStations3D: "Style_Stations3D.qml",
            self.editStyleWalls3D:    "Style_Wall3D.qml",
        }

        for widget, filename in mapping.items():
            # Ne pas écraser si déjà rempli par l'utilisateur
            if widget.text().strip():
                continue
            full_path = os.path.join(styles_dir, filename)
            if os.path.isfile(full_path):
                widget.setText(full_path)
            else:
                # Fichier absent : mettre le chemin en placeholder (grisé)
                widget.setPlaceholderText(
                    f"{os.path.join('styles_therion', filename)} (introuvable)"
                )

    def _tlog(self, msg):
        self.textLogTherion.append(msg)
        QtWidgets.QApplication.processEvents()

    def _fix_shp(self, source):
        """Répare les géométries avec native:fixgeometries.
        `source` est une couche déjà ouverte (avec son encodage) ou un chemin ;
        la couche réparée hérite du texte déjà décodé. En cas d'échec, la
        source est renvoyée telle quelle."""
        label = source.name() if isinstance(source, QgsVectorLayer) else os.path.basename(source)
        try:
            result = processing.run(
                "native:fixgeometries",
                {'INPUT': source, 'METHOD': 1, 'OUTPUT': 'TEMPORARY_OUTPUT'}
            )
            fixed = result.get('OUTPUT')
            if fixed and (isinstance(fixed, QgsVectorLayer) and fixed.isValid() or
                          isinstance(fixed, str) and fixed):
                self._tlog(f"   ✔ Géométries réparées : {label}")
                return fixed
        except Exception as e:
            self._tlog(f"   ⚠ fixgeometries échoué ({e}) — couche d'origine utilisée")
        return source

    # ── Outils Processing natifs (plus besoin de geopandas/pandas) ────
    @staticmethod
    def _therion_expr_out(layer):
        """Expression des lignes/aires qui ne doivent PAS être découpées
        sur l'outline : le cheminement, les étiquettes, les écoulements, ce
        qui porte _CLIP = off, et les parois. Le contour étant fait des parois
        elles-mêmes, les découper n'enlèverait que des morceaux utiles là où
        il se recoupe."""
        names = [f.name() for f in layer.fields()]
        parts = []
        if "_TYPE" in names:
            parts.append(""""_TYPE" IN ('centerline', 'water-flow', """
                         """'water_flow', 'label', 'wall')""")
        if "_CLIP" in names:
            parts.append(""""_CLIP" = 'off'""")
        return " OR ".join(parts) if parts else None

    def _run(self, alg, params, controle=None):
        """Lance un traitement. `controle` : que faire des géométries
        invalides (par défaut, le réglage de QGIS : tout arrêter)."""
        contexte = None
        if controle is not None:
            contexte = QgsProcessingContext()
            contexte.setProject(QgsProject.instance())
            contexte.setInvalidGeometryCheck(controle)
        res = processing.run(alg, params, context=contexte)
        sortie = res.get("OUTPUT")
        if contexte is not None and isinstance(sortie, str):
            sortie = contexte.takeResultLayer(sortie) or sortie
        return sortie

    def _therion_clip_on_outline(self, layer, outline, label):
        """Découpe les entités sur l'outline de leur propre scrap.
        Remplace l'overlay GeoPandas par native:intersection + filtre."""
        # Une seule ligne invalide sur 11 000 (un trait réduit à un point)
        # suffirait à arrêter QGIS : on la laisse passer, l'intersection
        # l'élimine. Si elle bute quand même, on l'écarte.
        try:
            params = {
                "INPUT": layer, "OVERLAY": outline,
                "INPUT_FIELDS": [], "OVERLAY_FIELDS": [],
                "OVERLAY_FIELDS_PREFIX": "ol_", "OUTPUT": "TEMPORARY_OUTPUT"}
            try:
                inter = self._run("native:intersection", params,
                                  _GEOM_SANS_CONTROLE)
            except Exception:
                inter = self._run("native:intersection", params,
                                  _GEOM_ECARTER)
                self._tlog(f"   ⚠ {label} : les géométries invalides ont été "
                           "écartées de la découpe")
            names = [f.name() for f in inter.fields()]
            if "_SCRAP_ID" in names and "ol__ID" in names:
                inter = self._run("native:extractbyexpression", {
                    "INPUT": inter, "EXPRESSION": '"_SCRAP_ID" = "ol__ID"',
                    "OUTPUT": "TEMPORARY_OUTPUT"})
            drop = [n for n in [f.name() for f in inter.fields()] if n.startswith("ol_")]
            if drop:
                inter = self._run("native:deletecolumn", {
                    "INPUT": inter, "COLUMN": drop, "OUTPUT": "TEMPORARY_OUTPUT"})
            return self._therion_sans_contour(layer, outline, inter, label)
        except Exception as e:
            self._tlog(f"   ⚠ Découpe {label} impossible ({e}) — entités brutes conservées")
            return layer

    def _therion_sans_contour(self, layer, outline, decoupe, label):
        """Rajoute au résultat de la découpe les dessins des scraps sans
        contour : faute de contour, l'intersection les effacerait."""
        if "_SCRAP_ID" not in [f.name() for f in layer.fields()] or \
                "_ID" not in [f.name() for f in outline.fields()]:
            return decoupe
        connus = {f["_ID"] for f in outline.getFeatures()}
        orphelins = {f["_SCRAP_ID"] for f in layer.getFeatures()} - connus
        orphelins = sorted(QgsExpression.quotedValue(i) for i in orphelins
                           if i is not None and str(i) != "NULL")
        if not orphelins:
            return decoupe
        entiers = self._run("native:extractbyexpression", {
            "INPUT": layer, "OUTPUT": "TEMPORARY_OUTPUT",
            "EXPRESSION": '"_SCRAP_ID" IN (%s)' % ",".join(orphelins)})
        self._tlog(f"   {label} : {len(orphelins)} scrap(s) sans contour, "
                   "gardés sans découpe")
        decoupe.dataProvider().addFeatures(list(entiers.getFeatures()))
        decoupe.updateExtents()
        return decoupe

    def _therion_add_alt_fields(self, layer):
        """Ajoute _ALT, _EASTING, _NORTHING depuis la géométrie (remplace
        les lambda GeoPandas)."""
        out = QgsVectorLayer(
            f"{QgsWkbTypes.displayString(layer.wkbType())}?crs={layer.crs().authid()}",
            layer.name(), "memory")
        out.setCrs(layer.crs())
        dp = out.dataProvider()
        dp.addAttributes(list(layer.fields()) +
                         [_field("_ALT", TYPE_STRING, 16),
                          _field("_EASTING", TYPE_DOUBLE),
                          _field("_NORTHING", TYPE_DOUBLE)])
        out.updateFields()
        feats = []
        for f in layer.getFeatures():
            g = f.geometry()
            if g is None or g.isEmpty():
                continue
            v = next(g.vertices())
            nf = QgsFeature(out.fields())
            nf.setGeometry(g)
            attrs = list(f.attributes())
            z = v.z() if v.is3D() else float("nan")
            attrs += ["" if (z != z) else str(int(round(z))), v.x(), v.y()]
            nf.setAttributes(attrs)
            feats.append(nf)
        dp.addFeatures(feats)
        out.updateExtents()
        return out

    def _therion_save(self, layer, path, layername=None):
        """Écrit une couche en GeoPackage (écrase le fichier existant)."""
        opts = QgsVectorFileWriter.SaveVectorOptions()
        opts.driverName = "GPKG"
        opts.fileEncoding = "UTF-8"
        opts.layerName = layername or os.path.splitext(os.path.basename(path))[0]
        opts.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteFile
        res = QgsVectorFileWriter.writeAsVectorFormatV3(
            layer, path, QgsProject.instance().transformContext(), opts)
        if res[0] != QgsVectorFileWriter.NoError:
            raise IOError(f"Écriture {path} : {res[1]}")
        return path

    ENCODINGS = ["", "UTF-8", "cp1252", "ISO-8859-1", "System"]

    def _therion_encoding(self, shp_path):
        """Encodage à appliquer aux attributs d'un shapefile Therion :
        choix de l'utilisateur, ou détection si « Détection automatique »."""
        idx = self.comboTherionEncoding.currentIndex()
        if idx > 0:
            return self.ENCODINGS[idx], "choisi dans l'onglet"
        return senc.detect_dbf_encoding(shp_path)

    def _open_therion_shp(self, shp_path, name, repair):
        """Ouvre un shapefile Therion avec le bon encodage de texte."""
        lyr = QgsVectorLayer(shp_path, name, "ogr")
        if not lyr.isValid():
            self._tlog(f"   ⚠ {name}.shp illisible")
            return None
        enc, why = self._therion_encoding(shp_path)
        lyr.setProviderEncoding(enc)
        self._tlog(f"   {name} : encodage {enc or 'système'} ({why})")
        # Seuls les polygones ont besoin d'être réparés. Sur des points et des
        # lignes 3D, native:fixgeometries efface l'altitude et supprime les
        # visées verticales, réduites à un point une fois vues de dessus.
        if repair and lyr.geometryType() == QgsWkbTypes.PolygonGeometry:
            fixed = self._fix_shp(lyr)
            if isinstance(fixed, QgsVectorLayer) and fixed.isValid():
                return fixed
        return lyr

    def run_therion_import(self, *_):
        """Bouton de l'onglet Import Therion."""
        return self.importer_therion()

    def importer_therion(self, silencieux=False, epsg=None):
        """Import complet des sorties Therion (Shapefile → GeoPackage) :
        1. Réparation des géométries
        2. Découpe des lignes/aires sur l'outline de leur scrap
        3. Ajout des altitudes aux points et stations
        4. Conversion en GPKG
        5. Import dans QGIS, groupé et stylé

        N'utilise que QGIS et GDAL : ni geopandas ni pandas ne sont requis.

        Un export du seul modèle 3D suffit : une cavité pas encore dessinée
        n'a ni contour ni scrap. `epsg` donne le système des couches quand
        Therion n'a pas écrit de .prj.

        Rend `{nom: couche chargée}`, ou None en cas d'échec.
        """
        shp_path = self.editTherionShpPath.text().strip()
        if not shp_path or not os.path.isdir(shp_path):
            QtWidgets.QMessageBox.warning(
                self, "Erreur", "Dossier SHP Therion invalide ou non renseigné.")
            return None

        shp_path = os.path.normpath(shp_path) + os.sep

        gpkg_path_txt = self.editTherionGpkgPath.text().strip()
        if gpkg_path_txt:
            outputs_path = os.path.normpath(gpkg_path_txt) + os.sep
        else:
            outputs_path = os.path.join(
                os.path.dirname(shp_path.rstrip(os.sep)), "GPKG") + os.sep
        try:
            os.makedirs(outputs_path, exist_ok=True)
        except OSError as e:
            QtWidgets.QMessageBox.warning(
                self, "Erreur", "Dossier de sortie impossible à créer : %s" % e)
            return None

        repair_geom = self.chkRepairGeom.isChecked()
        add_alt     = self.chkAddAlt.isChecked()
        use_group   = self.chkGroupLayers.isChecked()
        group_name  = self.editGroupName.text().strip() or \
                      os.path.basename(shp_path.rstrip(os.sep))

        def _qml(w): return w.text().strip() or None
        styles = {
            'areas2d':    _qml(self.editStyleAreas2D),
            'lines2d':    _qml(self.editStyleLines2D),
            'points2d':   _qml(self.editStylePoints2D),
            'outline2d':  _qml(self.editStyleOutline2D),
            'shots3d':    _qml(self.editStyleShots3D),
            'stations3d': _qml(self.editStyleStations3D),
            'walls3d':    _qml(self.editStyleWalls3D),
        }

        self.textLogTherion.clear()
        self.progressTherion.setValue(0)
        self._tlog(f"▶ Import Therion depuis : {shp_path}")
        self._tlog(f"  Sortie GPKG : {outputs_path}")

        if not any(os.path.isfile(shp_path + n + '.shp') for n in
                   ('lines2d', 'points2d', 'shots3d', 'stations3d')):
            QtWidgets.QMessageBox.critical(
                self, "Aucun export Therion",
                f"Ni plan ni modèle 3D dans : {shp_path}\n\n"
                "Il faut un « export map -fmt esri » ou un « export model "
                "-fmt esri » : l'onglet Therion peut les ajouter au thconfig.")
            return None

        # Therion n'écrit pas toujours le .prj : on prend alors le système du
        # thconfig, sinon celui du projet s'il est en mètres.
        secours = QgsCoordinateReferenceSystem()
        if epsg:
            secours = QgsCoordinateReferenceSystem("EPSG:%d" % epsg)
        elif not silencieux and not QgsProject.instance().crs().isGeographic():
            secours = QgsProject.instance().crs()
        sans_prj = []

        def _open(name):
            """Charge un SHP Therion (encodage du texte compris) et répare ses
            géométries si demandé."""
            path = shp_path + name + '.shp'
            if not os.path.isfile(path):
                return None
            lyr = self._open_therion_shp(path, name, repair_geom)
            if lyr is not None and not lyr.crs().isValid() \
                    and secours.isValid():
                lyr.setCrs(secours)
                sans_prj.append(name)
            return lyr

        gpkg_map = {}
        lines_gpkg = areas_gpkg = None

        try:
            # ── 1 : Outline ───────────────────────────────────────────
            self._tlog("1/6 Lecture de l'outline…")
            self.progressTherion.setValue(5)
            outline = _open('outline2d')
            if outline is None or outline.featureCount() == 0:
                outline = None
                self._tlog("   Pas de contour : les dessins ne sont pas découpés.")
            else:
                self._tlog(f"   outline2d : {outline.featureCount()} entité(s)")

            # ── 2 : Lignes ────────────────────────────────────────────
            self._tlog("2/6 Lignes (lines2d)…")
            self.progressTherion.setValue(15)
            lines = _open('lines2d')
            if lines is not None:
                expr_out = self._therion_expr_out(lines)
                parts = []
                if expr_out:
                    lines_out = self._run("native:extractbyexpression", {
                        "INPUT": lines, "EXPRESSION": expr_out, "OUTPUT": "TEMPORARY_OUTPUT"})
                    lines_in = self._run("native:extractbyexpression", {
                        "INPUT": lines, "EXPRESSION": f"NOT ({expr_out})",
                        "OUTPUT": "TEMPORARY_OUTPUT"})
                    parts.append(lines_out)
                else:
                    lines_in = lines
                parts.append(lines_in if outline is None else
                             self._therion_clip_on_outline(lines_in, outline, "lignes"))
                merged = self._run("native:mergevectorlayers", {
                    "LAYERS": parts, "CRS": lines.crs(), "OUTPUT": "TEMPORARY_OUTPUT"})
                lines_gpkg = self._therion_save(merged, outputs_path + 'lines2dMasked.gpkg',
                                                'lines2dMasked')
                self._tlog(f"   ✔ lines2dMasked.gpkg : {merged.featureCount()} entité(s)")

            # ── 3 : Aires ─────────────────────────────────────────────
            self._tlog("3/6 Aires (areas2d)…")
            self.progressTherion.setValue(30)
            areas = _open('areas2d')
            if areas is None:
                self._tlog("   Pas d'areas2d.shp — étape ignorée.")
            else:
                clipped = (areas if outline is None else
                           self._therion_clip_on_outline(areas, outline, "aires"))
                areas_gpkg = self._therion_save(clipped, outputs_path + 'areas2dMasked.gpkg',
                                                'areas2dMasked')
                self._tlog(f"   ✔ areas2dMasked.gpkg : {clipped.featureCount()} entité(s)")

            # ── 4 : Points et stations (altitudes) ────────────────────
            self._tlog("4/6 Points et stations (ajout altitude)…")
            self.progressTherion.setValue(50)
            for fname in ['points2d', 'stations3d']:
                lyr = _open(fname)
                if lyr is None:
                    self._tlog(f"   {fname}.shp absent — ignoré.")
                    continue
                if fname == 'stations3d' and lyr.fields().indexOf("_NAME") >= 0:
                    n = sum(nom_abime(f["_NAME"]) for f in lyr.getFeatures())
                    if n:
                        self._tlog(
                            f"   ⚠ {n} station(s) renommée(s) par Therion à "
                            "l'export : 1.1 et 1.10 s'y lisent tous deux "
                            "1.100000. Le nom juste est dans vos .th")
                if add_alt:
                    lyr = self._therion_add_alt_fields(lyr)
                out_gpkg = self._therion_save(lyr, outputs_path + fname + 'Alt.gpkg',
                                              fname + 'Alt')
                gpkg_map[fname] = out_gpkg
                self._tlog(f"   ✔ {fname}Alt.gpkg : {lyr.featureCount()} entité(s)")

            # ── 5 : shots3d + outline2d + walls3d ─────────────────────
            self._tlog("5/6 Conversion shots3d, outline, walls3d…")
            self.progressTherion.setValue(70)
            for fname in ['shots3d', 'outline2d']:
                lyr = _open(fname)
                if lyr is None:
                    continue
                out_gpkg = self._therion_save(lyr, outputs_path + fname + '.gpkg', fname)
                gpkg_map[fname] = out_gpkg
                self._tlog(f"   ✔ {fname}.gpkg : {lyr.featureCount()} entité(s)")

        except Exception as e:
            self._tlog(f"   ❌ {e}")
            QtWidgets.QMessageBox.critical(self, "Import Therion", str(e))
            return None

        # walls3d : copie SHP (format maillage 3D non supporté en GPKG)
        walls_dest = None
        if os.path.isfile(shp_path + 'walls3d.shp'):
            import shutil
            for ext in ['.shp', '.dbf', '.prj', '.shx', '.cpg', '.qix', '.sbn']:
                src = shp_path + 'walls3d' + ext
                if os.path.isfile(src):
                    shutil.copy2(src, outputs_path + 'walls3d' + ext)
            walls_dest = outputs_path + 'walls3d.shp'
            gpkg_map['walls3d'] = walls_dest
            self._tlog("   ✔ walls3d.shp copié (maillage 3D → SHP conservé)")

        # ── 6 : Import QGIS ───────────────────────────────────────────
        self._tlog("6/6 Import dans QGIS avec styles…")
        self.progressTherion.setValue(85)

        root  = QgsProject.instance().layerTreeRoot()
        group = None
        if use_group:
            group = (root.findGroup(group_name)
                     or root.insertGroup(0, group_name))

        def _subgroup(parent, name):
            if parent is None:
                return None
            sg = parent.findGroup(name)
            return sg or parent.addGroup(name)

        grp2d = _subgroup(group, "2D")
        grp3d = _subgroup(group, "3D")
        chargees = {}

        def _load(path, name, subgrp, qml=None):
            if not path or not os.path.isfile(path):
                return None
            lyr = QgsVectorLayer(path, name, "ogr")
            if not lyr.isValid():
                self._tlog(f"   ⚠ Invalide : {path}")
                return None
            if path.lower().endswith(".shp"):        # GPKG est toujours en UTF-8
                lyr.setProviderEncoding(self._therion_encoding(path)[0])
            if not lyr.crs().authid() and lyr.crs().description().startswith(
                    "Undefined"):       # GDAL le dit géographique : c'est faux
                lyr.setCrs(QgsCoordinateReferenceSystem())
            if not lyr.crs().isValid() and secours.isValid():
                lyr.setCrs(secours)
            if qml and os.path.isfile(qml):
                lyr.loadNamedStyle(qml)
                self._tlog(f"   🎨 Style {os.path.basename(qml)} → {name}")
            QgsProject.instance().addMapLayer(lyr, False)
            (subgrp or root).insertLayer(0, lyr)
            chargees[name] = lyr
            return lyr

        # Ordre visuel (haut → bas) : Points · Lignes · Aires · Outline
        # chaque couche se pose en haut du groupe : on ajoute donc à l'envers
        _load(gpkg_map.get('outline2d', outputs_path + 'outline2d.gpkg'),
              "Outline 2D", grp2d, styles.get('outline2d'))
        if areas_gpkg:
            _load(areas_gpkg, "Aires 2D", grp2d, styles['areas2d'])
        if lines_gpkg:
            _load(lines_gpkg, "Lignes 2D", grp2d, styles['lines2d'])
        _load(gpkg_map.get('points2d', outputs_path + 'points2dAlt.gpkg'),
              "Points 2D", grp2d, styles['points2d'])

        if walls_dest:
            _load(walls_dest, "Parois 3D", grp3d, styles['walls3d'])
        _load(gpkg_map.get('shots3d', outputs_path + 'shots3d.gpkg'),
              "Cheminements 3D", grp3d, styles['shots3d'])
        _load(gpkg_map.get('stations3d', outputs_path + 'stations3dAlt.gpkg'),
              "Stations 3D", grp3d, styles['stations3d'])

        self.progressTherion.setValue(100)
        self._tlog("✅ Import Therion terminé.")

        alerte = ""
        if any(not l.crs().isValid() for l in chargees.values()):
            alerte = ("Couches sans système de coordonnées. Donnez au projet "
                      "le système de votre topographie (EPSG:2154 en France), "
                      "puis recommencez l'import.")
        elif sans_prj and not epsg:
            alerte = ("Therion n'a pas écrit le système de coordonnées : "
                      "celui du projet (%s) a été repris. Vérifiez que c'est "
                      "le bon." % secours.authid())
        if alerte:
            self._tlog("⚠ " + alerte)
        if not silencieux:
            self.annoncer(alerte or "Couches importées dans le groupe "
                          "« %s »" % group_name, bool(alerte))
        return chargees
# -------------------------------------------------
# Classe Plugin QGIS standard
# -------------------------------------------------
class SpeleoTools:
    def __init__(self, iface):
        self.iface = iface
        self.plugin_dir = os.path.dirname(__file__)
        self.dialog = None
        self.action = None
        self.provider = None

    def initGui(self):
        """Ajoute le plugin dans le menu et toolbar QGIS"""
        from qgis.PyQt.QtWidgets import QAction
        from qgis.PyQt.QtGui import QIcon

        # Fournisseur Processing : les traitements deviennent utilisables en lot,
        # dans les modèles et en ligne de commande, avec annulation.
        self.provider = SpeleoToolsProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)

        icon_path = os.path.join(self.plugin_dir, "icon.png")
        icon = QIcon(icon_path) if os.path.isfile(icon_path) else QIcon()
        self.action = QAction(icon, "SpeleoTools", self.iface.mainWindow())
        self.action.triggered.connect(self.run)

        # Action secondaire : vérifier / réinstaller les dépendances
        self.action_deps = QAction(
            "🔧 SpeleoTools — Vérifier les dépendances",
            self.iface.mainWindow()
        )
        self.action_deps.triggered.connect(self.check_dependencies)

        # Ajouter au menu "Extensions"
        self.iface.addPluginToMenu("&SpeleoTools", self.action)
        self.iface.addPluginToMenu("&SpeleoTools", self.action_deps)

        # Ajouter à la toolbar
        self.iface.addToolBarIcon(self.action)

    def unload(self):
        """Supprime le plugin de QGIS (menus, barre d'outils, fournisseur
        Processing, fenêtre et signaux du projet)."""
        if self.dialog is not None:
            self.dialog.disconnect_project_signals()
            self.dialog.close()
            self.dialog.deleteLater()
            self.dialog = None
        if getattr(self, "provider", None) is not None:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None
        if self.action:
            self.iface.removePluginMenu("&SpeleoTools", self.action)
            self.iface.removeToolBarIcon(self.action)
            self.action = None
        if hasattr(self, 'action_deps') and self.action_deps:
            self.iface.removePluginMenu("&SpeleoTools", self.action_deps)
            self.action_deps = None

    def check_dependencies(self):
        """Lance la vérification/installation manuelle des dépendances."""
        try:
            from .install_dependencies import check_and_install
            check_and_install(
                parent_widget=self.iface.mainWindow(),
                silent_if_ok=False     # toujours afficher le résumé
            )
        except Exception as e:
            from qgis.PyQt import QtWidgets
            QtWidgets.QMessageBox.critical(
                self.iface.mainWindow(),
                "Erreur",
                f"Impossible de vérifier les dépendances :\n{e}"
            )

    def run(self):
        """Ouvre la fenêtre du plugin"""
        if not self.dialog:
            self.dialog = SpeleoToolsDialog(self.iface.mainWindow(), iface=self.iface)
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()
