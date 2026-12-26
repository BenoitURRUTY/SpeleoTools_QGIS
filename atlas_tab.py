# -*- coding: utf-8 -*-
"""SpeleoTools — page « Atlas PDF ».

Le travail est dans le paquet `atlas`. Ici : choisir le projet, ce qu'on
imprime et les textes, puis ouvrir les PDF.
"""
import os

from qgis.PyQt import QtCore, QtWidgets
from qgis.core import QgsCoordinateReferenceSystem, QgsProject, \
    QgsCoordinateTransform, QgsRectangle

from . import therion_core as tc
from .atlas import double, lecture, pages
from .atlas.papier import COTE_MAX, COTE_MIN, FORMATS, dimensions, libelle, \
    police_conseillee
from .atlas.relief import Relief
from .controle.modele import Projet
from .controle_tab import lire_ecarts, situer_ecarts
from .interface import peut_etre_mnt, reglage, retenir
from .reseau_tab import _aide, _bouton, _groupe, _texte

COULEURS = (("par réseau ou par cavité", "reseau"),
            ("selon l'altitude", "altitude"), ("une seule", "unie"))
AUTO = "Automatique"
PERSO = "Personnalisée…"


class _Impression(QtCore.QThread):
    """Lit le projet et, si on le demande, écrit les PDF."""

    dire = QtCore.pyqtSignal(str)
    avance = QtCore.pyqtSignal(int, int)

    def __init__(self, config, executable, reglages=None, mnt=None,
                 parent=None):
        super().__init__(parent)
        self.config, self.executable = config, executable
        self.reglages, self.mnt = reglages, mnt
        self.stop, self.erreur, self.arrete = False, "", False
        self.carte, self.resultat, self.projections = None, {}, []

    def run(self):
        try:
            self._faire()
        except pages.Arret:
            self.arrete = True
        except (lecture.ErreurAtlas, OSError) as e:
            self.erreur = str(e)
        except Exception as e:
            self.erreur = str(e) if getattr(e, "claire", False) else \
                "%s : %s" % (type(e).__name__, e)

    def _faire(self):
        d = lecture.exporter(self.config, self.executable, self.dire.emit)
        if self.stop:
            raise pages.Arret()
        self.dire.emit("Lecture des dessins…")
        c = self.carte = lecture.lire(d, self.config)
        for a in c.avertissements:
            self.dire.emit("⚠ " + a)
        self.projections = lecture.projections(self.config)
        r = self.reglages
        if r is None:
            return
        # « Créer » sans avoir lu : le projet remplit les cases vides
        if r["auteurs"] is None:
            r["auteurs"] = c.auteurs
        relief = None
        if self.mnt:
            self.dire.emit("Lecture du MNT…")
            e = c.emprise()
            marge = .35 * max(e[2] - e[0], e[3] - e[1]) + 50
            relief = Relief(self.mnt, e, c.epsg, marge)
            if relief.part < .02:
                self.dire.emit("⚠ Ce MNT ne couvre pas la cavité : pas de "
                               "relief.")
                relief = None
        ecarts = []
        if lire_ecarts(r["ecarts"]):
            P = Projet(self.config.chemin, self.executable)
            ecarts = situer_ecarts(P, P.calculer(), r["ecarts"])
        o = pages.Ouvrage(c, r, relief, self.dire.emit, self.avance.emit,
                          lambda: self.stop, ecarts)
        sorties = os.path.join(self.config.dossier, "Outputs")
        base = os.path.join(sorties, pages.nom_de_fichier(o.r["titre"]))
        R = self.resultat
        R.update(dossier=sorties, perdues=o.perdues)
        if r["plan"]:
            R["plan"] = self._feuille(o, base + "_plan")
        if r["coupe"] or r["double"]:
            p = lecture.exporter_coupe(self.config, self.executable,
                                       self.dire.emit,
                                       voulue=r.get("coupe_projection") or "")
            if p:
                k = pages.Ouvrage(lecture.lire_coupe(d, self.config, c, p), r,
                                  None, self.dire.emit, self.avance.emit,
                                  lambda: self.stop)
                if r["coupe"]:
                    R["coupe"] = self._feuille(k, base + "_coupe")
                    R["coupe"]["quoi"] = k.c.coupe
                if r["double"]:
                    b = base + "_plan_coupe"
                    R["double"] = q = double.plan_et_coupe(o, k, b + ".pdf")
                    q["fichier"] = _renommer(b + ".pdf", "%s_%s.pdf" % (
                        b, q["format"]))
                o.perdues += k.perdues
            else:
                self.dire.emit("⚠ Ce projet n'a aucun dessin en coupe : elle "
                               "n'est pas imprimée.")
        if r["atlas"]:
            f = "%s_atlas_%s.pdf" % (base, r["atlas_format"])
            R["atlas"] = o.atlas(f)
            R["atlas"]["fichier"] = f
            o.r["planches"] = o.reglages_planches
        if o.rendu.non_dessines:
            self.dire.emit("Symboles sans dessin propre, montrés par un "
                           "losange : %s." % ", ".join(
                               "%s (%d)" % q for q in
                               o.rendu.non_dessines.most_common(8)))
        for page, nom in o.perdues[:30]:
            self.dire.emit("Nom sans place, %s : %s" % (
                page, nom.replace("\n", " ")))
        pages.ecrire_reglages(sorties, o.r)

    @staticmethod
    def _feuille(ouvrage, base):
        """Plan ou coupe : le nom porte le format, connu une fois composé."""
        r = ouvrage.plan(base + ".pdf")
        r["fichier"] = _renommer(base + ".pdf", "%s_%s.pdf" % (
            base, r["format"]))
        return r


