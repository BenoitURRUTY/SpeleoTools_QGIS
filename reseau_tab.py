# -*- coding: utf-8 -*-
"""SpeleoTools — page « Réunir ou compléter ».

Deux travaux voisins, une question en haut : faire un projet de plusieurs relevés,
ou ajouter un relevé récent à un projet qui existe.

Le travail est dans `conversion/reseau.py`. Ici : choisir les fichiers, voir ce
qui est commun ou contradictoire avant d'écrire, puis ouvrir le résultat.
"""
import os

from qgis.PyQt import QtCore, QtGui, QtWidgets
from qgis.PyQt.QtCore import Qt

from . import conversion as cv
from .conversion import reseau
from .conversion.modele import Releve
from .conversion_tab import version_plugin
from .interface import reglage, retenir
from .speleo_compat import alignement


class _Tache(QtCore.QThread):
    """Une fonction hors de la fenêtre ; `resultat` ou `erreur` à la fin."""

    dire = QtCore.pyqtSignal(str)

    def __init__(self, fonction, parent=None):
        super().__init__(parent)
        self.fonction = fonction
        self.resultat, self.erreur = None, ""

    def run(self):
        try:
            self.resultat = self.fonction(self.dire.emit)
        except (cv.ErreurFormat, OSError) as e:
            self.erreur = str(e)
        except Exception as e:
            # une erreur prévue porte son message ; les autres disent leur nom
            self.erreur = str(e) if getattr(e, "claire", False) else \
                "%s : %s" % (type(e).__name__, e)


def _ouvrir(chemin, dessins):
    """Lit un fichier ; les dessins ne concernent que TopoCalc'R."""
    f = cv.reconnaitre(chemin)
    return cv.ouvrir(chemin, **(dict(dessins=dessins)
                                if f.cle == "topocalcr" else {}))


def _nombre(n, sing, plur):
    return "%d %s" % (n, sing if n < 2 else plur)


def _metres(x):
    return ("%.1f m" % x).replace(".", ",")


def _groupe(titre):
    g = QtWidgets.QGroupBox(titre)
    return g, QtWidgets.QVBoxLayout(g)


def _bouton(texte, action, aide=""):
    b = QtWidgets.QPushButton(texte)
    b.setProperty("role", "etape")
    b.setToolTip(aide)
    b.clicked.connect(lambda *_: action())
    return b


def _aide(texte):
    q = QtWidgets.QLabel(texte)
    q.setWordWrap(True)
    q.setProperty("role", "aide")
    return q


def _ligne(*quoi):
    """Côte à côte ; les champs prennent la place, sinon elle reste à droite."""
    h = QtWidgets.QHBoxLayout()
    champs = False
    for w in quoi:
        champ = isinstance(w, QtWidgets.QLineEdit)
        champs |= champ
        h.addWidget(w, int(champ))
    if not champs:
        h.addStretch(1)
    return h


def _texte():
    q = QtWidgets.QLabel()
    q.setWordWrap(True)
    q.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return q


