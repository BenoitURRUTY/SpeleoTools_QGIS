# -*- coding: utf-8 -*-
"""
SpeleoTools — Onglet « Coupe géologique ».

Construit une coupe géologique verticale le long d'une polyligne :

1. le tracé est choisi en cliquant dessus sur la carte ;
2. le MNT donne le profil topographique ;
3. la carte géologique — couche de polygones, ou image raster / WMS — donne
   les formations traversées et la position des contacts ;
4. l'orientation de chaque interface est estimée (mesure structurale, sinon
   ajustement d'un plan sur le contact drapé sur le MNT), puis corrigée à la
   main dans une seconde fenêtre ;
5. les interfaces sont descendues en profondeur (plan, ou arcs concentriques
   de Busk quand un même contact est recoupé plusieurs fois), les failles les
   découpent et les décalent, et les formations sont refermées en polygones.

Le calcul géométrique est dans coupe_geol_core.py (sans dépendance QGIS).
"""

import csv
import math
import os

from qgis.PyQt import QtCore, QtGui, QtWidgets
from qgis.PyQt.QtCore import Qt

from qgis.core import (
    Qgis, QgsCategorizedSymbolRenderer, QgsCoordinateTransform, QgsFeature,
    QgsFeatureRequest, QgsFillSymbol, QgsGeometry, QgsLineSymbol,
    QgsMarkerSymbol, QgsPointXY, QgsProject, QgsRasterLayer, QgsRectangle,
    QgsRendererCategory, QgsSingleSymbolRenderer, QgsVectorFileWriter,
    QgsVectorLayer, QgsWkbTypes,
)
from qgis.gui import QgsMapToolEmitPoint, QgsRubberBand

from . import coupe_geol_core as cg
from . import speleo_utils as su
from .speleo_compat import TYPE_DOUBLE, TYPE_INT, TYPE_STRING, field as _field

PROP = "speleotools/cg_"

ABREGE = {
    "mesure": "mesure",
    "mnt": "MNT",
    "saisie": "saisi",
    "defaut": "défaut",
}

SOURCES = {
    "mesure": "mesure structurale",
    "mnt": "plan ajusté sur la trace (MNT)",
    "saisie": "saisi à la main",
    "defaut": "valeur par défaut",
}


# ═══════════════════════════════════════════════════════════════════════
#   Outil carte : choisir une polyligne en cliquant dessus
# ═══════════════════════════════════════════════════════════════════════

class LinePickerTool(QgsMapToolEmitPoint):
    """Sélectionne l'entité linéaire la plus proche du clic, toutes couches
    de lignes confondues."""

    def __init__(self, canvas, callback):
        super().__init__(canvas)
        self.canvas = canvas
        self.callback = callback
        self.band = QgsRubberBand(canvas, QgsWkbTypes.LineGeometry)
        self.band.setColor(QtGui.QColor("#E53935"))
        self.band.setWidth(3)
        self.canvasClicked.connect(self._on_click)

    def _on_click(self, point, button):
        if button == Qt.MouseButton.RightButton:
            self._cleanup()
            self.canvas.unsetMapTool(self)
            return
        dest = self.canvas.mapSettings().destinationCrs()
        tol = self.canvas.mapUnitsPerPixel() * 10
        best = None
        for lyr in QgsProject.instance().mapLayers().values():
            if (not isinstance(lyr, QgsVectorLayer)
                    or lyr.geometryType() != QgsWkbTypes.LineGeometry
                    or lyr.customProperty(PROP + "internal")):
                continue
            to_layer = QgsCoordinateTransform(dest, lyr.crs(), QgsProject.instance())
            to_dest = QgsCoordinateTransform(lyr.crs(), dest, QgsProject.instance())
            try:
                p_lyr = to_layer.transform(QgsPointXY(point))
            except Exception:
                continue
            rect = QgsRectangle(p_lyr.x() - tol, p_lyr.y() - tol,
                                p_lyr.x() + tol, p_lyr.y() + tol)
            for f in lyr.getFeatures(QgsFeatureRequest().setFilterRect(rect)):
                g = QgsGeometry(f.geometry())
                if g.isEmpty():
                    continue
                d = g.distance(QgsGeometry.fromPointXY(p_lyr))
                if best is None or d < best[0]:
                    g_dest = QgsGeometry(g)
                    g_dest.transform(to_dest)
                    best = (d, lyr, f, g_dest)
        if best is None:
            return
        _, lyr, feat, g_dest = best
        self.band.setToGeometry(g_dest, None)
        self.canvas.unsetMapTool(self)
        self.callback(lyr, feat)

    def _cleanup(self):
        try:
            self.band.reset(QgsWkbTypes.LineGeometry)
        except Exception:
            pass

    def deactivate(self):
        super().deactivate()


# ═══════════════════════════════════════════════════════════════════════
#   Seconde fenêtre : orientation des interfaces et des failles
# ═══════════════════════════════════════════════════════════════════════

