# -*- coding: utf-8 -*-
"""
SpeleoTools — onglet Therion.

Du relevé de terrain aux couches QGIS sans quitter QGIS : créer le projet
depuis un `.th`, régler le thconfig, compiler, lire les erreurs et les
boucles, charger le plan, le modèle 3D et la coupe.

L'onglet ne garde pas de copie structurée du thconfig : tout se lit et s'écrit
dans le texte du fichier (`therion_core.Thconfig`). Les tableaux et l'éditeur
de texte montrent donc toujours la même chose.
"""

import os
import re
import shutil
import tempfile

from qgis.PyQt import QtCore, QtGui, QtWidgets
from qgis.PyQt.QtCore import Qt
from qgis.core import (
    QgsCoordinateReferenceSystem, QgsFeature, QgsFeatureSink, QgsGeometry,
    QgsMapLayerStyle, QgsPointXY, QgsProject, QgsVectorFileWriter,
    QgsVectorLayer, QgsWkbTypes,
)

from . import therion_core as tc
from . import therion_options as opt
from .coupe_speleo_core import nom_exporte
from .speleo_compat import TYPE_DOUBLE, TYPE_INT, TYPE_STRING, field as _field

NIVEAUX = (("Essentielles", opt.ESSENTIEL), ("Courantes", opt.COURANT),
           ("Toutes", opt.AVANCE))

BOUTON = ("QPushButton { background-color:#2196F3; color:white; padding:6px; "
          "border-radius:4px; font-weight:bold; } "
          "QPushButton:hover { background-color:#1976D2; } "
          "QPushButton:disabled { background-color:#B0BEC5; }")

#: Exports tout prêts : libellé, niveau, type, options.
MODELES = (
    ("Plan en PDF", 1, "map",
     (("-projection", "plan"), ("-o", "Outputs/{nom}-plan.pdf"))),
    ("Coupe développée en PDF", 1, "map",
     (("-projection", "extended"), ("-o", "Outputs/{nom}-coupe.pdf"))),
    ("Coupe projetée en PDF", 1, "map",
     (("-projection", "[elevation 0]"),
      ("-o", "Outputs/{nom}-elevation.pdf"))),
    ("Plan pour QGIS", 1, "map",
     (("-projection", "plan"), ("-fmt", "esri"), ("-o", "Outputs/gis"))),
    ("Modèle 3D pour QGIS", 1, "model",
     (("-fmt", "esri"), ("-o", "Outputs/gis"))),
    ("Coupe développée pour QGIS", 1, "map",
     (("-projection", "extended"), ("-fmt", "esri"),
      ("-o", "Outputs/gis_coupe"))),
    ("Modèle 3D pour Loch", 1, "model", (("-o", "Outputs/{nom}.lox"),)),
    ("Plan pour Google Earth", 1, "map",
     (("-projection", "plan"), ("-fmt", "kml"), ("-o", "Outputs/{nom}.kml"))),
    ("Fond de dessin du plan (XVI)", 2, "map",
     (("-projection", "plan"), ("-fmt", "xvi"),
      ("-o", "Data/{nom}-map.xvi"))),
    ("Fond de dessin de la coupe (XVI)", 2, "map",
     (("-projection", "extended"), ("-fmt", "xvi"),
      ("-o", "Data/{nom}-coupe.xvi"))),
    ("Modèle 3D pour Aven (Survex)", 2, "model",
     (("-fmt", "survex"), ("-o", "Outputs/{nom}.3d"))),
    ("Liste des continuations", 2, "continuation-list",
     (("-o", "Outputs/{nom}-continuations.html"),)),
    ("Liste des cavités", 2, "cave-list",
     (("-o", "Outputs/{nom}-cavites.html"),)),
    ("Base de données SQL", 3, "database",
     (("-fmt", "sql"), ("-o", "Outputs/{nom}.sql"))),
    ("Atlas en plusieurs pages", 3, "atlas",
     (("-projection", "plan"), ("-o", "Outputs/{nom}-atlas.pdf"))),
)


def reglage(nom, defaut=""):
    return QtCore.QSettings().value("SpeleoTools/therion/" + nom, defaut)


def retenir(nom, valeur):
    QtCore.QSettings().setValue("SpeleoTools/therion/" + nom, valeur)


def libelle_export(e):
    """« Coupe développée » plutôt que « map -projection extended »."""
    if e.type == "map":
        if e.projection == "extended":
            return "Coupe développée"
        if e.projection.lstrip("[").startswith("elevation"):
            return "Coupe projetée"
        return "Plan" if e.projection == "plan" else "Dessin"
    return {"continuation-list": "Continuations", "cave-list": "Cavités",
            "survey-list": "Surveys", "atlas": "Atlas",
            "database": "Base de données"}.get(
                e.type, opt.EXPORTS.get(e.type, (e.type,))[0])


def _liste(valeurs, courante="", editable=True):
    """Liste déroulante où la valeur du fichier est toujours présente."""
    c = QtWidgets.QComboBox()
    c.setEditable(editable)
    valeurs = list(valeurs)
    if courante not in valeurs:
        valeurs.insert(0, courante)
    c.addItems(valeurs)
    c.setCurrentIndex(valeurs.index(courante))
    # la molette ne doit pas changer un réglage en faisant défiler le tableau
    c.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    c.wheelEvent = lambda e: e.ignore()
    return c


# ═══════════════════════════════════════════════════════════════════════
#   FENÊTRES
# ═══════════════════════════════════════════════════════════════════════

class AjouterOption(QtWidgets.QDialog):
    """Choix d'une option dans le catalogue, avec recherche et explication."""

    def __init__(self, catalogue, niveau, sauf=(), titre="Ajouter une option",
                 parent=None):
        super().__init__(parent)
        self.setWindowTitle(titre)
        self.resize(560, 460)
        self.catalogue, self.niveau, self.sauf = catalogue, niveau, sauf
        v = QtWidgets.QVBoxLayout(self)
        ligne = QtWidgets.QHBoxLayout()
        self.recherche = QtWidgets.QLineEdit()
        self.recherche.setPlaceholderText(
            "Chercher : grille, couleur, nord, atlas…")
        self.recherche.setClearButtonEnabled(True)
        self.tout = QtWidgets.QCheckBox("Tout montrer")
        self.tout.setChecked(niveau >= opt.AVANCE)
        ligne.addWidget(self.recherche, 1)
        ligne.addWidget(self.tout)
        v.addLayout(ligne)
        self.arbre = QtWidgets.QTreeWidget()
        self.arbre.setHeaderLabels(["Option", "À quoi ça sert"])
        self.arbre.setColumnWidth(0, 170)
        self.arbre.setUniformRowHeights(True)
        v.addWidget(self.arbre, 1)
        self.aide = QtWidgets.QLabel()
        self.aide.setWordWrap(True)
        self.aide.setMinimumHeight(74)
        self.aide.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        v.addWidget(self.aide)
        forme = QtWidgets.QFormLayout()
        self.valeur = QtWidgets.QComboBox()
        self.valeur.setEditable(True)
        forme.addRow("Valeur :", self.valeur)
        v.addLayout(forme)
        self.boutons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        self.boutons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).setText("Ajouter")
        self.boutons.button(QtWidgets.QDialogButtonBox.StandardButton.Cancel).setText(
            "Annuler")
        self.boutons.accepted.connect(self.accept)
        self.boutons.rejected.connect(self.reject)
        v.addWidget(self.boutons)
        self.recherche.textChanged.connect(self.remplir)
        self.tout.toggled.connect(self.remplir)
        self.arbre.currentItemChanged.connect(self._montrer)
        self.arbre.itemDoubleClicked.connect(
            lambda i, _c: i.data(0, Qt.ItemDataRole.UserRole) and self.accept())
        self.remplir()

    def remplir(self, *_):
        self.arbre.clear()
        niveau = opt.AVANCE if self.tout.isChecked() else self.niveau
        familles = {}
        for o in opt.filtrer(self.catalogue, self.recherche.text(), niveau,
                             self.sauf):
            nom = o.famille if isinstance(o.famille, str) else \
                "Options " + opt.NIVEAUX[o.niveau] + "es"
            if nom not in familles:
                f = QtWidgets.QTreeWidgetItem(self.arbre, [nom])
                f.setFirstColumnSpanned(True)
                f.setFlags(Qt.ItemFlag.ItemIsEnabled)
                police = f.font(0)
                police.setBold(True)
                f.setFont(0, police)
                f.setExpanded(True)
                familles[nom] = f
            item = QtWidgets.QTreeWidgetItem(familles[nom],
                                             [o.nom, o.aide.split(". ")[0]])
            item.setData(0, Qt.ItemDataRole.UserRole, o.nom)
        for f in familles.values():
            f.setExpanded(True)
        premier = self.arbre.topLevelItem(0)
        if premier is not None:
            self.arbre.setCurrentItem(premier.child(0))
        self._montrer()

    def option(self):
        item = self.arbre.currentItem()
        nom = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        return opt.par_nom(self.catalogue, nom) if nom else None

    def _montrer(self, *_):
        o = self.option()
        self.boutons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).setEnabled(
            o is not None)
        self.valeur.clear()
        if o is None:
            self.aide.setText("")
            return
        self.aide.setText(
            "<b>%s</b> <code>%s</code><br>%s<br><i>Par défaut : %s</i>" % (
                o.nom, o.syntaxe.replace("<", "&lt;"),
                o.aide.replace("<", "&lt;"), o.defaut))
        self.valeur.addItems(o.valeurs or [o.exemple])
        self.valeur.setCurrentText(o.exemple or
                                   (o.valeurs[0] if o.valeurs else ""))