class ReseauMixin:
    """Ajoute la page « Réunir ou compléter »."""

    def _rs_init(self):
        self._rs_travail = None
        self._ru_fichiers, self._ru_resultat = [], None
        self._mj_synthese, self._mj_resultat = None, None
        page = self.tabReunir = QtWidgets.QWidget()
        page.setObjectName("tabReunir")
        v = QtWidgets.QVBoxLayout(page)
        g, d = _groupe("Que voulez-vous faire ?")
        self.radioRuReunir = QtWidgets.QRadioButton(
            "Réunir plusieurs relevés dans un nouveau projet")
        self.radioRuCompleter = QtWidgets.QRadioButton(
            "Compléter un projet Therion avec un relevé plus récent")
        for b in (self.radioRuReunir, self.radioRuCompleter):
            d.addWidget(b)
        v.addWidget(g)
        # un seul journal, une seule barre : un travail à la fois
        self.progressReunir = QtWidgets.QProgressBar()
        self.textLogReunir = QtWidgets.QTextEdit()
        self._ru_page()
        self._mj_page()
        for p in (self.panneauReunir, self.panneauCompleter):
            p.layout().setContentsMargins(0, 0, 0, 0)
            v.addWidget(p)
        self.radioRuCompleter.toggled.connect(self._ru_montrer)
        (self.radioRuCompleter if reglage("reunir", "") == "completer"
         else self.radioRuReunir).setChecked(True)
        self._ru_montrer()

    def _ru_montrer(self, *_):
        completer = self.radioRuCompleter.isChecked()
        self.panneauReunir.setVisible(not completer)
        self.btnRunReunir.setVisible(not completer)
        self.panneauCompleter.setVisible(completer)
        self.btnRunMiseAJour.setVisible(completer)
        retenir("reunir", "completer" if completer else "reunir")

    def _rs_lancer(self, fonction, fini, boutons, journal, barre):
        """Lance une tâche ; `fini(resultat)` seulement si elle aboutit."""
        if self._rs_travail is not None:
            return
        etats = [(b, b.isEnabled()) for b in boutons]
        for b in boutons:
            b.setEnabled(False)
        barre.setRange(0, 0)
        t = self._rs_travail = _Tache(fonction, self)
        t.dire.connect(journal.append)

        def terminer():
            self._rs_travail = None
            barre.setRange(0, 1)
            barre.setValue(0)
            for b, e in etats:
                b.setEnabled(e)
            if t.erreur:
                journal.append("❌ " + t.erreur)
                QtWidgets.QMessageBox.warning(self, "SpeleoTools", t.erreur)
            else:
                fini(t.resultat)
        t.finished.connect(terminer)
        t.start()

    @staticmethod
    def _rs_devoiler(groupe):
        """Montre un résultat, en faisant défiler la page jusqu'à lui."""
        groupe.show()
        p = groupe.parent()
        while p is not None and not isinstance(p, QtWidgets.QScrollArea):
            p = p.parent()
        if p is not None:
            QtCore.QTimer.singleShot(
                0, lambda: p.ensureWidgetVisible(groupe, 0, 12))

    @staticmethod
    def _rs_montrer(chemin):
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(chemin))

    @staticmethod
    def _rs_points(r, n=5):
        """Les premiers points à vérifier, en HTML."""
        t = "".join("<br>⚠ " + a.replace("<", "&lt;")
                    for a in r.avertissements[:n])
        if len(r.avertissements) > n:
            t += "<br>… et %d autres, dans le compte rendu." % (
                len(r.avertissements) - n)
        return t

    # ── Réunir des topos ────────────────────────────────────────────
    def _ru_page(self):
        page = self.panneauReunir = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(page)
        g, d = _groupe("Les relevés, du plus sûr au moins sûr")
        d.addWidget(_aide(
            "En cas de désaccord, le relevé le plus haut dans la liste "
            "l'emporte. Rien n'est effacé : la mesure écartée reste en "
            "commentaire."))
        t = self.tableRu = QtWidgets.QTableWidget(0, 6)
        t.setHorizontalHeaderLabels(["Fichier", "Logiciel", "Visées",
                                     "Gardées", "Communes", "Contredites"])
        t.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        t.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        t.setMinimumHeight(128)
        t.horizontalHeader().setSectionResizeMode(
            0, QtWidgets.QHeaderView.ResizeMode.Stretch)
        for j, w in ((1, 96), (2, 58), (3, 64), (4, 76), (5, 82)):
            t.setColumnWidth(j, w)
        t.verticalHeader().setDefaultSectionSize(24)
        d.addWidget(t)
        h = QtWidgets.QHBoxLayout()
        self.btnRuAjouter = _bouton("Ajouter…", self._ru_ajouter)
        self.btnRuRetirer = _bouton("Retirer", self._ru_retirer)
        self.btnRuMonter = _bouton("Monter", lambda: self._ru_deplacer(-1))
        self.btnRuDescendre = _bouton("Descendre",
                                      lambda: self._ru_deplacer(1))
        self.btnRuComparer = _bouton(
            "Comparer", self._ru_comparer, "Montre ce qui est commun ou "
            "contradictoire, sans rien écrire.")
        for b in (self.btnRuAjouter, self.btnRuRetirer, self.btnRuMonter,
                  self.btnRuDescendre):
            h.addWidget(b)
        h.addStretch(1)
        h.addWidget(self.btnRuComparer)
        d.addLayout(h)
        self.labRuBilan = _texte()
        d.addWidget(self.labRuBilan)
        v.addWidget(g)

        g = QtWidgets.QGroupBox("Le projet Therion à créer")
        f = QtWidgets.QFormLayout(g)
        h = QtWidgets.QHBoxLayout()
        self.editRuDossier = QtWidgets.QLineEdit(str(reglage(
            "conversion_dossier", "") or ""))
        h.addWidget(self.editRuDossier, 1)
        h.addWidget(_bouton("Choisir…", self._ru_dossier))
        f.addRow("Créer dans :", h)
        self.editRuNom = QtWidgets.QLineEdit()
        f.addRow("Nom du dossier :", self.editRuNom)
        self.chkRuJonctions = QtWidgets.QCheckBox(
            "Relier les stations de même nom à moins d'un mètre")
        self.chkRuJonctions.setChecked(True)
        self.chkRuJonctions.setToolTip(
            "Il faut des coordonnées dans les deux relevés. Les autres "
            "jonctions possibles sont proposées dans le compte rendu.")
        self.chkRuUneFois = QtWidgets.QCheckBox(
            "Ne compter qu'une fois les galeries levées deux fois")
        self.chkRuUneFois.setToolTip(
            "Deux levés différents d'une même galerie restent tous les deux, "
            "mais le second sort du développement (flags duplicate).")
        self.chkRuDessins = QtWidgets.QCheckBox(
            "Convertir aussi les dessins en plan de TopoCalc'R")
        self.chkRuDessins.setChecked(True)
        for c in (self.chkRuJonctions, self.chkRuUneFois, self.chkRuDessins):
            f.addRow("", c)
        v.addWidget(g)

        self.grpRuSuite, d = _groupe("C'est réuni")
        self.labRuSuite = _texte()
        d.addWidget(self.labRuSuite)
        h = QtWidgets.QHBoxLayout()
        R = lambda k: lambda: self._rs_montrer(
            self._ru_resultat["rapport"] if k == "rapport" else
            os.path.join(self._ru_resultat["dossier"], k))
        h.addWidget(_bouton("Compiler dans QGIS…", self._ru_vers_therion))
        h.addWidget(_bouton("Compte rendu", R("rapport")))
        h.addWidget(_bouton(
            "Origine des visées", R("PROVENANCE.csv"), "Un tableau : pour "
            "chaque visée, sa source et ce qu'elle est devenue."))
        h.addWidget(_bouton("Ouvrir le dossier", R("")))
        h.addStretch(1)
        d.addLayout(h)
        v.addWidget(self.grpRuSuite)
        self.grpRuSuite.hide()
        self.btnRunReunir = QtWidgets.QPushButton("Réunir")
        self.btnRunReunir.clicked.connect(lambda *_: self._ru_reunir())
        self._ru_actualiser()

    def ru_ouvrir(self, fichiers):
        """Ajoute des fichiers à la liste."""
        refus = []
        for f in fichiers:
            f = os.path.normpath(f)
            if f in [q[0] for q in self._ru_fichiers]:
                continue
            try:
                self._ru_fichiers.append((f, cv.reconnaitre(f).nom))
            except (cv.ErreurFormat, OSError) as e:
                refus.append("%s : %s" % (os.path.basename(f), e))
        if fichiers and not self.editRuDossier.text():
            self.editRuDossier.setText(os.path.dirname(fichiers[0]))
        if self._ru_fichiers and not self.editRuNom.text():
            self.editRuNom.setText("Synthese")
        self._ru_actualiser()
        if refus:
            self.labRuBilan.setText("⚠ " + "<br>⚠ ".join(refus))

    def _ru_actualiser(self, chiffres=None):
        t = self.tableRu
        t.setRowCount(len(self._ru_fichiers))
        for i, (f, nom) in enumerate(self._ru_fichiers):
            c = chiffres[i] if chiffres else None
            L = [os.path.basename(f), nom] + ([
                str(c[k]) for k in ("visees", "gardees", "communes",
                                    "contredites")] if c else [""] * 4)
            for j, x in enumerate(L):
                q = QtWidgets.QTableWidgetItem(x)
                q.setToolTip(f)
                if j > 1:
                    q.setTextAlignment(alignement(
                        Qt.AlignmentFlag.AlignRight
                        | Qt.AlignmentFlag.AlignVCenter))
                t.setItem(i, j, q)
        n = len(self._ru_fichiers)
        for b in (self.btnRuRetirer, self.btnRuMonter, self.btnRuDescendre):
            b.setEnabled(n > 0)
        for b in (self.btnRuComparer, self.btnRunReunir):
            b.setEnabled(n > 1)
        if not chiffres:
            self.labRuBilan.setText(
                "" if n > 1 else "Ajoutez au moins deux relevés. Ils peuvent "
                "venir de logiciels différents, ou d'un projet Therion.")
            self.grpRuSuite.hide()

    def _ru_ajouter(self):
        f, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self, "Relevés à réunir", str(reglage(
                "conversion_source", "") or os.path.expanduser("~")),
            cv.filtre_fichiers())
        if f:
            retenir("conversion_source", os.path.dirname(f[0]))
            self.ru_ouvrir(f)

    def _ru_retirer(self):
        for i in sorted({q.row() for q in self.tableRu.selectedIndexes()},
                        reverse=True):
            del self._ru_fichiers[i]
        self._ru_actualiser()

    def _ru_deplacer(self, pas):
        i = self.tableRu.currentRow()
        L = self._ru_fichiers
        if not 0 <= i < len(L) or not 0 <= i + pas < len(L):
            return
        L[i], L[i + pas] = L[i + pas], L[i]
        self._ru_actualiser()
        self.tableRu.selectRow(i + pas)

    def _ru_dossier(self):
        d = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Dossier de vos topographies",
            self.editRuDossier.text() or os.path.expanduser("~"))
        if d:
            self.editRuDossier.setText(d)

    def _ru_travail(self, dossier):
        """La tâche : lire, réunir, et écrire si un dossier est donné."""
        fichiers = [q[0] for q in self._ru_fichiers]
        nom = self.editRuNom.text().strip() or "Synthese"
        dessins = self.chkRuDessins.isChecked() and dossier is not None
        relier = self.chkRuJonctions.isChecked()
        une_fois = self.chkRuUneFois.isChecked()

        def travail(dire):
            R = []
            for f in fichiers:
                dire("Lecture de %s…" % os.path.basename(f))
                try:
                    R.append(_ouvrir(f, dessins))
                except cv.ErreurFormat as e:
                    raise cv.ErreurFormat("%s : %s" % (
                        os.path.basename(f), e))
            dire("Comparaison des visées…")
            r = reseau.reunir(R, None, relier, une_fois)
            b = None
            if dossier is not None:
                dire("Écriture du projet…")
                b = cv.convertir(r, dossier, nom, version_plugin(), dessins)
            return r, b
        return travail

    def _ru_boutons(self):
        return [self.btnRuAjouter, self.btnRuRetirer, self.btnRuMonter,
                self.btnRuDescendre, self.btnRuComparer, self.btnRunReunir]

    def _ru_comparer(self):
        self.textLogReunir.clear()
        self._rs_lancer(self._ru_travail(None), self._ru_compare,
                        self._ru_boutons(), self.textLogReunir,
                        self.progressReunir)

    def _ru_compare(self, resultat):
        r, b = resultat
        C = r.synthese.chiffres()
        self._ru_actualiser(C)
        t = "<b>%s, %s</b>" % (
            _nombre(sum(c["gardees"] for c in C), "visée", "visées"),
            _metres(sum(c["longueur"] for c in C)))
        self.labRuBilan.setText(t + self._rs_points(r))
        for a in r.avertissements:
            self.textLogReunir.append("⚠ " + a)
        for a in r.infos:
            self.textLogReunir.append(a)
        return b

    def _ru_reunir(self):
        dossier = self.editRuDossier.text().strip()
        if not os.path.isdir(dossier):
            QtWidgets.QMessageBox.warning(
                self, "Réunir ou compléter",
                "Choisissez le dossier où créer le projet Therion.")
            return
        retenir("conversion_dossier", dossier)
        self.textLogReunir.clear()
        self.grpRuSuite.hide()

        def fini(resultat):
            b = self._ru_resultat = self._ru_compare(resultat)
            t = "Projet créé dans %s." % b["dossier"]
            n = len(resultat[0].avertissements)
            if n:
                t += " %s à vérifier : lisez le compte rendu." % _nombre(
                    n, "point", "points")
            self.labRuSuite.setText(t)
            self._rs_devoiler(self.grpRuSuite)
            self.annoncer(t)
        self._rs_lancer(self._ru_travail(dossier), fini, self._ru_boutons(),
                        self.textLogReunir, self.progressReunir)

    def _ru_vers_therion(self):
        if self._th_abandonner() and self._th_ouvrir(
                self._ru_resultat["thconfig"]):
            self.ouvrir_page("pageTherion")
            self._th_dire("Réseau réuni. Étape suivante : Compiler.")

    # ── Mettre à jour un projet ─────────────────────────────────────
    def _mj_page(self):
        page = self.panneauCompleter = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(page)
        g = QtWidgets.QGroupBox("Le projet et le relevé")
        f = QtWidgets.QFormLayout(g)

        def ligne(action, aide):
            h = QtWidgets.QHBoxLayout()
            e = QtWidgets.QLineEdit()
            e.setPlaceholderText(aide)
            e.textChanged.connect(self._mj_change)
            h.addWidget(e, 1)
            h.addWidget(_bouton("Choisir…", action))
            return e, h
        self.editMjProjet, h = ligne(
            self._mj_projet, "Le .thconfig ou le .th principal")
        f.addRow("Projet Therion :", h)
        self.editMjFichier, h = ligne(
            self._mj_fichier, "Un .cav, .tro, .zip… plus récent")
        f.addRow("Nouveau relevé :", h)
        v.addWidget(g)
        g, d = _groupe("Ce qui change")
        self.labMjBilan = _texte()
        d.addWidget(self.labMjBilan)
        h = QtWidgets.QHBoxLayout()
        self.btnMjComparer = _bouton(
            "Comparer", self._mj_comparer, "Cherche ce qui manque au projet, "
            "sans rien écrire.")
        h.addWidget(self.btnMjComparer)
        h.addStretch(1)
        d.addLayout(h)
        self.chkMjDessins = QtWidgets.QCheckBox(
            "Ajouter le dessin des nouvelles galeries (TopoCalc'R)")
        self.chkMjDessins.setChecked(True)
        self.chkMjAppeler = QtWidgets.QCheckBox(
            "Appeler les ajouts depuis le projet (une ligne « input »)")
        self.chkMjAppeler.setChecked(True)
        self.chkMjAppeler.setToolTip(
            "La ligne est ajoutée avant le dernier endsurvey du .th "
            "principal, copié d'abord en .bak. Sinon, elle est donnée dans le "
            "compte rendu.")
        d.addWidget(self.chkMjDessins)
        d.addWidget(self.chkMjAppeler)
        v.addWidget(g)
        self.grpMjSuite, d = _groupe("C'est ajouté")
        self.labMjSuite = _texte()
        d.addWidget(self.labMjSuite)
        h = QtWidgets.QHBoxLayout()
        R = lambda k: lambda: self._rs_montrer(self._mj_resultat[k])
        self.btnMjTherion = _bouton("Compiler dans QGIS…",
                                    self._mj_vers_therion)
        h.addWidget(self.btnMjTherion)
        h.addWidget(_bouton("Compte rendu", R("rapport")))
        h.addWidget(_bouton("Ouvrir le dossier", R("dossier")))
        h.addStretch(1)
        d.addLayout(h)
        v.addWidget(self.grpMjSuite)
        self.grpMjSuite.hide()
        v.addWidget(_aide(
            "Vos fichiers ne sont pas réécrits : les visées nouvelles vont "
            "dans un dossier Ajouts, à côté du projet. Une mesure corrigée "
            "dans le nouveau relevé est signalée, jamais changée d'office."))
        self.btnRunMiseAJour = QtWidgets.QPushButton("Ajouter au projet")
        self.btnRunMiseAJour.clicked.connect(lambda *_: self._mj_ajouter())
        self._mj_change()

    def _mj_change(self, *_):
        self._mj_synthese = None
        a, b = (os.path.isfile(e.text().strip().strip('"')) for e in (
            self.editMjProjet, self.editMjFichier)) if hasattr(
                self, "editMjFichier") else (False, False)
        if hasattr(self, "btnMjComparer"):
            self.btnMjComparer.setEnabled(a and b)
            self.labMjBilan.setText(
                "Cliquez sur Comparer." if a and b else
                "Choisissez le projet et le relevé.")
            self.grpMjSuite.hide()
        if hasattr(self, "btnRunMiseAJour"):
            self.btnRunMiseAJour.setEnabled(False)

    def _mj_projet(self):
        f, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Projet Therion", self.editMjProjet.text() or str(reglage(
                "conversion_dossier", "") or os.path.expanduser("~")),
            "Projet Therion (*.thconfig *.th)")
        if f:
            self.editMjProjet.setText(f)

    def _mj_fichier(self):
        f, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Relevé plus récent", self.editMjFichier.text() or str(
                reglage("conversion_source", "") or os.path.expanduser("~")),
            cv.filtre_fichiers())
        if f:
            retenir("conversion_source", os.path.dirname(f))
            self.editMjFichier.setText(f)

    def _mj_boutons(self):
        return [self.btnMjComparer, self.btnRunMiseAJour]

    def _mj_comparer(self):
        p, f = (e.text().strip().strip('"') for e in (
            self.editMjProjet, self.editMjFichier))
        self.textLogReunir.clear()
        self.grpMjSuite.hide()

        def travail(dire):
            if cv.reconnaitre(p).cle != "therion":
                raise cv.ErreurFormat("le projet doit être un .thconfig ou un "
                                      ".th.")
            dire("Lecture du projet…")
            a = cv.ouvrir(p)
            dire("Lecture de %s…" % os.path.basename(f))
            b = _ouvrir(f, True)
            dire("Comparaison des visées…")
            return reseau.comparer_projet(a, b)
        self._rs_lancer(travail, self._mj_compare, self._mj_boutons(),
                        self.textLogReunir, self.progressReunir)

    def _mj_compare(self, S):
        self._mj_synthese = S
        c = S.chiffres()[1]
        r = Releve("", "")
        S.raconter(r)
        if c["gardees"]:
            t = "<b>%s, %s</b> à ajouter. %d déjà dans le projet." % (
                _nombre(c["gardees"], "visée nouvelle", "visées nouvelles"),
                _metres(c["longueur"]), c["communes"])
        else:
            t = ("<b>Rien à ajouter</b> : les %d visées de ce relevé sont "
                 "déjà dans le projet." % (c["visees"]))
        if not c["communes"]:
            t += ("<br>⚠ Aucune visée commune avec le projet. Est-ce bien la "
                  "même cavité ?")
        self.labMjBilan.setText(t + self._rs_points(r))
        for a in r.avertissements:
            self.textLogReunir.append("⚠ " + a)
        for a in r.infos:
            self.textLogReunir.append(a)
        self.btnRunMiseAJour.setEnabled(c["gardees"] > 0)

    def _mj_ajouter(self):
        S = self._mj_synthese
        if S is None:
            return
        dessins = self.chkMjDessins.isChecked()
        appeler = self.chkMjAppeler.isChecked()

        def travail(dire):
            dire("Écriture des ajouts…")
            return reseau.mettre_a_jour(S, None, version_plugin(), dessins,
                                        appeler)

        def fini(b):
            self._mj_resultat = b
            t = "%s dans %s." % (
                _nombre(b["visees"], "visée ajoutée", "visées ajoutées"),
                b["dossier"])
            t += " Une ligne « input » a été ajoutée à %s, copié d'abord en " \
                "%s." % (os.path.basename(b["principal"]), os.path.basename(
                    b["sauvegarde"])) if b["sauvegarde"] else \
                "<br>Ligne à ajouter à %s :<br><code>%s</code>" % (
                    os.path.basename(b["principal"]), b["ligne"])
            self.labMjSuite.setText(t)
            self.btnMjTherion.setVisible(self.editMjProjet.text().lower()
                                         .strip().endswith("config"))
            self._rs_devoiler(self.grpMjSuite)
            # le projet a changé : il faudrait comparer de nouveau
            self._mj_synthese = None
            self.btnRunMiseAJour.setEnabled(False)
            self.annoncer("%s au projet." % _nombre(
                b["visees"], "visée ajoutée", "visées ajoutées"))
        self._rs_lancer(travail, fini, self._mj_boutons(),
                        self.textLogReunir, self.progressReunir)

    def _mj_vers_therion(self):
        if self._th_abandonner() and self._th_ouvrir(
                self.editMjProjet.text().strip().strip('"')):
            self.ouvrir_page("pageTherion")
            self._th_dire("Projet mis à jour. Étape suivante : Compiler.")
