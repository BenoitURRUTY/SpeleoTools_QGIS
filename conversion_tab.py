# -*- coding: utf-8 -*-
"""SpeleoTools — page « Convertir une topo ».

Fine couche d'interface autour du paquet `conversion` : choisir un ou plusieurs
fichiers, voir ce qui a été compris, écrire un dossier par fichier, en Therion ou
pour un autre logiciel.
"""
import os

from qgis.PyQt import QtCore, QtGui, QtWidgets
from qgis.PyQt.QtCore import Qt

from . import conversion as cv
from .conversion import exporter, tableur
from .interface import reglage, retenir

UNITES = {
    "unite_longueur": (("mètres", "m"), ("pieds", "ft")),
    "unite_azimut": (("degrés", "deg"), ("grades", "gr")),
    "unite_pente": (
        ("degrés, 0 à l'horizontale", "deg"),
        ("grades, 0 à l'horizontale", "gr"), ("pour cent", "pct"),
        ("degrés, 0 au zénith (Vulcain)", "zenith_deg"),
        ("grades, 0 au zénith (Vulcain)", "zenith_gr"))}


def version_plugin():
    try:
        with open(os.path.join(os.path.dirname(__file__), "metadata.txt"),
                  encoding="utf-8") as f:
            for l in f:
                if l.startswith("version="):
                    return l.split("=", 1)[1].strip()
    except OSError:                                  # pragma: no cover
        pass
    return ""


class _Travail(QtCore.QThread):
    """Lit et écrit hors de la fenêtre : un grand réseau prend une minute."""

    avance = QtCore.pyqtSignal(int, str)

    def __init__(self, taches, dossier, dessins, vers="therion",
                 antennes=True, parent=None):
        super().__init__(parent)
        self.vers, self.antennes = vers, antennes
        self.taches, self.dossier, self.dessins = taches, dossier, dessins
        self.resultats = []         # (fichier, dict ou None, message)
        self.stop = False

    def run(self):
        v = version_plugin()
        for i, (chemin, nom, options) in enumerate(self.taches):
            if self.stop:
                break
            self.avance.emit(i, os.path.basename(chemin))
            try:
                r = cv.ouvrir(chemin, **options)
                if self.vers == "therion":
                    if r.cle == "therion":
                        raise cv.ErreurFormat("c'est déjà du Therion.")
                    b = cv.convertir(r, self.dossier, nom, v, self.dessins)
                    b["avertissements"] = list(r.avertissements)
                else:
                    b = self.exporter(r, nom or cv.nom_fichier(chemin))
                self.resultats.append((chemin, b, ""))
            except (cv.ErreurFormat, OSError) as e:
                self.resultats.append((chemin, None, str(e)))
            except Exception as e:      # un fichier abîmé n'arrête pas le lot
                self.resultats.append((chemin, None, "%s : %s" % (
                    type(e).__name__, e)))


    def exporter(self, r, nom):
        dossier = os.path.join(self.dossier, nom + "_echange")
        formats = [k for k, _n, _e in exporter.FORMATS] \
            if self.vers == "tous" else [self.vers]
        bilan = cv.bilan(r)
        e = exporter.exporter(r, dossier, formats, nom, self.antennes)
        return dict(dossier=dossier, bilan=bilan, fichiers=e["fichiers"],
                    avertissements=list(r.avertissements) + e["messages"])