class NouveauProjet(QtWidgets.QDialog):
    """Crée l'arborescence d'une cavité depuis un .th de terrain."""

    def __init__(self, onglet):
        super().__init__(onglet)
        self.onglet = onglet
        self.resume = None
        self.resultat = None
        self.outil = None
        self.setWindowTitle("Nouveau projet Therion")
        self.resize(560, 0)
        v = QtWidgets.QVBoxLayout(self)
        f = QtWidgets.QFormLayout()
        v.addLayout(f)

        def chemin(bouton, action, aide=""):
            w = QtWidgets.QWidget()
            h = QtWidgets.QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            e = QtWidgets.QLineEdit()
            e.setPlaceholderText(aide)
            b = QtWidgets.QPushButton(bouton)
            b.clicked.connect(action)
            h.addWidget(e, 1)
            h.addWidget(b)
            return w, e

        w, self.th = chemin("Choisir…", self._choisir_th,
                            "Export TopoDroid ou autre ; vide = projet vierge")
        f.addRow("Relevé (.th) :", w)
        self.info = QtWidgets.QLabel()
        self.info.setWordWrap(True)
        f.addRow("", self.info)
        self.nom = QtWidgets.QLineEdit()
        f.addRow("Nom du projet :", self.nom)
        self.titre = QtWidgets.QLineEdit()
        f.addRow("Titre :", self.titre)
        w, self.parent_ = chemin("Choisir…", self._choisir_parent)
        self.parent_.setText(reglage("parent", ""))
        f.addRow("Créer dans :", w)
        self.auteur = QtWidgets.QLineEdit(reglage("auteur", ""))
        f.addRow("Auteur :", self.auteur)
        self.commentaire = QtWidgets.QLineEdit()
        self.commentaire.setPlaceholderText("Commune, département, pays")
        f.addRow("Lieu :", self.commentaire)

        # ── entrée ──────────────────────────────────────────────────
        self.geo = QtWidgets.QGroupBox("Coordonnées de l'entrée")
        self.geo.setCheckable(True)
        self.geo.setChecked(False)
        g = QtWidgets.QGridLayout(self.geo)
        self.station = QtWidgets.QComboBox()
        self.station.setEditable(True)
        self.cs = QtWidgets.QComboBox()
        self.cs.setEditable(True)
        self.cs.addItems(["EPSG:2154", "long-lat", "UTM31", "UTM32"])
        self.x, self.y, self.z = (QtWidgets.QLineEdit() for _ in range(3))
        self.x.setPlaceholderText("X ou longitude")
        self.y.setPlaceholderText("Y ou latitude")
        self.z.setPlaceholderText("altitude (m)")
        carte = QtWidgets.QPushButton("Cliquer sur la carte")
        carte.setToolTip("L'altitude est prise dans le MNT choisi dans "
                         "l'onglet Profils, s'il y en a un.")
        carte.clicked.connect(self._cliquer)
        g.addWidget(QtWidgets.QLabel("Station :"), 0, 0)
        g.addWidget(self.station, 0, 1)
        g.addWidget(QtWidgets.QLabel("Système :"), 0, 2)
        g.addWidget(self.cs, 0, 3)
        g.addWidget(self.x, 1, 0, 1, 2)
        g.addWidget(self.y, 1, 2)
        g.addWidget(self.z, 1, 3)
        g.addWidget(carte, 2, 0, 1, 4)
        v.addWidget(self.geo)

        # ── réglages moins courants ─────────────────────────────────
        self.plus = QtWidgets.QGroupBox("Autres réglages")
        p = QtWidgets.QFormLayout(self.plus)
        self.decalage = QtWidgets.QDoubleSpinBox()
        self.decalage.setRange(-5.0, 5.0)
        self.decalage.setDecimals(3)
        self.decalage.setSingleStep(0.01)
        self.decalage.setSuffix(" m")
        self.decalage.setToolTip(
            "Ajouté à toutes les longueurs de la copie du relevé, par "
            "« calibrate length ». Votre fichier d'origine ne change pas.")
        p.addRow("Décaler les longueurs de :", self.decalage)
        w, self.th2 = chemin("Choisir…", self._choisir_th2,
                             "Dessin TopoDroid, facultatif")
        p.addRow("Dessin (.th2) :", w)
        w, self.gabarits = chemin("Choisir…", self._choisir_gabarits,
                                  "Ceux du plugin")
        self.gabarits.setText(reglage("gabarits", ""))
        self.gabarits.setToolTip(
            "Votre dossier Templates : il doit contenir CAVENAME.thconfig.")
        p.addRow("Mes gabarits :", w)
        v.addWidget(self.plus)
        self.plus.setVisible(onglet.niveau_therion() >= opt.COURANT)

        b = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        b.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).setText("Créer le projet")
        b.button(QtWidgets.QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        b.accepted.connect(self.creer)
        b.rejected.connect(self.reject)
        v.addWidget(b)
        self.th.editingFinished.connect(self.lire_th)

    # ── choix de fichiers ───────────────────────────────────────────
    def _choisir_th(self):
        f, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Relevé Therion", reglage("releve", os.path.expanduser("~")),
            "Relevé Therion (*.th);;Tous (*)")
        if f:
            retenir("releve", os.path.dirname(f))
            self.th.setText(f)
            self.lire_th()

    def _choisir_th2(self):
        f, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Dessin Therion", reglage("releve", os.path.expanduser("~")),
            "Dessin Therion (*.th2)")
        if f:
            self.th2.setText(f)

    def _choisir_parent(self):
        d = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Dossier de vos topographies",
            self.parent_.text() or os.path.expanduser("~"))
        if d:
            self.parent_.setText(d)

    def _choisir_gabarits(self):
        d = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Dossier de gabarits",
            self.gabarits.text() or os.path.expanduser("~"))
        if d and not tc.gabarits_valides(d):
            QtWidgets.QMessageBox.warning(
                self, "Gabarits", "Ce dossier ne contient pas de fichier "
                "CAVENAME.thconfig.")
        elif d:
            self.gabarits.setText(d)

    def lire_th(self):
        """Résume le relevé et pré-remplit ce qu'il permet de deviner."""
        chemin = self.th.text().strip()
        if not os.path.isfile(chemin):
            self.info.setText("Fichier introuvable." if chemin else "")
            self.resume = None
            return
        r = self.resume = tc.resumer_th(tc.lire_texte(chemin)[0])
        survey = r["survey"] or os.path.splitext(os.path.basename(chemin))[0]
        t = "%d visées, %d antennes, %d stations" % (
            r["visees"], r["antennes"], len(r["stations"]))
        if r["date"]:
            t += ", levé du %s" % r["date"]
        t += ". "
        if not r["nom_valide"]:
            t += ("Le survey « %s » a un accent que Therion refuse : il sera "
                  "renommé dans la copie. " % survey)
        if r["fix"]:
            t += "Le relevé contient déjà des coordonnées."
        elif r["fix_commente"]:
            t += ("Coordonnées trouvées en commentaire dans le relevé : "
                  "vérifiez-les ci-dessous.")
        else:
            t += "Pas de coordonnées."
        self.info.setText(t)
        self.info.setMinimumHeight(self.info.heightForWidth(
            340))
        self.nom.setText(tc.nom_therion(survey))
        self.titre.setText(r["titre"] or survey.replace("_", " "))
        if r["equipe"] and not self.auteur.text():
            self.auteur.setText(", ".join(r["equipe"]))
        self.station.clear()
        self.station.addItems(r["stations"])
        if r["entrees"]:
            self.station.setCurrentText(r["entrees"][0])
        if r["fix_commente"] and not r["fix"]:
            s, x, y, z = r["fix_commente"]
            self.geo.setChecked(True)
            self.station.setCurrentText(s)
            self.cs.setCurrentText(r["cs"] or (
                "long-lat" if abs(float(x)) <= 180 and abs(float(y)) <= 90
                else "EPSG:2154"))
            for champ, v in ((self.x, x), (self.y, y), (self.z, z or "")):
                champ.setText(v)

    # ── coordonnées prises sur la carte ─────────────────────────────
    def _cliquer(self):
        from .topo_ancienne_tab import PointCollectorTool
        canevas = self.onglet.iface.mapCanvas()
        self.outil = PointCollectorTool(canevas, 1, self._point_pris)
        self.hide()
        self.onglet.showMinimized()
        canevas.setMapTool(self.outil)

    def _point_pris(self, points):
        from .speleo_utils import sample_raster_at_point
        crs = self.onglet.iface.mapCanvas().mapSettings().destinationCrs()
        p = points[0]
        epsg = tc.code_epsg(crs.authid())
        self.geo.setChecked(True)
        if epsg:
            self.cs.setCurrentText("long-lat" if epsg == 4326
                                   else crs.authid())
        decimales = 6 if crs.isGeographic() else 2
        self.x.setText("%.*f" % (decimales, p.x()))
        self.y.setText("%.*f" % (decimales, p.y()))
        mnt = self.onglet.get_layer_by_combo(self.onglet.comboDEM)
        if mnt is not None:
            z = sample_raster_at_point(mnt, p, crs)
            if z is not None:
                self.z.setText("%.2f" % z)
        self.onglet.showNormal()
        self.show()
        self.raise_()

    # ── création ────────────────────────────────────────────────────
    def creer(self):
        def refuser(texte):
            QtWidgets.QMessageBox.warning(self, "Nouveau projet", texte)

        nom, parent = self.nom.text().strip(), self.parent_.text().strip()
        th = self.th.text().strip()
        if not nom:
            return refuser("Donnez un nom au projet.")
        if not os.path.isdir(parent):
            return refuser("Choisissez le dossier où créer le projet.")
        if th and not os.path.isfile(th):
            return refuser("Le relevé « %s » est introuvable." % th)
        fix = cs = None
        if self.geo.isChecked():
            try:
                fix = [float(e.text().replace(",", ".").replace(" ", ""))
                       for e in (self.x, self.y, self.z)]
            except ValueError:
                return refuser("Les trois coordonnées de l'entrée doivent "
                               "être des nombres, altitude comprise.")
            cs = self.cs.currentText().strip()
            if tc.code_epsg(cs) is None:
                return refuser("Système de coordonnées non reconnu : « %s »."
                               % cs)
        try:
            self.resultat = tc.creer_projet(
                parent, nom, th=th or None, th2=self.th2.text().strip() or None,
                gabarits=self.gabarits.text().strip() or None,
                titre=self.titre.text().strip() or None,
                auteur=self.auteur.text().strip() or None,
                commentaire=self.commentaire.text().strip() or None,
                cs=cs, fix=fix,
                entree=self.station.currentText().strip() or None
                if fix else None,
                decalage=self.decalage.value())
        except (OSError, ValueError) as e:
            return refuser(str(e))
        retenir("parent", parent)
        retenir("auteur", self.auteur.text().strip())
        retenir("gabarits", self.gabarits.text().strip())
        self.accept()