class EditeurInterfaces(QtWidgets.QDialog):
    """Interfaces, failles, colonne stratigraphique et charnières imposées,
    avec aperçu et application."""

    COLS = ["Contact", "X (m)", "Z (m)", "Pendage °", "Azimut °",
            "Pendage apparent °", "Méthode", "Source", "Écart colonne (m)", "Actif"]
    COLS_F = ["Faille", "X (m)", "Pendage °", "Azimut °", "Type", "Rejet (m)",
              "Déplacement (m)", "Compartiment mobile", "Actif", "Source"]
    COLS_C = ["Ordre", "Formation", "Épaisseur (m)", "Origine", "Description"]
    COLS_H = ["Contact", "X (m)", "Z (m)", "Pendage apparent °", "Actif"]

    TYPES_F = ["verticale", "chevauchement"]

    def __init__(self, modele, on_apply, parent=None, on_canevas=None):
        super().__init__(parent)
        self.modele = modele
        self.on_apply = on_apply
        self.on_canevas = on_canevas
        self.setWindowTitle("Coupe géologique — interprétation")
        self.resize(1060, 700)

        info = QtWidgets.QLabel(
            "<b>Interfaces</b> : un contact recoupé par le tracé par ligne ; pendage "
            "et azimut viennent d'une mesure structurale ou d'un plan ajusté sur le "
            "contact drapé sur le MNT, corrigez-les librement. "
            "<b>Failles</b> : rejet vertical, ou déplacement le long du plan pour un "
            "chevauchement — qui transporte son compartiment supérieur et redouble la "
            "série. <b>Colonne</b> : épaisseurs des formations, qui descendent la série "
            "sous les affleurements à partir d'une interface de référence. "
            "<b>Charnières</b> : points de contrôle imposés (x, z, pendage apparent) "
            "pour dessiner un pli là où aucun affleurement ne le répète.")
        info.setWordWrap(True)
        info.setStyleSheet("QLabel { background:#e8f4fd; border:1px solid #aad4f0;"
                           " border-radius:4px; padding:6px; color:#1a4a6b; }")

        self.table = QtWidgets.QTableWidget()
        self.table_f = QtWidgets.QTableWidget()
        self.table_c = QtWidgets.QTableWidget()
        self.table_h = QtWidgets.QTableWidget()

        page_c = QtWidgets.QWidget()
        lc = QtWidgets.QVBoxLayout(page_c)
        lc.setContentsMargins(0, 0, 0, 0)
        aide_c = QtWidgets.QLabel(
            "Ordre 1 = terme le plus récent (haut de la série). Les épaisseurs "
            "proposées sont mesurées perpendiculairement à la stratification entre "
            "les contacts qui affleurent ; complétez les formations dont un seul "
            "contact est visible. Cochez « Référence » sur le contact le mieux "
            "contraint : c'est de lui que part la propagation.")
        aide_c.setWordWrap(True)
        self.comboRef = QtWidgets.QComboBox()
        ligne_ref = QtWidgets.QHBoxLayout()
        ligne_ref.addWidget(QtWidgets.QLabel("Interface de référence :"))
        ligne_ref.addWidget(self.comboRef, 1)
        lc.addWidget(aide_c)
        lc.addWidget(self.table_c)
        lc.addLayout(ligne_ref)

        page_h = QtWidgets.QWidget()
        lh2 = QtWidgets.QVBoxLayout(page_h)
        lh2.setContentsMargins(0, 0, 0, 0)
        self.btnAjouterCharniere = QtWidgets.QPushButton("+ Ajouter une charnière")
        self.btnRetirerCharniere = QtWidgets.QPushButton("− Retirer la ligne")
        barre_h = QtWidgets.QHBoxLayout()
        barre_h.addWidget(self.btnAjouterCharniere)
        barre_h.addWidget(self.btnRetirerCharniere)
        barre_h.addStretch()
        aide_h = QtWidgets.QLabel(
            "Un point de contrôle est une hypothèse assumée : il impose au contact de "
            "passer par (x, z) avec le pendage apparent donné (positif = l'interface "
            "monte vers la droite). Deux points de contrôle sur un même contact sont "
            "raccordés par un arc concentrique (Busk).")
        aide_h.setWordWrap(True)
        lh2.addWidget(aide_h)
        lh2.addWidget(self.table_h)
        lh2.addLayout(barre_h)

        onglets = QtWidgets.QTabWidget()
        onglets.addTab(self.table, "Interfaces")
        onglets.addTab(self.table_f, "Failles")
        onglets.addTab(page_c, "Colonne")
        onglets.addTab(page_h, "Charnières")

        self.apercu = ApercuCoupe(self)

        self.btnAppliquer = QtWidgets.QPushButton("↻ Appliquer et redessiner")
        self.btnExporter = QtWidgets.QPushButton("💾 Exporter (GPKG + figure)")
        self.btnFermer = QtWidgets.QPushButton("Fermer")
        barre = QtWidgets.QHBoxLayout()
        barre.addWidget(self.btnAppliquer)
        barre.addWidget(self.btnExporter)
        barre.addStretch()
        barre.addWidget(self.btnFermer)

        self.onglets = onglets
        self.btnToutCocher = QtWidgets.QPushButton("☑ Tout cocher")
        self.btnToutDecocher = QtWidgets.QPushButton("☐ Tout décocher")
        self.btnReinit = QtWidgets.QPushButton("↺ Réinitialiser les valeurs")
        self.btnObservation = QtWidgets.QPushButton("➕ Ajouter une observation")
        self.btnDessinFaille = QtWidgets.QPushButton("✏ Tracer les failles")
        self.btnCanevas = QtWidgets.QPushButton("🖊 Canevas SVG")
        for bouton, bulle in (
                (self.btnToutCocher, "Rend actives toutes les lignes de l'onglet."),
                (self.btnToutDecocher,
                 "Désactive toutes les lignes de l'onglet : utile pour repartir "
                 "d'une coupe vide et ne rallumer que ce qu'on veut."),
                (self.btnReinit,
                 "Rend à l'onglet ses valeurs calculées : pendages d'origine, "
                 "rejets nuls, épaisseurs mesurées sur les affleurements."),
                (self.btnObservation,
                 "Ajoute un contact observé — en galerie, en sondage, sur le "
                 "terrain — que la carte ne porte pas, ou une charnière imposée."),
                (self.btnDessinFaille,
                 "Ouvre le tracé des failles une par une, pour celles dont le "
                 "pendage n'a pas pu être déterminé."),
                (self.btnCanevas,
                 "Écrit un SVG à l'échelle ne portant que la surface, les "
                 "contacts et les failles, à compléter à la main.")):
            bouton.setToolTip(bulle)
        outils = QtWidgets.QHBoxLayout()
        for bouton in (self.btnToutCocher, self.btnToutDecocher, self.btnReinit,
                       self.btnObservation, self.btnDessinFaille):
            outils.addWidget(bouton)
        outils.addStretch()
        outils.addWidget(self.btnCanevas)

        split = QtWidgets.QSplitter(Qt.Orientation.Vertical)
        haut = QtWidgets.QWidget()
        lh = QtWidgets.QVBoxLayout(haut)
        lh.setContentsMargins(0, 0, 0, 0)
        lh.addWidget(onglets)
        lh.addLayout(outils)
        split.addWidget(haut)
        split.addWidget(self.apercu)
        split.setSizes([340, 300])

        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(info)
        lay.addWidget(split)
        lay.addLayout(barre)

        self.btnAppliquer.clicked.connect(self.appliquer)
        self.btnExporter.clicked.connect(lambda: self.appliquer(exporter=True))
        self.btnFermer.clicked.connect(self.accept)
        self.btnAjouterCharniere.clicked.connect(self.ajouter_charniere)
        self.btnRetirerCharniere.clicked.connect(self.retirer_charniere)
        self.btnToutCocher.clicked.connect(lambda: self.cocher_tout(True))
        self.btnToutDecocher.clicked.connect(lambda: self.cocher_tout(False))
        self.btnReinit.clicked.connect(self.reinitialiser)
        self.btnObservation.clicked.connect(self.ajouter_observation)
        self.btnDessinFaille.clicked.connect(self.tracer_failles)
        self.btnCanevas.clicked.connect(self.ecrire_canevas)

        self.remplir()
        self.apercu.dessiner(self.modele)

    # -- remplissage -----------------------------------------------------
    def remplir(self):
        inters = self.modele["interfaces"]
        self.table.setRowCount(len(inters))
        self.table.setColumnCount(len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        for i, it in enumerate(inters):
            self._cellule(self.table, i, 0, it["nom"], editable=False)
            manuel = bool(it.get("manuel"))
            self._cellule(self.table, i, 1, "%.1f" % it["x"], editable=manuel)
            self._cellule(self.table, i, 2, "%.1f" % it["z"], editable=manuel)
            self._cellule(self.table, i, 3, "%.1f" % it["pendage"])
            self._cellule(self.table, i, 4, "%.1f" % it["azimut"])
            self._cellule(self.table, i, 5, "%.1f" % it.get("pendage_apparent", 0.0),
                          editable=False)
            combo = QtWidgets.QComboBox()
            combo.addItems(["planaire", "busk"])
            combo.setCurrentText(it.get("methode", "planaire"))
            self.table.setCellWidget(i, 6, combo)
            self._cellule(self.table, i, 7,
                          SOURCES.get(it.get("source"), it.get("source", "")),
                          editable=False)
            ecart = it.get("ecart_colonne")
            self._cellule(self.table, i, 8,
                          "" if ecart is None else "%+.0f" % ecart, editable=False)
            case = QtWidgets.QTableWidgetItem()
            case.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            case.setCheckState(Qt.CheckState.Checked if it.get("actif", True) else Qt.CheckState.Unchecked)
            self.table.setItem(i, 9, case)
        self.table.resizeColumnsToContents()

        failles = self.modele["failles"]
        self.table_f.setRowCount(len(failles))
        self.table_f.setColumnCount(len(self.COLS_F))
        self.table_f.setHorizontalHeaderLabels(self.COLS_F)
        for i, fa in enumerate(failles):
            self._cellule(self.table_f, i, 0, fa["nom"], editable=False)
            self._cellule(self.table_f, i, 1, "%.1f" % fa["x"], editable=False)
            self._cellule(self.table_f, i, 2, "%.1f" % fa["pendage"])
            self._cellule(self.table_f, i, 3, "%.1f" % fa["azimut"])
            combo_t = QtWidgets.QComboBox()
            combo_t.addItems(self.TYPES_F)
            combo_t.setCurrentText("chevauchement"
                                   if str(fa.get("mode", "vertical")).startswith("chev")
                                   else "verticale")
            self.table_f.setCellWidget(i, 4, combo_t)
            self._cellule(self.table_f, i, 5, "%.1f" % fa.get("rejet", 0.0))
            self._cellule(self.table_f, i, 6, "%.1f" % fa.get("deplacement", 0.0))
            combo = QtWidgets.QComboBox()
            combo.addItems(["automatique", "droite", "gauche"])
            combo.setCurrentText("automatique" if fa.get("sens_auto", True)
                                 else fa.get("sens", "droite"))
            self.table_f.setCellWidget(i, 7, combo)
            case = QtWidgets.QTableWidgetItem()
            case.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            case.setCheckState(Qt.CheckState.Checked if fa.get("actif", True) else Qt.CheckState.Unchecked)
            self.table_f.setItem(i, 8, case)
            self._cellule(self.table_f, i, 9,
                          SOURCES.get(fa.get("source"), fa.get("source", "")),
                          editable=False)
            if fa.get("commentaire"):
                self.table_f.item(i, 9).setToolTip(fa["commentaire"])
        self.table_f.resizeColumnsToContents()

        self._remplir_colonne()
        self._remplir_charnieres()

    def _remplir_colonne(self):
        colonne = self.modele.get("colonne", [])
        noms_ref = [it["nom"] for it in self.modele["interfaces"]]
        self.table_c.setRowCount(len(colonne))
        self.table_c.setColumnCount(len(self.COLS_C))
        self.table_c.setHorizontalHeaderLabels(self.COLS_C)
        for i, u in enumerate(colonne):
            self._cellule(self.table_c, i, 0, "%d" % (i + 1))
            self._cellule(self.table_c, i, 1, u.get("formation", ""), editable=False)
            self._cellule(self.table_c, i, 2, "%.0f" % float(u.get("epaisseur", 0.0)))
            self._cellule(self.table_c, i, 3, u.get("origine", ""), editable=False)
            self._cellule(self.table_c, i, 4, u.get("description", ""),
                          editable=False)
            if u.get("description"):
                self.table_c.item(i, 4).setToolTip(u["description"])
        self.table_c.resizeColumnsToContents()

        ref = self.modele.get("ref_nom") or self.comboRef.currentText()
        self.comboRef.blockSignals(True)
        self.comboRef.clear()
        self.comboRef.addItems(noms_ref)
        if ref in noms_ref:
            self.comboRef.setCurrentText(ref)
        self.comboRef.blockSignals(False)

    def _remplir_charnieres(self):
        charnieres = self.modele.setdefault("charnieres", [])
        noms = [it["nom"] for it in self.modele["interfaces"]] or [""]
        self.table_h.setRowCount(len(charnieres))
        self.table_h.setColumnCount(len(self.COLS_H))
        self.table_h.setHorizontalHeaderLabels(self.COLS_H)
        for i, ch in enumerate(charnieres):
            combo = QtWidgets.QComboBox()
            combo.addItems(noms)
            if ch.get("nom") in noms:
                combo.setCurrentText(ch["nom"])
            self.table_h.setCellWidget(i, 0, combo)
            self._cellule(self.table_h, i, 1, "%.1f" % float(ch.get("x", 0.0)))
            self._cellule(self.table_h, i, 2, "%.1f" % float(ch.get("z", 0.0)))
            self._cellule(self.table_h, i, 3, "%.1f" % float(ch.get("pendage_apparent", 0.0)))
            case = QtWidgets.QTableWidgetItem()
            case.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            case.setCheckState(Qt.CheckState.Checked if ch.get("actif", True) else Qt.CheckState.Unchecked)
            self.table_h.setItem(i, 4, case)
        self.table_h.resizeColumnsToContents()

    def ajouter_charniere(self):
        modele = self.modele
        noms = [it["nom"] for it in modele["interfaces"]]
        x = 0.5 * (modele["x_min"] + modele["x_max"])
        z = 0.5 * (modele["z_min"] + cg.z_topo(modele["topo"], x))
        modele.setdefault("charnieres", []).append(
            dict(nom=noms[0] if noms else "", x=x, z=z,
                 pendage_apparent=0.0, actif=True))
        self._remplir_charnieres()

    def retirer_charniere(self):
        ligne = self.table_h.currentRow()
        charnieres = self.modele.setdefault("charnieres", [])
        if 0 <= ligne < len(charnieres):
            charnieres.pop(ligne)
            self._remplir_charnieres()

    @staticmethod
    def _cellule(table, ligne, col, texte, editable=True):
        item = QtWidgets.QTableWidgetItem(str(texte))
        if not editable:
            item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            item.setForeground(QtGui.QBrush(QtGui.QColor("#555555")))
        table.setItem(ligne, col, item)

    # -- lecture ---------------------------------------------------------
    def lire(self):
        """Reporte les valeurs saisies dans le modèle."""
        for i, it in enumerate(self.modele["interfaces"]):
            if it.get("manuel"):
                it["x"] = _nombre(self.table.item(i, 1), it["x"])
                it["z"] = _nombre(self.table.item(i, 2), it["z"])
                _xy, az = cg.point_at_distance(self.modele["trace"], it["x"])
                it["azimut_coupe"] = az
            it["pendage"] = _nombre(self.table.item(i, 3), it["pendage"])
            it["azimut"] = _nombre(self.table.item(i, 4), it["azimut"])
            widget = self.table.cellWidget(i, 6)
            if widget is not None:
                it["methode"] = widget.currentText()
            case = self.table.item(i, 9)
            it["actif"] = bool(case is None or case.checkState() == Qt.CheckState.Checked)
            # la table affiche les angles au dixième : une valeur relue
            # identique à l'affichage n'est pas une saisie de l'utilisateur
            if (abs(it["pendage"] - it.get("pendage_init", it["pendage"])) > 0.06 or
                    abs(it["azimut"] - it.get("azimut_init", it["azimut"])) > 0.06):
                it["source"] = "saisie"
        for i, fa in enumerate(self.modele["failles"]):
            fa["pendage"] = _nombre(self.table_f.item(i, 2), fa["pendage"])
            fa["azimut"] = _nombre(self.table_f.item(i, 3), fa["azimut"])
            widget = self.table_f.cellWidget(i, 4)
            if widget is not None:
                fa["mode"] = ("chevauchement"
                              if widget.currentText().startswith("chev") else "vertical")
            fa["rejet"] = _nombre(self.table_f.item(i, 5), fa.get("rejet", 0.0))
            fa["deplacement"] = _nombre(self.table_f.item(i, 6),
                                        fa.get("deplacement", 0.0))
            widget = self.table_f.cellWidget(i, 7)
            if widget is not None:
                choix = widget.currentText()
                fa["sens_auto"] = (choix == "automatique")
                if choix != "automatique":
                    fa["sens"] = choix
            case = self.table_f.item(i, 8)
            fa["actif"] = bool(case is None or case.checkState() == Qt.CheckState.Checked)

        colonne = self.modele.get("colonne", [])
        for i, u in enumerate(colonne):
            u["ordre"] = _nombre(self.table_c.item(i, 0), i + 1)
            nouvelle = _nombre(self.table_c.item(i, 2), u.get("epaisseur", 0.0))
            if abs(nouvelle - float(u.get("epaisseur", 0.0))) > 1e-6:
                u["origine"] = "saisie"
            u["epaisseur"] = nouvelle
        colonne.sort(key=lambda u: u.get("ordre", 0))
        if self.comboRef.count():
            self.modele["ref_nom"] = self.comboRef.currentText()

        charnieres = self.modele.setdefault("charnieres", [])
        for i, ch in enumerate(charnieres):
            widget = self.table_h.cellWidget(i, 0)
            if widget is not None:
                ch["nom"] = widget.currentText()
            ch["x"] = _nombre(self.table_h.item(i, 1), ch.get("x", 0.0))
            ch["z"] = _nombre(self.table_h.item(i, 2), ch.get("z", 0.0))
            ch["pendage_apparent"] = _nombre(self.table_h.item(i, 3),
                                             ch.get("pendage_apparent", 0.0))
            case = self.table_h.item(i, 4)
            ch["actif"] = bool(case is None or case.checkState() == Qt.CheckState.Checked)

    def appliquer(self, exporter=False):
        self.lire()
        self.on_apply(self.modele, exporter)
        self.remplir()
        self.apercu.dessiner(self.modele)

    # -- outils communs aux onglets --------------------------------------
    def _onglet_courant(self):
        """(table, liste du modèle, colonne de la case « Actif »)."""
        index = self.onglets.currentIndex()
        if index == 0:
            return self.table, self.modele["interfaces"], 9
        if index == 1:
            return self.table_f, self.modele["failles"], 8
        if index == 3:
            return self.table_h, self.modele.setdefault("charnieres", []), 4
        return None, None, None

    def cocher_tout(self, etat):
        table, liste, colonne = self._onglet_courant()
        if table is None:
            return
        self.lire()
        for element in liste:
            element["actif"] = bool(etat)
        self.remplir()

    def reinitialiser(self):
        """Rend à l'onglet courant ses valeurs calculées."""
        index = self.onglets.currentIndex()
        if index == 0:
            for it in self.modele["interfaces"]:
                it["pendage"] = it.get("pendage_init", it["pendage"])
                it["azimut"] = it.get("azimut_init", it["azimut"])
                it["methode"] = it.get("methode_init", it.get("methode", "planaire"))
                it["source"] = it.get("source_init", it.get("source", "defaut"))
                it["actif"] = True
        elif index == 1:
            for fa in self.modele["failles"]:
                fa["pendage"] = fa.get("pendage_init", fa["pendage"])
                fa["azimut"] = fa.get("azimut_init", fa["azimut"])
                fa["source"] = fa.get("source_init", fa.get("source", "defaut"))
                fa["mode"] = "vertical"
                fa["rejet"] = 0.0
                fa["deplacement"] = 0.0
                fa["sens_auto"] = True
                fa["actif"] = True
        elif index == 2:
            for u in self.modele.get("colonne", []):
                u["epaisseur"] = u.get("epaisseur_init", u.get("epaisseur", 0.0))
                u["origine"] = ("affleurement" if u["epaisseur"] > 0
                                else "à saisir")
        else:
            self.modele["charnieres"] = []
        self.remplir()
        self.apercu.dessiner(self.modele)

    def ajouter_observation(self):
        """Ajoute un contact observé ailleurs que sur la carte, ou une charnière."""
        if self.onglets.currentIndex() == 3:
            self.ajouter_charniere()
            return
        self.lire()
        modele = self.modele
        formations = [u["formation"] for u in modele.get("colonne", [])]
        if not formations:
            formations = sorted({b["formation"] for b in modele.get("bandes", [])})
        if len(formations) < 2:
            QtWidgets.QMessageBox.information(
                self, "Observation", "Il faut au moins deux formations dans la "
                "colonne pour décrire un contact.")
            return
        dlg = ObservationDialog(modele, formations, self)
        if dlg.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        observation = dlg.observation()
        modele["interfaces"].append(observation)
        modele["interfaces"].sort(key=lambda it: it["x"])
        self.onglets.setCurrentIndex(0)
        self.remplir()
        self.apercu.dessiner(modele)

    def tracer_failles(self):
        if not self.modele.get("failles"):
            QtWidgets.QMessageBox.information(
                self, "Failles", "Aucune faille ne recoupe ce tracé.")
            return
        self.lire()
        depart = 0
        for i, fa in enumerate(self.modele["failles"]):
            if fa.get("source") in (None, "", "defaut"):
                depart = i
                break

        def appliquer(modele, exporter):
            self.on_apply(modele, exporter)
            self.remplir()
            self.apercu.dessiner(modele)

        fenetre = DessinFaille(self.modele, appliquer, self, depart=depart)
        fenetre.exec()
        self.remplir()
        self.apercu.dessiner(self.modele)

    def ecrire_canevas(self):
        self.lire()
        chemin = self.on_canevas(self.modele) if self.on_canevas else None
        if chemin:
            QtWidgets.QMessageBox.information(
                self, "Canevas SVG", "Canevas écrit :\n%s" % chemin)


def _nombre(item, defaut):
    if item is None:
        return defaut
    try:
        return float(str(item.text()).replace(",", "."))
    except ValueError:
        return defaut


class ApercuCoupe(QtWidgets.QWidget):
    """Aperçu de la coupe : matplotlib si disponible, sinon résumé texte."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.canvas = None
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        try:
            try:                            # matplotlib >= 3.5, Qt 5 ou 6
                from matplotlib.backends.backend_qtagg import (
                    FigureCanvasQTAgg)
            except ImportError:
                from matplotlib.backends.backend_qt5agg import (
                    FigureCanvasQTAgg)
            from matplotlib.figure import Figure
            self.figure = Figure(figsize=(8, 3.2), tight_layout=True)
            self.canvas = FigureCanvasQTAgg(self.figure)
            lay.addWidget(self.canvas)
        except Exception:
            self.texte = QtWidgets.QTextEdit()
            self.texte.setReadOnly(True)
            self.texte.setPlaceholderText(
                "matplotlib n'est pas installé : aperçu indisponible, "
                "les couches QGIS restent produites.")
            lay.addWidget(self.texte)

    def dessiner(self, modele, surbrillance=None, points=None):
        if self.canvas is None:
            self.texte.setPlainText(
                "%d interfaces, %d failles, %d formations.\n"
                "Les couches sont mises à jour dans QGIS à chaque « Appliquer »."
                % (len(modele["interfaces"]), len(modele["failles"]),
                   len(modele.get("bandes", []))))
            return
        self.figure.clear()
        ax = self.figure.add_subplot(111)
        topo = modele["topo"]
        ax.plot([p[0] for p in topo], [p[1] for p in topo], "-k", linewidth=1.4)
        for poly, couleur, _nom in modele.get("polygones", []):
            if len(poly) >= 3:
                ax.fill([p[0] for p in poly], [p[1] for p in poly],
                        color=couleur, alpha=0.75, linewidth=0)
        for lim in modele.get("limites", []):
            for morceau in lim.get("courbes", []):
                if len(morceau) >= 2:
                    ax.plot([p[0] for p in morceau], [p[1] for p in morceau],
                            "-", color="#555555", linewidth=0.6)
        for it in modele["interfaces"]:
            for morceau in it.get("courbe", []):
                if len(morceau) >= 2:
                    ax.plot([p[0] for p in morceau], [p[1] for p in morceau],
                            "-", color="#333333", linewidth=0.8)
        for fa in modele["failles"]:
            if fa.get("trace"):
                vedette = surbrillance is not None and fa is surbrillance
                ax.plot([p[0] for p in fa["trace"]], [p[1] for p in fa["trace"]],
                        "-", color="#FF6F00" if vedette else "#C62828",
                        linewidth=3.0 if vedette else 1.6)
        if surbrillance is not None:
            ax.plot([surbrillance["x"]], [surbrillance["z"]], "o",
                    color="#FF6F00", markersize=8, markeredgecolor="white")
        if points:
            ax.plot([p[0] for p in points], [p[1] for p in points], "--o",
                    color="#6A1B9A", linewidth=1.2, markersize=5)
        for cav in modele.get("cavites", []):
            for morceau in cav.get("morceaux", []):
                if len(morceau) >= 2:
                    ax.plot([p[0] for p in morceau], [p[1] for p in morceau],
                            "-", color="#0D47A1", linewidth=1.4, alpha=0.9)
        if modele.get("points3d"):
            ax.plot([p["x"] for p in modele["points3d"]],
                    [p["z"] for p in modele["points3d"]], "o",
                    color="#0D47A1", markersize=3)
        for ch in modele.get("charnieres", []):
            if ch.get("actif", True):
                ax.plot([ch["x"]], [ch["z"]], "x", color="#6A1B9A", markersize=7)
        ax.set_xlabel("Distance (m)")
        ax.set_ylabel("Altitude (m)")
        ax.set_xlim(modele["x_min"], modele["x_max"])
        ax.set_ylim(modele["z_min"], modele["z_max"])
        ax.grid(True, linestyle="--", alpha=0.3)
        self.canvas.draw_idle()


class ObservationDialog(QtWidgets.QDialog):
    """Saisie d'un contact observé que la carte ne porte pas.

    Un contact vu en galerie, recoupé par un sondage ou relevé sur le terrain
    vaut autant qu'un contact cartographié — souvent mieux, puisqu'il est
    daté et situé. Il entre ensuite dans la construction comme les autres :
    il contraint le pli, il compte dans l'ordre de la série, et il peut
    servir de référence à la propagation.
    """

    def __init__(self, modele, formations, parent=None):
        super().__init__(parent)
        self.modele = modele
        self.setWindowTitle("Coupe géologique — ajouter une observation")

        x_defaut = 0.5 * (modele["x_min"] + modele["x_max"])
        self.comboGauche = QtWidgets.QComboBox()
        self.comboDroite = QtWidgets.QComboBox()
        self.comboGauche.addItems(formations)
        self.comboDroite.addItems(formations)
        if len(formations) > 1:
            self.comboDroite.setCurrentIndex(1)
        self.spinX = QtWidgets.QDoubleSpinBox()
        self.spinX.setRange(modele["x_min"], modele["x_max"])
        self.spinX.setDecimals(1)
        self.spinX.setSuffix(" m le long du tracé")
        self.spinX.setValue(x_defaut)
        self.spinZ = QtWidgets.QDoubleSpinBox()
        self.spinZ.setRange(modele["z_min"] - 1000.0, modele["z_max"] + 1000.0)
        self.spinZ.setDecimals(1)
        self.spinZ.setSuffix(" m d'altitude")
        self.spinZ.setValue(cg.z_topo(modele["topo"], x_defaut))
        self.btnSol = QtWidgets.QPushButton("= terrain")
        self.btnSol.setToolTip("Place l'observation à l'altitude du MNT à cette "
                               "abscisse (contact vu en surface).")
        self.spinPendage = QtWidgets.QDoubleSpinBox()
        self.spinPendage.setRange(0.0, 90.0)
        self.spinPendage.setSuffix(" ° de pendage")
        self.spinAzimut = QtWidgets.QDoubleSpinBox()
        self.spinAzimut.setRange(0.0, 360.0)
        self.spinAzimut.setSuffix(" ° d'azimut de pendage")
        _xy, az = cg.point_at_distance(modele["trace"], x_defaut)
        self.spinAzimut.setValue(az % 360.0)

        ligne_z = QtWidgets.QHBoxLayout()
        ligne_z.addWidget(self.spinZ, 1)
        ligne_z.addWidget(self.btnSol)

        form = QtWidgets.QFormLayout()
        form.addRow("Formation à gauche", self.comboGauche)
        form.addRow("Formation à droite", self.comboDroite)
        form.addRow("Position", self.spinX)
        form.addRow("Altitude", ligne_z)
        form.addRow("Pendage", self.spinPendage)
        form.addRow("Azimut de pendage", self.spinAzimut)

        aide = QtWidgets.QLabel(
            "La position est comptée le long du tracé, l'altitude est libre : "
            "une observation souterraine se place à sa profondeur réelle. "
            "« Gauche » et « droite » se lisent dans le sens du tracé — c'est "
            "ce qui dit, avec le pendage, quelle formation surmonte l'autre.")
        aide.setWordWrap(True)

        boutons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(aide)
        lay.addLayout(form)
        lay.addWidget(boutons)

        boutons.accepted.connect(self.accept)
        boutons.rejected.connect(self.reject)
        self.btnSol.clicked.connect(self._poser_au_sol)
        self.spinX.valueChanged.connect(self._x_change)

    def _poser_au_sol(self):
        self.spinZ.setValue(cg.z_topo(self.modele["topo"], self.spinX.value()))

    def _x_change(self, valeur):
        _xy, az = cg.point_at_distance(self.modele["trace"], float(valeur))
        self.spinAzimut.setValue(az % 360.0)

    def observation(self):
        gauche = self.comboGauche.currentText()
        droite = self.comboDroite.currentText()
        x = float(self.spinX.value())
        _xy, az_section = cg.point_at_distance(self.modele["trace"], x)
        pendage = float(self.spinPendage.value())
        azimut = float(self.spinAzimut.value())
        return dict(nom=" / ".join(sorted([gauche or "?", droite or "?"])),
                    x=x, z=float(self.spinZ.value()),
                    formation_gauche=gauche, formation_droite=droite,
                    pendage=pendage, azimut=azimut,
                    pendage_init=pendage, azimut_init=azimut,
                    source="saisie", source_init="saisie",
                    methode="planaire", methode_init="planaire",
                    actif=True, manuel=True, anormal=False,
                    commentaire="observation saisie à la main",
                    azimut_coupe=az_section,
                    pendage_apparent=cg.apparent_dip(pendage, azimut, az_section))


class DessinFaille(QtWidgets.QDialog):
    """Tracer à la main, une par une, les failles dont le pendage est inconnu.

    Quand la couche ne porte pas de pendage et que la trace de la faille est
    trop rectiligne pour qu'un plan s'y ajuste, aucune valeur n'est
    défendable : c'est alors à l'interprète de décider. On clique deux points
    dans la coupe, la pente du segment devient le pendage apparent de la
    faille, et son point d'affleurement — lui, observé — reste où il est.
    """

    def __init__(self, modele, on_apply, parent=None, depart=None):
        super().__init__(parent)
        self.modele = modele
        self.on_apply = on_apply
        self.failles = modele["failles"]
        self.index = 0
        if depart is not None and 0 <= depart < len(self.failles):
            self.index = depart
        self.points = []

        self.setWindowTitle("Coupe géologique — tracer une faille")
        self.resize(900, 620)

        self.lblFaille = QtWidgets.QLabel("")
        self.lblFaille.setStyleSheet("font-weight:bold;")
        aide = QtWidgets.QLabel(
            "Cliquez <b>deux points</b> dans la coupe pour donner son inclinaison "
            "à la faille : seule la pente du segment est retenue, l'affleurement "
            "reste à l'abscisse où la carte le place. Vous pouvez aussi saisir "
            "directement le pendage apparent (positif = la faille remonte vers la "
            "droite).")
        aide.setWordWrap(True)
        aide.setStyleSheet("QLabel { background:#fff6e5; border:1px solid #f0d9aa;"
                           " border-radius:4px; padding:6px; color:#6b4a1a; }")

        self.apercu = ApercuCoupe(self)
        self.spinPendage = QtWidgets.QDoubleSpinBox()
        self.spinPendage.setRange(-89.9, 89.9)
        self.spinPendage.setDecimals(1)
        self.spinPendage.setSuffix(" ° apparent")
        self.btnPrec = QtWidgets.QPushButton("◀ Précédente")
        self.btnSuiv = QtWidgets.QPushButton("Suivante ▶")
        self.btnEffacer = QtWidgets.QPushButton("Effacer les points")
        self.btnAppliquer = QtWidgets.QPushButton("↻ Appliquer")
        self.btnFermer = QtWidgets.QPushButton("Fermer")

        barre = QtWidgets.QHBoxLayout()
        barre.addWidget(self.btnPrec)
        barre.addWidget(self.btnSuiv)
        barre.addSpacing(12)
        barre.addWidget(QtWidgets.QLabel("Pendage apparent :"))
        barre.addWidget(self.spinPendage)
        barre.addWidget(self.btnEffacer)
        barre.addStretch()
        barre.addWidget(self.btnAppliquer)
        barre.addWidget(self.btnFermer)

        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(self.lblFaille)
        lay.addWidget(aide)
        lay.addWidget(self.apercu, 1)
        lay.addLayout(barre)

        self.btnPrec.clicked.connect(lambda: self.aller(-1))
        self.btnSuiv.clicked.connect(lambda: self.aller(+1))
        self.btnEffacer.clicked.connect(self.effacer)
        self.btnAppliquer.clicked.connect(self.appliquer)
        self.btnFermer.clicked.connect(self.accept)
        self.spinPendage.valueChanged.connect(self.pendage_saisi)

        if self.apercu.canvas is not None:
            self.apercu.canvas.mpl_connect("button_press_event", self._clic)
        self.rafraichir()

    # -- navigation ------------------------------------------------------
    def faille(self):
        if not self.failles:
            return None
        return self.failles[self.index % len(self.failles)]

    def aller(self, pas):
        if not self.failles:
            return
        self.index = (self.index + pas) % len(self.failles)
        self.points = []
        self.rafraichir()

    def effacer(self):
        self.points = []
        self.rafraichir()

    def rafraichir(self):
        fa = self.faille()
        if fa is None:
            self.lblFaille.setText("Aucune faille dans cette coupe.")
            return
        self.lblFaille.setText(
            "Faille %d / %d — %s, affleurement à %.0f m — pendage %.0f° vers "
            "%.0f° (%s)" % (self.index + 1, len(self.failles), fa["nom"], fa["x"],
                            fa["pendage"], fa["azimut"],
                            SOURCES.get(fa.get("source"), fa.get("source", ""))))
        self.spinPendage.blockSignals(True)
        self.spinPendage.setValue(max(-89.9, min(89.9,
                                  fa.get("pendage_apparent", 0.0))))
        self.spinPendage.blockSignals(False)
        self.apercu.dessiner(self.modele, surbrillance=fa, points=self.points)

    # -- saisie ----------------------------------------------------------
    def _clic(self, event):
        if event.inaxes is None or event.xdata is None:
            return
        self.points.append((float(event.xdata), float(event.ydata)))
        if len(self.points) >= 2:
            self.definir(self.points[-2], self.points[-1])
            self.points = self.points[-2:]
        self.rafraichir()

    def definir(self, p1, p2):
        """Donne à la faille courante la pente du segment tracé."""
        fa = self.faille()
        if fa is None:
            return
        pente = cg.slope_between(p1, p2)
        az_section = fa.get("azimut_coupe", 0.0)
        if pente is None:
            fa["pendage"] = 90.0
            fa["azimut"] = (az_section + 90.0) % 360.0
        else:
            fa["pendage"], fa["azimut"] = cg.slope_to_dip(pente, az_section)
        fa["source"] = "saisie"
        fa["commentaire"] = "tracée à la main"
        fa["pendage_apparent"] = cg.apparent_dip(fa["pendage"], fa["azimut"],
                                                 az_section)

    def pendage_saisi(self, valeur):
        fa = self.faille()
        if fa is None:
            return
        pente = math.tan(math.radians(max(-89.9, min(89.9, float(valeur)))))
        self.definir((0.0, 0.0), (1.0, pente))
        self.rafraichir()

    def appliquer(self):
        self.on_apply(self.modele, False)
        self.rafraichir()


# ═══════════════════════════════════════════════════════════════════════
#   Mixin de l'onglet
# ═══════════════════════════════════════════════════════════════════════

class CoupeGeologiqueMixin:
    """Logique de l'onglet « Coupe géologique ». Nécessite self.iface."""

    def _cg_init(self):
        self._cg_tool = None
        self._cg_trace = None          # (couche, feature)
        self._cg_modele = None
        self._cg_dialog = None

        self.btnCgPickLine.clicked.connect(self._cg_choisir_trace)
        self.btnCgRun.clicked.connect(self._cg_construire)
        self.btnCgEditer.clicked.connect(self._cg_ouvrir_editeur)
        self.btnCgBrowseOut.clicked.connect(lambda: self._browse_dir(self.editCgOutDir))
        self.radioCgVecteur.toggled.connect(self._cg_toggle_source)
        self.comboCgGeol.currentIndexChanged.connect(self._cg_remplir_champs)
        self._cg_toggle_source()

    # -- utilitaires -----------------------------------------------------
    def _cglog(self, msg):
        self.textLogCg.append(msg)
        QtWidgets.QApplication.processEvents()

    def _cg_toggle_source(self, *args):
        vecteur = self.radioCgVecteur.isChecked()
        self.grpCgVecteur.setEnabled(vecteur)
        self.grpCgRaster.setEnabled(not vecteur)

    def _cg_remplir_champs(self, *args):
        """Propose les champs de la couche géologique choisie."""
        lyr = self.get_layer_by_combo(self.comboCgGeol)
        self.comboCgChamp.clear()
        self.comboCgChampDescr.clear()
        self.comboCgChampDescr.addItem("— aucun —", "")
        if not isinstance(lyr, QgsVectorLayer):
            return
        noms = [f.name() for f in lyr.fields()]
        self.comboCgChamp.addItems(noms)
        for prefere in ("NOTATION", "notation", "CODE", "code", "FORMATION",
                        "formation", "LEGENDE", "legende", "DESCR", "nom", "NAME"):
            if prefere in noms:
                self.comboCgChamp.setCurrentText(prefere)
                break
        # la description est la légende longue : le champ le plus bavard
        self.comboCgChampDescr.addItems(noms)
        for prefere in ("DESCR", "descr", "DESCRIPTION", "description",
                        "LEGENDE", "legende", "LIBELLE", "libelle", "LEGEND",
                        "lithologie", "LITHOLOGIE", "commentaire"):
            if prefere in noms and prefere != self.comboCgChamp.currentText():
                self.comboCgChampDescr.setCurrentText(prefere)
                break

    def _cg_out_dir(self):
        d = self.editCgOutDir.text().strip()
        if not d:
            import tempfile
            d = os.path.join(tempfile.gettempdir(), "SpeleoTools_coupe")
            self.editCgOutDir.setText(d)
        os.makedirs(d, exist_ok=True)
        return d

    def _cg_nom(self):
        return self.editCgNom.text().strip() or "Coupe"

    @staticmethod
    def _cg_safe(nom):
        import re
        import unicodedata
        s = unicodedata.normalize("NFKD", nom or "").encode("ascii", "ignore").decode("ascii")
        s = re.sub(r"[^A-Za-z0-9\-]+", "_", s).strip("_")
        return s or "coupe"

    def _cg_browse_table_couleurs(self):
        depart = os.path.dirname(self.editCgTableCouleurs.text().strip()) or os.path.expanduser("~")
        f, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Table couleur → formation", depart, "CSV (*.csv)")
        if f:
            if not f.lower().endswith(".csv"):
                f += ".csv"
            self.editCgTableCouleurs.setText(f)

    def _cg_remplir_champs_points(self, *args):
        """Propose les champs de nom et d'altitude de la couche de points 3D."""
        lyr = self.get_layer_by_combo(self.comboCgPoints3D)
        for combo, prefs in ((self.comboCgChampNomPt,
                              ("nom", "NOM", "name", "NAME", "station", "label",
                               "id", "ID", "toponyme")),
                             (self.comboCgChampAltPt,
                              ("z", "Z", "altitude", "ALTITUDE", "alt", "ALT",
                               "elev", "ELEV", "cote"))):
            combo.clear()
            combo.addItem("— aucun —", "")
            if not isinstance(lyr, QgsVectorLayer):
                continue
            noms = [f.name() for f in lyr.fields()]
            combo.addItems(noms)
            for prefere in prefs:
                if prefere in noms:
                    combo.setCurrentText(prefere)
                    break

    def _cg_remplir_champs_mesures(self, *args):
        """Propose les champs de pendage et d'azimut de la couche de mesures."""
        lyr = self.get_layer_by_combo(self.comboCgMesures)
        self.comboCgChampPendage.clear()
        self.comboCgChampAzimut.clear()
        if not isinstance(lyr, QgsVectorLayer):
            return
        noms = [f.name() for f in lyr.fields()]
        self.comboCgChampPendage.addItems(noms)
        self.comboCgChampAzimut.addItems(noms)
        for prefere in ("pendage", "PENDAGE", "dip", "DIP", "plongement"):
            if prefere in noms:
                self.comboCgChampPendage.setCurrentText(prefere)
                break
        for prefere in ("azimut", "AZIMUT", "dip_dir", "DIPDIR", "direction", "azimuth"):
            if prefere in noms:
                self.comboCgChampAzimut.setCurrentText(prefere)
                break

    # -- 1) choix du tracé ------------------------------------------------
    def _cg_choisir_trace(self):
        def fait(layer, feature):
            self._cg_trace = (layer, feature)
            self.lblCgTrace.setText("%s — entité %s" % (layer.name(), feature.id()))
            self.lblCgTrace.setStyleSheet("color:#2E7D32;")
            self._cglog("Tracé : %s, entité %s" % (layer.name(), feature.id()))
            self.show()
            self.raise_()

        self._cg_tool = LinePickerTool(self.iface.mapCanvas(), fait)
        self.iface.mapCanvas().setMapTool(self._cg_tool)
        try:
            self.iface.messageBar().pushMessage(
                "Coupe géologique", "Cliquez la polyligne du tracé de coupe "
                "(clic droit : annuler)", Qgis.Info, 8)
        except Exception:
            pass

    # -- 2) construction --------------------------------------------------
    def _cg_construire(self):
        self.textLogCg.clear()
        self.progressCg.setValue(0)
        try:
            modele = self._cg_modele_initial()
            if modele is None:
                return
            self._cg_modele = modele
            self._cg_calculer(modele)
            self._cg_publier(modele, exporter=False)
            self.progressCg.setValue(100)
            self._cglog("✅ Coupe construite. Ouvrez « Orientation des interfaces » "
                        "pour corriger les pendages.")
            self._cg_ouvrir_editeur()
        except Exception as e:
            import traceback
            self._cglog("[ERREUR] %s" % e)
            self._cglog(traceback.format_exc())
            QtWidgets.QMessageBox.critical(self, "Coupe géologique", str(e))

    def _cg_modele_initial(self):
        """Profil topographique, formations traversées, contacts et failles."""
        dem = self.get_layer_by_combo(self.comboCgDEM)
        if not isinstance(dem, QgsRasterLayer) or not dem.isValid():
            QtWidgets.QMessageBox.warning(self, "Coupe géologique",
                                          "Sélectionnez un MNT valide.")
            return None
        if self._cg_trace is None:
            QtWidgets.QMessageBox.warning(
                self, "Coupe géologique",
                "Cliquez d'abord la polyligne du tracé sur la carte.")
            return None

        couche_trace, feat = self._cg_trace
        crs = dem.crs()
        geom = QgsGeometry(feat.geometry())
        if couche_trace.crs() != crs:
            geom.transform(QgsCoordinateTransform(couche_trace.crs(), crs,
                                                  QgsProject.instance()))
            self._cglog("Tracé reprojeté %s → %s"
                        % (couche_trace.crs().authid(), crs.authid()))
        if geom.isMultipart():
            parties = geom.asMultiPolyline()
            ligne = max(parties, key=len)
        else:
            ligne = geom.asPolyline()
        if len(ligne) < 2:
            raise ValueError("Le tracé choisi n'est pas une polyligne.")
        pts = [(p.x(), p.y()) for p in ligne]
        geom_trace = QgsGeometry.fromPolylineXY([QgsPointXY(x, y) for x, y in pts])
        longueur = geom_trace.length()

        pas = float(self.spinCgPas.value())
        n = max(2, int(longueur / max(pas, 0.01)))
        topo, manquants = [], 0
        for i in range(n + 1):
            d = longueur * i / n
            (x, y), _az = cg.point_at_distance(pts, d)
            z = su.sample_dem_at_point(dem, QgsPointXY(x, y))
            if z is None:
                manquants += 1
                continue
            topo.append((d, float(z)))
        if len(topo) < 2:
            raise ValueError("Le MNT ne couvre pas le tracé.")
        if manquants:
            self._cglog("⚠ %d point(s) sans altitude (hors MNT) ignorés." % manquants)

        z_topo = [z for _, z in topo]
        prof = float(self.spinCgProfondeur.value())
        z_min = min(z_topo) - prof
        z_max = max(z_topo) + 0.05 * (max(z_topo) - z_min)

        self._cglog("Profil : %.0f m de long, %d points, altitudes %.0f à %.0f m"
                    % (longueur, len(topo), min(z_topo), max(z_topo)))
        self.progressCg.setValue(20)

        modele = dict(nom=self._cg_nom(), trace=pts, geom_trace=geom_trace,
                      crs=crs, topo=topo, x_min=0.0, x_max=longueur,
                      z_min=z_min, z_max=z_max, dem=dem,
                      azimut_debut=cg.azimuth(pts[0], pts[1]),
                      azimut_fin=cg.azimuth(pts[-2], pts[-1]),
                      interfaces=[], failles=[], bandes=[], colonne=[],
                      charnieres=[], limites=[], blocs=[], cavites=[],
                      points3d=[])

        if self.radioCgVecteur.isChecked():
            self._cg_bandes_vecteur(modele)
        else:
            self._cg_bandes_raster(modele)
        self.progressCg.setValue(45)
        self._cg_contacts(modele)
        self._cg_failles(modele)
        self.progressCg.setValue(60)
        self._cg_colonne_initiale(modele)
        self._cg_appliquer_palette(modele)
        self._cg_projections(modele)
        self.progressCg.setValue(70)
        return modele

    # -- 3a) formations depuis une couche de polygones --------------------
    def _cg_bandes_vecteur(self, modele):
        geol = self.get_layer_by_combo(self.comboCgGeol)
        if not isinstance(geol, QgsVectorLayer):
            raise ValueError("Sélectionnez la couche de polygones géologiques.")
        champ = self.comboCgChamp.currentText()
        if not champ:
            raise ValueError("Choisissez le champ qui porte le nom des formations.")

        champ_descr = self.comboCgChampDescr.currentText()
        if champ_descr in ("— aucun —", champ):
            champ_descr = ""
        descriptions = {}
        couleurs, origine = self._cg_couleurs_couche(geol, champ)
        modele["couleurs"] = dict(couleurs)
        if couleurs:
            self._cglog("Couleurs des formations : %s (%d teintes)"
                        % (origine, len(set(couleurs.values()))))
        crs = modele["crs"]
        xf = (QgsCoordinateTransform(crs, geol.crs(), QgsProject.instance())
              if geol.crs() != crs else None)
        trace = QgsGeometry(modele["geom_trace"])
        trace_geol = QgsGeometry(trace)
        if xf:
            trace_geol.transform(xf)

        bandes = []
        req = QgsFeatureRequest().setFilterRect(trace_geol.boundingBox())
        for f in geol.getFeatures(req):
            g = QgsGeometry(f.geometry())
            if g.isEmpty() or not g.intersects(trace_geol):
                continue
            inter = g.intersection(trace_geol)
            if inter.isEmpty():
                continue
            if xf:
                inter.transform(QgsCoordinateTransform(geol.crs(), crs,
                                                       QgsProject.instance()))
            parties = (inter.asMultiPolyline() if inter.isMultipart()
                       else [inter.asPolyline()])
            valeur = f[champ]
            nom = "" if valeur is None else str(valeur)
            if champ_descr:
                try:
                    texte = f[champ_descr]
                except KeyError:
                    texte = None
                if texte not in (None, "") and not descriptions.get(nom):
                    descriptions[nom] = str(texte).strip()
            for part in parties:
                if len(part) < 2:
                    continue
                ds = [trace.lineLocatePoint(QgsGeometry.fromPointXY(QgsPointXY(p)))
                      for p in part]
                ds = [d for d in ds if d is not None and d >= 0]
                if len(ds) < 2:
                    continue
                bandes.append(dict(x_debut=min(ds), x_fin=max(ds), formation=nom,
                                   couleur=couleurs.get(nom, "")))
        if not bandes:
            raise ValueError("Le tracé ne recoupe aucun polygone de la couche "
                             "géologique.")
        bandes.sort(key=lambda b: b["x_debut"])
        # Deux polygones voisins de même formation donnent deux bandes : c'est
        # un artefact du découpage de la carte, pas un contact. On les fusionne,
        # sinon la colonne, le bandeau et les contacts les comptent deux fois.
        fusionnees = []
        for b in bandes:
            if (fusionnees and fusionnees[-1]["formation"] == b["formation"]
                    and b["x_debut"] - fusionnees[-1]["x_fin"] < 1.0):
                fusionnees[-1]["x_fin"] = max(fusionnees[-1]["x_fin"], b["x_fin"])
            else:
                fusionnees.append(dict(b))
        if len(fusionnees) < len(bandes):
            self._cglog("Bandes fusionnées : %d → %d (polygones voisins de même "
                        "formation)" % (len(bandes), len(fusionnees)))
        bandes = fusionnees
        modele["bandes"] = bandes
        modele["descriptions"] = descriptions
        if descriptions:
            self._cglog("Descriptions lues dans « %s » : %d formation(s)"
                        % (champ_descr, len(descriptions)))
        self._cglog("Formations traversées : %d bandes, %d formations distinctes"
                    % (len(bandes), len({b["formation"] for b in bandes})))

    def _cg_couleurs_couche(self, layer, champ):
        """Couleurs des formations, prises là où elles se trouvent.

        Dans l'ordre : la symbologie catégorisée sur le même champ ; sinon la
        couleur que le rendu donne réellement à chaque entité, ce qui couvre
        les styles par règles, gradués, ou à couleur pilotée par expression —
        c'est le cas des cartes BRGM stylées autrement que par catégories ;
        sinon un champ d'attribut qui contient une couleur ; sinon rien, et
        c'est une palette générée qui prendra le relais.
        """
        couleurs = {}
        self._cg_symboles = {}
        rend = layer.renderer()
        if (isinstance(rend, QgsCategorizedSymbolRenderer)
                and rend.classAttribute() == champ):
            for cat in rend.categories():
                try:
                    couleurs[str(cat.value())] = cat.symbol().color().name()
                    self._cg_symboles[str(cat.value())] = cat.symbol().clone()
                except Exception:
                    pass
            if couleurs:
                return couleurs, "symbologie catégorisée"

        # couleur réellement rendue, entité par entité
        try:
            from qgis.core import (QgsExpressionContext, QgsExpressionContextUtils,
                                   QgsRenderContext)
            contexte = QgsRenderContext()
            expression = QgsExpressionContext()
            expression.appendScopes(
                QgsExpressionContextUtils.globalProjectLayerScopes(layer))
            contexte.setExpressionContext(expression)
            rendu = rend.clone()
            rendu.startRender(contexte, layer.fields())
            vues = {}
            for f in layer.getFeatures():
                valeur = "" if f[champ] is None else str(f[champ])
                if valeur in vues:
                    continue
                # un style par règles filtre sur les attributs : la valeur de
                # l'entité doit être dans le contexte d'expression
                contexte.expressionContext().setFeature(f)
                symbole = None
                try:
                    symboles = rendu.symbolsForFeature(f, contexte)
                    symbole = symboles[0] if symboles else None
                except Exception:
                    pass
                if symbole is None:
                    symbole = rendu.symbolForFeature(f, contexte)
                if symbole is None:
                    continue
                vues[valeur] = symbole.color().name()
                try:
                    self._cg_symboles[valeur] = symbole.clone()
                except Exception:
                    pass
            rendu.stopRender(contexte)
            if len(set(vues.values())) > 1:
                return vues, "couleurs du rendu de la couche"
        except Exception as e:
            self._cglog("[INFO] couleurs du rendu indisponibles : %s" % e)

        # champ d'attribut contenant une couleur
        noms = [c.name() for c in layer.fields()]
        for candidat in noms:
            if not any(mot in candidat.lower()
                       for mot in ("couleur", "color", "rvb", "rgb", "hex")):
                continue
            trouve = {}
            for f in layer.getFeatures():
                valeur = "" if f[champ] is None else str(f[champ])
                couleur = _couleur_depuis(f[candidat])
                if couleur:
                    trouve.setdefault(valeur, couleur)
            if len(set(trouve.values())) > 1:
                # couleur lue dans un attribut : le figuré de la couche ne
                # correspond à rien d'utile, on n'en garde pas de vignette
                self._cg_symboles = {}
                return trouve, "champ « %s »" % candidat

        self._cg_symboles = {}
        return {}, ""

    def _cg_appliquer_palette(self, modele):
        """Donne une couleur aux formations qui n'en ont pas.

        La palette est calculée **dans l'ordre de la colonne** : des teintes
        voisines ne peuvent donc pas tomber sur deux termes superposés, ce qui
        est exactement ce qu'on veut sur une coupe.
        """
        bandes = modele.get("bandes", [])
        ordre = [u["formation"] for u in modele.get("colonne", [])]
        for b in bandes:
            if b["formation"] not in ordre:
                ordre.append(b["formation"])
        manquantes = [n for n in ordre
                      if not modele.get("couleurs", {}).get(n)]
        if not manquantes:
            return
        palette = cg.palette_formations(ordre)
        couleurs = modele.setdefault("couleurs", {})
        for nom in manquantes:
            couleurs[nom] = palette[nom]
        for b in bandes:
            b["couleur"] = couleurs.get(b["formation"], b["couleur"])
        for u in modele.get("colonne", []):
            u["couleur"] = couleurs.get(u["formation"], u.get("couleur"))
        self._cglog("Palette automatique appliquée à %d formation(s) sans "
                    "couleur dans la carte." % len(manquantes))

    # -- 3b) formations depuis une image (raster ou WMS) ------------------
    def _cg_bandes_raster(self, modele):
        carte = self.get_layer_by_combo(self.comboCgRaster)
        if not isinstance(carte, QgsRasterLayer) or not carte.isValid():
            raise ValueError("Sélectionnez la carte géologique (raster ou WMS).")
        pas = max(float(self.spinCgPasCouleur.value()), 0.1)
        quant = int(self.spinCgQuantif.value())
        mini = float(self.spinCgBandeMin.value())

        crs = modele["crs"]
        xf = (QgsCoordinateTransform(crs, carte.crs(), QgsProject.instance())
              if carte.crs() != crs else None)
        pts = modele["trace"]
        longueur = modele["x_max"]
        echantillons = []
        n = max(2, int(longueur / pas))
        for i in range(n + 1):
            d = longueur * i / n
            (x, y), _ = cg.point_at_distance(pts, d)
            p = QgsPointXY(x, y)
            if xf:
                p = xf.transform(p)
            rgb = self._cg_couleur_au_point(carte, p)
            echantillons.append((d, rgb))

        bandes_couleur = cg.color_bands(echantillons, quantize=quant, min_length=mini)
        table = self._cg_table_couleurs()
        bandes = []
        for b in bandes_couleur:
            cle = "#%02X%02X%02X" % b["couleur"]
            bandes.append(dict(x_debut=b["x_debut"], x_fin=b["x_fin"],
                               formation=table.get(cle, cle), couleur=cle))
        if not bandes:
            raise ValueError("Aucune couleur lisible le long du tracé : vérifiez "
                             "que la carte est visible à cette échelle.")
        modele["bandes"] = bandes
        modele["table_couleurs"] = {b["couleur"]: b["formation"] for b in bandes}
        # en mode image, la couleur EST la donnée : elle ne doit pas être
        # remplacée par une palette de secours
        modele["couleurs"] = dict((b["formation"], b["couleur"]) for b in bandes)
        self._cglog("Carte image : %d bandes de couleur, %d teintes distinctes"
                    % (len(bandes), len({b["couleur"] for b in bandes})))
        self._cg_ecrire_table_couleurs(modele)

    def _cg_couleur_au_point(self, carte, point):
        """Couleur rendue de la carte au point donné (fonctionne aussi pour un
        WMS : c'est le rendu qui est lu, pas la donnée source)."""
        from qgis.core import QgsMapSettings, QgsMapRendererParallelJob
        taille = 3
        res = carte.rasterUnitsPerPixelX() or 1.0
        rect = QgsRectangle(point.x() - res, point.y() - res,
                            point.x() + res, point.y() + res)
        ms = QgsMapSettings()
        ms.setLayers([carte])
        ms.setExtent(rect)
        ms.setOutputSize(QtCore.QSize(taille, taille))
        ms.setDestinationCrs(carte.crs())
        ms.setBackgroundColor(QtGui.QColor(255, 255, 255))
        job = QgsMapRendererParallelJob(ms)
        job.start()
        job.waitForFinished()
        img = job.renderedImage()
        if img.isNull():
            return None
        couleur = QtGui.QColor(img.pixel(taille // 2, taille // 2))
        return (couleur.red(), couleur.green(), couleur.blue())

    def _cg_table_couleurs(self):
        """Table couleur → formation, lue dans le CSV choisi s'il existe."""
        chemin = self.editCgTableCouleurs.text().strip()
        table = {}
        if chemin and os.path.isfile(chemin):
            with open(chemin, newline="", encoding="utf-8-sig") as fh:
                for ligne in csv.DictReader(fh, delimiter=";"):
                    cle = (ligne.get("couleur") or "").strip().upper()
                    if cle:
                        table[cle] = (ligne.get("formation") or cle).strip()
            self._cglog("Table de couleurs : %d correspondances lues" % len(table))
        return table

    def _cg_ecrire_table_couleurs(self, modele):
        """Écrit (ou complète) le CSV couleur → formation à remplir une fois."""
        chemin = self.editCgTableCouleurs.text().strip()
        if not chemin:
            chemin = os.path.join(self._cg_out_dir(),
                                  self._cg_safe(self._cg_nom()) + "_couleurs.csv")
            self.editCgTableCouleurs.setText(chemin)
        existant = self._cg_table_couleurs()
        with open(chemin, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(["couleur", "formation"])
            for couleur in sorted({b["couleur"] for b in modele["bandes"]}):
                w.writerow([couleur, existant.get(couleur, "")])
        self._cglog("Table de couleurs à compléter : %s" % chemin)

    # -- 4) contacts et orientation --------------------------------------
    def _cg_contacts(self, modele):
        bandes = modele["bandes"]
        topo = modele["topo"]
        interfaces = []
        for gauche, droite in zip(bandes[:-1], bandes[1:]):
            x = 0.5 * (gauche["x_fin"] + droite["x_debut"])
            if droite["formation"] == gauche["formation"]:
                continue
            # Le nom ne dépend pas du côté : sur les deux flancs d'un pli, le
            # même contact se présente une fois dans un sens, une fois dans
            # l'autre. Les nommer pareil est ce qui permet de les reconnaître
            # comme un seul contact replié, et donc de les raccorder.
            nom = " / ".join(sorted([gauche["formation"] or "?",
                                     droite["formation"] or "?"]))
            interfaces.append(dict(nom=nom, x=x, z=_z_topo(topo, x),
                                   formation_gauche=gauche["formation"],
                                   formation_droite=droite["formation"],
                                   pendage=0.0, azimut=0.0, source="defaut",
                                   methode="planaire", actif=True))
        if not interfaces:
            self._cglog("⚠ Aucun contact : une seule formation le long du tracé.")

        for it in interfaces:
            self._cg_orienter(modele, it)
            # plusieurs occurrences d'un même contact → pli, raccord en arcs
            jumeaux = [a for a in interfaces if a["nom"] == it["nom"]]
            if len(jumeaux) > 1:
                it["methode"] = "busk"
            it["pendage_init"] = it["pendage"]
            it["azimut_init"] = it["azimut"]
            it["methode_init"] = it.get("methode", "planaire")
            it["source_init"] = it.get("source", "defaut")
        modele["interfaces"] = interfaces
        sources = {}
        for it in interfaces:
            sources[it["source"]] = sources.get(it["source"], 0) + 1
        self._cglog("Contacts : %d — origine des pendages : %s"
                    % (len(interfaces),
                       ", ".join("%s=%d" % kv for kv in sorted(sources.items()))))

    def _cg_orienter(self, modele, it):
        """Pendage et azimut d'un contact : mesure structurale, sinon plan
        ajusté sur le contact drapé sur le MNT."""
        xy, az_section = cg.point_at_distance(modele["trace"], it["x"])
        it["azimut_coupe"] = az_section

        mesure = self._cg_mesure_proche(modele, xy)
        if mesure is not None:
            it["pendage"], it["azimut"], d = mesure
            it["source"] = "mesure"
            it["commentaire"] = "mesure à %.0f m" % d
        else:
            plan = self._cg_plan_sur_contact(modele, it, xy)
            if plan is not None:
                it["pendage"] = plan["dip"]
                it["azimut"] = plan["dip_azimuth"]
                it["source"] = "mnt"
                it["fiable"] = bool(plan["fiable"])
                it["commentaire"] = ("%d points, RMS %.1f m%s"
                                     % (plan["n"], plan["rms"],
                                        "" if plan["fiable"] else " — " + plan["raison"]))
                if not plan["fiable"]:
                    self._cglog("⚠ %s : %s" % (it["nom"], plan["raison"]))
        it["pendage_apparent"] = cg.apparent_dip(it["pendage"], it["azimut"], az_section)

    def _cg_mesure_proche(self, modele, xy):
        if getattr(self, "chkCgSansMesures", None) is not None \
                and self.chkCgSansMesures.isChecked():
            return None
        lyr = self.get_layer_by_combo(self.comboCgMesures)
        if not isinstance(lyr, QgsVectorLayer) or lyr.geometryType() != QgsWkbTypes.PointGeometry:
            return None
        champ_p = self.comboCgChampPendage.currentText()
        champ_a = self.comboCgChampAzimut.currentText()
        if not champ_p or not champ_a:
            return None
        rayon = float(self.spinCgRayonMesure.value())
        crs = modele["crs"]
        xf = (QgsCoordinateTransform(lyr.crs(), crs, QgsProject.instance())
              if lyr.crs() != crs else None)
        best = None
        for f in lyr.getFeatures():
            g = f.geometry()
            if g.isEmpty():
                continue
            p = QgsPointXY(g.asPoint())
            if xf:
                p = xf.transform(p)
            d = math.hypot(p.x() - xy[0], p.y() - xy[1])
            if d > rayon:
                continue
            try:
                pendage = float(f[champ_p])
                azimut = float(f[champ_a])
            except (TypeError, ValueError):
                continue
            if best is None or d < best[2]:
                best = (pendage, azimut, d)
        return best

    def _cg_plan_sur_contact(self, modele, it, xy):
        """Ajuste un plan sur la ligne de contact entre les deux formations,
        drapée sur le MNT (méthode des 3 points généralisée)."""
        geol = self.get_layer_by_combo(self.comboCgGeol)
        if not isinstance(geol, QgsVectorLayer):
            return None
        rayon = float(self.spinCgRayonContact.value())
        crs = modele["crs"]
        to_crs = (QgsCoordinateTransform(geol.crs(), crs, QgsProject.instance())
                  if geol.crs() != crs else None)
        to_geol = (QgsCoordinateTransform(crs, geol.crs(), QgsProject.instance())
                   if geol.crs() != crs else None)
        centre = QgsPointXY(*xy)
        if to_geol:
            centre = to_geol.transform(centre)
        rect = QgsRectangle(centre.x() - rayon, centre.y() - rayon,
                            centre.x() + rayon, centre.y() + rayon)

        champ = self.comboCgChamp.currentText()
        voisins = {}
        for f in geol.getFeatures(QgsFeatureRequest().setFilterRect(rect)):
            val = "" if f[champ] is None else str(f[champ])
            if val in (it["formation_gauche"], it["formation_droite"]):
                voisins.setdefault(val, []).append(QgsGeometry(f.geometry()))
        if len(voisins) < 2:
            return None

        def fusion(geoms):
            g = geoms[0]
            for autre in geoms[1:]:
                g = g.combine(autre)
            return g

        a = fusion(voisins[it["formation_gauche"]])
        b = fusion(voisins[it["formation_droite"]])
        contact = a.intersection(b)
        if contact.isEmpty():
            contact = a.buffer(0.5, 4).intersection(b.buffer(0.5, 4))
            if contact.isEmpty():
                return None
            contact = QgsGeometry(contact).convertToType(QgsWkbTypes.LineGeometry)
            if contact is None or contact.isEmpty():
                return None
        if to_crs:
            contact.transform(to_crs)

        cercle = QgsGeometry.fromPointXY(QgsPointXY(*xy)).buffer(rayon, 24)
        contact = contact.intersection(cercle)
        if contact.isEmpty():
            return None

        points = []
        for v in contact.vertices():
            points.append((v.x(), v.y()))
        if len(points) > 400:
            pas = len(points) // 400 + 1
            points = points[::pas]
        points3d = []
        for x, y in points:
            z = su.sample_dem_at_point(modele["dem"], QgsPointXY(x, y))
            if z is not None:
                points3d.append((x, y, float(z)))
        return cg.fit_plane(points3d)

    # -- 5) failles -------------------------------------------------------
    def _cg_failles(self, modele):
        lyr = self.get_layer_by_combo(self.comboCgFailles)
        modele["failles"] = []
        if not isinstance(lyr, QgsVectorLayer) or lyr.geometryType() != QgsWkbTypes.LineGeometry:
            return
        crs = modele["crs"]
        xf = (QgsCoordinateTransform(lyr.crs(), crs, QgsProject.instance())
              if lyr.crs() != crs else None)
        trace = modele["geom_trace"]
        n = 0
        for f in lyr.getFeatures():
            g = QgsGeometry(f.geometry())
            if g.isEmpty():
                continue
            if xf:
                g.transform(xf)
            if not g.intersects(trace):
                continue
            inter = g.intersection(trace)
            points = [QgsPointXY(v.x(), v.y()) for v in inter.vertices()]
            for p in points:
                x = trace.lineLocatePoint(QgsGeometry.fromPointXY(p))
                if x is None or x < 0:
                    continue
                n += 1
                nom = "Faille %d" % n
                for champ in ("nom", "NOM", "name", "NAME", "type", "TYPE"):
                    if lyr.fields().indexOf(champ) >= 0 and f[champ]:
                        nom = "%s %d" % (str(f[champ]), n)
                        break
                _xy, az_section = cg.point_at_distance(modele["trace"], x)
                pendage, azimut, source = 90.0, (az_section + 90.0) % 360.0, "defaut"
                for champ in ("pendage", "PENDAGE", "dip", "DIP"):
                    if lyr.fields().indexOf(champ) >= 0:
                        try:
                            pendage = float(f[champ])
                            source = "mesure"
                        except (TypeError, ValueError):
                            pass
                        break
                for champ in ("azimut", "AZIMUT", "dip_dir", "DIPDIR", "direction"):
                    if lyr.fields().indexOf(champ) >= 0:
                        try:
                            azimut = float(f[champ])
                        except (TypeError, ValueError):
                            pass
                        break
                commentaire = ""
                if source != "mesure":
                    plan = self._cg_plan_sur_ligne(modele, g, (p.x(), p.y()))
                    if plan is not None:
                        commentaire = ("%d points, RMS %.1f m"
                                       % (plan["n"], plan["rms"]))
                        if plan["fiable"]:
                            pendage = plan["dip"]
                            azimut = plan["dip_azimuth"]
                            source = "mnt"
                        else:
                            commentaire += " — " + plan["raison"]
                            self._cglog("⚠ %s : pendage non estimable sur le MNT "
                                        "(%s) — faille laissée verticale."
                                        % (nom, plan["raison"]))
                modele["failles"].append(dict(
                    nom=nom, x=x, z=_z_topo(modele["topo"], x), pendage=pendage,
                    azimut=azimut, pendage_init=pendage, azimut_init=azimut,
                    mode="vertical", rejet=0.0, deplacement=0.0,
                    sens="droite", sens_auto=True, actif=True,
                    source=source, source_init=source, commentaire=commentaire,
                    azimut_coupe=az_section))
        # Un « contact » qui tombe sur la trace d'une faille n'est pas une
        # limite stratigraphique : c'est une juxtaposition tectonique. Il est
        # marqué comme tel, pour ne servir ni à ordonner la série, ni à
        # mesurer une épaisseur, ni de référence à la propagation.
        tolerance = max(2.0 * float(self.spinCgPas.value()), 15.0)
        anormaux = 0
        for it in modele["interfaces"]:
            it["anormal"] = any(abs(it["x"] - fa["x"]) <= tolerance
                                for fa in modele["failles"])
            if it["anormal"]:
                anormaux += 1
                it["commentaire"] = ((it.get("commentaire", "") + " ; ").lstrip(" ;")
                                     + "contact anormal (sur une faille)")
        if modele["failles"]:
            origines = {}
            for fa in modele["failles"]:
                origines[fa["source"]] = origines.get(fa["source"], 0) + 1
            self._cglog("Failles recoupées : %d — origine des pendages : %s%s"
                        % (len(modele["failles"]),
                           ", ".join("%s=%d" % kv for kv in sorted(origines.items())),
                           " — %d contact(s) marqué(s) anormaux" % anormaux
                           if anormaux else ""))
            self._cglog("   rejet ou déplacement à saisir dans la seconde fenêtre.")

    def _cg_plan_sur_ligne(self, modele, geom, xy):
        """Ajuste un plan sur une ligne cartographiée drapée sur le MNT.

        C'est la même méthode que pour un contact — plan des moindres carrés
        sur les sommets, altitude prise au MNT — appliquée ici à la trace
        d'une faille. Une faille se comporte comme n'importe quel plan : si
        elle est inclinée, sa trace dessine un V dans les vallées, et ce V
        suffit à retrouver pendage et azimut. Une faille **rectiligne** en
        plan, elle, ne dit rien : toute inclinaison passe par une droite.
        C'est précisément ce que `fit_plane` signale, et dans ce cas la faille
        reste verticale plutôt que de recevoir un chiffre inventé.

        La ligne est densifiée avant l'échantillonnage : une faille dessinée
        en deux sommets n'a aucun point intermédiaire à draper.
        """
        rayon = float(self.spinCgRayonContact.value())
        cercle = QgsGeometry.fromPointXY(QgsPointXY(*xy)).buffer(rayon, 24)
        morceau = QgsGeometry(geom).intersection(cercle)
        if morceau is None or morceau.isEmpty():
            return None
        try:
            morceau = morceau.densifyByDistance(max(2.0, rayon / 60.0))
        except Exception:
            pass
        points3d = []
        for v in morceau.vertices():
            z = su.sample_dem_at_point(modele["dem"], QgsPointXY(v.x(), v.y()))
            if z is not None:
                points3d.append((v.x(), v.y(), float(z)))
        if len(points3d) > 400:
            pas = len(points3d) // 400 + 1
            points3d = points3d[::pas]
        return cg.fit_plane(points3d)

    # -- 5b) colonne stratigraphique --------------------------------------
    def _cg_colonne_initiale(self, modele):
        """Ordonne les formations traversées et estime leurs épaisseurs.

        L'ordre stratigraphique n'est pas donné par la carte : il est déduit du
        sens du pendage. Dans une série monoclinale, la direction vers laquelle
        les couches plongent est celle des terrains les plus récents — on
        descend la série en remontant le pendage. L'ordre proposé suit cette
        règle et se corrige à la main : c'est une lecture, pas une mesure.

        L'épaisseur d'une formation encadrée par deux contacts qui affleurent
        est en revanche mesurable : c'est la distance perpendiculaire entre les
        deux contacts, parallèles par hypothèse.
        """
        interfaces = modele["interfaces"]
        bandes = modele["bandes"]
        if not bandes:
            return

        pentes = {}
        for it in interfaces:
            pentes[it["nom"]] = cg.apparent_slope(it["pendage"], it["azimut"],
                                                  it.get("azimut_coupe", 0.0))
        pente_moy = (sum(pentes.values()) / len(pentes)) if pentes else 0.0

        # position moyenne de chaque formation, pondérée par la largeur de bande
        milieu, poids = {}, {}
        for b in bandes:
            nom = b["formation"]
            largeur = max(b["x_fin"] - b["x_debut"], 1e-6)
            milieu[nom] = milieu.get(nom, 0.0) + largeur * 0.5 * (b["x_debut"] + b["x_fin"])
            poids[nom] = poids.get(nom, 0.0) + largeur
        centre = {nom: milieu[nom] / poids[nom] for nom in milieu}

        # Chaque contact dit lui-même qui est au-dessus : du côté vers lequel
        # l'interface plonge, on monte dans la série. Une structure plissée
        # donne des pendages de signes opposés, mais chaque contact reste
        # lisible isolément — d'où un vote contact par contact, plus robuste
        # qu'un classement d'après le pendage moyen, qui s'annule dans un pli.
        votes = {}
        for it in interfaces:
            if it.get("anormal"):
                continue
            g, d = it.get("formation_gauche"), it.get("formation_droite")
            if g not in centre or d not in centre or g == d:
                continue
            pente = pentes.get(it["nom"], 0.0)
            if abs(pente) < 1e-6:
                continue
            jeune, vieux = (d, g) if pente < 0 else (g, d)
            votes[(jeune, vieux)] = votes.get((jeune, vieux), 0) + 1
        if votes:
            signe = -1.0 if pente_moy < 0 else 1.0
            ordre = cg.order_formations(
                list(centre), votes,
                cle=dict((n, signe * centre[n]) for n in centre))
        else:
            # aucun pendage exploitable : classement par position, le haut de
            # la série étant du côté vers lequel la série plonge en moyenne
            ordre = sorted(centre, key=lambda n: centre[n], reverse=(pente_moy < 0))

        couleurs = {}
        for b in bandes:
            couleurs.setdefault(b["formation"], b["couleur"])

        # contacts observés, repérés par la paire de formations
        contacts = {}
        for it in interfaces:
            if it.get("anormal"):
                continue
            cle = frozenset((it.get("formation_gauche"), it.get("formation_droite")))
            contacts.setdefault(cle, []).append(it)

        ancien = {}
        precedent = getattr(self, "_cg_modele", None)
        if isinstance(precedent, dict):
            for u in precedent.get("colonne", []):
                if u.get("origine") == "saisie":
                    ancien[u.get("formation")] = float(u.get("epaisseur", 0.0))

        colonne = []
        for i, nom in enumerate(ordre):
            epaisseur, origine = 0.0, "à saisir"
            haut = contacts.get(frozenset((ordre[i - 1], nom))) if i > 0 else None
            bas = contacts.get(frozenset((nom, ordre[i + 1]))) if i + 1 < len(ordre) else None
            if haut and bas:
                a, b = haut[0], bas[0]
                pente = 0.5 * (pentes.get(a["nom"], 0.0) + pentes.get(b["nom"], 0.0))
                epaisseur = cg.thickness_between(a["x"], a["z"], b["x"], b["z"], pente)
                origine = "affleurement"
            if nom in ancien:
                epaisseur, origine = ancien[nom], "saisie"
            colonne.append(dict(formation=nom, epaisseur=round(epaisseur, 1),
                                epaisseur_init=round(epaisseur, 1),
                                origine=origine, ordre=i + 1,
                                description=modele.get("descriptions", {}).get(nom, ""),
                                couleur=couleurs.get(nom, "")))
        modele["colonne"] = colonne

        # interface de référence : la mieux contrainte
        rang = {"saisie": 0, "mesure": 1, "mnt": 2, "defaut": 4}

        def qualite(it):
            r = rang.get(it.get("source"), 3)
            if it.get("source") == "mnt" and not it.get("fiable", True):
                r = 3
            return (r, -abs(it.get("pendage", 0.0)))

        if interfaces:
            ref = sorted([i for i in interfaces if i.get("actif", True)] or interfaces,
                         key=qualite)[0]
            if isinstance(precedent, dict) and precedent.get("ref_nom") in \
                    [i["nom"] for i in interfaces]:
                modele["ref_nom"] = precedent["ref_nom"]
            else:
                modele["ref_nom"] = ref["nom"]
        if isinstance(precedent, dict) and precedent.get("charnieres"):
            modele["charnieres"] = [dict(c) for c in precedent["charnieres"]]

        connues = sum(1 for u in colonne if u["epaisseur"] > 0)
        self._cglog("Colonne : %d formations, %d épaisseur(s) estimée(s) sur "
                    "affleurement — ordre proposé du plus récent au plus ancien : %s"
                    % (len(colonne), connues,
                       " → ".join(u["formation"] or "?" for u in colonne)))

    # -- 5c) projection d'objets 3D ---------------------------------------
    def _cg_projections(self, modele):
        """Reporte cavités 3D et points 3D dans le plan de coupe.

        La projection est orthogonale au plan de coupe : chaque sommet est
        reporté à l'abscisse de son pied de perpendiculaire, son altitude
        inchangée. Tout ce qui est plus loin du tracé que la demi-largeur
        choisie est écarté, et l'écart au tracé est conservé en attribut :
        c'est lui qui dit de combien une galerie oblique est raccourcie sur la
        figure, et jusqu'où la coupe reste honnête.
        """
        modele["cavites"] = []
        modele["points3d"] = []
        demi = float(self.spinCgLargeurProj.value())
        demi = None if demi <= 0 else demi
        trace = modele["trace"]
        crs = modele["crs"]

        lyr = self.get_layer_by_combo(self.comboCgCavites)
        if isinstance(lyr, QgsVectorLayer) and lyr.geometryType() == QgsWkbTypes.LineGeometry:
            xf = (QgsCoordinateTransform(lyr.crs(), crs, QgsProject.instance())
                  if lyr.crs() != crs else None)
            sans_z = 0
            for f in lyr.getFeatures():
                g = QgsGeometry(f.geometry())
                if g.isEmpty():
                    continue
                if xf:
                    g.transform(xf)
                nom = self._cg_nom_entite(lyr, f, "Cavité %d" % (f.id() or 0))
                for part in g.asGeometryCollection():
                    sommets, manquants = self._cg_sommets_3d(modele, part)
                    sans_z += manquants
                    if len(sommets) < 2:
                        continue
                    morceaux = cg.project_3d_polyline(sommets, trace, demi)
                    morceaux = [m for m in morceaux if len(m) >= 2]
                    if not morceaux:
                        continue
                    ecarts = [abs(e) for m in morceaux for _x, _z, e in m]
                    longueur = sum(
                        math.hypot(b[0] - a[0], b[1] - a[1])
                        for m in morceaux for a, b in zip(m[:-1], m[1:]))
                    modele["cavites"].append(dict(
                        nom=nom, morceaux=morceaux, ecart_min=min(ecarts),
                        ecart_max=max(ecarts), longueur=longueur))
            if modele["cavites"]:
                e_max = max(c["ecart_max"] for c in modele["cavites"])
                self._cglog("Cavités projetées : %d objet(s), %d tronçon(s), écart "
                            "maximal %.0f m%s"
                            % (len(modele["cavites"]),
                               sum(len(c["morceaux"]) for c in modele["cavites"]),
                               e_max,
                               " ; %d sommet(s) sans Z pris sur le MNT" % sans_z
                               if sans_z else ""))
            else:
                self._cglog("⚠ Aucune cavité dans le couloir de projection "
                            "(%s)." % ("sans limite" if demi is None
                                       else "± %.0f m" % demi))

        lyr = self.get_layer_by_combo(self.comboCgPoints3D)
        if isinstance(lyr, QgsVectorLayer) and lyr.geometryType() == QgsWkbTypes.PointGeometry:
            xf = (QgsCoordinateTransform(lyr.crs(), crs, QgsProject.instance())
                  if lyr.crs() != crs else None)
            champ_nom = self.comboCgChampNomPt.currentText()
            champ_alt = self.comboCgChampAltPt.currentText()
            noms_champs = [c.name() for c in lyr.fields()]
            sommets, etiquettes = [], []
            for f in lyr.getFeatures():
                g = QgsGeometry(f.geometry())
                if g.isEmpty():
                    continue
                if xf:
                    g.transform(xf)
                v = next(g.vertices(), None)
                if v is None:
                    continue
                z = v.z()
                if z is None or math.isnan(z):
                    z = None
                    if champ_alt in noms_champs:
                        try:
                            z = float(f[champ_alt])
                        except (TypeError, ValueError):
                            z = None
                    if z is None:
                        zz = su.sample_dem_at_point(modele["dem"],
                                                    QgsPointXY(v.x(), v.y()))
                        z = None if zz is None else float(zz)
                if z is None:
                    continue
                sommets.append((v.x(), v.y(), float(z)))
                etiquettes.append(self._cg_nom_entite(lyr, f, "", champ_nom))
            projetes = cg.project_3d_points(sommets, trace, demi)
            for p in projetes:
                modele["points3d"].append(dict(
                    nom=etiquettes[p["i"]], x=p["x"], z=p["z"], ecart=p["ecart"]))
            if modele["points3d"]:
                self._cglog("Points projetés : %d sur %d (couloir %s)"
                            % (len(modele["points3d"]), len(sommets),
                               "sans limite" if demi is None else "± %.0f m" % demi))

    @staticmethod
    def _cg_nom_entite(layer, feature, defaut, champ=None):
        noms = [c.name() for c in layer.fields()]
        candidats = ([champ] if champ else []) + ["nom", "NOM", "name", "NAME",
                                                  "cavite", "CAVITE", "label",
                                                  "station", "id", "ID"]
        for c in candidats:
            if c and c in noms:
                try:
                    valeur = feature[c]
                except KeyError:
                    continue
                if valeur not in (None, ""):
                    return str(valeur)
        return defaut

    def _cg_sommets_3d(self, modele, geom):
        """Sommets (x, y, z) d'une géométrie : Z de la géométrie, sinon MNT."""
        sommets, manquants = [], 0
        for v in geom.vertices():
            z = v.z()
            if z is None or math.isnan(z):
                zz = su.sample_dem_at_point(modele["dem"], QgsPointXY(v.x(), v.y()))
                if zz is None:
                    continue
                z = float(zz)
                manquants += 1
            sommets.append((v.x(), v.y(), float(z)))
        return sommets, manquants

    # -- 6) construction géométrique --------------------------------------
    def _cg_calculer(self, modele):
        """Descend les interfaces en profondeur, applique les failles et
        referme les formations en polygones."""
        x_min, x_max = modele["x_min"], modele["x_max"]
        z_min, z_max = modele["z_min"], modele["z_max"]

        # pendages apparents à jour
        for it in modele["interfaces"]:
            it["pendage_apparent"] = cg.apparent_dip(
                it["pendage"], it["azimut"], it.get("azimut_coupe", 0.0))
        for fa in modele["failles"]:
            fa["pendage_apparent"] = cg.apparent_dip(
                fa["pendage"], fa["azimut"], fa.get("azimut_coupe", 0.0))
            fa["pente"] = cg.apparent_slope(fa["pendage"], fa["azimut"],
                                            fa.get("azimut_coupe", 0.0))
            trace = cg.fault_line(fa["x"], fa["z"], fa["pente"], z_min, z_max)
            morceaux = cg.clip_below_topography(trace, modele["topo"], marge=1.0)
            fa["trace"] = max(morceaux, key=len) if morceaux else trace

        # Les compartiments sont découpés avant toute construction : deux
        # occurrences d'un même contact de part et d'autre d'une faille ne sont
        # pas les deux flancs d'un pli, et les raccorder par un arc n'aurait
        # aucun sens. Chaque compartiment est donc reconstruit chez lui.
        modele["blocs"] = self._cg_blocs(modele)
        for it in modele["interfaces"]:
            it["bloc"] = self._cg_bloc_de(modele, it["x"], it["z"])
        for ch in modele.get("charnieres", []):
            ch["bloc"] = self._cg_bloc_de(modele, ch.get("x", 0.0),
                                          ch.get("z", 0.0) + 1.0)

        # regroupement des occurrences d'un même contact (plis), par compartiment
        groupes = {}
        for it in modele["interfaces"]:
            if it.get("actif", True):
                groupes.setdefault((it["nom"], it.get("bloc", 0)), []).append(it)

        charnieres = [ch for ch in modele.get("charnieres", [])
                      if ch.get("actif", True)]
        for (nom, i_bloc), occurrences in groupes.items():
            controles = [(o["x"], o["z"],
                          cg.apparent_slope(o["pendage"], o["azimut"],
                                            o.get("azimut_coupe", 0.0)))
                         for o in occurrences]
            imposees = [(ch["x"], ch["z"],
                         math.tan(math.radians(max(-89.9, min(89.9,
                                  float(ch.get("pendage_apparent", 0.0)))))))
                        for ch in charnieres
                        if ch.get("nom") == nom
                        and ch.get("bloc", i_bloc) == i_bloc]
            controles_tous = sorted(controles + imposees, key=lambda c: c[0])
            # Plusieurs points de contrôle sur un même contact dans un même
            # compartiment, c'est un pli : on le raccorde en arcs, sauf si
            # l'utilisateur a explicitement remis « planaire » sur une ligne.
            refus = any(o.get("methode") == "planaire"
                        and o.get("methode_init") == "busk" for o in occurrences)
            busk = (len(controles_tous) > 1 and not refus
                    and (bool(imposees) or len(occurrences) > 1
                         or any(o.get("methode") == "busk" for o in occurrences)))
            if busk:
                for o in occurrences:
                    o["methode"] = "busk"
                courbe = cg.busk_curve(controles_tous, x_min, x_max, z_min, z_max)
                morceaux = self._cg_appliquer_failles(modele, courbe)
                for o in occurrences:
                    o["courbe_brute"] = courbe if o is occurrences[0] else []
                    o["courbe"] = morceaux if o is occurrences[0] else []
            else:
                for o, (x0, z0, pente) in zip(occurrences, controles):
                    courbe = cg.planar_interface(x0, z0, pente, x_min, x_max,
                                                 z_min, z_max)
                    o["courbe_brute"] = courbe
                    o["courbe"] = self._cg_appliquer_failles(modele, courbe)
        for it in modele["interfaces"]:
            if not it.get("actif", True):
                it["courbe"] = []
                it["courbe_brute"] = []
            it["ecart_colonne"] = None

        modele["limites"] = []
        modele["blocs"] = []
        if getattr(self, "chkCgPropager", None) is not None and self.chkCgPropager.isChecked():
            try:
                self._cg_propager(modele)
            except Exception as e:
                import traceback
                self._cglog("⚠ Propagation impossible : %s" % e)
                self._cglog(traceback.format_exc())

        if modele["limites"]:
            self._cg_polygones_colonne(modele)
        else:
            self._cg_polygones(modele)

    def _cg_appliquer_failles(self, modele, courbe):
        # une interface n'existe pas au-dessus du relief : la roche a été érodée
        morceaux = cg.clip_below_topography(courbe, modele["topo"], marge=0.5)
        for fa in modele["failles"]:
            if not fa.get("actif", True):
                continue
            faille = dict(x0=fa["x"], z0=fa["z"], pente=fa.get("pente", 0.0),
                          mode=fa.get("mode", "vertical"),
                          rejet=fa.get("rejet", 0.0),
                          deplacement=fa.get("deplacement", 0.0),
                          sens=fa.get("sens", "droite"),
                          sens_auto=fa.get("sens_auto", True))
            suite = []
            for m in morceaux:
                suite.extend(cg.apply_fault(m, faille))
            morceaux = [m for m in suite if len(m) >= 2]
        return morceaux

    # -- 6b) propagation de la colonne sous les affleurements -------------
    def _cg_propager(self, modele):
        """Descend toute la série en profondeur par épaisseurs constantes.

        Une coupe ne se limite pas à ce qui affleure : sous les contacts
        cartographiés, la série continue, et c'est l'épaisseur des formations
        qui dit où. À partir d'une interface de référence — celle dont
        l'orientation est la mieux contrainte — chaque limite de la colonne est
        tracée comme une parallèle à cette interface, décalée de la somme des
        épaisseurs qui les séparent. L'hypothèse est celle du pli concentrique :
        épaisseurs conservées, mesurées perpendiculairement à la
        stratification. Elle se trahit d'elle-même là où elle cesse d'être
        tenable, puisque la parallèle s'interrompt au centre de courbure du pli.

        Les compartiments de failles sont traités séparément : dans chacun, la
        série est translatée du déplacement cumulé des failles franchies depuis
        le compartiment de référence. Un chevauchement translate son
        compartiment supérieur le long du plan de faille, ce qui ramène sa
        série au-dessus de celle du compartiment chevauché : le redoublement
        apparaît alors de lui-même, sans avoir à le dessiner.
        """
        colonne = modele.get("colonne") or []
        if len(colonne) < 2:
            self._cglog("Propagation : il faut au moins deux formations dans la "
                        "colonne.")
            return
        formations = [u["formation"] for u in colonne]
        epaisseurs = [float(u.get("epaisseur", 0.0)) for u in colonne]
        if max(epaisseurs) <= 0:
            self._cglog("Propagation : aucune épaisseur renseignée — complétez "
                        "l'onglet « Colonne » de la seconde fenêtre.")
            return

        # Une épaisseur nulle veut dire inconnue, pas nulle. Aux deux bouts de la
        # colonne, le terme est ouvert : il remplit la coupe jusqu'au bord. À
        # l'intérieur, une épaisseur inconnue coupe la propagation, puisqu'on ne
        # sait pas de combien descendre pour franchir ce terme.
        hauteur = max(10.0, modele["z_max"] - modele["z_min"])
        n = len(epaisseurs)
        effectives = list(epaisseurs)
        ouverts = []
        for bord in (0, n - 1):
            if effectives[bord] <= 0:
                effectives[bord] = hauteur + sum(e for e in epaisseurs if e > 0)
                ouverts.append(formations[bord])
        niveaux = cg.column_levels(effectives)

        actives = [it for it in modele["interfaces"]
                   if it.get("actif", True) and it.get("courbe_brute")]
        if not actives:
            self._cglog("Propagation : aucune interface active à prendre comme "
                        "référence.")
            return

        def limite_de(it):
            return cg.boundary_index(formations, it.get("formation_gauche"),
                                     it.get("formation_droite"))

        rang = {"saisie": 0, "mesure": 1, "mnt": 2, "defaut": 4}
        charnieres = [c for c in modele.get("charnieres", []) if c.get("actif", True)]

        def controles(it):
            """Nombre de points qui contraignent ce contact dans son compartiment."""
            n = sum(1 for a in modele["interfaces"]
                    if a.get("actif", True) and a["nom"] == it["nom"]
                    and a.get("bloc", 0) == it.get("bloc", 0))
            n += sum(1 for c in charnieres if c.get("nom") == it["nom"])
            return n

        def qualite(it):
            r = rang.get(it.get("source"), 3)
            if it.get("source") == "mnt" and not it.get("fiable", True):
                r = 3
            # un contact recoupé plusieurs fois porte la forme du pli : c'est
            # la meilleure base pour propager toute la série
            return (-min(controles(it), 4), r, -len(it.get("courbe_brute") or []))

        def contigus(it):
            try:
                i = formations.index(it.get("formation_gauche"))
                j = formations.index(it.get("formation_droite"))
            except ValueError:
                return False
            return abs(i - j) == 1

        # Une série ne se cale que sur un contact qui en est vraiment une
        # limite : ni un contact anormal, ni une juxtaposition de termes non
        # contigus, qui placerait toute la colonne à faux.
        utilisables = [it for it in actives
                       if limite_de(it) is not None and contigus(it)
                       and not it.get("anormal")]
        if not utilisables:
            utilisables = [it for it in actives if limite_de(it) is not None]
        if not utilisables:
            self._cglog("Propagation : aucun contact observé ne correspond à une "
                        "limite de la colonne.")
            return
        ref = None
        for it in utilisables:
            if it["nom"] == modele.get("ref_nom"):
                ref = it
                break
        if ref is None:
            ref = sorted(utilisables, key=qualite)[0]
            modele["ref_nom"] = ref["nom"]
        k_ref = limite_de(ref)

        blocs = modele.get("blocs") or self._cg_blocs(modele)
        # les déplacements se comptent depuis le compartiment de référence
        v_ref = (0.0, 0.0)
        i_ref = ref.get("bloc", 0)
        for b in blocs:
            if b["index"] == i_ref:
                v_ref = b["vecteur"]
                break
        for b in blocs:
            b["vecteur"] = (b["vecteur"][0] - v_ref[0], b["vecteur"][1] - v_ref[1])
        modele["blocs"] = blocs

        def atteignables(k_depart):
            k_min = k_max = k_depart
            while k_min - 1 >= 0 and effectives[k_min - 1] > 0:
                k_min -= 1
            while k_max <= n - 1 and effectives[k_max] > 0:
                k_max += 1
            return k_min, k_max

        # Chaque compartiment est reconstruit depuis un contact qui lui
        # appartient. Un compartiment sans contact exploitable — entièrement
        # dans une seule formation, par exemple — hérite de la série du
        # compartiment de référence, translatée du déplacement de la faille.
        reglages = []
        for bloc in blocs:
            locaux = [it for it in utilisables if it.get("bloc", 0) == bloc["index"]]
            if locaux:
                choix = sorted(locaux, key=qualite)[0]
                courbe = cg.extend_curve(cg.resample_curve(choix["courbe_brute"]),
                                         modele["x_min"], modele["x_max"])
                reglages.append(dict(bloc=bloc, courbe=courbe, k=limite_de(choix),
                                     vecteur=(0.0, 0.0), ref=choix["nom"],
                                     herite=False))
            else:
                courbe = cg.extend_curve(cg.resample_curve(ref["courbe_brute"]),
                                         modele["x_min"], modele["x_max"])
                reglages.append(dict(bloc=bloc, courbe=courbe, k=k_ref,
                                     vecteur=bloc["vecteur"], ref=ref["nom"],
                                     herite=True))

        limites, tronquees = [], 0
        for k, prof in enumerate(niveaux):
            nom = ("toit %s" % formations[k] if k < len(formations)
                   else "base %s" % formations[-1])
            lim = dict(k=k, nom=nom, profondeur=prof - niveaux[k_ref],
                       par_bloc={}, courbes=[])
            for reglage in reglages:
                k_b = reglage["k"]
                k_min, k_max = atteignables(k_b)
                if not (k_min <= k <= k_max):
                    continue
                rel = prof - niveaux[k_b]
                if abs(rel) < 1e-6:
                    morceaux = [list(reglage["courbe"])]
                else:
                    morceaux = cg.parallel_curve(
                        reglage["courbe"], -rel,
                        x_min=modele["x_min"], x_max=modele["x_max"])
                if len(morceaux) > 1:
                    tronquees += 1
                vecteur = reglage["vecteur"]
                if any(abs(c) > 1e-9 for c in vecteur):
                    morceaux = [cg.translate_curve(m, *vecteur) for m in morceaux]
                lim["par_bloc"][reglage["bloc"]["index"]] = morceaux
                for m in morceaux:
                    for piece in self._cg_rogner(m, reglage["bloc"].get("geom")):
                        lim["courbes"].extend(cg.clip_below_topography(
                            piece, modele["topo"], marge=0.5))
            lim["courbes"] = [c for c in lim["courbes"] if len(c) >= 2]
            limites.append(lim)
        modele["limites"] = limites

        # écart entre chaque contact observé et la limite propagée
        pires = []
        for it in modele["interfaces"]:
            if not it.get("actif", True):
                continue
            k = cg.boundary_index(formations, it.get("formation_gauche"),
                                  it.get("formation_droite"))
            if k is None or k >= len(limites):
                continue
            # la comparaison se fait sur la limite non rognée : un contact
            # observé est par définition à la surface, donc à l'extrémité même
            # de la portion dessinée
            courbes = limites[k]["par_bloc"].get(it.get("bloc", 0), [])
            z_prop = _z_sur_courbes(courbes, it["x"])
            if z_prop is None:
                continue
            it["ecart_colonne"] = z_prop - it["z"]
            if it is not ref:
                pires.append((abs(it["ecart_colonne"]), it["nom"]))

        profondeur = min((min(z for _x, z in c)
                          for lim in limites for c in lim["courbes"]),
                         default=modele["z_min"])
        self._cglog("Propagation : %d limites tracées jusqu'à %.0f m%s"
                    % (sum(1 for l in limites if l["courbes"]), profondeur,
                       " ; %d limite(s) interrompue(s) par la fermeture d'un pli"
                       % tronquees if tronquees else ""))
        for reglage in reglages:
            self._cglog("   compartiment %d : série calée sur « %s »%s"
                        % (reglage["bloc"]["index"] + 1, reglage["ref"],
                           " (héritée du compartiment voisin, translatée de "
                           "%.0f m)" % math.hypot(*reglage["vecteur"])
                           if reglage["herite"] else ""))
        if ouverts:
            self._cglog("Termes ouverts (épaisseur inconnue, prolongés jusqu'au "
                        "bord de la coupe) : %s" % ", ".join(ouverts))
        if k_min > 0 or k_max < n:
            manquants = [formations[i] for i in range(n)
                         if not (k_min <= i < k_max) and effectives[i] <= 0]
            if manquants:
                self._cglog("⚠ Propagation arrêtée de part et d'autre de : %s "
                            "(épaisseur inconnue)." % ", ".join(manquants))
        if pires:
            pires.sort(reverse=True)
            self._cglog("Contrôle : écart maximal entre colonne propagée et "
                        "contact observé = %.0f m (%s)" % (pires[0][0], pires[0][1]))

    def _cg_domaine(self, modele):
        """Polygone de la coupe : tout ce qui est sous le relief."""
        anneau = ([(modele["x_min"], modele["z_min"])]
                  + [(x, z) for x, z in modele["topo"]]
                  + [(modele["x_max"], modele["z_min"])])
        g = QgsGeometry.fromPolygonXY([[QgsPointXY(x, z) for x, z in anneau]])
        if not g.isGeosValid():
            g = g.makeValid()
        return g

    def _cg_demi_plan(self, modele, fa):
        """Polygone du demi-plan situé du côté des X croissants d'une faille."""
        z_min, z_max = modele["z_min"], modele["z_max"]
        h = max(10.0, z_max - z_min)
        largeur = max(10.0, modele["x_max"] - modele["x_min"])
        pente = fa.get("pente", 0.0)
        if abs(pente) < 1e-6:
            pente = 1e6                      # faille verticale
        z_hi, z_lo = z_max + h, z_min - h
        x_hi = fa["x"] + (z_hi - fa["z"]) / pente
        x_lo = fa["x"] + (z_lo - fa["z"]) / pente
        loin = max(modele["x_max"], x_hi, x_lo) + largeur
        anneau = [(x_hi, z_hi), (loin, z_hi), (loin, z_lo), (x_lo, z_lo)]
        return QgsGeometry.fromPolygonXY([[QgsPointXY(x, z) for x, z in anneau]])

    @staticmethod
    def _cg_bloc_de(modele, x, z, marge=1.0):
        """Indice du compartiment qui contient un point de la coupe."""
        blocs = modele.get("blocs") or []
        if len(blocs) <= 1:
            return 0
        pt = QgsGeometry.fromPointXY(QgsPointXY(x, z - marge))
        for b in blocs:
            g = b.get("geom")
            if g is not None and not g.isEmpty() and g.contains(pt):
                return b["index"]
        # point hors des polygones (juste sur une limite) : on tranche sur les x
        failles = sorted([fa["x"] for fa in modele.get("failles", [])
                          if fa.get("actif", True)])
        return sum(1 for xf in failles if x > xf)

    def _cg_blocs(self, modele):
        """Compartiments délimités par les failles, avec leur déplacement cumulé."""
        domaine = self._cg_domaine(modele)
        failles = sorted([fa for fa in modele["failles"] if fa.get("actif", True)],
                         key=lambda fa: fa["x"])
        if not failles:
            return [dict(index=0, geom=domaine, vecteur=(0.0, 0.0))]

        cotes = []
        for fa in failles:
            pente = fa.get("pente", 0.0)
            if str(fa.get("mode", "vertical")).startswith("chev"):
                if fa.get("sens_auto", True):
                    cote = cg.hanging_wall_side(pente)
                else:
                    cote = 1.0 if str(fa.get("sens", "droite")).startswith("d") else -1.0
                vecteur = cg.fault_slip_vector(pente, fa.get("deplacement", 0.0))
            else:
                cote = 1.0 if str(fa.get("sens", "droite")).startswith("d") else -1.0
                vecteur = (0.0, float(fa.get("rejet", 0.0)))
            cotes.append((cote, vecteur))

        demi_plans = [self._cg_demi_plan(modele, fa) for fa in failles]
        geoms, courant = [], domaine
        for d in demi_plans:
            geoms.append(courant.difference(d))
            courant = courant.intersection(d)
        geoms.append(courant)

        blocs = []
        for i, g in enumerate(geoms):
            vx = vz = 0.0
            for j, (cote, vecteur) in enumerate(cotes):
                mobile = (cote > 0 and j < i) or (cote < 0 and j >= i)
                if mobile:
                    vx += vecteur[0]
                    vz += vecteur[1]
            blocs.append(dict(index=i, geom=g, vecteur=(vx, vz)))
        return blocs

    @staticmethod
    def _cg_rogner(courbe, geom):
        """Portions d'une courbe situées dans un polygone."""
        if geom is None or geom.isEmpty() or len(courbe) < 2:
            return []
        ligne = QgsGeometry.fromPolylineXY([QgsPointXY(x, z) for x, z in courbe])
        inter = ligne.intersection(geom)
        if inter is None or inter.isEmpty():
            return []
        out = []
        for part in inter.asGeometryCollection():
            if part.type() != QgsWkbTypes.LineGeometry:
                continue
            pts = [(v.x(), v.y()) for v in part.vertices()]
            if len(pts) >= 2:
                out.append(pts)
        return out

    @staticmethod
    def _cg_bande_x(courbes, z_bas, z_haut):
        """Bandes verticales couvrant l'étendue en x de chaque tronçon."""
        if not courbes:
            return None
        total = None
        for c in courbes:
            if len(c) < 2:
                continue
            xs = [p[0] for p in c]
            anneau = [(min(xs), z_bas), (max(xs), z_bas),
                      (max(xs), z_haut), (min(xs), z_haut)]
            g = QgsGeometry.fromPolygonXY([[QgsPointXY(x, z) for x, z in anneau]])
            total = g if total is None else total.combine(g)
        return total

    def _cg_emprise(self, haut, bas, z_bas, z_haut):
        """Domaine en x où les deux limites encadrant un terme existent."""
        b_haut = self._cg_bande_x(haut, z_bas, z_haut)
        b_bas = self._cg_bande_x(bas, z_bas, z_haut)
        if b_haut is not None and b_bas is not None:
            return b_haut.intersection(b_bas)
        return b_haut if b_haut is not None else b_bas

    @staticmethod
    def _cg_region_sous(courbes, z_bas):
        """Union des régions situées sous une ou plusieurs courbes."""
        total = None
        for c in courbes:
            if len(c) < 2:
                continue
            anneau = list(c) + [(c[-1][0], z_bas), (c[0][0], z_bas)]
            g = QgsGeometry.fromPolygonXY([[QgsPointXY(x, z) for x, z in anneau]])
            if not g.isGeosValid():
                g = g.makeValid()
            total = g if total is None else total.combine(g)
        return total

    @staticmethod
    def _cg_anneaux(geom):
        """Anneaux extérieurs des polygones d'une géométrie."""
        out = []
        if geom is None or geom.isEmpty():
            return out
        if not geom.isGeosValid():
            geom = geom.makeValid()
        for part in geom.asGeometryCollection():
            if part.type() != QgsWkbTypes.PolygonGeometry:
                continue
            polys = (part.asMultiPolygon() if part.isMultipart()
                     else [part.asPolygon()])
            for poly in polys:
                if poly and len(poly[0]) >= 4:
                    out.append([(p.x(), p.y()) for p in poly[0]])
        return out

    def _cg_polygones_colonne(self, modele):
        """Referme chaque formation entre les deux limites qui l'encadrent.

        Chaque compartiment est traité à part : la série y est translatée de son
        déplacement, et les formations sont découpées par le polygone du
        compartiment. Un terme dont ni le toit ni la base n'atteint un
        compartiment n'y est pas dessiné — on ne remplit pas un bloc d'une
        formation dont rien ne dit qu'elle y est.
        """
        domaine = self._cg_domaine(modele)
        limites = modele["limites"]
        colonne = modele["colonne"]
        blocs = modele.get("blocs") or [dict(index=0, geom=domaine,
                                             vecteur=(0.0, 0.0))]
        hauteur = max(10.0, modele["z_max"] - modele["z_min"])
        z_bas = modele["z_min"] - 20.0 * hauteur

        polygones = []
        for bloc in blocs:
            zone = bloc.get("geom")
            if zone is None or zone.isEmpty():
                continue
            zone = zone.intersection(domaine)
            if zone.isEmpty():
                continue
            def courbes_de(k, _i=bloc["index"]):
                if k < 0 or k >= len(limites):
                    return []
                return limites[k]["par_bloc"].get(_i, [])

            for j, u in enumerate(colonne):
                haut = courbes_de(j)
                bas = courbes_de(j + 1)
                if not haut and not bas:
                    continue
                # Une formation n'est dessinée que là où les limites qui
                # l'encadrent existent : quand la construction concentrique
                # s'interrompt au cœur d'un pli, le terme s'arrête là aussi,
                # plutôt que de s'étendre sous un toit ou sur un mur imaginaire.
                emprise = self._cg_emprise(haut, bas, z_bas,
                                           modele["z_max"] + 20.0 * hauteur)
                if emprise is None or emprise.isEmpty():
                    continue
                toit = self._cg_region_sous(haut, z_bas)
                socle = self._cg_region_sous(bas, z_bas)
                g = zone if toit is None else zone.intersection(toit)
                if g is None or g.isEmpty():
                    continue
                if socle is not None:
                    g = g.difference(socle)
                g = g.intersection(emprise)
                if g is None or g.isEmpty():
                    continue
                for anneau in self._cg_anneaux(g):
                    if abs(_aire(anneau)) < 1.0:
                        continue
                    polygones.append((anneau, u.get("couleur", "#CCCCCC"),
                                      u["formation"]))
        modele["polygones"] = polygones
        self._cglog("Formations refermées : %d polygone(s) pour %d terme(s) de la "
                    "colonne et %d compartiment(s)"
                    % (len(polygones), len(colonne), len(blocs)))

    def _cg_polygones(self, modele):
        """Referme chaque formation entre deux interfaces, la topographie et
        le fond de la coupe."""
        topo = modele["topo"]
        z_min = modele["z_min"]
        x_min, x_max = modele["x_min"], modele["x_max"]
        bandes = modele["bandes"]
        interfaces = [it for it in modele["interfaces"] if it.get("actif", True)]

        # courbe « descendante » utilisable comme bord : la première de chaque
        # interface, remise dans l'ordre des Z décroissants
        bords = {}
        for it in interfaces:
            pts = []
            for m in it.get("courbe", []):
                pts.extend(m)
            if len(pts) >= 2:
                bords[round(it["x"], 3)] = sorted(pts, key=lambda p: -p[1])

        polygones = []
        for b in bandes:
            x_g = max(x_min, b["x_debut"])
            x_d = min(x_max, b["x_fin"])
            if x_d - x_g < 1e-6:
                continue
            haut = [(x, z) for x, z in topo if x_g - 1e-9 <= x <= x_d + 1e-9]
            if len(haut) < 2:
                haut = [(x_g, _z_topo(topo, x_g)), (x_d, _z_topo(topo, x_d))]
            gauche = bords.get(round(x_g, 3))
            droite = bords.get(round(x_d, 3))

            contour = list(haut)
            if droite:
                contour += [p for p in droite if p[1] <= haut[-1][1]]
            else:
                contour.append((x_d, z_min))
            contour.append((x_d if not droite else contour[-1][0], z_min))
            contour.append((x_g if not gauche else x_g, z_min))
            if gauche:
                contour += [p for p in reversed(gauche) if p[1] <= haut[0][1]]
            polygones.append((contour, b["couleur"], b["formation"]))
        modele["polygones"] = polygones

    # -- 7) publication dans QGIS et export -------------------------------
    def _cg_publier(self, modele, exporter=False):
        proj = QgsProject.instance()
        for lyr in list(proj.mapLayers().values()):
            if lyr.customProperty(PROP + "internal") == modele["nom"]:
                if lyr.customProperty(PROP + "role") == "formations":
                    self._cg_reprendre_couleurs(lyr, modele)
                proj.removeMapLayer(lyr.id())

        couches = []

        topo = self._cg_couche("LineString", "Topographie",
                               [("nom", TYPE_STRING, 40)])
        f = QgsFeature(topo.fields())
        f.setGeometry(QgsGeometry.fromPolylineXY(
            [QgsPointXY(x, z) for x, z in modele["topo"]]))
        f.setAttributes([modele["nom"]])
        topo.dataProvider().addFeatures([f])
        topo.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol.createSimple(
            {"color": "#000000", "width": "0.5"})))
        couches.append(("topographie", topo))

        formations = self._cg_couche("Polygon", "Formations", [
            ("formation", TYPE_STRING, 60), ("description", TYPE_STRING, 254),
            ("couleur", TYPE_STRING, 10),
            ("x_debut", TYPE_DOUBLE, 0), ("x_fin", TYPE_DOUBLE, 0)])
        feats = []
        for contour, couleur, nom in modele.get("polygones", []):
            if len(contour) < 3:
                continue
            g = QgsGeometry.fromPolygonXY([[QgsPointXY(x, z) for x, z in contour]])
            if not g.isGeosValid():
                g = g.makeValid()
            f = QgsFeature(formations.fields())
            f.setGeometry(g)
            f.setAttributes([nom, modele.get("descriptions", {}).get(nom, ""),
                             couleur,
                             round(min(p[0] for p in contour), 2),
                             round(max(p[0] for p in contour), 2)])
            feats.append(f)
        formations.dataProvider().addFeatures(feats)
        self._cg_style_formations(formations, modele)
        couches.append(("formations", formations))

        inter = self._cg_couche("LineString", "Interfaces", [
            ("contact", TYPE_STRING, 80), ("pendage", TYPE_DOUBLE, 0),
            ("azimut", TYPE_DOUBLE, 0), ("pendage_app", TYPE_DOUBLE, 0),
            ("methode", TYPE_STRING, 10), ("source", TYPE_STRING, 10),
            ("commentaire", TYPE_STRING, 120)])
        feats = []
        for it in modele["interfaces"]:
            for m in it.get("courbe", []):
                if len(m) < 2:
                    continue
                f = QgsFeature(inter.fields())
                f.setGeometry(QgsGeometry.fromPolylineXY(
                    [QgsPointXY(x, z) for x, z in m]))
                f.setAttributes([it["nom"], round(it["pendage"], 2),
                                 round(it["azimut"], 2),
                                 round(it.get("pendage_apparent", 0.0), 2),
                                 it.get("methode", "planaire"), it.get("source", ""),
                                 it.get("commentaire", "")])
                feats.append(f)
        inter.dataProvider().addFeatures(feats)
        inter.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol.createSimple(
            {"color": "#333333", "width": "0.3"})))
        couches.append(("interfaces", inter))

        failles = self._cg_couche("LineString", "Failles", [
            ("nom", TYPE_STRING, 60), ("pendage", TYPE_DOUBLE, 0),
            ("azimut", TYPE_DOUBLE, 0), ("type", TYPE_STRING, 14),
            ("rejet", TYPE_DOUBLE, 0), ("deplacement", TYPE_DOUBLE, 0),
            ("sens", TYPE_STRING, 10), ("source", TYPE_STRING, 10),
            ("commentaire", TYPE_STRING, 120)])
        feats = []
        for fa in modele["failles"]:
            if not fa.get("actif", True) or not fa.get("trace"):
                continue
            f = QgsFeature(failles.fields())
            f.setGeometry(QgsGeometry.fromPolylineXY(
                [QgsPointXY(x, z) for x, z in fa["trace"]]))
            f.setAttributes([fa["nom"], round(fa["pendage"], 2),
                             round(fa["azimut"], 2), fa.get("mode", "vertical"),
                             round(fa.get("rejet", 0.0), 2),
                             round(fa.get("deplacement", 0.0), 2),
                             fa.get("sens", "droite"), fa.get("source", ""),
                             fa.get("commentaire", "")])
            feats.append(f)
        failles.dataProvider().addFeatures(feats)
        failles.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol.createSimple(
            {"color": "#C62828", "width": "0.6"})))
        couches.append(("failles", failles))

        if modele.get("limites"):
            limites = self._cg_couche("LineString", "Limites propagées", [
                ("limite", TYPE_STRING, 80), ("profondeur", TYPE_DOUBLE, 0),
                ("rang", TYPE_INT, 0)])
            feats = []
            for lim in modele["limites"]:
                for m in lim["courbes"]:
                    if len(m) < 2:
                        continue
                    f = QgsFeature(limites.fields())
                    f.setGeometry(QgsGeometry.fromPolylineXY(
                        [QgsPointXY(x, z) for x, z in m]))
                    f.setAttributes([lim["nom"], round(lim["profondeur"], 2),
                                     int(lim["k"])])
                    feats.append(f)
            limites.dataProvider().addFeatures(feats)
            limites.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol.createSimple(
                {"color": "#555555", "width": "0.26", "line_style": "dash"})))
            couches.append(("limites", limites))

        if modele.get("cavites"):
            cavites = self._cg_couche("LineString", "Cavités projetées", [
                ("nom", TYPE_STRING, 80), ("ecart_min", TYPE_DOUBLE, 0),
                ("ecart_max", TYPE_DOUBLE, 0), ("longueur", TYPE_DOUBLE, 0)])
            feats = []
            for cav in modele["cavites"]:
                for m in cav["morceaux"]:
                    if len(m) < 2:
                        continue
                    f = QgsFeature(cavites.fields())
                    f.setGeometry(QgsGeometry.fromPolylineXY(
                        [QgsPointXY(p[0], p[1]) for p in m]))
                    f.setAttributes([cav["nom"], round(cav["ecart_min"], 1),
                                     round(cav["ecart_max"], 1),
                                     round(cav["longueur"], 1)])
                    feats.append(f)
            cavites.dataProvider().addFeatures(feats)
            cavites.setRenderer(QgsSingleSymbolRenderer(QgsLineSymbol.createSimple(
                {"color": "#0D47A1", "width": "0.55"})))
            couches.append(("cavites", cavites))

        if modele.get("points3d"):
            points = self._cg_couche("Point", "Points projetés", [
                ("nom", TYPE_STRING, 80), ("z", TYPE_DOUBLE, 0),
                ("ecart", TYPE_DOUBLE, 0)])
            feats = []
            for p in modele["points3d"]:
                f = QgsFeature(points.fields())
                f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(p["x"], p["z"])))
                f.setAttributes([p["nom"], round(p["z"], 2), round(p["ecart"], 1)])
                feats.append(f)
            points.dataProvider().addFeatures(feats)
            points.setRenderer(QgsSingleSymbolRenderer(QgsMarkerSymbol.createSimple(
                {"name": "circle", "color": "#0D47A1", "size": "1.8",
                 "outline_color": "#FFFFFF", "outline_width": "0.3"})))
            couches.append(("points", points))

        racine = proj.layerTreeRoot()
        nom_groupe = "Coupe géologique — %s" % modele["nom"]
        grp = racine.findGroup(nom_groupe) or racine.insertGroup(0, nom_groupe)
        for _nom, lyr in couches:
            lyr.setCustomProperty(PROP + "internal", modele["nom"])
            lyr.setCustomProperty(PROP + "role", _nom)
            proj.addMapLayer(lyr, False)
            grp.insertLayer(0, lyr)
        modele["couches"] = couches

        if exporter:
            self._cg_exporter(modele, couches)

    def _cg_reprendre_couleurs(self, layer, modele):
        """Récupère les couleurs que l'utilisateur a données à la couche dans
        QGIS, pour que son restylage survive au recalcul — et se retrouve sur
        la figure exportée.

        Seules les couleurs **modifiées à la main** sont reprises : le plugin
        retient ce qu'il avait lui-même appliqué, et ne considère comme choix
        de l'utilisateur que ce qui en diffère. Sans cela, un vieux rendu
        automatique écraserait indéfiniment les couleurs de la carte.
        """
        import json
        rend = layer.renderer()
        if not isinstance(rend, QgsCategorizedSymbolRenderer):
            return
        try:
            posees = json.loads(layer.customProperty(PROP + "couleurs") or "{}")
        except ValueError:
            posees = {}
        if not posees:
            return
        reprises = {}
        for cat in rend.categories():
            try:
                nom, couleur = str(cat.value()), cat.symbol().color().name()
            except Exception:
                continue
            ancienne = posees.get(nom)
            if ancienne and ancienne.lower() != couleur.lower():
                reprises[nom] = couleur
        if not reprises:
            return
        couleurs = modele.setdefault("couleurs", {})
        change = len(reprises)
        couleurs.update(reprises)
        # une couleur choisie à la main l'emporte sur le figuré de la carte
        modele.setdefault("couleurs_reprises", {}).update(reprises)
        for b in modele.get("bandes", []):
            b["couleur"] = couleurs.get(b["formation"], b.get("couleur"))
        for u in modele.get("colonne", []):
            u["couleur"] = couleurs.get(u["formation"], u.get("couleur"))
        modele["polygones"] = [(anneau, couleurs.get(nom, couleur), nom)
                               for anneau, couleur, nom
                               in modele.get("polygones", [])]
        if change:
            self._cglog("Couleurs reprises de la couche restylée dans QGIS "
                        "(%d modifiée(s) à la main)." % change)

    def _cg_couche(self, geom, nom, champs):
        lyr = QgsVectorLayer("%s?crs=" % geom, nom, "memory")
        lyr.dataProvider().addAttributes([_field(n, t, l) for n, t, l in champs])
        lyr.updateFields()
        return lyr

    def _cg_style_formations(self, layer, modele):
        """Style de la couche des formations : le figuré de la carte quand il
        existe — hachures et semis compris — sinon un aplat de couleur."""
        import json
        symboles = getattr(self, "_cg_symboles", {}) or {}
        reprises = modele.get("couleurs_reprises", {})
        cats = []
        posees = {}
        for _contour, couleur, nom in modele.get("polygones", []):
            if nom in posees:
                continue
            posees[nom] = couleur
            sym = None
            source = symboles.get(nom)
            if source is not None and nom not in reprises:
                try:
                    sym = source.clone()
                except Exception:
                    sym = None
            if sym is None:
                sym = QgsFillSymbol.createSimple(
                    {"color": couleur, "outline_color": "#555555",
                     "outline_width": "0.2"})
            cats.append(QgsRendererCategory(nom, sym, nom or "(sans nom)"))
        if cats:
            layer.setRenderer(QgsCategorizedSymbolRenderer("formation", cats))
            # trace de ce que le plugin a posé : sert à distinguer, au
            # recalcul suivant, un restylage manuel d'un rendu automatique
            couleurs_qt = dict((nom, QtGui.QColor(c).name())
                               for nom, c in posees.items() if QtGui.QColor(c).isValid())
            layer.setCustomProperty(PROP + "couleurs", json.dumps(couleurs_qt))

    def _cg_exporter(self, modele, couches):
        out_dir = self._cg_out_dir()
        base = self._cg_safe(modele["nom"])
        gpkg = os.path.join(out_dir, base + "_coupe.gpkg")
        if os.path.exists(gpkg):
            try:
                os.remove(gpkg)
            except OSError:
                pass
        premier = True
        for nom, lyr in couches:
            opts = QgsVectorFileWriter.SaveVectorOptions()
            opts.driverName = "GPKG"
            opts.fileEncoding = "UTF-8"
            opts.layerName = nom
            opts.actionOnExistingFile = (
                QgsVectorFileWriter.CreateOrOverwriteFile if premier
                else QgsVectorFileWriter.CreateOrOverwriteLayer)
            res = QgsVectorFileWriter.writeAsVectorFormatV3(
                lyr, gpkg, QgsProject.instance().transformContext(), opts)
            if res[0] != QgsVectorFileWriter.NoError:
                self._cglog("⚠ Écriture %s : %s" % (nom, res[1]))
            premier = False
        self._cglog("GPKG : %s" % gpkg)

        csv_path = os.path.join(out_dir, base + "_interfaces.csv")
        with open(csv_path, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(["contact", "x_m", "z_m", "pendage_deg", "azimut_deg",
                        "pendage_apparent_deg", "methode", "source", "commentaire"])
            for it in modele["interfaces"]:
                w.writerow([it["nom"], round(it["x"], 2), round(it["z"], 2),
                            round(it["pendage"], 2), round(it["azimut"], 2),
                            round(it.get("pendage_apparent", 0.0), 2),
                            it.get("methode", ""), it.get("source", ""),
                            it.get("commentaire", "")])
        self._cglog("CSV des interfaces : %s" % csv_path)

        if modele.get("colonne"):
            col_path = os.path.join(out_dir, base + "_colonne.csv")
            with open(col_path, "w", newline="", encoding="utf-8-sig") as fh:
                w = csv.writer(fh, delimiter=";")
                w.writerow(["ordre", "formation", "description", "epaisseur_m",
                            "origine", "profondeur_toit_m"])
                niveaux = cg.column_levels([float(u.get("epaisseur", 0.0))
                                            for u in modele["colonne"]])
                for i, u in enumerate(modele["colonne"]):
                    w.writerow([i + 1, u["formation"], u.get("description", ""),
                                round(float(u.get("epaisseur", 0.0)), 1),
                                u.get("origine", ""), round(niveaux[i], 1)])
            self._cglog("CSV de la colonne : %s" % col_path)

        if modele.get("points3d") or modele.get("cavites"):
            proj_path = os.path.join(out_dir, base + "_projections.csv")
            with open(proj_path, "w", newline="", encoding="utf-8-sig") as fh:
                w = csv.writer(fh, delimiter=";")
                w.writerow(["type", "nom", "x_m", "z_m", "ecart_m",
                            "longueur_projetee_m"])
                for p in modele.get("points3d", []):
                    w.writerow(["point", p["nom"], round(p["x"], 2),
                                round(p["z"], 2), round(p["ecart"], 1), ""])
                for c in modele.get("cavites", []):
                    w.writerow(["cavite", c["nom"], "", "",
                                "%.1f à %.1f" % (c["ecart_min"], c["ecart_max"]),
                                round(c["longueur"], 1)])
            self._cglog("CSV des projections : %s" % proj_path)

        self._cg_canevas(modele, out_dir, base)

        figure = self._cg_figure(modele, out_dir, base)
        if figure:
            self._cglog("Figure : %s" % figure)

    @staticmethod
    def _cg_vignette(symbole, taille=(64, 38)):
        """Aperçu du symbole QGIS, encodé en PNG base64 pour le SVG.

        Reprendre le figuré lui-même — hachures, semis, remplissage SVG —
        plutôt qu'un simple aplat de couleur : c'est ce qui permet de poser le
        canevas à côté de la carte et de reconnaître les terrains d'un coup
        d'œil, y compris sur une impression en noir et blanc.
        """
        if symbole is None:
            return ""
        try:
            from qgis.core import QgsSymbolLayerUtils
            from qgis.PyQt.QtCore import QBuffer, QByteArray, QSize
            pixmap = QgsSymbolLayerUtils.symbolPreviewPixmap(
                symbole, QSize(int(taille[0]), int(taille[1])))
            if pixmap.isNull():
                return ""
            # le QByteArray doit survivre au QBuffer : passé en temporaire,
            # il est libéré pendant l'écriture et corrompt la mémoire
            octets = QByteArray()
            tampon = QBuffer(octets)
            tampon.open(QBuffer.OpenModeFlag.WriteOnly)
            pixmap.toImage().save(tampon, "PNG")
            tampon.close()
            return ("data:image/png;base64,"
                    + bytes(octets.toBase64()).decode("ascii"))
        except Exception:
            return ""

    def _cg_annotations(self, modele):
        """Bandeau du canevas : un bloc de description par terme traversé.

        Le bloc est accroché au contact qui ouvre la bande — c'est là qu'on
        lit le pendage — et porte, dans l'ordre : le code de la formation, sa
        description telle que la carte la donne, le pendage réel avec son
        azimut, et le pendage apparent, celui qu'on trace effectivement sur
        la feuille. Les deux sont donnés côte à côte parce qu'ils diffèrent
        dès que la coupe n'est pas perpendiculaire à la direction des
        couches : confondre l'un avec l'autre est l'erreur classique du
        dessin de coupe.
        """
        import textwrap
        descriptions = modele.get("descriptions", {})
        topo = modele["topo"]
        contacts = sorted([it for it in modele["interfaces"]
                           if it.get("actif", True)], key=lambda i: i["x"])
        tolerance = max(2.0 * float(self.spinCgPas.value()), 15.0)
        annotations = []
        for b in modele.get("bandes", []):
            if b["x_fin"] - b["x_debut"] < 1e-6:
                continue
            proche = None
            for it in contacts:
                if abs(it["x"] - b["x_debut"]) <= tolerance:
                    proche = it
                    break
            x = proche["x"] if proche is not None else 0.5 * (b["x_debut"] + b["x_fin"])
            # Le bloc reste court — code et angles. Sur une coupe qui traverse
            # vingt bandes, une description complète par bloc mange la feuille :
            # elle est reportée dans la légende, en pied de page, où elle n'est
            # écrite qu'une fois par formation.
            lignes = [b["formation"] or "?"]
            if proche is not None:
                lignes.append("%.0f° vers %03d° (%s)"
                              % (proche["pendage"], round(proche["azimut"]) % 360,
                                 _rose(proche["azimut"])))
                lignes.append("apparent %+.0f°%s"
                              % (proche.get("pendage_apparent", 0.0),
                                 " · %s" % ABREGE.get(proche.get("source"), "")
                                 if proche.get("source") else ""))
            symboles = getattr(self, "_cg_symboles", {}) or {}
            annotations.append(dict(
                x=x, z=cg.z_topo(topo, x), lignes=lignes,
                couleur=modele.get("couleurs", {}).get(b["formation"], ""),
                vignette=self._cg_vignette(symboles.get(b["formation"]))))
        return annotations

    def _cg_legende(self, modele):
        """Légende du canevas : une entrée par formation, avec sa description."""
        import textwrap
        descriptions = modele.get("descriptions", {})
        symboles = getattr(self, "_cg_symboles", {}) or {}
        couleurs = modele.get("couleurs", {})
        ordre = [u["formation"] for u in modele.get("colonne", [])]
        for b in modele.get("bandes", []):
            if b["formation"] not in ordre:
                ordre.append(b["formation"])
        legende = []
        for nom in ordre:
            lignes = textwrap.wrap(descriptions.get(nom, ""), 46)[:3]
            legende.append(dict(code=nom or "?", lignes=lignes,
                                couleur=couleurs.get(nom, ""),
                                vignette=self._cg_vignette(symboles.get(nom))))
        return legende

    def _cg_canevas(self, modele, out_dir=None, base=None):
        """Écrit le canevas SVG : surface, contacts, failles, rien d'autre."""
        out_dir = out_dir or self._cg_out_dir()
        base = base or self._cg_safe(modele["nom"])
        topo = modele["topo"]
        contacts = []
        for it in modele["interfaces"]:
            if not it.get("actif", True):
                continue
            contacts.append(dict(
                nom=it["nom"], x=it["x"], z=it["z"],
                pente=cg.apparent_slope(it["pendage"], it["azimut"],
                                        it.get("azimut_coupe", 0.0)),
                pendage_apparent=it.get("pendage_apparent", 0.0)))
        failles = [dict(nom=fa["nom"], trace=fa.get("trace") or [],
                        source=fa.get("source", "defaut"))
                   for fa in modele["failles"] if fa.get("actif", True)]
        bandes = [dict(x_debut=b["x_debut"], x_fin=b["x_fin"],
                       formation=b["formation"],
                       z=cg.z_topo(topo, 0.5 * (b["x_debut"] + b["x_fin"])))
                  for b in modele.get("bandes", [])]
        annotations = self._cg_annotations(modele)
        donnees = dict(
            nom=modele["nom"], x_min=modele["x_min"], x_max=modele["x_max"],
            z_min=modele["z_min"], z_max=modele["z_max"], topo=topo,
            bandes=bandes, contacts=contacts, failles=failles,
            annotations=annotations, legende=self._cg_legende(modele),
            cavites=modele.get("cavites", []), points=modele.get("points3d", []),
            orientation_gauche=_rose(modele.get("azimut_debut", 90.0) + 180.0),
            orientation_droite=_rose(modele.get("azimut_fin", 90.0)))
        texte = cg.svg_canevas(donnees,
                               exageration=float(self.spinCgExag.value()))
        chemin = os.path.join(out_dir, base + "_canevas.svg")
        with open(chemin, "w", encoding="utf-8") as fh:
            fh.write(texte)
        self._cglog("Canevas SVG (surface, contacts, failles) : %s" % chemin)
        return chemin

    def _cg_figure(self, modele, out_dir, base):
        try:
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
            from matplotlib import patheffects
        except ImportError:
            self._cglog("[INFO] matplotlib absent — figure non produite.")
            return None
        exag = float(self.spinCgExag.value())
        habille = (getattr(self, "chkCgHabillage", None) is None
                   or self.chkCgHabillage.isChecked())
        x_min, x_max = modele["x_min"], modele["x_max"]
        z_min, z_max = modele["z_min"], modele["z_max"]
        W = max(x_max - x_min, 1.0)
        H = max(z_max - z_min, 1.0)

        largeur = 14.0
        hauteur = max(3.0, min(10.0, largeur * exag * H / W))
        fig, ax = plt.subplots(figsize=(largeur, hauteur))
        halo = [patheffects.withStroke(linewidth=2.2, foreground="white")]

        for contour, couleur, nom in modele.get("polygones", []):
            if len(contour) >= 3:
                ax.fill([p[0] for p in contour], [p[1] for p in contour],
                        color=couleur, alpha=0.85, linewidth=0, label=nom)
        for lim in modele.get("limites", []):
            for m in lim["courbes"]:
                if len(m) >= 2:
                    ax.plot([p[0] for p in m], [p[1] for p in m], "-",
                            color="#444444", linewidth=0.6)
        if modele.get("limites"):
            # la série propagée porte déjà tous les contacts : le contact
            # observé n'est plus rappelé que par un trait de pendage à
            # l'affleurement, comme sur une carte
            for it in modele["interfaces"]:
                if not it.get("actif", True):
                    continue
                pente = cg.apparent_slope(it["pendage"], it["azimut"],
                                          it.get("azimut_coupe", 0.0))
                demi = 0.012 * W
                ax.plot([it["x"] - demi, it["x"] + demi],
                        [it["z"] - pente * demi, it["z"] + pente * demi],
                        "-", color="#111111", linewidth=1.8,
                        solid_capstyle="round")
        else:
            for it in modele["interfaces"]:
                for m in it.get("courbe", []):
                    if len(m) >= 2:
                        ax.plot([p[0] for p in m], [p[1] for p in m], "-",
                                color="#222222", linewidth=1.0)
        for fa in modele["failles"]:
            if not fa.get("actif", True) or not fa.get("trace"):
                continue
            trace = fa["trace"]
            chev = str(fa.get("mode", "vertical")).startswith("chev")
            ax.plot([p[0] for p in trace], [p[1] for p in trace], "-",
                    color="#C62828", linewidth=2.2 if chev else 1.8)
            if habille:
                haut = max(trace, key=lambda p: p[1])
                ax.text(haut[0], haut[1] - 0.02 * H, fa["nom"], fontsize=7.5,
                        color="#B71C1C", ha="center", va="top",
                        path_effects=halo, clip_on=True)

        for cav in modele.get("cavites", []):
            for m in cav["morceaux"]:
                if len(m) >= 2:
                    ax.plot([p[0] for p in m], [p[1] for p in m], "-",
                            color="#0D47A1", linewidth=1.6, alpha=0.95,
                            solid_capstyle="round",
                            label="cavité projetée" if cav is modele["cavites"][0]
                            and m is cav["morceaux"][0] else None)
        etiq_points = (getattr(self, "chkCgEtiqPoints", None) is None
                       or self.chkCgEtiqPoints.isChecked())
        decalage, precedent = 0, None
        for p in sorted(modele.get("points3d", []), key=lambda q: q["x"]):
            ax.plot([p["x"]], [p["z"]], "o", color="#0D47A1", markersize=4,
                    markeredgecolor="white", markeredgewidth=0.6)
            if not (etiq_points and p.get("nom")):
                continue
            if precedent is not None and abs(p["x"] - precedent) < 0.12 * W:
                decalage = (decalage + 1) % 3
            else:
                decalage = 0
            precedent = p["x"]
            # près du toit de la figure, l'étiquette passe sous le point
            vers_le_bas = p["z"] > modele["z_min"] + 0.85 * H
            dy = -(10 + 11 * decalage) if vers_le_bas else (6 + 11 * decalage)
            ax.annotate(p["nom"], (p["x"], p["z"]), textcoords="offset points",
                        xytext=(5, dy), fontsize=7,
                        color="#0D47A1", path_effects=halo, clip_on=True,
                        arrowprops=dict(arrowstyle="-", color="#0D47A1",
                                        linewidth=0.5, shrinkA=0, shrinkB=2)
                        if decalage else None)
        for ch in modele.get("charnieres", []):
            if ch.get("actif", True):
                ax.plot([ch["x"]], [ch["z"]], "x", color="#6A1B9A", markersize=8,
                        markeredgewidth=1.6)

        topo = modele["topo"]
        ax.plot([p[0] for p in topo], [p[1] for p in topo], "-k", linewidth=1.6)

        if habille:
            self._cg_etiqueter_formations(ax, modele, halo, W, H)
            # barre d'échelle : une longueur ronde, à l'échelle horizontale
            L = _longueur_ronde(W)
            x0 = x_min + 0.03 * W
            z0 = z_min + 0.05 * H
            ax.plot([x0, x0 + L], [z0, z0], "-k", linewidth=3.5,
                    solid_capstyle="butt")
            ax.text(x0 + L / 2.0, z0 + 0.015 * H, "%.0f m" % L, fontsize=8,
                    ha="center", va="bottom", path_effects=halo)
            # orientation aux deux extrémités
            gauche = _rose(modele.get("azimut_debut", 90.0) + 180.0)
            droite = _rose(modele.get("azimut_fin", 90.0))
            ax.text(x_min + 0.01 * W, z_max - 0.04 * H, gauche, fontsize=12,
                    fontweight="bold", ha="left", va="top", path_effects=halo)
            ax.text(x_max - 0.01 * W, z_max - 0.04 * H, droite, fontsize=12,
                    fontweight="bold", ha="right", va="top", path_effects=halo)

        ax.set_xlim(x_min, x_max)
        ax.set_ylim(z_min, z_max)
        ax.set_xlabel("Distance le long du tracé (m)")
        ax.set_ylabel("Altitude (m)")
        titre = "%s — exagération verticale ×%.1f" % (modele["nom"], exag)
        demi = float(self.spinCgLargeurProj.value())
        if (modele.get("cavites") or modele.get("points3d")) and demi > 0:
            titre += " — projection ± %.0f m" % demi
        ax.set_title(titre)
        ax.grid(True, linestyle="--", alpha=0.3)
        poignees, etiquettes = ax.get_legend_handles_labels()
        uniques = dict(zip(etiquettes, poignees))
        if uniques:
            ax.legend(uniques.values(), uniques.keys(), fontsize=8,
                      loc="upper left", bbox_to_anchor=(0.0, -0.12),
                      ncol=max(2, min(6, len(uniques))), frameon=False)
        fig.tight_layout()
        png = os.path.join(out_dir, base + "_coupe.png")
        svg = os.path.join(out_dir, base + "_coupe.svg")
        fig.savefig(png, dpi=200)
        fig.savefig(svg)
        plt.close(fig)
        return png

    @staticmethod
    def _cg_etiqueter_formations(ax, modele, halo, W, H):
        """Pose le nom de chaque formation dans ses polygones les plus grands,
        une fois par zone et sans empiler les étiquettes."""
        polygones = sorted(modele.get("polygones", []),
                           key=lambda p: -abs(_aire(p[0])))
        seuil = 0.002 * W * H
        posees = []
        for anneau, _couleur, nom in polygones:
            if not nom or len(anneau) < 3 or abs(_aire(anneau)) < seuil:
                continue
            x, z = _centre(anneau)
            if not (modele["x_min"] <= x <= modele["x_max"]
                    and modele["z_min"] <= z <= modele["z_max"]):
                continue
            trop_pres = any(abs(x - px) < 0.05 * W and abs(z - pz) < 0.08 * H
                            for px, pz, _n in posees)
            deja = any(n == nom and abs(x - px) < 0.25 * W
                       for px, _pz, n in posees)
            if trop_pres or deja:
                continue
            ax.text(x, z, nom, fontsize=7.5, ha="center", va="center",
                    color="#1a1a1a", path_effects=halo, clip_on=True)
            posees.append((x, z, nom))

    # -- 8) seconde fenêtre ------------------------------------------------
    def _cg_ouvrir_editeur(self):
        if self._cg_modele is None:
            QtWidgets.QMessageBox.information(
                self, "Coupe géologique", "Construisez d'abord la coupe.")
            return

        def appliquer(modele, exporter):
            self._cg_calculer(modele)
            self._cg_publier(modele, exporter=exporter)
            self._cglog("↻ Coupe mise à jour (%d interfaces actives)."
                        % sum(1 for i in modele["interfaces"] if i.get("actif", True)))

        if self._cg_dialog is None:
            self._cg_dialog = EditeurInterfaces(self._cg_modele, appliquer, self,
                                                on_canevas=self._cg_canevas)
        else:
            self._cg_dialog.modele = self._cg_modele
            self._cg_dialog.on_apply = appliquer
            self._cg_dialog.remplir()
            self._cg_dialog.apercu.dessiner(self._cg_modele)
        self._cg_dialog.show()
        self._cg_dialog.raise_()


def _couleur_depuis(valeur):
    """Couleur lue dans un attribut : « #RRGGBB », « 255,128,0 » ou un nom Qt."""
    if valeur is None:
        return None
    texte = str(valeur).strip()
    if not texte:
        return None
    if "," in texte or ";" in texte:
        morceaux = [m for m in texte.replace(";", ",").split(",") if m.strip()]
        if len(morceaux) >= 3:
            try:
                rvb = [max(0, min(255, int(float(m)))) for m in morceaux[:3]]
            except ValueError:
                return None
            return "#%02X%02X%02X" % tuple(rvb)
        return None
    couleur = QtGui.QColor(texte if texte.startswith("#") else texte)
    return couleur.name() if couleur.isValid() else None


def _z_topo(topo, x):
    """Altitude du profil à l'abscisse x (interpolation linéaire)."""
    return cg.z_topo(topo, x)


def _z_sur_courbes(courbes, x):
    """Altitude d'un faisceau de courbes à l'abscisse x, None si aucune n'y passe."""
    for courbe in courbes:
        for (x1, z1), (x2, z2) in zip(courbe[:-1], courbe[1:]):
            if min(x1, x2) - 1e-9 <= x <= max(x1, x2) + 1e-9:
                if abs(x2 - x1) < 1e-12:
                    return 0.5 * (z1 + z2)
                t = (x - x1) / (x2 - x1)
                return z1 + t * (z2 - z1)
    return None


def _aire(anneau):
    """Aire algébrique d'un anneau (formule du lacet)."""
    s = 0.0
    for (x1, z1), (x2, z2) in zip(anneau, anneau[1:] + anneau[:1]):
        s += x1 * z2 - x2 * z1
    return 0.5 * s


def _centre(anneau):
    """Centre de gravité d'un anneau, pour y poser une étiquette."""
    a = _aire(anneau)
    if abs(a) < 1e-9:
        xs = [p[0] for p in anneau]
        zs = [p[1] for p in anneau]
        return sum(xs) / len(xs), sum(zs) / len(zs)
    cx = cz = 0.0
    for (x1, z1), (x2, z2) in zip(anneau, anneau[1:] + anneau[:1]):
        f = x1 * z2 - x2 * z1
        cx += (x1 + x2) * f
        cz += (z1 + z2) * f
    return cx / (6.0 * a), cz / (6.0 * a)


ROSE = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
        "S", "SSO", "SO", "OSO", "O", "ONO", "NO", "NNO"]


def _rose(azimut):
    """Direction cardinale (16 secteurs) d'un azimut en degrés."""
    return ROSE[int(round((float(azimut) % 360.0) / 22.5)) % 16]


def _longueur_ronde(etendue):
    """Longueur ronde pour une barre d'échelle : environ un cinquième de la coupe."""
    cible = max(etendue / 5.0, 1.0)
    for pas in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500,
                1000, 2000, 2500, 5000, 10000, 20000):
        if pas >= cible:
            return float(pas)
    return float(int(cible))