class ConversionMixin:
    """Ajoute la page « Convertir une topo »."""

    def _cv_init(self):
        self._cv_fichiers = []
        self._cv_releve = None
        self._cv_travail = None
        self._cv_feuilles = []
        self._cv_bloque = False
        page = self.tabConversion = QtWidgets.QWidget()
        page.setObjectName("tabConversion")
        v = QtWidgets.QVBoxLayout(page)

        def chemin(bouton, action):
            h = QtWidgets.QHBoxLayout()
            e = QtWidgets.QLineEdit()
            b = QtWidgets.QPushButton(bouton)
            b.setProperty("role", "etape")
            b.clicked.connect(action)
            h.addWidget(e, 1)
            h.addWidget(b)
            return h, e

        # ── le fichier ──────────────────────────────────────────────
        g = QtWidgets.QGroupBox("Le fichier à convertir")
        d = QtWidgets.QVBoxLayout(g)
        h, self.editCvFichier = chemin("Choisir…", self._cv_choisir)
        self.editCvFichier.setPlaceholderText(
            "Un ou plusieurs fichiers de n'importe quel logiciel")
        self.editCvFichier.editingFinished.connect(self._cv_saisi)
        d.addLayout(h)
        self.labCvApercu = QtWidgets.QLabel()
        self.labCvApercu.setWordWrap(True)
        self.labCvApercu.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        d.addWidget(self.labCvApercu)
        self.comboCvDeg = QtWidgets.QComboBox()
        for t, k in (("choisir d'après le fichier", "auto"),
                     ("degrés et minutes (12.30 = 12°30')", "minutes"),
                     ("degrés décimaux (12.30 = 12,3°)", "decimal")):
            self.comboCvDeg.addItem(t, k)
        self.comboCvDeg.setToolTip(
            "Dans Visual Topo, l'unité « Deg » veut dire degrés-minutes, mais "
            "on y trouve souvent des degrés décimaux recopiés d'un DistoX.")
        self.comboCvDeg.currentIndexChanged.connect(self._cv_lire)
        self.ligneCvDeg = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(self.ligneCvDeg)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(QtWidgets.QLabel("Angles « Deg » de Visual Topo :"))
        h.addWidget(self.comboCvDeg, 1)
        d.addWidget(self.ligneCvDeg)
        v.addWidget(g)

        v.addWidget(self._cv_groupe_colonnes())

        # ── la sortie ───────────────────────────────────────────────
        g = QtWidgets.QGroupBox("Ce qu'il faut créer")
        d = QtWidgets.QFormLayout(g)
        self.comboCvVers = QtWidgets.QComboBox()
        self.comboCvVers.addItem("Un projet Therion, prêt à compiler",
                                 "therion")
        for k, n, x in exporter.FORMATS:
            self.comboCvVers.addItem("%s (%s)" % (
                n, ".dat et .mak" if k == "compass" else x), k)
        self.comboCvVers.addItem("Survex, Compass et Visual Topo", "tous")
        self.comboCvVers.setToolTip(
            "Hors de Therion, seules les mesures partent, pas les dessins.")
        self.comboCvVers.currentIndexChanged.connect(self._cv_destination)
        d.addRow("Format :", self.comboCvVers)
        h, self.editCvDossier = chemin("Choisir…", self._cv_choisir_dossier)
        self.editCvDossier.setText(str(reglage("conversion_dossier", "")
                                       or ""))
        d.addRow("Créer dans :", h)
        self.editCvNom = QtWidgets.QLineEdit()
        d.addRow("Nom du dossier :", self.editCvNom)
        self.chkCvDessins = QtWidgets.QCheckBox(
            "Convertir aussi le dessin en plan de TopoCalc'R")
        self.chkCvDessins.setChecked(True)
        self.chkCvDessins.setToolTip(
            "Les traits deviennent des scraps .th2, à reprendre dans "
            "xtherion. Compter deux minutes pour un réseau de 50 km ; Therion "
            "met aussi plus longtemps à compiler.")
        d.addRow("", self.chkCvDessins)
        self.chkCvAntennes = QtWidgets.QCheckBox("Écrire aussi les antennes")
        self.chkCvAntennes.setChecked(True)
        self.chkCvAntennes.setToolTip(
            "Compass et Visual Topo s'alourdissent vite avec des milliers "
            "d'antennes.")
        d.addRow("", self.chkCvAntennes)
        v.addWidget(g)

        # ── après ───────────────────────────────────────────────────
        self.grpCvSuite = QtWidgets.QGroupBox("C'est converti")
        d = QtWidgets.QVBoxLayout(self.grpCvSuite)
        self.labCvSuite = QtWidgets.QLabel()
        self.labCvSuite.setWordWrap(True)
        d.addWidget(self.labCvSuite)
        h = QtWidgets.QHBoxLayout()
        self.btnCvTherion = QtWidgets.QPushButton("Compiler dans QGIS…")
        self.btnCvTherion.setToolTip(
            "Ouvre le projet dans la page « Therion dans QGIS ».")
        self.btnCvTherion.clicked.connect(self._cv_vers_therion)
        self.btnCvRapport = QtWidgets.QPushButton("Compte rendu")
        self.btnCvRapport.clicked.connect(
            lambda: self._cv_montrer(self._cv_dernier["rapport"]))
        self.btnCvOuvrir = QtWidgets.QPushButton("Ouvrir le dossier")
        self.btnCvOuvrir.clicked.connect(
            lambda: self._cv_montrer(self._cv_dernier["dossier"]))
        for b in (self.btnCvTherion, self.btnCvRapport, self.btnCvOuvrir):
            b.setProperty("role", "etape")
            h.addWidget(b)
        h.addStretch(1)
        d.addLayout(h)
        v.addWidget(self.grpCvSuite)
        self.grpCvSuite.hide()

        essayes = [f.nom for f in cv.FORMATS if f.controle == "reel"]
        doc = [f.nom for f in cv.FORMATS if f.controle != "reel"]
        note = QtWidgets.QLabel(
            "Lus et comparés à de vrais fichiers : %s.\nLus d'après leur "
            "documentation, à contrôler : %s.\nLe fichier d'origine n'est "
            "jamais modifié ; une copie va dans le dossier Source." % (
                ", ".join(essayes), ", ".join(doc)))
        note.setWordWrap(True)
        note.setProperty("role", "aide")
        v.addWidget(note)

        self.btnRunConversion = QtWidgets.QPushButton("Convertir en Therion")
        self.btnRunConversion.setEnabled(False)
        self.btnRunConversion.clicked.connect(self._cv_convertir)
        self.progressConversion = QtWidgets.QProgressBar()
        self.textLogConversion = QtWidgets.QTextEdit()
        self._cv_dernier = None
        self.ligneCvDeg.hide()
        self.grpCvColonnes.hide()
        self.chkCvDessins.hide()
        self.chkCvAntennes.hide()

    # ── colonnes d'un tableur ───────────────────────────────────────
    def _cv_groupe_colonnes(self):
        g = self.grpCvColonnes = QtWidgets.QGroupBox("Les colonnes du tableau")
        v = QtWidgets.QVBoxLayout(g)
        f = QtWidgets.QGridLayout()
        self.comboCvFeuille = QtWidgets.QComboBox()
        self.comboCvFeuille.setSizeAdjustPolicy(
            QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.comboCvFeuille.setMinimumContentsLength(12)
        self.comboCvFeuille.currentIndexChanged.connect(self._cv_feuille)
        self.spinCvPremiere = QtWidgets.QSpinBox()
        self.spinCvPremiere.setRange(1, 100000)
        self.spinCvPremiere.valueChanged.connect(self._cv_lire)
        f.addWidget(QtWidgets.QLabel("Feuille :"), 0, 0)
        f.addWidget(self.comboCvFeuille, 0, 1)
        f.addWidget(QtWidgets.QLabel("Mesures dès la ligne :"), 0, 2)
        f.addWidget(self.spinCvPremiere, 0, 3)
        self._cv_unites = {}
        for i, (k, t) in enumerate((("unite_longueur", "Longueurs :"),
                                    ("unite_azimut", "Azimuts :"),
                                    ("unite_pente", "Pentes :"))):
            c = self._cv_unites[k] = QtWidgets.QComboBox()
            for a, b in UNITES[k]:
                c.addItem(a, b)
            c.setSizeAdjustPolicy(
                QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            c.setMinimumContentsLength(12)
            c.currentIndexChanged.connect(self._cv_lire)
            f.addWidget(QtWidgets.QLabel(t), 1 + i // 2, 2 * (i % 2))
            f.addWidget(c, 1 + i // 2, 2 * (i % 2) + 1)
        self.spinCvEtal = QtWidgets.QDoubleSpinBox()
        self.spinCvEtal.setRange(0.0001, 1000)
        self.spinCvEtal.setDecimals(4)
        self.spinCvEtal.setValue(1.0)
        self.spinCvEtal.setSuffix(" cm/graduation")
        self.spinCvEtal.setToolTip(
            "Étalonnage : longueur de fil, en centimètres, pour une unité du "
            "compteur.")
        self.spinCvEtal.valueChanged.connect(self._cv_lire)
        f.addWidget(QtWidgets.QLabel("Topofil :"), 2, 2)
        f.addWidget(self.spinCvEtal, 2, 3)
        f.setColumnStretch(1, 1)
        f.setColumnStretch(3, 1)
        v.addLayout(f)
        h = QtWidgets.QHBoxLayout()
        self.chkCvAzInv = QtWidgets.QCheckBox("Azimuts visés à l'envers")
        self.chkCvPteInv = QtWidgets.QCheckBox("Pentes visées à l'envers")
        for c in (self.chkCvAzInv, self.chkCvPteInv):
            c.toggled.connect(self._cv_lire)
            h.addWidget(c)
        h.addStretch(1)
        v.addLayout(h)
        t = self.tableCv = QtWidgets.QTableWidget()
        t.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        t.setMinimumHeight(210)
        t.setToolTip("Dites en haut de chaque colonne ce qu'elle contient.")
        v.addWidget(t)
        return g

    def _cv_feuille(self, *_):
        """Montre la feuille, avec les colonnes que l'on devine."""
        i = self.comboCvFeuille.currentIndex()
        if self._cv_bloque or not 0 <= i < len(self._cv_feuilles):
            return
        L = self._cv_feuilles[i][1]
        premiere, col, regl = tableur.deviner(L)
        self._cv_bloque = True
        self.spinCvPremiere.setValue((premiere or 0) + 1)
        for k, c in self._cv_unites.items():
            c.setCurrentIndex(max(0, c.findData(regl.get(k, ""))))
        self.chkCvAzInv.setChecked(bool(regl.get("azimut_inverse")))
        self.chkCvPteInv.setChecked(bool(regl.get("pente_inverse")))
        t = self.tableCv
        n = min(30, max([len(l) for l in L[:200]] or [0]))
        debut = max(0, (premiere or 0) - 3)
        apercu = L[debut:debut + 12]
        t.clear()
        t.setColumnCount(n)
        t.setRowCount(len(apercu) + 1)
        t.setVerticalHeaderLabels([""] + [
            str(debut + k + 1) for k in range(len(apercu))])
        t.setHorizontalHeaderLabels([tableur._lettre(j) for j in range(n)])
        inverse = {j: r for r, j in col.items()}
        for j in range(n):
            c = QtWidgets.QComboBox()
            c.addItem("(ignorer)", "")
            for r, titre in tableur.ROLES:
                c.addItem(titre, r)
            c.setCurrentIndex(max(0, c.findData(inverse.get(j, ""))))
            c.wheelEvent = lambda e: e.ignore()
            c.currentIndexChanged.connect(self._cv_lire)
            t.setCellWidget(0, j, c)
            for k, l in enumerate(apercu):
                t.setItem(k + 1, j, QtWidgets.QTableWidgetItem(
                    str(l[j]) if j < len(l) else ""))
        t.resizeColumnsToContents()
        for j in range(n):
            t.setColumnWidth(j, max(96, min(170, t.columnWidth(j))))
        self._cv_bloque = False
        self._cv_lire()

    def _cv_options(self):
        """Options de lecture lues dans la page."""
        if not self.ligneCvDeg.isHidden():
            return dict(unites=self.comboCvDeg.currentData())
        if self.grpCvColonnes.isHidden():
            return {}
        col = {}
        for j in range(self.tableCv.columnCount()):
            r = self.tableCv.cellWidget(0, j).currentData()
            if r:
                col.setdefault(r, j)
        g = {k: c.currentData() for k, c in self._cv_unites.items()}
        g.update(azimut_inverse=self.chkCvAzInv.isChecked(),
                 pente_inverse=self.chkCvPteInv.isChecked(),
                 etalonnage=self.spinCvEtal.value())
        return dict(feuille=self.comboCvFeuille.currentIndex(), colonnes=col,
                    premiere=self.spinCvPremiere.value() - 1, reglages=g)

    # ── choix des fichiers ──────────────────────────────────────────
    def _cv_choisir(self):
        f, _ = QtWidgets.QFileDialog.getOpenFileNames(
            self, "Topographies à convertir",
            str(reglage("conversion_source", "") or os.path.expanduser("~")),
            cv.filtre_fichiers())
        if f:
            retenir("conversion_source", os.path.dirname(f[0]))
            self.cv_ouvrir(f)

    def _cv_saisi(self):
        t = self.editCvFichier.text().strip().strip('"')
        if t and t != "%d fichiers" % len(self._cv_fichiers) and [
                t] != self._cv_fichiers:
            self.cv_ouvrir([t])

    def _cv_choisir_dossier(self):
        d = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Dossier de vos topographies",
            self.editCvDossier.text() or os.path.expanduser("~"))
        if d:
            self.editCvDossier.setText(d)

    def cv_ouvrir(self, fichiers):
        """Prend un ou plusieurs fichiers et montre ce qui en est compris."""
        self._cv_fichiers = list(fichiers)
        self.textLogConversion.clear()
        self.grpCvSuite.hide()
        self._cv_bloque = True
        self.comboCvDeg.setCurrentIndex(0)
        self._cv_bloque = False
        self.ligneCvDeg.hide()
        self.grpCvColonnes.hide()
        self.chkCvDessins.hide()
        self._cv_releve = None
        if not self.editCvDossier.text():
            self.editCvDossier.setText(os.path.dirname(fichiers[0]))
        plusieurs = len(fichiers) > 1
        self.editCvNom.setEnabled(not plusieurs)
        self.editCvFichier.setText(
            "%d fichiers" % len(fichiers) if plusieurs else fichiers[0])
        if plusieurs:
            self.editCvNom.setText("")
            self.editCvNom.setPlaceholderText("Un dossier par fichier")
            noms, inconnus = [], []
            for f in fichiers:
                try:
                    noms.append(cv.reconnaitre(f).nom)
                except (cv.ErreurFormat, OSError):
                    inconnus.append(os.path.basename(f))
            t = "Reconnus : " + ", ".join("%d %s" % (
                noms.count(n), n) for n in sorted(set(noms)))
            if inconnus:
                t += "<br>⚠ Non reconnus : " + ", ".join(inconnus)
            t += ("<br>Pour régler les unités ou les colonnes d'un fichier, "
                  "convertissez-le seul.")
            self.labCvApercu.setText(t)
            self.chkCvDessins.setVisible("TopoCalc'R" in noms)
            self.btnRunConversion.setEnabled(bool(noms))
            return
        self.editCvNom.setPlaceholderText("")
        self.editCvNom.setText(cv.nom_fichier(fichiers[0]))
        try:
            if cv.reconnaitre(fichiers[0]).cle == "tableur":
                self._cv_ouvrir_tableur(fichiers[0])
                return
        except (cv.ErreurFormat, OSError) as e:
            self._cv_refus(e)
            return
        self._cv_lire()

    def _cv_ouvrir_tableur(self, chemin):
        self._cv_feuilles = tableur.feuilles(chemin)
        for _n, L in self._cv_feuilles:     # export de TopoCalc'R
            if any(tableur._cle(c) == "cavite" for l in L[:3]
                   for c in l[:2]):
                self._cv_lire()
                return
        notes = [len(tableur.deviner(L)[1]) for _n, L in self._cv_feuilles]
        self._cv_bloque = True
        self.comboCvFeuille.clear()
        self.comboCvFeuille.addItems([n or "(unique)" for n, _L in
                                      self._cv_feuilles])
        self.comboCvFeuille.setCurrentIndex(notes.index(max(notes)))
        self._cv_bloque = False
        self.grpCvColonnes.show()
        self._cv_feuille()

    def _cv_refus(self, e):
        self._cv_releve = None
        self.labCvApercu.setText("⚠ " + str(e)[:1].upper() + str(e)[1:])
        self.btnRunConversion.setEnabled(False)

    def _cv_lire(self, *_):
        """Relit le fichier avec les réglages de la page et le résume."""
        if self._cv_bloque or len(self._cv_fichiers) != 1:
            return
        QtWidgets.QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            r = cv.ouvrir(self._cv_fichiers[0], **self._cv_options())
            b = cv.bilan(r)
        except (cv.ErreurFormat, OSError) as e:
            self._cv_refus(e)
            return
        except Exception as e:
            self._cv_refus("Fichier illisible (%s : %s)." % (
                type(e).__name__, e))
            return
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self._cv_releve = r
        if r.cle.startswith("visualtopo") and any(
                "« Deg »" in a or "degrés-minutes (12.30" in a
                for a in r.avertissements + r.infos):
            self.ligneCvDeg.show()
        self.chkCvDessins.setVisible(any(
            c.dessin is not None for c in r.cavites))
        if r.cle == "therion" and self.comboCvVers.currentData() == "therion":
            self.comboCvVers.setCurrentIndex(1)
        dates = sorted(s.date for c in r.toutes() for s in c.seances
                       if s.date and s.visees)
        t = "<b>%s</b>" % r.format
        if r.controle == "doc":
            t += " (lu d'après sa documentation, à contrôler)"
        t += "<br>%d visées, %s m, %d antennes" % (
            b["visees"], ("%.1f" % b["longueur"]).replace(".", ","),
            b["antennes"])
        if b["cavites"] > 1:
            t += ", %d cavités" % b["cavites"]
        t += ". Dénivelé : %s m." % ("%.1f" % b["denivele"]).replace(
            ".", ",")
        if dates:
            a, z = (d.strftime("%d/%m/%Y") for d in (dates[0], dates[-1]))
            t += " Levé le %s." % a if a == z else " Levé du %s au %s." % (
                a, z)
        t += "<br>%s" % (
            "Pas de coordonnées dans le fichier." if not b["fixes"] else
            "Un point de coordonnées connues." if b["fixes"] == 1 else
            "%d points de coordonnées connues." % b["fixes"])
        for a in r.avertissements[:5]:
            t += "<br>⚠ " + a
        if len(r.avertissements) > 5:
            t += "<br>… et %d autres, dans le compte rendu." % (
                len(r.avertissements) - 5)
        self.labCvApercu.setText(t)
        self.btnRunConversion.setEnabled(b["visees"] > 0 or any(
            c.imports for c in r.cavites))
        self._cv_destination()

    def _cv_destination(self, *_):
        """Adapte la page au format demandé."""
        therion = self.comboCvVers.currentData() == "therion"
        self.chkCvAntennes.setVisible(not therion)
        self.chkCvDessins.setEnabled(therion)
        self.btnRunConversion.setText("Convertir en Therion" if therion
                                      else "Exporter")
        r = self._cv_releve
        if len(self._cv_fichiers) == 1 and r is not None:
            deja = therion and r.cle == "therion"
            self.btnRunConversion.setEnabled(not deja and (
                cv.bilan(r)["visees"] > 0 or therion))
            self.btnRunConversion.setToolTip(
                "C'est déjà du Therion : choisissez un autre format." if deja
                else "")

    # ── conversion ──────────────────────────────────────────────────
    def _cv_convertir(self):
        if self._cv_travail is not None:
            self._cv_travail.stop = True
            self.btnRunConversion.setEnabled(False)
            return
        dossier = self.editCvDossier.text().strip()
        if not os.path.isdir(dossier):
            QtWidgets.QMessageBox.warning(
                self, "Convertir une topo",
                "Choisissez le dossier où écrire le résultat.")
            return
        retenir("conversion_dossier", dossier)
        seul = len(self._cv_fichiers) == 1
        options = self._cv_options() if seul else {}
        taches = [(f, self.editCvNom.text().strip() or None if seul else None,
                   options) for f in self._cv_fichiers]
        self.grpCvSuite.hide()
        self.textLogConversion.clear()
        self.progressConversion.setRange(0, len(taches) * 10 + 1)
        t = self._cv_travail = _Travail(
            taches, dossier, self.chkCvDessins.isChecked(),
            self.comboCvVers.currentData(), self.chkCvAntennes.isChecked(),
            self)
        t.avance.connect(self._cv_avance)
        t.finished.connect(self._cv_fini)
        self.btnRunConversion.setText("Arrêter" if not seul else
                                      "Conversion…")
        self.btnRunConversion.setEnabled(not seul)
        t.start()

    def _cv_avance(self, i, nom):
        self.progressConversion.setValue(i * 10 + 5)
        self.textLogConversion.append("%s…" % nom)

    def _cv_fini(self):
        R = self._cv_travail.resultats
        self._cv_travail = None
        self.progressConversion.setValue(0)
        self.btnRunConversion.setEnabled(True)
        self._cv_destination()
        bons = [(f, b) for f, b, _m in R if b]
        for f, b, m in R:
            n = os.path.basename(f)
            if b is None:
                self.textLogConversion.append("❌ %s : %s" % (n, m))
                continue
            self.textLogConversion.append("✔ %s → %s (%d visées, %.1f m)" % (
                n, b["dossier"], b["bilan"]["visees"],
                b["bilan"]["longueur"]))
            for a in b["avertissements"]:
                self.textLogConversion.append("   ⚠ " + a)
        if not bons:
            if len(R) == 1:
                QtWidgets.QMessageBox.warning(self, "Convertir une topo",
                                              R[0][2])
            return
        f, b = bons[-1]
        self._cv_dernier = b
        n = len(b["avertissements"])
        if len(R) > 1:
            t = "%d fichiers convertis sur %d, un dossier chacun dans %s." % (
                len(bons), len(R), os.path.dirname(b["dossier"]))
            if len(bons) < len(R):
                t += " Les refus sont expliqués dans le journal."
        else:
            t = "Projet créé dans %s." % b["dossier"]
            if "thconfig" not in b:
                t = "Écrit dans %s : %s." % (b["dossier"], ", ".join(
                    os.path.basename(q) for q in b["fichiers"][:5])
                    + ("…" if len(b["fichiers"]) > 5 else ""))
                if n:
                    t += " À lire dans le journal : %d remarque%s." % (
                        n, "s" if n > 1 else "")
            elif n:
                t += (" Un point est à vérifier" if n == 1 else
                      " %d points sont à vérifier" % n) + \
                    " : lisez le compte rendu."
        self.labCvSuite.setText(t)
        for q in (self.btnCvTherion, self.btnCvRapport):
            q.setVisible(len(R) == 1 and "thconfig" in b)
        self.grpCvSuite.show()
        self.annoncer(t, alerte=len(bons) < len(R))

    def _cv_montrer(self, chemin):
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(chemin))

    def _cv_vers_therion(self):
        if self._th_abandonner() and self._th_ouvrir(
                self._cv_dernier["thconfig"]):
            self.ouvrir_page("pageTherion")
            self._th_dire("Projet converti. Étape suivante : Compiler.")