class DecalerLongueurs(QtWidgets.QDialog):
    """Ajoute une même valeur à toutes les longueurs d'un .th."""

    def __init__(self, parent, chemin=""):
        super().__init__(parent)
        self.setWindowTitle("Décaler les longueurs d'un relevé")
        self.resize(520, 0)
        v = QtWidgets.QVBoxLayout(self)
        f = QtWidgets.QFormLayout()
        v.addLayout(f)
        h = QtWidgets.QHBoxLayout()
        self.chemin = QtWidgets.QLineEdit(chemin)
        b = QtWidgets.QPushButton("Choisir…")
        b.clicked.connect(self._choisir)
        h.addWidget(self.chemin, 1)
        h.addWidget(b)
        f.addRow("Relevé (.th) :", h)
        self.valeur = QtWidgets.QDoubleSpinBox()
        self.valeur.setRange(-5.0, 5.0)
        self.valeur.setDecimals(3)
        self.valeur.setSingleStep(0.01)
        self.valeur.setSuffix(" m")
        f.addRow("Ajouter à chaque longueur :", self.valeur)
        self.calibrer = QtWidgets.QRadioButton(
            "Par une ligne « calibrate length » : vos mesures restent "
            "intactes (conseillé)")
        self.reecrire = QtWidgets.QRadioButton(
            "En réécrivant chaque longueur")
        self.calibrer.setChecked(True)
        self.antennes = QtWidgets.QCheckBox("Décaler aussi les antennes")
        self.antennes.setChecked(True)
        self.antennes.setEnabled(False)
        self.reecrire.toggled.connect(self.antennes.setEnabled)
        self.calibrer.toggled.connect(
            lambda oui: oui and self.antennes.setChecked(True))
        for w in (self.calibrer, self.reecrire, self.antennes):
            v.addWidget(w)
        self.apercu = QtWidgets.QLabel()
        self.apercu.setWordWrap(True)
        v.addWidget(self.apercu)
        b = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        self.ok = b.button(QtWidgets.QDialogButtonBox.StandardButton.Ok)
        self.ok.setText("Appliquer")
        b.button(QtWidgets.QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        b.accepted.connect(self.appliquer)
        b.rejected.connect(self.reject)
        v.addWidget(b)
        self.message = ""
        self.chemin.textChanged.connect(self._previsualiser)
        self.valeur.valueChanged.connect(self._previsualiser)
        self.calibrer.toggled.connect(self._previsualiser)
        self.antennes.toggled.connect(self._previsualiser)
        self._previsualiser()

    def _choisir(self):
        f, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Relevé Therion",
            self.chemin.text() or reglage("releve", os.path.expanduser("~")),
            "Relevé Therion (*.th)")
        if f:
            self.chemin.setText(f)

    def _calculer(self):
        texte, encodage, fin = tc.lire_texte(self.chemin.text().strip())
        nouveau, info = tc.decaler_longueurs(
            texte, self.valeur.value(),
            "calibrate" if self.calibrer.isChecked() else "valeurs",
            self.antennes.isChecked())
        return nouveau, info, encodage, fin

    def _previsualiser(self, *_):
        possible = False
        if not os.path.isfile(self.chemin.text().strip()):
            self.apercu.setText("Choisissez un fichier .th.")
        else:
            _t, info, _e, _f = self._calculer()
            possible = bool(self.valeur.value()) and bool(
                info["visees"] or info["antennes"])
            t = "%d visées et %d antennes concernées." % (
                info["visees"], info["antennes"])
            if self.valeur.value():
                t += " Développement : environ %+.2f m." % (
                    self.valeur.value() * info["visees"])
            if info["avertissements"]:
                t += "<br>⚠ " + "<br>⚠ ".join(info["avertissements"][:4])
            self.apercu.setText(t)
        self.ok.setEnabled(possible)

    def appliquer(self):
        chemin = self.chemin.text().strip()
        try:
            nouveau, info, encodage, fin = self._calculer()
            copie = tc.ecrire_texte(chemin, nouveau, encodage, fin)
        except OSError as e:
            QtWidgets.QMessageBox.critical(self, "Décaler les longueurs",
                                           str(e))
            return
        self.message = ("%s : longueurs décalées de %+g m (%d visées, %d "
                        "antennes). Original gardé dans %s."
                        % (os.path.basename(chemin), self.valeur.value(),
                           info["visees"], info["antennes"],
                           os.path.basename(copie)))
        self.accept()


# ═══════════════════════════════════════════════════════════════════════
#   L'ONGLET
# ═══════════════════════════════════════════════════════════════════════