def _renommer(ancien, nouveau):
    try:
        os.replace(ancien, nouveau)
    except PermissionError:
        os.remove(ancien)
        raise lecture.ErreurAtlas(
            "« %s » est ouvert dans un autre programme. Fermez-le, puis "
            "recommencez." % os.path.basename(nouveau))
    return nouveau


class AtlasMixin:
    """Ajoute la page « Atlas PDF »."""

    def _at_init(self):
        self._at_travail, self._at_lu, self._at_resultat = None, None, {}
        self._at_planches = None
        page = self.tabAtlas = QtWidgets.QWidget()
        page.setObjectName("tabAtlas")
        v = QtWidgets.QVBoxLayout(page)

        g, d = _groupe("Le projet Therion")
        h = QtWidgets.QHBoxLayout()
        self.editAtProjet = QtWidgets.QLineEdit()
        self.editAtProjet.setPlaceholderText("Le thconfig de la cavité")
        self.editAtProjet.editingFinished.connect(self._at_projet_change)
        h.addWidget(self.editAtProjet, 1)
        h.addWidget(_bouton("Choisir…", self._at_choisir))
        self.btnAtLire = _bouton(
            "Lire", self._at_lire, "Compile le projet et remplit les textes "
            "ci-dessous. Rien n'est changé dans vos fichiers.")
        h.addWidget(self.btnAtLire)
        d.addLayout(h)
        self.labAtBilan = _texte()
        self.labAtBilan.setText("Il faut un projet qui compile, avec des "
                                "dessins en plan (.th2).")
        d.addWidget(self.labAtBilan)
        v.addWidget(g)

        g = QtWidgets.QGroupBox("Ce qu'on imprime")
        q = QtWidgets.QGridLayout(g)
        self.chkAtPlan = QtWidgets.QCheckBox("Plan d'ensemble")
        self.chkAtCoupe = QtWidgets.QCheckBox("Coupe")
        self.chkAtDouble = QtWidgets.QCheckBox("Plan et coupe ensemble")
        self.chkAtDouble.setToolTip(
            "Les deux dessins sur une seule feuille, à la même échelle.")
        self.chkAtAtlas = QtWidgets.QCheckBox("Atlas à feuilleter")
        self.comboAtPlanFormat = QtWidgets.QComboBox()
        self.comboAtCoupeFormat = QtWidgets.QComboBox()
        self.comboAtDoubleFormat = QtWidgets.QComboBox()
        for combo in (self.comboAtPlanFormat, self.comboAtCoupeFormat,
                      self.comboAtDoubleFormat):
            combo.addItem(AUTO, "auto")
        self.comboAtAtlasFormat = QtWidgets.QComboBox()
        for nom in FORMATS:
            self.comboAtPlanFormat.addItem(nom, nom)
            self.comboAtCoupeFormat.addItem(nom, nom)
            self.comboAtDoubleFormat.addItem(nom, nom)
            if nom not in ("A1", "A0"):
                self.comboAtAtlasFormat.addItem(nom, nom)
        self._at_formats = (self.comboAtPlanFormat, self.comboAtCoupeFormat,
                            self.comboAtDoubleFormat, self.comboAtAtlasFormat)
        self.comboAtDoubleFormat.setCurrentIndex(
            self.comboAtDoubleFormat.findData("A3"))
        self.comboAtAtlasFormat.setCurrentIndex(
            self.comboAtAtlasFormat.findData("A4"))
        for combo in self._at_formats:
            combo.addItem(PERSO, PERSO)
            combo.setProperty("avant", combo.currentData())
            combo.activated.connect(
                lambda *_, c=combo: self._at_format_choisi(c))
        self.comboAtPlanEchelle = QtWidgets.QComboBox()
        self.comboAtCoupeEchelle = QtWidgets.QComboBox()
        self.comboAtDoubleEchelle = QtWidgets.QComboBox()
        self.comboAtAtlasEchelle = QtWidgets.QComboBox()
        for combo, limites, echelles in (
                (self.comboAtPlanEchelle, (100, 25000), pages.ECHELLES),
                (self.comboAtCoupeEchelle, (100, 25000), pages.ECHELLES),
                (self.comboAtDoubleEchelle, (100, 25000), double.ECHELLES),
                (self.comboAtAtlasEchelle, (100, 2500), pages.ECHELLES)):
            combo.addItem(AUTO, 0)
            for e in echelles:
                if limites[0] <= e <= limites[1]:
                    combo.addItem("1/%d" % e, e)
        for i, (case, f, e) in enumerate((
                (self.chkAtPlan, self.comboAtPlanFormat,
                 self.comboAtPlanEchelle),
                (self.chkAtCoupe, self.comboAtCoupeFormat,
                 self.comboAtCoupeEchelle),
                (self.chkAtDouble, self.comboAtDoubleFormat,
                 self.comboAtDoubleEchelle),
                (self.chkAtAtlas, self.comboAtAtlasFormat,
                 self.comboAtAtlasEchelle))):
            case.setChecked(case in (self.chkAtPlan, self.chkAtAtlas))
            for w in (f, e):
                w.setEnabled(case.isChecked())
            q.addWidget(case, i, 0)
            q.addWidget(QtWidgets.QLabel("feuille"), i, 1)
            q.addWidget(f, i, 2)
            q.addWidget(QtWidgets.QLabel("échelle"), i, 3)
            q.addWidget(e, i, 4)
            for w in (f, e):
                case.toggled.connect(w.setEnabled)
        # deux sortes de coupe dans le projet : on choisit laquelle
        self.comboAtCoupeQuoi = QtWidgets.QComboBox()
        self.comboAtCoupeQuoi.addItem(AUTO, "")
        self.comboAtCoupeQuoi.setToolTip(
            "Automatique : celle qui a le plus de dessins.")
        for case in (self.chkAtCoupe, self.chkAtDouble):
            case.toggled.connect(lambda *_: self.comboAtCoupeQuoi.setEnabled(
                self.chkAtCoupe.isChecked() or self.chkAtDouble.isChecked()))
        self.comboAtCoupeQuoi.setEnabled(False)
        self.comboAtCoupeQuoi.hide()
        q.addWidget(self.comboAtCoupeQuoi, 1, 5)
        q.setColumnStretch(6, 1)
        self.chkAtGarder = QtWidgets.QCheckBox(
            "Garder les numéros de planche du dernier atlas")
        self.chkAtGarder.setToolTip(
            "Les nouvelles galeries vont sur des planches ajoutées à la fin. "
            "Décochez pour tout ranger et numéroter à neuf.")
        self.chkAtGarder.setChecked(True)
        q.addWidget(self.chkAtGarder, 4, 0, 1, 7)
        v.addWidget(g)

        g = QtWidgets.QGroupBox("Les textes")
        f = QtWidgets.QFormLayout(g)
        self.editAtTitre = QtWidgets.QLineEdit()
        self.editAtLieu = QtWidgets.QLineEdit()
        self.editAtLieu.setPlaceholderText("Commune, massif (département)")
        self.editAtCredit = QtWidgets.QLineEdit()
        self.editAtCredit.setPlaceholderText(
            "Clubs, année : au pied de chaque planche")
        self.editAtAuteurs = QtWidgets.QPlainTextEdit()
        self.editAtAuteurs.setFixedHeight(92)
        f.addRow("Titre :", self.editAtTitre)
        f.addRow("Lieu :", self.editAtLieu)
        f.addRow("Auteurs :", self.editAtAuteurs)
        f.addRow("Pied de page :", self.editAtCredit)
        self.editAtNote = QtWidgets.QLineEdit()
        self.editAtNote.setPlaceholderText(
            "Une remarque, sous les auteurs du plan (facultatif)")
        f.addRow("Note :", self.editAtNote)
        self.editAtEcarts = QtWidgets.QPlainTextEdit()
        self.editAtEcarts.setFixedHeight(52)
        self.editAtEcarts.setPlaceholderText(
            "12@riviere ; 45@affluent ; écart 85 m")
        self.editAtEcarts.setToolTip(
            "Jonctions franchies mais non raccordées dans le projet, une par "
            "ligne : les deux stations, puis le texte. Elles sont tracées en "
            "rouge, et « Contrôler un projet » les mesure.")
        f.addRow("Jonctions ouvertes :", self.editAtEcarts)
        v.addWidget(g)

        g = QtWidgets.QGroupBox("L'habillage")
        f = QtWidgets.QFormLayout(g)
        self.comboAtMnt = QtWidgets.QComboBox()
        self.comboAtMnt.activated.connect(
            lambda *_: setattr(self, "_at_mnt_choisi", True))
        self._at_mnt_choisi = False
        self.comboAtCouleurs = QtWidgets.QComboBox()
        for t, k in COULEURS:
            self.comboAtCouleurs.addItem(t, k)
        self.comboAtPolice = QtWidgets.QFontComboBox()
        self.comboAtPolice.setEditable(False)
        self._at_police(police_conseillee())
        f.addRow("Relief sous le plan :", self.comboAtMnt)
        f.addRow("Couleur des galeries :", self.comboAtCouleurs)
        f.addRow("Police :", self.comboAtPolice)
        f.addRow("", _aide(
            "Le relief est celui d'un MNT chargé dans QGIS. Développements, "
            "dénivelés et noms des réseaux viennent de Therion."))
        v.addWidget(g)

        self.grpAtSuite, d = _groupe("C'est imprimé")
        self.labAtSuite = _texte()
        d.addWidget(self.labAtSuite)
        h = QtWidgets.QHBoxLayout()
        self.btnAtVoirPlan = _bouton(
            "Ouvrir le plan", lambda: self._rs_montrer(
                self._at_resultat["plan"]["fichier"]))
        self.btnAtVoirCoupe = _bouton(
            "Ouvrir la coupe", lambda: self._rs_montrer(
                self._at_resultat["coupe"]["fichier"]))
        self.btnAtVoirDouble = _bouton(
            "Ouvrir plan et coupe", lambda: self._rs_montrer(
                self._at_resultat["double"]["fichier"]))
        self.btnAtVoirAtlas = _bouton(
            "Ouvrir l'atlas", lambda: self._rs_montrer(
                self._at_resultat["atlas"]["fichier"]))
        for b in (self.btnAtVoirPlan, self.btnAtVoirCoupe,
                  self.btnAtVoirDouble, self.btnAtVoirAtlas, _bouton(
                "Ouvrir le dossier", lambda: self._rs_montrer(
                    self._at_resultat["dossier"]))):
            h.addWidget(b)
        h.addStretch(1)
        d.addLayout(h)
        v.addWidget(self.grpAtSuite)
        self.grpAtSuite.hide()

        self.btnRunAtlas = QtWidgets.QPushButton("Créer les PDF")
        self.btnRunAtlas.clicked.connect(lambda *_: self._at_creer())
        self.progressAtlas = QtWidgets.QProgressBar()
        self.textLogAtlas = QtWidgets.QTextEdit()
        self._at_mnts()

    # ── le projet ───────────────────────────────────────────────────
    def _at_visible(self):
        """Quand la page s'ouvre : le projet en cours et les MNT chargés."""
        self._at_mnts()
        if not self.editAtProjet.text():
            c = getattr(self, "_th_config", None)
            chemin = c.chemin if c is not None and c.chemin else \
                str(reglage("atlas_projet", "") or "")
            if os.path.isfile(chemin):
                self.editAtProjet.setText(chemin)
                self._at_projet_change()

    def _at_choisir(self):
        f, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Projet à imprimer", os.path.dirname(
                self.editAtProjet.text() or str(reglage("thconfig", ""))),
            "Configuration Therion (*.thconfig thconfig thconfig.*);;Tous (*)")
        if f:
            self.at_ouvrir(f)

    def at_ouvrir(self, chemin):
        self.editAtProjet.setText(os.path.normpath(chemin))
        self._at_projet_change()

    def _at_projet_change(self):
        """Un autre projet : on oublie les textes, ou on reprend les siens."""
        chemin = self.editAtProjet.text().strip()
        if chemin == self._at_lu:
            return
        self._at_lu = chemin
        self._at_carte = None
        self.grpAtSuite.hide()
        r = dict(pages.DEFAUTS)
        connus = pages.lire_reglages(os.path.join(
            os.path.dirname(chemin), "Outputs")) if chemin else {}
        r.update(connus)
        self._at_connus = bool(connus)
        self._at_planches = r["planches"]
        self.editAtTitre.setText(r["titre"])
        self.editAtLieu.setText(r["lieu"])
        self.editAtCredit.setText(r["credit"])
        self.editAtAuteurs.setPlainText(r["auteurs"])
        self.editAtNote.setText(r["note"])
        self.editAtEcarts.setPlainText(r["ecarts"])
        for combo, k in zip(self._at_formats, (
                "plan_format", "coupe_format", "double_format",
                "atlas_format")):
            self._at_format(combo, r[k])
        for combo, k in ((self.comboAtPlanEchelle, "plan_echelle"),
                         (self.comboAtCoupeEchelle, "coupe_echelle"),
                         (self.comboAtDoubleEchelle, "double_echelle"),
                         (self.comboAtAtlasEchelle, "atlas_echelle"),
                         (self.comboAtCouleurs, "couleurs")):
            combo.setCurrentIndex(max(0, combo.findData(r[k])))
        p = r["coupe_projection"]
        self._at_coupes([], "")
        if p:                          # le choix d'avant, en attendant de lire
            self.comboAtCoupeQuoi.addItem(lecture.nom_projection(p), p)
            self.comboAtCoupeQuoi.setCurrentIndex(1)
            self.comboAtCoupeQuoi.show()
        for case, k in ((self.chkAtPlan, "plan"), (self.chkAtAtlas, "atlas"),
                        (self.chkAtCoupe, "coupe"),
                        (self.chkAtDouble, "double"),
                        (self.chkAtGarder, "garder")):
            case.setChecked(bool(r[k]))
        if r["police"]:
            self._at_police(r["police"])
        self.chkAtGarder.setVisible(bool(self._at_planches))
        self.labAtBilan.setText(
            "Réglages du dernier atlas repris. « Lire » vérifie les chiffres."
            if connus else "« Lire » remplit le titre et les auteurs depuis "
            "le projet.")

    # ── la taille de la feuille ─────────────────────────────────────
    @staticmethod
    def _at_format(combo, nom):
        """Choisit un format ; une taille à soi entre dans la liste."""
        i = combo.findData(nom)
        if i < 0 and dimensions(nom):
            i = combo.count() - 1              # « Personnalisée… » reste au bout
            combo.insertItem(i, libelle(nom), nom)
        combo.setCurrentIndex(max(0, i))
        combo.setProperty("avant", combo.currentData())

    def _at_format_choisi(self, combo):
        avant = combo.property("avant")
        if combo.currentData() != PERSO:
            combo.setProperty("avant", combo.currentData())
            return
        nom = self._at_demander_taille(dimensions(avant) or FORMATS["A3"])
        self._at_format(combo, nom or avant)

    def _at_demander_taille(self, depart):
        """« 700x500 », ou None si l'on renonce."""
        d = QtWidgets.QDialog(self)
        d.setWindowTitle("Taille de la feuille")
        f = QtWidgets.QFormLayout(d)
        cases = []
        for texte, v in zip(("Largeur :", "Hauteur :"), depart):
            s = QtWidgets.QSpinBox()
            s.setRange(COTE_MIN, COTE_MAX)
            s.setSuffix(" mm")
            s.setValue(v)
            f.addRow(texte, s)
            cases.append(s)
        f.addRow(_aide("La feuille sort dans ce sens, sans être tournée. Pour "
                       "un traceur, mettez la largeur du rouleau."))
        B = QtWidgets.QDialogButtonBox.StandardButton
        b = QtWidgets.QDialogButtonBox(B.Ok | B.Cancel)
        b.accepted.connect(d.accept)
        b.rejected.connect(d.reject)
        f.addRow(b)
        if d.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return None
        return "%dx%d" % tuple(s.value() for s in cases)

    def _at_police(self, nom):
        i = self.comboAtPolice.findText(nom)
        if i >= 0:
            self.comboAtPolice.setCurrentIndex(i)

    def _at_mnts(self):
        """La liste des MNT du projet QGIS, sans perdre le choix."""
        combo = getattr(self, "comboAtMnt", None)
        if combo is None:                      # la fenêtre se construit encore
            return
        choix = combo.currentData()
        combo.clear()
        combo.addItem("Aucun", "")
        for c in QgsProject.instance().mapLayers().values():
            if peut_etre_mnt(c) and c.dataProvider() is not None \
                    and c.providerType() == "gdal":
                combo.addItem(c.name(), c.id())
        combo.setCurrentIndex(max(0, combo.findData(choix or "")))

    def _at_deviner_mnt(self, carte):
        """Le MNT le plus fin parmi ceux qui couvrent toute la cavité."""
        if self._at_mnt_choisi or not carte.epsg:
            return
        e = QgsRectangle(*carte.emprise())
        la = QgsCoordinateReferenceSystem.fromEpsgId(carte.epsg)
        trouves = []
        for i in range(1, self.comboAtMnt.count()):
            c = QgsProject.instance().mapLayer(self.comboAtMnt.itemData(i))
            try:
                ici = QgsCoordinateTransform(
                    la, c.crs(), QgsProject.instance()).transformBoundingBox(e)
            except Exception:
                continue
            if c.extent().contains(ici):
                trouves.append((c.rasterUnitsPerPixelX(), i))
        if trouves:
            self.comboAtMnt.setCurrentIndex(min(trouves)[1])

    # ── le travail ──────────────────────────────────────────────────
    def _at_lancer(self, reglages, mnt, fini):
        self._at_projet_change()
        chemin = self.editAtProjet.text().strip()
        if not os.path.isfile(chemin):
            QtWidgets.QMessageBox.warning(
                self, "Atlas PDF", "Choisissez d'abord le thconfig de la "
                "cavité.")
            return
        exe = self._th_executable()
        if not exe:
            return
        try:
            config = tc.Thconfig.lire(chemin)
        except OSError as e:
            QtWidgets.QMessageBox.warning(self, "Atlas PDF", str(e))
            return
        retenir("atlas_projet", chemin)
        self.textLogAtlas.clear()
        self.grpAtSuite.hide()
        self.btnAtLire.setEnabled(False)
        self.btnRunAtlas.setText("Arrêter")
        self.progressAtlas.setRange(0, 0)
        self.progressAtlas.show()
        t = self._at_travail = _Impression(config, exe, reglages, mnt, self)
        t.dire.connect(self.textLogAtlas.append)
        t.avance.connect(self._at_avance)

        def terminer():
            self._at_travail = None
            self.btnAtLire.setEnabled(True)
            self.btnRunAtlas.setEnabled(True)
            self.btnRunAtlas.setText("Créer les PDF")
            self.progressAtlas.setRange(0, 1)
            self.progressAtlas.setValue(0)
            self.progressAtlas.hide()
            if t.carte is not None:
                self._at_montrer_carte(t.carte)
                self._at_coupes(t.projections)
            if t.arrete:
                self.textLogAtlas.append("Arrêté.")
            elif t.erreur:
                self.textLogAtlas.append("❌ " + t.erreur)
                QtWidgets.QMessageBox.warning(self, "Atlas PDF", t.erreur)
            else:
                fini(t)
        t.finished.connect(terminer)
        t.start()

    def _at_avance(self, i, n):
        self.progressAtlas.setRange(0, max(1, n))
        self.progressAtlas.setValue(i)
        self.progressAtlas.show()

    def _at_lire(self):
        if self._at_travail is None:
            self._at_lancer(None, None, lambda t: self.textLogAtlas.append(
                "Projet lu."))

    def _at_coupes(self, projections, choix=None):
        """Les coupes dessinées ; la liste ne sert que s'il y en a plusieurs."""
        combo = self.comboAtCoupeQuoi
        choix = combo.currentData() if choix is None else choix
        combo.clear()
        combo.addItem(AUTO, "")
        for p, n in projections:
            combo.addItem("%s, %d dessin%s" % (
                lecture.nom_projection(p).replace("coupe ", ""), n,
                "s" if n > 1 else ""), p)
        combo.setCurrentIndex(max(0, combo.findData(choix or "")))
        combo.setVisible(len(projections) > 1)

    def _at_montrer_carte(self, c):
        premiere = self._at_carte is None and not self._at_connus
        self._at_carte = c
        if premiere:
            if not self.editAtTitre.text().strip():
                self.editAtTitre.setText(c.titre)
            if not self.editAtAuteurs.toPlainText().strip():
                self.editAtAuteurs.setPlainText(c.auteurs)
        self._at_deviner_mnt(c)
        n = sum(1 for s in c.scraps.values() if s["anneaux"])
        t = "<b>%s</b>, dénivelé %s, %d cavité%s, %d dessin%s." % (
            pages.metres(c.longueur), pages.metres(c.zmax - c.zmin),
            len(c.cavites), "s" if len(c.cavites) > 1 else "", n,
            "s" if n > 1 else "")
        if not n:
            t += "<br>⚠ Aucun dessin en plan : seul le cheminement sera tracé."
        for a in c.avertissements:
            t += "<br>⚠ " + a
        self.labAtBilan.setText(t)

    def _at_reglages(self):
        lu = self._at_carte is not None or self._at_connus
        auteurs = self.editAtAuteurs.toPlainText()
        return dict(
            titre=self.editAtTitre.text(), lieu=self.editAtLieu.text(),
            credit=self.editAtCredit.text(),
            auteurs=auteurs if lu or auteurs.strip() else None,
            police=self.comboAtPolice.currentText(),
            couleurs=self.comboAtCouleurs.currentData(),
            plan=self.chkAtPlan.isChecked(),
            plan_format=self.comboAtPlanFormat.currentData(),
            plan_echelle=self.comboAtPlanEchelle.currentData(),
            note=self.editAtNote.text(),
            ecarts=self.editAtEcarts.toPlainText(),
            coupe=self.chkAtCoupe.isChecked(),
            coupe_projection=self.comboAtCoupeQuoi.currentData() or "",
            coupe_format=self.comboAtCoupeFormat.currentData(),
            coupe_echelle=self.comboAtCoupeEchelle.currentData(),
            double=self.chkAtDouble.isChecked(),
            double_format=self.comboAtDoubleFormat.currentData(),
            double_echelle=self.comboAtDoubleEchelle.currentData(),
            atlas=self.chkAtAtlas.isChecked(),
            atlas_format=self.comboAtAtlasFormat.currentData(),
            atlas_echelle=self.comboAtAtlasEchelle.currentData(),
            garder=self.chkAtGarder.isChecked(), planches=self._at_planches)

    def _at_creer(self):
        if self._at_travail is not None:
            self._at_travail.stop = True
            self.btnRunAtlas.setEnabled(False)
            self.textLogAtlas.append("Arrêt demandé…")
            return
        self._at_projet_change()
        r = self._at_reglages()
        if not any(r[q] for q in ("plan", "coupe", "double", "atlas")):
            QtWidgets.QMessageBox.warning(
                self, "Atlas PDF", "Cochez le plan, la coupe ou l'atlas.")
            return
        couche = QgsProject.instance().mapLayer(
            self.comboAtMnt.currentData() or "")
        self._at_lancer(r, couche.source() if couche is not None else None,
                        self._at_fini)

    def _at_fini(self, t):
        R = self._at_resultat = t.resultat
        L = []
        if "plan" in R:
            L.append("Plan au 1/%d sur une feuille %s." % (
                R["plan"]["echelle"], libelle(R["plan"]["format"])))
        if "coupe" in R:
            L.append("%s au 1/%d sur une feuille %s." % (
                R["coupe"]["quoi"].capitalize(), R["coupe"]["echelle"],
                libelle(R["coupe"]["format"])))
        if "double" in R:
            q = R["double"]
            L.append("Plan et coupe au 1/%d sur une feuille %s, %s." % (
                q["echelle"], libelle(q["format"]),
                "en largeur" if q["paysage"] else "en hauteur"))
        if not {"coupe", "double"} & set(R) and (
                self.chkAtCoupe.isChecked() or self.chkAtDouble.isChecked()):
            L.append("Pas de coupe : aucun dessin en coupe.")
        if "atlas" in R:
            q = R["atlas"]
            L.append("Atlas au 1/%d : %d pages, dont %d planche%s." % (
                q["echelle"], q["pages"], q["planches"],
                "s" if q["planches"] > 1 else ""))
            if q["ajoutees"]:
                L.append("%d planche(s) ajoutée(s) à la fin pour les "
                         "nouvelles galeries." % q["ajoutees"])
            self._at_planches = pages.lire_reglages(
                R["dossier"]).get("planches")
            self.chkAtGarder.setVisible(True)
        if R["perdues"]:
            L.append("%d nom(s) sans place : la liste est dans le journal."
                     % len(R["perdues"]))
        self._at_connus = True
        self.labAtSuite.setText(" ".join(L))
        self.btnAtVoirPlan.setVisible("plan" in R)
        self.btnAtVoirCoupe.setVisible("coupe" in R)
        self.btnAtVoirDouble.setVisible("double" in R)
        self.btnAtVoirAtlas.setVisible("atlas" in R)
        self._rs_devoiler(self.grpAtSuite)
        self.textLogAtlas.append("Terminé, dans %s." % R["dossier"])
        self.annoncer(" ".join(L[:2]))