class TherionMixin:
    """Ajoute l'onglet Therion à la fenêtre SpeleoTools."""

    # ── construction ────────────────────────────────────────────────
    def _th_init(self):
        self._th_config = None
        self._th_modifie = False
        self._th_date = None              # date du fichier à la lecture
        self._th_sauve = False            # copie .bak déjà faite ?
        self._th_process = None
        self._th_journal = {}
        self._th_couches = {}
        self._th_bloque = False

        page = QtWidgets.QWidget()
        page.setObjectName("pageTherion")
        self.pageTherion = page
        v = QtWidgets.QVBoxLayout(page)

        ligne = QtWidgets.QHBoxLayout()
        self.btnThNouveau = QtWidgets.QPushButton("Nouveau projet…")
        self.btnThNouveau.setToolTip(
            "Crée les dossiers et les fichiers d'une cavité à partir d'un .th")
        self.btnThOuvrir = QtWidgets.QPushButton("Ouvrir un thconfig…")
        ligne.addWidget(self.btnThNouveau)
        ligne.addWidget(self.btnThOuvrir)
        ligne.addStretch(1)
        ligne.addWidget(QtWidgets.QLabel("Options :"))
        self.comboThNiveau = QtWidgets.QComboBox()
        self.comboThNiveau.addItems([n for n, _v in NIVEAUX])
        self.comboThNiveau.setToolTip(
            "Essentielles : pour commencer. Courantes : aussi la page Données. "
            "Toutes : aussi le texte du fichier.")
        self.comboThNiveau.setCurrentIndex(
            min(2, max(0, int(reglage("niveau", 0) or 0))))
        ligne.addWidget(self.comboThNiveau)
        v.addLayout(ligne)
        self.labThFichier = QtWidgets.QLabel()
        self.labThFichier.setWordWrap(True)
        v.addWidget(self.labThFichier)

        coupe = QtWidgets.QSplitter(Qt.Orientation.Vertical)
        v.addWidget(coupe, 1)
        self.tabThPages = QtWidgets.QTabWidget()
        coupe.addWidget(self.tabThPages)
        self._th_page_exports()
        self._th_page_layout()
        self._th_page_donnees()
        self._th_page_texte()

        # ── actions ─────────────────────────────────────────────────
        bas = QtWidgets.QWidget()
        b = QtWidgets.QVBoxLayout(bas)
        b.setContentsMargins(0, 0, 0, 0)
        actions = QtWidgets.QHBoxLayout()
        self.btnThEnregistrer = QtWidgets.QPushButton("Enregistrer")
        self.btnThCompiler = QtWidgets.QPushButton("Compiler")
        self.btnThCompiler.setStyleSheet(BOUTON)
        self.btnThCharger = QtWidgets.QPushButton("Charger dans QGIS")
        self.btnThCoupe = QtWidgets.QPushButton("Coupe + terrain…")
        self.btnThCoupe.setToolTip(
            "Ajoute le profil du terrain au-dessus de la coupe")
        for w in (self.btnThEnregistrer, self.btnThCompiler,
                  self.btnThCharger, self.btnThCoupe):
            actions.addWidget(w)
        b.addLayout(actions)
        self.progressTh = QtWidgets.QProgressBar()
        self.progressTh.setRange(0, 0)
        self.progressTh.setVisible(False)
        self.progressTh.setMaximumHeight(8)
        self.progressTh.setTextVisible(False)
        b.addWidget(self.progressTh)
        self.treeThResultat = QtWidgets.QTreeWidget()
        self.treeThResultat.setHeaderLabels(["Résultat", "Où"])
        tete = self.treeThResultat.header()
        tete.setStretchLastSection(False)
        tete.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        tete.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeMode.ResizeToContents)
        self.treeThResultat.setWordWrap(True)
        self.treeThResultat.setToolTip(
            "Double-clic sur une erreur : ouvrir le fichier. Double-clic sur "
            "une boucle : la montrer sur la carte.")
        b.addWidget(self.treeThResultat, 1)
        coupe.addWidget(bas)
        coupe.setStretchFactor(0, 3)
        coupe.setStretchFactor(1, 2)

        self.tabWidget.addTab(page, "Therion")

        self.btnThNouveau.clicked.connect(self._th_nouveau)
        self.btnThOuvrir.clicked.connect(self._th_choisir)
        self.btnThEnregistrer.clicked.connect(lambda: self._th_enregistrer())
        self.btnThCompiler.clicked.connect(self._th_compiler)
        self.btnThCharger.clicked.connect(self._th_charger)
        self.btnThCoupe.clicked.connect(self._th_coupe)
        self.comboThNiveau.currentIndexChanged.connect(self._th_niveau_change)
        self.treeThResultat.itemDoubleClicked.connect(self._th_ouvrir_erreur)
        dernier = reglage("thconfig", "")
        if dernier and os.path.isfile(dernier):
            self._th_ouvrir(dernier)
        else:
            self._th_actualiser()

    def _th_page_exports(self):
        w = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(w)
        h = QtWidgets.QHBoxLayout()
        h.addWidget(QtWidgets.QLabel("Coordonnées :"))
        self.comboThCs = QtWidgets.QComboBox()
        self.comboThCs.setEditable(True)
        self.comboThCs.addItems(["", "EPSG:2154", "UTM31", "UTM32"])
        self.comboThCs.setToolTip(opt.par_nom(opt.GENERAL, "cs").aide.replace(
            "**", ""))
        h.addWidget(self.comboThCs)
        h.addWidget(QtWidgets.QLabel("Dessiner :"))
        self.comboThSelect = QtWidgets.QComboBox()
        self.comboThSelect.setToolTip(
            "« select » : ce que contiennent les plans et les coupes. Vaut "
            "pour tous les exports à la fois.")
        self.comboThSelect.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding,
                                         QtWidgets.QSizePolicy.Policy.Fixed)
        h.addWidget(self.comboThSelect, 1)
        v.addLayout(h)
        self.tableThExports = QtWidgets.QTableWidget(0, 6)
        self.tableThExports.setHorizontalHeaderLabels(
            ["", "Produire", "Projection", "Format", "Fichier",
             "Mise en page"])
        self.tableThExports.verticalHeader().setVisible(False)
        self.tableThExports.setSelectionBehavior(
            QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.tableThExports.setSelectionMode(
            QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        tete = self.tableThExports.horizontalHeader()
        for i, largeur in enumerate((26, 132, 112, 76, 0, 112)):
            if largeur:
                self.tableThExports.setColumnWidth(i, largeur)
        tete.setSectionResizeMode(4, QtWidgets.QHeaderView.ResizeMode.Stretch)
        v.addWidget(self.tableThExports, 1)
        h = QtWidgets.QHBoxLayout()
        self.btnThAjouter = QtWidgets.QPushButton("Ajouter")
        self.menuThAjouter = QtWidgets.QMenu(self.btnThAjouter)
        self.btnThAjouter.setMenu(self.menuThAjouter)
        self.btnThOptions = QtWidgets.QPushButton("Options…")
        self.btnThDupliquer = QtWidgets.QPushButton("Dupliquer")
        self.btnThSupprimer = QtWidgets.QPushButton("Supprimer")
        self.btnThQgis = QtWidgets.QPushButton("Préparer pour QGIS")
        self.btnThQgis.setToolTip(
            "Ajoute les exports qui manquent pour charger le plan, le modèle "
            "3D et la coupe dans QGIS")
        for b in (self.btnThAjouter, self.btnThOptions, self.btnThDupliquer,
                  self.btnThSupprimer, self.btnThQgis):
            h.addWidget(b)
        v.addLayout(h)
        self.tabThPages.addTab(w, "Exports")
        self.btnThOptions.clicked.connect(self._th_options_export)
        self.btnThDupliquer.clicked.connect(
            lambda: self._th_sur_export(self._th_config.dupliquer_export))
        self.btnThSupprimer.clicked.connect(
            lambda: self._th_sur_export(self._th_config.supprimer_export))
        self.btnThQgis.clicked.connect(self._th_preparer)
        self.comboThCs.activated.connect(self._th_cs_change)
        self.comboThCs.lineEdit().editingFinished.connect(self._th_cs_change)
        self.comboThSelect.activated.connect(self._th_select_change)

    def _th_page_layout(self):
        w = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(w)
        h = QtWidgets.QHBoxLayout()
        h.addWidget(QtWidgets.QLabel("Mise en page :"))
        self.comboThLayout = QtWidgets.QComboBox()
        h.addWidget(self.comboThLayout, 1)
        self.btnThLayoutNouveau = QtWidgets.QPushButton("Nouvelle…")
        h.addWidget(self.btnThLayoutNouveau)
        v.addLayout(h)
        self.tableThLayout = QtWidgets.QTableWidget(0, 3)
        self.tableThLayout.setHorizontalHeaderLabels(
            ["Option", "Valeur", "À quoi ça sert"])
        self.tableThLayout.verticalHeader().setVisible(False)
        self.tableThLayout.setSelectionBehavior(
            QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.tableThLayout.setSelectionMode(
            QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.tableThLayout.setColumnWidth(0, 130)
        self.tableThLayout.setColumnWidth(1, 200)
        self.tableThLayout.horizontalHeader().setSectionResizeMode(
            2, QtWidgets.QHeaderView.ResizeMode.Stretch)
        v.addWidget(self.tableThLayout, 1)
        h = QtWidgets.QHBoxLayout()
        self.btnThReglage = QtWidgets.QPushButton("Ajouter une option…")
        self.btnThRetirer = QtWidgets.QPushButton("Retirer")
        self.btnThRetirer.setToolTip(
            "Met la ligne en commentaire : vous pourrez la retrouver")
        h.addWidget(self.btnThReglage)
        h.addWidget(self.btnThRetirer)
        h.addStretch(1)
        v.addLayout(h)
        self.tabThPages.addTab(w, "Mise en page")
        self.comboThLayout.activated.connect(self._th_remplir_layout)
        self.btnThLayoutNouveau.clicked.connect(self._th_nouveau_layout)
        self.btnThReglage.clicked.connect(self._th_ajouter_reglage)
        self.btnThRetirer.clicked.connect(self._th_retirer_reglage)

    def _th_page_donnees(self):
        w = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(w)
        self.treeThDonnees = QtWidgets.QTreeWidget()
        self.treeThDonnees.setHeaderHidden(True)
        v.addWidget(self.treeThDonnees, 1)
        g = QtWidgets.QGridLayout()
        self.btnThDecaler = QtWidgets.QPushButton("Décaler les longueurs…")
        self.btnThDecaler.setToolTip(
            "Ajoute une même valeur à toutes les longueurs d'un .th")
        self.btnThScraps = QtWidgets.QPushButton("Créer les scraps")
        self.btnThScraps.setToolTip(
            "Lit les fonds XVI et place les stations dans des scraps vides, "
            "prêts à dessiner dans xtherion")
        self.btnThNettoyer = QtWidgets.QPushButton("Nettoyer les dessins")
        self.btnThNettoyer.setToolTip(
            "Retire les lignes et aires vides des fichiers .th2 du projet")
        self.btnThLot = QtWidgets.QPushButton("Compiler un dossier…")
        self.btnThLot.setToolTip(
            "Compile tous les thconfig d'un dossier et de ses sous-dossiers")
        for i, b in enumerate((self.btnThDecaler, self.btnThScraps,
                               self.btnThNettoyer, self.btnThLot)):
            g.addWidget(b, i // 2, i % 2)
        v.addLayout(g)
        self.tabThPages.addTab(w, "Données")
        self.btnThDecaler.clicked.connect(self._th_decaler)
        self.btnThScraps.clicked.connect(self._th_scraps)
        self.btnThNettoyer.clicked.connect(self._th_nettoyer)
        self.btnThLot.clicked.connect(self._th_lot)
        self.treeThDonnees.itemDoubleClicked.connect(
            lambda i, _c: self._th_ouvrir_fichier(i.data(0, Qt.ItemDataRole.UserRole)))

    def _th_page_texte(self):
        w = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(w)
        self.textTh = QtWidgets.QPlainTextEdit()
        police = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.SystemFont.FixedFont)
        self.textTh.setFont(police)
        self.textTh.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
        v.addWidget(self.textTh, 1)
        h = QtWidgets.QHBoxLayout()
        self.btnThCommande = QtWidgets.QPushButton("Ajouter une commande…")
        h.addWidget(self.btnThCommande)
        h.addStretch(1)
        v.addLayout(h)
        self.tabThPages.addTab(w, "Texte")
        self.textTh.textChanged.connect(self._th_texte_change)
        self.btnThCommande.clicked.connect(self._th_ajouter_commande)
        self.tabThPages.currentChanged.connect(
            lambda _i: self._th_actualiser(texte=False))

    # ── niveau d'utilisateur ────────────────────────────────────────
    def niveau_therion(self):
        return NIVEAUX[self.comboThNiveau.currentIndex()][1]

    def _th_niveau_change(self, *_):
        retenir("niveau", self.comboThNiveau.currentIndex())
        self._th_actualiser()

    # ── fichier ─────────────────────────────────────────────────────
    def _th_dire(self, texte, enfants=(), genre=None, ou="", donnee=None):
        """Ajoute une ligne au panneau de résultat."""
        item = QtWidgets.QTreeWidgetItem(self.treeThResultat, [texte, ou])
        item.setToolTip(0, texte)
        sombre = self.palette().window().color().lightness() < 128
        couleur = {"erreur": ("#C62828", "#FF8A80"),
                   "alerte": ("#B84300", "#FFB74D"),
                   "ok": ("#2E7D32", "#81C784")}.get(genre, ("", ""))[sombre]
        if couleur:
            item.setForeground(0, QtGui.QBrush(QtGui.QColor(couleur)))
        if donnee is not None:
            item.setData(0, Qt.ItemDataRole.UserRole, donnee)
        for e in enfants:
            sous = QtWidgets.QTreeWidgetItem(item, [e, ""])
            sous.setToolTip(0, e)
        item.setExpanded(genre == "erreur")
        return item

    def _th_abandonner(self):
        """Vrai si l'on peut quitter le fichier courant sans perte."""
        if not self._th_modifie:
            return True
        r = QtWidgets.QMessageBox.question(
            self, "Modifications non enregistrées",
            "Enregistrer les changements de « %s » ?"
            % os.path.basename(self._th_config.chemin),
            QtWidgets.QMessageBox.StandardButton.Save | QtWidgets.QMessageBox.StandardButton.Discard
            | QtWidgets.QMessageBox.StandardButton.Cancel)
        if r == QtWidgets.QMessageBox.StandardButton.Save:
            return self._th_enregistrer()
        return r == QtWidgets.QMessageBox.StandardButton.Discard

    def _th_choisir(self):
        if not self._th_abandonner():
            return
        f, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Ouvrir un thconfig",
            os.path.dirname(reglage("thconfig", "")) or reglage("parent", ""),
            "Configuration Therion (*.thconfig thconfig thconfig.*);;Tous (*)")
        if f:
            self._th_ouvrir(f)

    def _th_ouvrir(self, chemin):
        try:
            self._th_config = tc.Thconfig.lire(chemin)
        except OSError as e:
            QtWidgets.QMessageBox.critical(self, "Therion", str(e))
            return False
        self._th_modifie, self._th_sauve = False, False
        self._th_date = os.path.getmtime(chemin)
        self._th_couches = {}
        self.treeThResultat.clear()
        retenir("thconfig", chemin)
        self.comboThLayout.clear()
        self._th_actualiser()
        return True

    def _th_enregistrer(self):
        c = self._th_config
        if c is None:
            return False
        if (os.path.isfile(c.chemin) and self._th_date is not None
                and abs(os.path.getmtime(c.chemin) - self._th_date) > 1.0):
            r = QtWidgets.QMessageBox.question(
                self, "Fichier modifié ailleurs",
                "Un autre programme a changé « %s » depuis son ouverture.\n\n"
                "Écraser ces changements par les vôtres ?"
                % os.path.basename(c.chemin),
                QtWidgets.QMessageBox.StandardButton.Yes | QtWidgets.QMessageBox.StandardButton.No,
                QtWidgets.QMessageBox.StandardButton.No)
            if r != QtWidgets.QMessageBox.StandardButton.Yes:
                return False
            self._th_sauve = False
        try:
            # Une seule copie par ouverture : la première, celle d'avant
            # toute modification.
            copie = c.enregistrer(sauvegarde=not self._th_sauve)
        except (OSError, UnicodeEncodeError) as e:
            QtWidgets.QMessageBox.critical(self, "Enregistrer", str(e))
            return False
        if copie:
            self._th_sauve = True
            self._th_dire("Enregistré. L'original est gardé dans %s."
                          % os.path.basename(copie))
        self._th_modifie = False
        self._th_date = os.path.getmtime(c.chemin)
        self._th_actualiser(tableaux=False, texte=False)
        return True

    def _th_nouveau(self):
        if not self._th_abandonner():
            return
        d = self._th_dialogue = NouveauProjet(self)
        d.setModal(False)
        d.accepted.connect(lambda: self._th_projet_cree(d.resultat))
        d.show()

    def _th_projet_cree(self, resultat):
        if not self._th_ouvrir(resultat["thconfig"]):
            return
        self._th_dire("Projet créé dans %s" % resultat["dossier"],
                      [os.path.relpath(f, resultat["dossier"])
                       for f in resultat["fichiers"]], "ok")
        for m in resultat["messages"]:
            self._th_dire(m, genre="alerte")
        self._th_dire("Étape suivante : Compiler.")

    # ── affichage ───────────────────────────────────────────────────
    def _th_change(self, tableaux=True, texte=True):
        """À appeler après toute modification du texte."""
        self._th_modifie = True
        # le widget qui vient de changer ne doit pas être détruit pendant
        # qu'il émet son signal
        QtCore.QTimer.singleShot(
            0, lambda: self._th_actualiser(tableaux, texte))

    def _th_actualiser(self, tableaux=True, texte=True):
        c, niveau = self._th_config, self.niveau_therion()
        ouvert = c is not None
        if ouvert:
            self.labThFichier.setText("<b>%s</b>%s<br><small>%s</small>" % (
                os.path.basename(c.chemin),
                " · modifié, pas encore enregistré" if self._th_modifie
                else "", c.dossier))
        else:
            self.labThFichier.setText(
                "Commencez par <b>Nouveau projet</b> si vous avez un .th de "
                "terrain, ou ouvrez un thconfig existant. Pour un fichier "
                "d'un autre logiciel, passez par <b>Convertir une topo</b>.")
        self.tabThPages.setEnabled(ouvert)
        occupe = self._th_process is not None
        self.btnThEnregistrer.setEnabled(ouvert and self._th_modifie)
        self.btnThCompiler.setEnabled(ouvert)
        self.btnThCompiler.setText("Arrêter" if occupe else "Compiler")
        dossiers = c.exports_qgis() if ouvert else []
        pret = any(os.path.isdir(d["dossier"]) for d in dossiers)
        self.btnThCharger.setEnabled(pret and not occupe)
        self.btnThCoupe.setEnabled(bool(self._th_couches.get("visees")))
        for page, minimum in ((2, opt.COURANT), (3, opt.AVANCE)):
            self._th_page_visible(page, niveau >= minimum)
        for b, minimum in ((self.btnThOptions, opt.COURANT),
                           (self.btnThDupliquer, opt.COURANT),
                           (self.btnThLayoutNouveau, opt.COURANT)):
            b.setVisible(niveau >= minimum)
        if not ouvert:
            return
        if tableaux:
            self._th_remplir_exports()
            self._th_remplir_layout()
            if self.tabThPages.currentIndex() == 2:
                self._th_remplir_donnees()
        if texte and self.textTh.toPlainText() != c.texte:
            self._th_bloque = True
            place = self.textTh.verticalScrollBar().value()
            self.textTh.setPlainText(c.texte)
            self.textTh.verticalScrollBar().setValue(place)
            self._th_bloque = False
        if not tableaux and not texte and self.tabThPages.currentIndex() == 2:
            self._th_remplir_donnees()

    def _th_page_visible(self, page, visible):
        try:
            self.tabThPages.setTabVisible(page, visible)       # Qt ≥ 5.15
        except AttributeError:                    # pragma: no cover
            self.tabThPages.setTabEnabled(page, visible)

    def _th_remplir_exports(self):
        c, t = self._th_config, self.tableThExports
        ligne_avant = t.currentRow()
        cs = c.generale("cs") or ""
        self.comboThCs.blockSignals(True)
        self.comboThCs.setCurrentText(cs)
        self.comboThCs.blockSignals(False)

        # ── select ──────────────────────────────────────────────────
        self.comboThSelect.clear()
        self.comboThSelect.addItem("tout", None)
        actives = [nu for s in c.selections() if s.actif and s.nom == "select"
                   for nu in [tc.nu(s.mots[1])]]
        contenu = tc.explorer(c.chemin) if os.path.isfile(c.chemin) else {}
        for m in contenu.get("maps", ()):
            self.comboThSelect.addItem("map " + m, m)
        for s in contenu.get("surveys", ()):
            self.comboThSelect.addItem("survey " + s, s)
        if len(actives) > 1:
            self.comboThSelect.addItem("%d sélections (voir Texte)"
                                       % len(actives), "")
            self.comboThSelect.setCurrentIndex(self.comboThSelect.count() - 1)
        elif actives:
            i = self.comboThSelect.findData(actives[0])
            if i < 0:
                self.comboThSelect.addItem(actives[0], actives[0])
                i = self.comboThSelect.count() - 1
            self.comboThSelect.setCurrentIndex(i)

        # ── une ligne par export ────────────────────────────────────
        exports = c.exports()
        layouts = [""] + list(c.layouts())
        t.setRowCount(0)
        t.setRowCount(len(exports))
        for i, e in enumerate(exports):
            coche = QtWidgets.QCheckBox()
            coche.setChecked(e.actif)
            coche.setToolTip("Décocher met la ligne en commentaire")
            coche.toggled.connect(
                lambda oui, i=i: self._th_modifier("activer_export", i, oui))
            t.setCellWidget(i, 0, coche)
            nom = libelle_export(e)
            item = QtWidgets.QTableWidgetItem(nom)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            item.setToolTip(" ".join(m.texte for m in e.commande.mots))
            t.setItem(i, 1, item)
            formats = opt.EXPORTS.get(e.type, ("", (e.format,)))[1]
            if e.type in opt.CARTES:
                p = _liste(("plan", "extended", "[elevation 0]"),
                           e.projection)
                p.setToolTip("extended : coupe développée. [elevation 45] : "
                             "coupe projetée en regardant vers 45°")
                p.activated.connect(lambda _n, i=i, w=p: self._th_modifier(
                    "regler_export", i, "-projection", w.currentText()))
                p.lineEdit().editingFinished.connect(
                    lambda i=i, w=p, a=e.projection:
                    w.currentText() != a and self._th_modifier(
                        "regler_export", i, "-projection", w.currentText()))
                t.setCellWidget(i, 2, p)
                m = _liste(layouts, e.layout, editable=False)
                m.activated.connect(lambda _n, i=i, w=m: self._th_modifier(
                    "regler_export", i, "-layout", w.currentText()))
                t.setCellWidget(i, 5, m)
            f = _liste(formats, e.format, editable=False)
            for k in range(f.count()):
                f.setItemData(k, opt.FORMATS.get(f.itemText(k), ""),
                              Qt.ItemDataRole.ToolTipRole)
            f.activated.connect(
                lambda _n, i=i, w=f: self._th_changer_format(
                    i, w.currentText()))
            t.setCellWidget(i, 3, f)
            s = QtWidgets.QLineEdit(e.sortie)
            s.setToolTip(e.sortie)
            s.editingFinished.connect(
                lambda i=i, w=s, a=e.sortie: w.text().strip() != a
                and self._th_modifier("regler_export", i, "-o", w.text()))
            t.setCellWidget(i, 4, s)
            for col in range(1, 6):
                w = t.cellWidget(i, col)
                if w is not None:
                    w.setEnabled(e.actif)
        if 0 <= ligne_avant < len(exports):
            t.selectRow(ligne_avant)

        # ── menu Ajouter ────────────────────────────────────────────
        self.menuThAjouter.clear()
        for libelle, niveau, type_, options in MODELES:
            if niveau <= self.niveau_therion():
                a = self.menuThAjouter.addAction(libelle)
                a.triggered.connect(
                    lambda _c=False, t_=type_, o=options:
                    self._th_ajouter_export(t_, o))

    def _th_modifier(self, methode, *arguments):
        """Applique une méthode du thconfig puis rafraîchit."""
        try:
            getattr(self._th_config, methode)(*arguments)
        except (KeyError, IndexError) as e:
            self._th_dire("Modification impossible : %s" % e, genre="alerte")
        self._th_change()

    def _th_sur_export(self, fonction):
        i = self.tableThExports.currentRow()
        if self._th_config is None or not 0 <= i < len(
                self._th_config.exports()):
            QtWidgets.QMessageBox.information(
                self, "Exports", "Choisissez d'abord une ligne du tableau.")
            return
        fonction(i)
        self._th_change()

    def _th_changer_format(self, i, nouveau):
        """Change le format, et l'extension du fichier avec lui."""
        c = self._th_config
        e = c.exports()[i]
        sortie = e.sortie
        c.regler_export(i, "-fmt", nouveau)
        if sortie:
            base, ext = os.path.splitext(sortie)
            if ext.lower() not in opt.EXTENSIONS.values():
                base = sortie
            c.regler_export(i, "-o", base + opt.EXTENSIONS.get(nouveau, ""))
        self._th_change()

    def _th_ajouter_export(self, type_, options):
        c = self._th_config
        nom = os.path.splitext(os.path.basename(c.chemin))[0]
        nom = "cavite" if nom == "thconfig" else nom
        options = [(k, v.format(nom=nom)) for k, v in options]
        if type_ == "map" and any(v.endswith(".pdf") for _k, v in options):
            # la mise en page déjà employée pour la même projection
            projection = dict(options).get("-projection", "plan")
            for e in c.exports():
                if e.layout and e.format == "pdf" and \
                        e.projection.split()[0] == projection.split()[0]:
                    options.append(("-layout", e.layout))
                    break
        rang = c.ajouter_export(type_, options)
        self._th_change()
        QtCore.QTimer.singleShot(
            0, lambda: self.tableThExports.selectRow(rang))

    def _th_options_export(self):
        i = self.tableThExports.currentRow()
        exports = self._th_config.exports() if self._th_config else []
        if not 0 <= i < len(exports):
            QtWidgets.QMessageBox.information(
                self, "Exports", "Choisissez d'abord une ligne du tableau.")
            return
        type_ = exports[i].type
        catalogue = [o for o in opt.EXPORT if type_ in o.famille]
        d = AjouterOption(catalogue, self.niveau_therion(),
                          ("-projection", "-fmt", "-o", "-layout"),
                          "Options de l'export « %s »"
                          % libelle_export(exports[i]), self)
        if not _executer(d):
            return
        o, valeur = d.option(), d.valeur.currentText().strip()
        if o.nom == "-layout-":
            nom, _e, valeur = valeur.partition(" ")
            self._th_modifier("regler_export", i, "-layout-" + nom, valeur)
        else:
            self._th_modifier("regler_export", i, o.nom, valeur)

    def _th_preparer(self):
        ajoutes = self._th_config.preparer_pour_qgis()
        self._th_dire("Ajouté pour QGIS : %s." % ", ".join(ajoutes) if ajoutes
                      else "Tout est déjà prêt pour QGIS.", genre="ok")
        if ajoutes:
            self._th_change()

    def _th_cs_change(self, *_):
        c = self._th_config
        cs = self.comboThCs.currentText().strip()
        if c is None or cs == (c.generale("cs") or ""):
            return
        if cs.lower() in ("long-lat", "lat-long"):
            self._th_dire("Pour les sorties, prenez un système en mètres : "
                          "EPSG:2154 en France.", genre="alerte")
        self._th_modifier("regler_general", "cs", cs)

    def _th_select_change(self, *_):
        c, objet = self._th_config, self.comboThSelect.currentData()
        if objet == "":
            return
        trouve = False
        for i in range(len(c.selections())):
            s = c.selections()[i]
            if s.nom != "select":
                continue
            voulu = objet is not None and tc.nu(s.mots[1]) == objet
            c.activer_selection(i, voulu)
            trouve = trouve or voulu
        if objet is not None and not trouve:
            c.ajouter_selection(objet)
        self._th_change()

    # ── mise en page ────────────────────────────────────────────────
    def _th_remplir_layout(self, *_):
        c, t = self._th_config, self.tableThLayout
        noms = list(c.layouts())
        courant = self.comboThLayout.currentText()
        if courant not in noms:             # la plus utilisée par les PDF
            utilises = [e.layout for e in c.exports()
                        if e.format == "pdf" and e.layout in noms]
            courant = (utilises or noms or [""])[0]
        self.comboThLayout.clear()
        self.comboThLayout.addItems(noms)
        self.comboThLayout.setCurrentText(courant)
        t.setRowCount(0)
        self.btnThReglage.setEnabled(bool(noms))
        self.btnThRetirer.setEnabled(bool(noms))
        if not noms:
            return
        niveau = self.niveau_therion()
        presents = c.valeurs(courant)
        lignes = []                     # (option, clé, valeur ou None)
        vus = set()
        for cle, r in presents.items():
            o = r.option
            if o is None or o.nom == "code":
                continue
            vus.add(o.nom)
            if o.niveau <= max(niveau, opt.COURANT):
                lignes.append((o, cle, r.valeur))
        for o in opt.LAYOUT:
            if o.niveau == opt.ESSENTIEL and o.nom not in vus \
                    and o.nom != "copy":
                lignes.append((o, (o.nom,), None))
        lignes.sort(key=lambda x: (x[0].niveau, opt.LAYOUT.index(x[0])))
        t.setRowCount(len(lignes))
        for i, (o, cle, valeur) in enumerate(lignes):
            nom = QtWidgets.QTableWidgetItem(o.nom)
            nom.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            nom.setData(Qt.ItemDataRole.UserRole, (cle, valeur is not None))
            if valeur is None:
                nom.setForeground(QtGui.QBrush(QtGui.QColor("#888")))
            bulle = "%s %s\nPar défaut : %s" % (o.nom, o.syntaxe, o.defaut)
            nom.setToolTip(bulle)
            t.setItem(i, 0, nom)
            choix = o.valeurs if o.nom != "copy" else [
                n for n in noms if n != courant]
            w = _liste(choix, "" if valeur is None else valeur)
            if valeur is None:
                w.lineEdit().setPlaceholderText("par défaut : %s" % o.defaut)
            w.setToolTip(bulle)

            def changer(_n=None, w=w, o=o, cle=cle, avant=valeur or ""):
                v = w.currentText().strip()
                if v == avant:
                    return
                if not v:
                    self._th_modifier("retirer_reglage", courant, cle)
                    return
                if o.exemple.startswith('"') and not v.startswith('"'):
                    v = tc.entre_guillemets(v)
                    v = v if v.startswith('"') else '"%s"' % v
                self._th_modifier("regler_layout", courant, o.nom, v,
                                  cle if avant else None)

            w.activated.connect(changer)
            w.lineEdit().editingFinished.connect(changer)
            t.setCellWidget(i, 1, w)
            aide = QtWidgets.QTableWidgetItem(o.aide.split(". ")[0])
            aide.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            aide.setToolTip(o.aide)
            t.setItem(i, 2, aide)

    def _th_nouveau_layout(self):
        nom, ok = QtWidgets.QInputDialog.getText(
            self, "Nouvelle mise en page", "Nom (sans espace ni accent) :")
        if not ok or not nom.strip():
            return
        nom = tc.nom_therion(nom)
        if nom in self._th_config.layouts():
            self._th_dire("La mise en page « %s » existe déjà." % nom,
                          genre="alerte")
            return
        self._th_config.ajouter_layout(
            nom, (("scale", "1 200"), ("legend", "on"), ("scale-bar", "20 m")))
        self.comboThLayout.addItem(nom)
        self.comboThLayout.setCurrentText(nom)
        self._th_change()

    def _th_ajouter_reglage(self):
        layout = self.comboThLayout.currentText()
        presents = {r.option.nom for r in
                    self._th_config.valeurs(layout).values()
                    if r.option is not None and r.option.identite == 0}
        d = AjouterOption([o for o in opt.LAYOUT if o.nom != "code"],
                          max(self.niveau_therion(), opt.COURANT), presents,
                          "Ajouter une option à « %s »" % layout, self)
        if _executer(d):
            self._th_modifier("regler_layout", layout, d.option().nom,
                              d.valeur.currentText())

    def _th_retirer_reglage(self):
        item = self.tableThLayout.item(self.tableThLayout.currentRow(), 0)
        if item is None or not item.data(Qt.ItemDataRole.UserRole)[1]:
            return
        self._th_modifier("retirer_reglage", self.comboThLayout.currentText(),
                          tuple(item.data(Qt.ItemDataRole.UserRole)[0]))

    # ── texte ───────────────────────────────────────────────────────
    def _th_texte_change(self):
        if self._th_bloque or self._th_config is None:
            return
        self._th_config.texte = self.textTh.toPlainText()
        if not self._th_modifie:
            self._th_modifie = True
            self._th_actualiser(tableaux=False, texte=False)

    def _th_ajouter_commande(self):
        d = AjouterOption([o for o in opt.GENERAL
                           if o.nom not in ("export", "layout", "lookup")],
                          opt.AVANCE, (), "Ajouter une commande", self)
        if not _executer(d):
            return
        o, valeur = d.option(), d.valeur.currentText().strip()
        if o.identite == 0:
            self._th_modifier("regler_general", o.nom, valeur)
        elif o.nom in ("select", "unselect"):
            self._th_modifier("ajouter_selection", valeur, o.nom == "unselect")
        else:
            c = self._th_config
            sources = [k for k in c.commandes() if k.nom in ("source", "input")]
            place = (min(sources[-1].fin + 1, len(c.texte)) if sources
                     else len(c.texte))
            c._inserer_ligne(place, "%s %s" % (o.nom, valeur))
            self._th_change()

    # ── données ─────────────────────────────────────────────────────
    def _th_ident(self):
        return os.path.splitext(os.path.basename(self._th_config.chemin))[0]

    def _th_remplir_donnees(self):
        arbre, c = self.treeThDonnees, self._th_config
        arbre.clear()
        if not os.path.isfile(c.chemin):
            return
        x = tc.explorer(c.chemin)

        def groupe(titre, lignes, ouvert=True):
            g = QtWidgets.QTreeWidgetItem(
                arbre, ["%s (%d)" % (titre, len(lignes))])
            for texte, chemin, manque in lignes:
                i = QtWidgets.QTreeWidgetItem(g, [texte])
                i.setData(0, Qt.ItemDataRole.UserRole, chemin)
                if manque:
                    i.setForeground(0, QtGui.QBrush(QtGui.QColor("#C62828")))
            g.setExpanded(ouvert)

        fichiers = []
        for f, existe in x["fichiers"][1:]:
            try:
                nom = os.path.relpath(f, c.dossier)
            except ValueError:                       # autre lecteur Windows
                nom = f
            fichiers.append((nom + ("" if existe else " : introuvable"),
                             f if existe else None, not existe))
        groupe("Fichiers", fichiers)
        groupe("Surveys", [(s, None, False) for s in x["surveys"]])
        groupe("Maps", [(m, None, False) for m in x["maps"]])
        groupe("Scraps", [
            ("%s   %s" % (s, x["projections"].get(s, "")), None, False)
            for s in x["scraps"]], False)

    def _th_ouvrir_fichier(self, chemin):
        if chemin and os.path.isfile(chemin):
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(chemin))

    def _th_decaler(self):
        chemin = ""
        if self._th_config is not None:
            essai = os.path.join(self._th_config.dossier, "Data",
                                 self._th_ident() + ".th")
            chemin = essai if os.path.isfile(essai) else ""
        d = DecalerLongueurs(self, chemin)
        if _executer(d):
            self._th_dire(d.message, genre="ok")
            self._th_dire("Compilez pour voir l'effet.")

    def _th_scraps(self):
        c = self._th_config
        try:
            ajoutes, messages = tc.ajouter_scraps(c.dossier, self._th_ident())
        except (OSError, ValueError) as e:
            self._th_dire("Scraps : %s" % e, genre="erreur")
            return
        for m in messages:
            self._th_dire(m, genre="ok" if "scrap(s)" in m else "alerte")
        if ajoutes:
            self._th_dire("Ouvrez les .th2 dans xtherion pour dessiner, puis "
                          "compilez.")
        self._th_actualiser()

    def _th_nettoyer(self):
        c, total = self._th_config, 0
        for f, existe in tc.explorer(c.chemin)["fichiers"]:
            if not existe or not f.lower().endswith(".th2"):
                continue
            texte, encodage, fin = tc.lire_texte(f)
            nouveau, n_l, n_a = tc.nettoyer_th2(texte)
            if n_l or n_a:
                tc.ecrire_texte(f, nouveau, encodage, fin)
                total += n_l + n_a
                self._th_dire("%s : %d ligne(s) et %d aire(s) vides retirées, "
                              "original gardé en .bak."
                              % (os.path.basename(f), n_l, n_a), genre="ok")
        if not total:
            self._th_dire("Aucune ligne ni aire vide dans les dessins.")

    # ── compilation ─────────────────────────────────────────────────
    def _th_executable(self):
        exe = tc.trouver_therion(reglage("executable", ""))
        if exe:
            return exe
        QtWidgets.QMessageBox.information(
            self, "Therion introuvable",
            "Therion n'est pas à son emplacement habituel. Indiquez le "
            "programme (therion.exe sous Windows).\n\n"
            "S'il n'est pas installé : https://therion.speleo.sk")
        exe, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Programme Therion")
        if exe:
            retenir("executable", exe)
        return exe or None

    def _th_compiler(self):
        if self._th_process is not None:
            self._th_process.kill()
            return
        if self._th_modifie and not self._th_enregistrer():
            return
        exe = self._th_executable()
        if not exe:
            return
        c = self._th_config
        manquants = [f for f, existe in tc.explorer(c.chemin)["fichiers"]
                     if not existe]
        self.treeThResultat.clear()
        for f in manquants:
            self._th_dire("Fichier appelé mais introuvable : %s" % f,
                          genre="alerte")
        try:
            tc.creer_dossiers_sorties(c)
        except OSError as e:
            self._th_dire(str(e), genre="alerte")
        p = self._th_process = QtCore.QProcess(self)
        p.setProcessChannelMode(QtCore.QProcess.ProcessChannelMode.MergedChannels)
        p.setWorkingDirectory(c.dossier)
        p.finished.connect(self._th_fini)
        p.errorOccurred.connect(self._th_echec)
        p.start(exe, [os.path.basename(c.chemin)])
        # sans cela, Therion attendrait « Press ENTER to exit! »
        p.closeWriteChannel()
        self.progressTh.setVisible(True)
        self._th_actualiser(tableaux=False, texte=False)

    def _th_echec(self, erreur):
        if erreur == QtCore.QProcess.ProcessError.FailedToStart:
            self._th_dire("Therion n'a pas pu démarrer.", genre="erreur")
            retenir("executable", "")
            self._th_process = None
            self.progressTh.setVisible(False)
            self._th_actualiser(tableaux=False, texte=False)

    def _th_fini(self, code, etat=None):
        p, self._th_process = self._th_process, None
        self.progressTh.setVisible(False)
        if p is None:
            return
        texte = tc.decoder_sortie(bytes(p.readAll()))
        p.deleteLater()
        if etat is not None and etat != QtCore.QProcess.ExitStatus.NormalExit:
            self._th_dire("Compilation arrêtée.", genre="alerte")
        else:
            self._th_afficher_journal(texte, code == 0)
        self._th_actualiser(tableaux=False, texte=False)

    def _th_afficher_journal(self, texte, reussi):
        # le détail des boucles n'est que dans therion.log
        chemin = os.path.join(self._th_config.dossier, "therion.log")
        if os.path.isfile(chemin):
            texte += "\n" + tc.lire_texte(chemin)[0]
        j = self._th_journal = tc.lire_journal(texte)
        n = len(j["erreurs"])
        if reussi and not n:
            self._th_dire("Compilation réussie : %d fichier(s) produit(s)."
                          % len(set(j["fichiers"])),
                          sorted(set(j["fichiers"])), "ok")
        else:
            self._th_dire("La compilation a échoué : %d erreur(s)."
                          % max(n, 1), genre="erreur")
        for genre, liste in (("erreur", j["erreurs"]),
                             ("alerte", j["avertissements"])):
            for e in liste:
                aide = tc.expliquer(e["message"], os.path.dirname(os.path.join(
                    self._th_config.dossier, e["fichier"] or "x")))
                ou = "%s, ligne %s" % (os.path.basename(e["fichier"]),
                                       e["ligne"]) if e["fichier"] else ""
                self._th_dire(aide or e["message"],
                              ["Message de Therion : " + e["message"]]
                              if aide else (), genre, ou, ("erreur", e))
        if j["boucles"]:
            pire = j["boucles"][0]
            titre = "%d boucle(s)" % len(j["boucles"])
            if j["erreur_moyenne"] is not None:
                titre += ", erreur moyenne %.2f %%" % j["erreur_moyenne"]
            titre += ", la pire : %.2f m" % pire["absolue"]
            g = self._th_dire(titre, genre="ok" if pire["relative"] < 5
                              else "alerte", donnee=("boucles", None))
            if pire["absolue"] >= 1:
                s = QtWidgets.QTreeWidgetItem(g, [
                    "Chercher la cause (double-cliquez)", ""])
                s.setForeground(0, QtGui.QBrush(QtGui.QColor("#1565C0")))
                s.setToolTip(0, "Relit les mesures et cherche, pour chaque "
                             "boucle, les visées sans dénivelé ou la visée "
                             "dont la correction ferait tomber l'erreur.")
                s.setData(0, Qt.ItemDataRole.UserRole, ("causes", None))
                g.setExpanded(True)
            for i, b in enumerate(j["boucles"]):
                s = QtWidgets.QTreeWidgetItem(g, [
                    "%.2f m sur %.0f m (%.1f %%), %d visées"
                    % (b["absolue"], b["longueur"], b["relative"],
                       b["visees"]),
                    " · ".join(b["stations"][:6])])
                s.setData(0, Qt.ItemDataRole.UserRole, ("boucles", i))
        if reussi and not n:
            if self._th_config.exports_qgis():
                self._th_dire("Étape suivante : Charger dans QGIS.")
            else:
                self._th_dire("Pour voir la cavité dans QGIS : Exports, puis "
                              "Préparer pour QGIS, et compilez à nouveau.")

    def _th_ouvrir_erreur(self, item, _colonne=0):
        donnee = item.data(0, Qt.ItemDataRole.UserRole)
        if not donnee:
            return
        genre, valeur = donnee
        if genre == "boucles":
            self._th_montrer_boucles(valeur)
            return
        if genre == "causes":
            self._th_causes()
            return
        if not valeur["fichier"]:
            return
        chemin = os.path.join(self._th_config.dossier, valeur["fichier"])
        meme = os.path.normcase(os.path.abspath(chemin)) == os.path.normcase(
            os.path.abspath(self._th_config.chemin))
        if meme and self.niveau_therion() >= opt.AVANCE:
            self.tabThPages.setCurrentIndex(3)
            curseur = QtGui.QTextCursor(
                self.textTh.document().findBlockByNumber(valeur["ligne"] - 1))
            self.textTh.setTextCursor(curseur)
            self.textTh.setFocus()
        else:
            self._th_ouvrir_fichier(chemin)

    def _th_causes(self):
        """Pourquoi les boucles ferment mal : le détail sous chacune."""
        exe = self._th_executable()
        boucles = [b for b in self._th_journal.get("boucles", ())
                   if b["absolue"] >= 1]
        if not exe or not boucles:
            return
        if self._th_process is not None:
            return
        # à part, pour ne pas figer QGIS : un grand réseau demande 20 s
        dossier = tempfile.mkdtemp(prefix="speleotools_")
        fichier, sortie = tc.preparer_mesures(self._th_config, dossier)
        p = self._th_process = QtCore.QProcess(self)
        environnement = QtCore.QProcessEnvironment.systemEnvironment()
        environnement.insert("THERION", dossier)
        p.setProcessEnvironment(environnement)
        p.setProcessChannelMode(QtCore.QProcess.ProcessChannelMode.MergedChannels)
        p.setWorkingDirectory(dossier)
        p.finished.connect(
            lambda *_: self._th_causes_lues(dossier, sortie, boucles))
        p.errorOccurred.connect(self._th_echec)
        p.start(exe, [os.path.basename(fichier)])
        p.closeWriteChannel()
        self.progressTh.setVisible(True)
        self._th_actualiser(tableaux=False, texte=False)

    def _th_causes_lues(self, dossier, sortie, boucles):
        p, self._th_process = self._th_process, None
        self.progressTh.setVisible(False)
        self._th_actualiser(tableaux=False, texte=False)
        try:
            if p is None:
                return
            journal = tc.decoder_sortie(bytes(p.readAll()))
            p.deleteLater()
            causes = tc.causes_depuis_mesures(sortie, journal, boucles)
        except (RuntimeError, OSError) as e:
            self._th_dire("Les mesures n'ont pas pu être relues : %s" % e,
                          genre="erreur")
            return
        finally:
            shutil.rmtree(dossier, ignore_errors=True)
        g = self._th_dire("Causes possibles, de la plus grosse erreur à la "
                          "plus petite", genre="alerte")
        for i, (b, liste) in enumerate(zip(boucles, causes)):
            s = QtWidgets.QTreeWidgetItem(g, [
                "%.1f m, dont %.1f m en altitude : %s … %s"
                % (b["absolue"], abs(b["dz"]), b["stations"][0],
                   b["stations"][-1]), ""])
            s.setToolTip(0, " - ".join(b["stations"]))
            s.setData(0, Qt.ItemDataRole.UserRole, ("boucles", i))
            for texte in _dire_causes(liste) or [
                    "Rien de net : l'erreur est sans doute répartie."]:
                e = QtWidgets.QTreeWidgetItem(s, [texte, ""])
                e.setToolTip(0, texte)
            s.setExpanded(i < 5)
        g.setExpanded(True)
        self.treeThResultat.scrollToItem(g)

    def _th_lot(self):
        dossier = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Compiler tous les projets de ce dossier",
            reglage("parent", ""))
        if not dossier:
            return
        fichiers = tc.trouver_thconfigs(dossier)
        if not fichiers:
            self._th_dire("Aucun thconfig dans %s" % dossier, genre="alerte")
            return
        exe = self._th_executable()
        if not exe:
            return
        self.treeThResultat.clear()
        attente = QtWidgets.QProgressDialog("", "Arrêter", 0, len(fichiers),
                                            self)
        attente.setWindowModality(Qt.WindowModality.WindowModal)
        attente.setMinimumDuration(0)
        reussis = 0
        for i, f in enumerate(fichiers):
            attente.setValue(i)
            attente.setLabelText(os.path.relpath(f, dossier))
            QtWidgets.QApplication.processEvents()
            if attente.wasCanceled():
                break
            ok, texte = tc.compiler(f, exe)
            j = tc.lire_journal(texte)
            reussis += ok
            self._th_dire(
                os.path.relpath(f, dossier),
                [(tc.expliquer(e["message"], os.path.dirname(os.path.join(
                    os.path.dirname(f), e["fichier"] or "x")))
                  or e["message"])
                 + (" (%s, ligne %s)" % (e["fichier"], e["ligne"])
                    if e["fichier"] else "") for e in j["erreurs"]],
                "ok" if ok else "erreur",
                "réussi" if ok else "échec")
        attente.setValue(len(fichiers))
        self._th_dire("%d projet(s) compilé(s) sur %d."
                      % (reussis, len(fichiers)))

    # ── chargement dans QGIS ────────────────────────────────────────
    def _th_charger(self):
        c = self._th_config
        epsg = tc.code_epsg(c.generale("cs") or "")
        nom = self._th_ident()
        vus, charge = set(), []
        # Plan et modèle 3D dans deux dossiers : deux jeux de GeoPackages, pour
        # que le second n'efface pas le premier.
        plusieurs = len({e["dossier"] for e in c.exports_qgis()
                         if e["type"] == "model" or e["projection"] == "plan"
                         if os.path.isdir(e["dossier"])}) > 1
        for e in c.exports_qgis():
            d = e["dossier"]
            if d in vus or not os.path.isdir(d):
                continue
            if e["type"] == "map" and e["projection"] != "plan":
                continue
            vus.add(d)
            self.editTherionShpPath.setText(d)
            sortie = os.path.join(os.path.dirname(d), "GPKG" + (
                "_" + os.path.basename(d) if plusieurs else ""))
            os.makedirs(sortie, exist_ok=True)
            self.editTherionGpkgPath.setText(sortie)
            self.chkGroupLayers.setChecked(True)
            self.editGroupName.setText(nom)
            styles = self._th_decharger(sortie)
            couches = self.importer_therion(silencieux=True, epsg=epsg) or {}
            for libelle, couche in couches.items():
                if libelle in styles:       # réglages faits à la main
                    styles[libelle].writeToLayer(couche)
                    couche.triggerRepaint()
            if "Cheminements 3D" in couches:
                self._th_couches["visees"] = couches["Cheminements 3D"].id()
            if "Stations 3D" in couches:
                self._th_couches["stations"] = couches["Stations 3D"].id()
            charge += list(couches)
            for ligne in self.textLogTherion.toPlainText().split("\n"):
                if "⚠" in ligne and "système de coordonnées" not in ligne:
                    self._th_dire(ligne.strip(" ⚠"), genre="alerte")
        for e in c.exports_qgis():
            d = e["dossier"]
            if d in vus or not os.path.isdir(d) or e["type"] != "map":
                continue
            vus.add(d)
            charge += self._th_charger_coupe(d, e["projection"], nom)
        if not charge:
            self._th_dire("Rien à charger : compilez d'abord le projet.",
                          genre="alerte")
            return
        self._th_dire("Chargé dans le groupe « %s »" % nom, charge, "ok")
        visees = QgsProject.instance().mapLayer(
            self._th_couches.get("visees", ""))
        if visees is not None and not visees.crs().isValid():
            self._th_dire("Pas de système de coordonnées : choisissez-le dans "
                          "« Coordonnées », puis compilez à nouveau.",
                          genre="alerte")
        elif visees is not None:
            etendue = visees.extent()
            if abs(etendue.xMinimum()) < 5000 and \
                    abs(etendue.yMinimum()) < 5000:
                self._th_dire(
                    "La cavité est autour de (0, 0) : aucune station n'a de "
                    "coordonnées. Ajoutez un « fix » à l'entrée.",
                    genre="alerte")
            self._th_zoomer(visees)
            self._th_dire("Étape suivante : Coupe + terrain, avec un MNT "
                          "chargé dans QGIS.")
        self._th_actualiser(tableaux=False, texte=False)

    def _th_zoomer(self, couche):
        try:
            from qgis.core import QgsCoordinateTransform
            canevas = self.iface.mapCanvas()
            t = QgsCoordinateTransform(
                couche.crs(), canevas.mapSettings().destinationCrs(),
                QgsProject.instance())
            boite = t.transformBoundingBox(couche.extent())
            boite.scale(1.2)
            canevas.setExtent(boite)
            canevas.refresh()
        except Exception:                            # simple confort
            pass

    def _th_decharger(self, dossier):
        """Retire du projet les couches d'un dossier ; rend leurs styles.

        Sous Windows, un GeoPackage ouvert ne peut pas être réécrit. Les
        styles sont gardés pour être remis aux couches rechargées.
        """
        dossier = os.path.normcase(os.path.abspath(dossier))
        styles, ids = {}, []
        for couche in list(QgsProject.instance().mapLayers().values()):
            if not isinstance(couche, QgsVectorLayer):
                continue
            source = couche.source().split("|")[0]
            if os.path.normcase(os.path.abspath(
                    os.path.dirname(source))) == dossier:
                style = QgsMapLayerStyle()
                style.readFromLayer(couche)
                styles[couche.name()] = style
                ids.append(couche.id())
        if ids:
            QgsProject.instance().removeMapLayers(ids)
        return styles

    def _th_charger_coupe(self, dossier, projection, nom):
        """Charge une coupe dessinée par Therion, en altitudes réelles."""
        from . import coupe_speleo_qgis as csq

        def ouvrir(n):
            chemin = os.path.join(dossier, n + ".shp")
            if not os.path.isfile(chemin):
                return None
            couche = self._open_therion_shp(chemin, n, False)
            return couche if couche is not None and couche.featureCount() \
                else None

        points = ouvrir("points2d")
        stations = QgsProject.instance().mapLayer(
            self._th_couches.get("stations", ""))
        dx = dy = 0.0
        if points is not None:
            dx, dy = csq.recalage_dessin(points, projection, stations)
        titre = ("Coupe développée" if projection == "extended"
                 else "Coupe %s" % projection.strip("[]"))
        sortie = os.path.join(os.path.dirname(dossier),
                              "GPKG_" + os.path.basename(dossier))
        styles = self._th_decharger(sortie)
        os.makedirs(sortie, exist_ok=True)
        racine = QgsProject.instance().layerTreeRoot()
        parent = racine.findGroup(nom) or racine.insertGroup(0, nom)
        groupe = parent.findGroup(titre) or parent.addGroup(titre)
        chargees = []
        for n, libelle, qml in (
                ("outline2d", "Contour", self.editStyleOutline2D),
                ("areas2d", "Aires", self.editStyleAreas2D),
                ("lines2d", "Lignes", self.editStyleLines2D),
                ("points2d", "Points", self.editStylePoints2D)):
            source = points if n == "points2d" else ouvrir(n)
            if source is None:
                continue
            chemin = os.path.join(sortie, n + ".gpkg")
            _copier_decale(source, chemin, n, dx, dy)
            couche = QgsVectorLayer(chemin, "%s (%s)" % (libelle, titre),
                                    "ogr")
            if couche.name() in styles:
                styles[couche.name()].writeToLayer(couche)
            elif os.path.isfile(qml.text()):
                couche.loadNamedStyle(qml.text())
            couche.setCrs(QgsCoordinateReferenceSystem())
            QgsProject.instance().addMapLayer(couche, False)
            groupe.insertLayer(0, couche)
            chargees.append(couche.name())
            if projection == "extended" and n in ("lines2d", "points2d"):
                self._th_couches["coupe_" + n] = couche.id()
        # une coupe n'est pas une carte : elle ne doit pas s'afficher avec
        groupe.setItemVisibilityChecked(False)
        return chargees

    def _th_montrer_boucles(self, rang=None):
        """Dessine les boucles sur la carte, avec leur erreur."""
        projet = QgsProject.instance()
        stations = projet.mapLayer(self._th_couches.get("stations", ""))
        if stations is None:
            self._th_dire("Chargez d'abord la cavité dans QGIS pour voir ses "
                          "boucles.", genre="alerte")
            return
        places, doubles = {}, set()
        champs = {f.name().upper(): f.name() for f in stations.fields()}

        def cle(nom):                       # 1.1 s'exporte en 1.100000
            court, arobase, ou = nom.partition("@")
            return nom_exporte(court) + arobase + ou

        for f in stations.getFeatures():
            nom = str(f[champs["_NAME"]])
            survey = str(f[champs["_SURVEY"]]) if "_SURVEY" in champs else ""
            v = next(f.geometry().vertices())
            nom = cle("%s@%s" % (nom, survey)
                      if survey not in ("", "NULL") else nom)
            ici = QgsPointXY(v.x(), v.y())
            if nom in places and places[nom].distance(ici) > 0.01:
                doubles.add(nom)            # 1.1 et 1.10 : on ne sait plus
            places[nom] = ici
        ancienne = projet.mapLayer(self._th_couches.get("boucles", ""))
        if ancienne is not None:
            projet.removeMapLayer(ancienne.id())
        couche = QgsVectorLayer("LineString", "Boucles (erreur)", "memory")
        couche.setCrs(stations.crs())
        fournisseur = couche.dataProvider()
        fournisseur.addAttributes([
            _field("erreur_m", TYPE_DOUBLE), _field("erreur_pct", TYPE_DOUBLE),
            _field("longueur_m", TYPE_DOUBLE), _field("visees", TYPE_INT),
            _field("dx", TYPE_DOUBLE), _field("dy", TYPE_DOUBLE),
            _field("dz", TYPE_DOUBLE), _field("stations", TYPE_STRING)])
        couche.updateFields()
        entites, cible = [], None
        for i, b in enumerate(self._th_journal.get("boucles", ())):
            points = [places[s] for s in map(cle, b["stations"])
                      if s in places and s not in doubles]
            if len(points) < 2:
                continue
            f = QgsFeature(couche.fields())
            f.setGeometry(QgsGeometry.fromPolylineXY(points))
            f.setAttributes([b["absolue"], b["relative"], b["longueur"],
                             b["visees"], b["dx"], b["dy"], b["dz"],
                             " - ".join(b["stations"])])
            entites.append(f)
            if i == rang:
                cible = f.geometry().boundingBox()
        if not entites:
            self._th_dire("Les stations des boucles ne sont pas dans les "
                          "couches chargées.", genre="alerte")
            return
        fournisseur.addFeatures(entites)
        couche.updateExtents()
        symbole = couche.renderer().symbol()
        symbole.setColor(QtGui.QColor("#D32F2F"))
        symbole.setWidth(0.9)
        projet.addMapLayer(couche, False)
        racine = projet.layerTreeRoot()
        (racine.findGroup(self._th_ident()) or racine).insertLayer(0, couche)
        self._th_couches["boucles"] = couche.id()
        if cible is not None:
            petite = QgsVectorLayer("LineString", "", "memory")
            petite.setCrs(stations.crs())
            f = QgsFeature()
            f.setGeometry(QgsGeometry.fromRect(cible).convertToType(
                QgsWkbTypes.LineGeometry))
            petite.dataProvider().addFeatures([f])
            petite.updateExtents()
            self._th_zoomer(petite)

    def _th_params_coupe(self):
        """Paramètres de la coupe : couches chargées, fond XVI, MNT."""
        ids = self._th_couches
        params = {"VISEES": ids.get("visees"), "STATIONS": ids.get("stations")}
        if ids.get("coupe_lines2d"):
            params["COUPE_LIGNES"] = ids["coupe_lines2d"]
            params["COUPE_POINTS"] = ids.get("coupe_points2d")
        mnt = self.get_layer_by_combo(self.comboDEM)
        if mnt is not None:
            params["MNT"] = mnt.id()
        projet = QgsProject.instance()
        params = {k: v for k, v in params.items()
                  if v and projet.mapLayer(v) is not None}
        fond = self._th_config.fond_coupe() if self._th_config else None
        if fond and os.path.isfile(fond):
            params["COUPE_XVI"] = fond
        return params

    def _th_coupe(self):
        """Ouvre l'algorithme de coupe avec les couches déjà choisies."""
        import processing
        params = self._th_params_coupe()
        processing.execAlgorithmDialog("speleotools:coupecavite", params)


def _executer(dialogue):
    """`exec_` en Qt 5, `exec` en Qt 6."""
    lancer = getattr(dialogue, "exec", None) or dialogue.exec_
    return bool(lancer())


def _dire_causes(causes):
    """Les causes possibles d'une boucle, en phrases."""
    def court(nom):                         # « A6@Autoroute » suffit
        station, arobase, survey = nom.partition("@")
        return station + arobase + survey.split(".")[0]

    phrases = []
    for c in causes:
        if c["genre"] == "sans_pente":
            phrases.append(
                "%d visées sans aucun dénivelé (%.0f m) : relevé repris d'un "
                "plan ? Therion les croit horizontales et déforme le reste "
                "pour fermer. S'il manque la pente, ajoutez dans leur "
                "centreline « sd clino 60 degrees » (« sd depth 30 meters » "
                "pour des données cylpolar)." % (c["nombre"], c["longueur"]))
            for debut, fin, n, longueur in c["series"][:4]:
                phrases.append("   de %s à %s : %d visées, %.0f m" % (
                    court(debut[0]), court(fin[1]), n, longueur))
        elif c["genre"] == "points_fixes":
            phrases.append(
                "Relie deux points fixés, %s et %s : vérifiez aussi leurs "
                "coordonnées et leur altitude." % tuple(map(court, c["stations"])))
        elif c["genre"] == "faute":
            for v in c["visees"]:
                phrases.append(
                    "À vérifier : %s → %s (%.2f m, %.1f°, %.1f°). Avec "
                    "%s, il ne resterait que %.1f m d'erreur." % (
                        (court(v["de"]), court(v["vers"]))
                        + tuple(v["mesure"])
                        + ({"pente de signe contraire":
                            "une pente de signe contraire",
                            "visée notée à l'envers":
                            "la visée retournée",
                            "azimut retourné de 180°":
                            "un azimut retourné de 180°"}[v["faute"]],
                           v["reste"])))
    return phrases


def _copier_decale(source, chemin, nom, dx, dy):
    """Copie une couche 2D en GeoPackage, déplacée et sans système."""
    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = "GPKG"
    options.layerName = nom
    options.fileEncoding = "UTF-8"
    options.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteFile
    type_ = QgsWkbTypes.multiType(QgsWkbTypes.flatType(source.wkbType()))
    ecrivain = QgsVectorFileWriter.create(
        chemin, source.fields(), type_, QgsCoordinateReferenceSystem(),
        QgsProject.instance().transformContext(), options)
    if ecrivain.hasError() != QgsVectorFileWriter.NoError:
        raise OSError("Écriture impossible de « %s » : %s"
                      % (chemin, ecrivain.errorMessage()))
    for f in source.getFeatures():
        g = QgsGeometry(f.geometry())
        if not g.isEmpty():
            brut = g.get()
            brut.dropZValue()
            brut.dropMValue()
            g.translate(dx, dy)
            g.convertToMultiType()
        n = QgsFeature(source.fields())
        n.setGeometry(g)
        n.setAttributes(f.attributes())
        ecrivain.addFeature(n, QgsFeatureSink.FastInsert)
    del ecrivain
    from .dessin_reorienter import marquer_sans_georeference
    marquer_sans_georeference(chemin)
