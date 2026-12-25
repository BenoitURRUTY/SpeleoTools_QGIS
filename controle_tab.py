# -*- coding: utf-8 -*-
"""SpeleoTools — page « Contrôler un projet ».

Le travail est dans le paquet `controle`. Ici : choisir le projet et ce qu'on
vérifie, lire les résultats avec la ligne en cause sous les yeux, chercher une
faute entre deux stations, et comparer les dessins avant et après.
"""
import collections
import os

from qgis.PyQt import QtGui, QtWidgets
from qgis.PyQt.QtCore import Qt
from qgis.core import QgsProject

from . import therion_core as tc
from .atlas import lecture as export
from .atlas import pages
from .atlas.terrain import Grille
from .controle import boucles, chiffres, deformation, dessins, jonctions, saisie
from .controle.lecture import court
from .controle.modele import ErreurControle, Projet
from .interface import peut_etre_mnt, reglage, retenir
from .reseau_tab import _aide, _bouton, _groupe, _nombre, _texte

#: Au-delà, un type de constat est tronqué à l'écran ; le tableau garde tout.
MAXI = 200
TEINTES = {saisie.GRAVE: "#C62828", saisie.VOIR: "#E65100"}


def _m(x, d=1):
    return ("%.*f" % (d, x)).replace(".", ",")


def lire_ecarts(texte):
    """« a@x ; b@y ; texte » par ligne : [(a, b, texte)]."""
    sortie = []
    for l in (texte or "").splitlines():
        q = [x.strip() for x in l.split(";")]
        if len(q) >= 2 and q[0] and q[1]:
            sortie.append((q[0], q[1], q[2] if len(q) > 2 else ""))
    return sortie


def situer_ecarts(projet, modele, texte):
    """Les jonctions ouvertes, prêtes à dessiner : [(xy, xy, texte)]."""
    import math
    sortie = []
    for a, b, t in lire_ecarts(texte):
        try:
            p, q = (modele.positions[projet.lu.trouver(x)] for x in (a, b))
        except (ValueError, KeyError) as e:
            raise ErreurControle("Jonction non raccordée. %s" % (
                e if isinstance(e, ValueError) else "%s n'est pas calculée."
                % e))
        sortie.append((p[:2], q[:2], t or "écart %.0f m" % math.dist(p, q)))
    return sortie


class ControleMixin:
    """Ajoute la page « Contrôler un projet »."""

    def _ct_init(self):
        self._ct_dossier = ""
        page = self.tabControle = QtWidgets.QWidget()
        page.setObjectName("tabControle")
        v = QtWidgets.QVBoxLayout(page)

        g, d = _groupe("Le projet Therion")
        h = QtWidgets.QHBoxLayout()
        self.editCtProjet = QtWidgets.QLineEdit()
        self.editCtProjet.setPlaceholderText("Le thconfig du projet")
        self.editCtProjet.editingFinished.connect(self._ct_change)
        h.addWidget(self.editCtProjet, 1)
        h.addWidget(_bouton("Choisir…", self._ct_choisir))
        d.addLayout(h)
        v.addWidget(g)
        g = self.grpCtReglages = QtWidgets.QGroupBox()
        d = QtWidgets.QVBoxLayout(g)
        f = QtWidgets.QHBoxLayout()
        self.chkCtSaisie = QtWidgets.QCheckBox("Saisie")
        self.chkCtSaisie.setToolTip(
            "Unités, dates, visées en double, séries recopiées, compteur "
            "topofil, fichiers oubliés, galeries comptées deux fois.")
        self.chkCtBoucles = QtWidgets.QCheckBox("Boucles")
        self.chkCtBoucles.setToolTip(
            "Écarts de fermeture ; pour chaque mauvaise boucle, les fautes "
            "simples qui l'expliqueraient.")
        self.chkCtJonctions = QtWidgets.QCheckBox("Jonctions")
        self.chkCtJonctions.setToolTip(
            "Recalcule chaque cavité depuis sa seule entrée et mesure l'écart "
            "à chaque jonction.")
        self.chkCtDessins = QtWidgets.QCheckBox("Dessins")
        self.chkCtDessins.setToolTip(
            "Symboles sans orientation, textes vides, dessins absents des "
            "maps.")
        for c in (self.chkCtSaisie, self.chkCtBoucles, self.chkCtJonctions,
                  self.chkCtDessins):
            c.setChecked(True)
            f.addWidget(c)
        f.addStretch(1)
        d.addLayout(f)
        f = QtWidgets.QFormLayout()
        self.comboCtMnt = QtWidgets.QComboBox()
        self.comboCtMnt.setToolTip("Pour comparer l'altitude des entrées et "
                                   "des galeries à celle du sol.")
        f.addRow("Comparer au terrain :", self.comboCtMnt)
        h = QtWidgets.QHBoxLayout()
        self.spinCtPct = QtWidgets.QDoubleSpinBox()
        self.spinCtM = QtWidgets.QDoubleSpinBox()
        for s, x, u in ((self.spinCtPct, 2.0, " %"), (self.spinCtM, 3.0, " m")):
            s.setDecimals(1)
            s.setRange(0, 100)
            s.setSuffix(u)
            s.setValue(float(reglage("controle" + u.strip(), x) or x))
        h.addWidget(self.spinCtPct)
        h.addWidget(QtWidgets.QLabel("et"))
        h.addWidget(self.spinCtM)
        h.addStretch(1)
        f.addRow("Boucle suspecte au-delà de :", h)
        d.addLayout(f)
        v.addWidget(g)

        self.grpCtResultat, d = _groupe("Ce qui a été trouvé")
        self.labCtBilan = _texte()
        d.addWidget(self.labCtBilan)
        t = self.treeCt = QtWidgets.QTreeWidget()
        t.setHeaderLabels(["Constat", "Où"])
        t.setMinimumHeight(300)
        t.header().setStretchLastSection(True)
        t.setColumnWidth(0, 500)
        t.setUniformRowHeights(True)
        t.currentItemChanged.connect(self._ct_extrait)
        t.itemDoubleClicked.connect(self._ct_ouvrir)
        d.addWidget(t)
        x = self.textCtExtrait = QtWidgets.QTextEdit()
        x.setReadOnly(True)
        x.setFixedHeight(118)
        x.setLineWrapMode(QtWidgets.QTextEdit.LineWrapMode.NoWrap)
        x.setPlaceholderText("Cliquez sur un constat : la ligne en cause "
                             "s'affiche ici. Double-cliquez pour ouvrir le "
                             "fichier.")
        d.addWidget(x)
        h = QtWidgets.QHBoxLayout()
        h.addWidget(_bouton("Ouvrir les tableaux", lambda: self._rs_montrer(
            self._ct_dossier), "Les mêmes résultats, en CSV pour Excel."))
        h.addStretch(1)
        d.addLayout(h)
        v.addWidget(self.grpCtResultat)
        self.grpCtResultat.hide()

        # ce qui ne sert qu'en montant une synthèse reste replié
        self.grpCtSynthese = QtWidgets.QGroupBox()
        v.addWidget(self.grpCtSynthese)
        v = QtWidgets.QVBoxLayout(self.grpCtSynthese)
        g, d = _groupe("Chercher une faute entre deux stations")
        d.addWidget(_aide(
            "Deux stations qui devraient se rejoindre, ou deux entrées dont "
            "les coordonnées sont sûres. Écrivez station@survey."))
        h = QtWidgets.QHBoxLayout()
        self.editCtA = QtWidgets.QLineEdit()
        self.editCtB = QtWidgets.QLineEdit()
        self.editCtA.setPlaceholderText("12@riviere")
        self.editCtB.setPlaceholderText("45@affluent")
        self.btnCtFaute = _bouton("Chercher", self._ct_faute)
        for w in (self.editCtA, self.editCtB):
            h.addWidget(w, 1)
        h.addWidget(self.btnCtFaute)
        d.addLayout(h)
        v.addWidget(g)

        g, d = _groupe("Avant et après une modification")
        d.addWidget(_aide(
            "Prenez une photo du plan, modifiez le projet, puis comparez. Un "
            "dessin étiré de plus de 5 % après un raccord : l'écart cache une "
            "faute."))
        h = QtWidgets.QHBoxLayout()
        self.btnCtPhoto = _bouton("Prendre une photo", self._ct_photo)
        self.btnCtComparer = _bouton("Comparer à la photo", self._ct_comparer)
        self.labCtPhoto = _texte()
        h.addWidget(self.btnCtPhoto)
        h.addWidget(self.btnCtComparer)
        h.addWidget(self.labCtPhoto, 1)
        d.addLayout(h)
        v.addWidget(g)

        g, d = _groupe("Les chiffres de la cavité")
        h = QtWidgets.QHBoxLayout()
        self.btnCtChiffres = _bouton(
            "Tableau et graphiques", self._ct_chiffres, "Développement, "
            "dénivelé, années et équipes par cavité ; direction et étagement "
            "des galeries.")
        h.addWidget(self.btnCtChiffres)
        h.addWidget(_aide("Pour un article ou un compte rendu."), 1)
        d.addLayout(h)
        v.addWidget(g)

        self.btnRunControle = QtWidgets.QPushButton("Contrôler")
        self.btnRunControle.clicked.connect(lambda *_: self._ct_controler())
        self.progressControle = QtWidgets.QProgressBar()
        self.textLogControle = QtWidgets.QTextEdit()
        self._ct_mnts()
        self._ct_change()

    # ── le projet ───────────────────────────────────────────────────
    def _ct_visible(self):
        self._ct_mnts()
        if not self.editCtProjet.text():
            c = getattr(self, "_th_config", None)
            chemin = c.chemin if c is not None and c.chemin else \
                str(reglage("controle_projet", "") or
                    reglage("atlas_projet", "") or "")
            if os.path.isfile(chemin):
                self.editCtProjet.setText(chemin)
        self._ct_change()

    def _ct_choisir(self):
        f, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Projet à contrôler", os.path.dirname(
                self.editCtProjet.text() or str(reglage("thconfig", ""))),
            "Configuration Therion (*.thconfig thconfig thconfig.*);;Tous (*)")
        if f:
            self.ct_ouvrir(f)

    def ct_ouvrir(self, chemin):
        self.editCtProjet.setText(os.path.normpath(chemin))
        self._ct_change()

    def _ct_chemin(self):
        return self.editCtProjet.text().strip()

    def _ct_change(self):
        chemin = self._ct_chemin()
        self._ct_dossier = os.path.join(os.path.dirname(chemin), "Outputs",
                                        "controle") if chemin else ""
        p = deformation.photo(self._ct_travail()) if chemin else None
        self.labCtPhoto.setText("Photo du %s, %d dessins." % (
            p["date"], p["dessins"]) if p else "Pas encore de photo.")
        self.btnCtComparer.setEnabled(p is not None)

    def _ct_travail(self):
        return os.path.join(os.path.dirname(self._ct_chemin()),
                            export.TRAVAIL)

    def _ct_mnts(self):
        combo = getattr(self, "comboCtMnt", None)
        if combo is None:
            return
        choix = combo.currentData()
        combo.clear()
        combo.addItem("Non", "")
        for c in QgsProject.instance().mapLayers().values():
            if peut_etre_mnt(c) and c.providerType() == "gdal":
                combo.addItem(c.name(), c.id())
        combo.setCurrentIndex(max(0, combo.findData(choix or "")))

    def _ct_lancer(self, fonction, fini):
        """Tout ce que fait cette page : une tâche, puis son affichage."""
        self._ct_change()
        chemin = self._ct_chemin()
        if not os.path.isfile(chemin):
            QtWidgets.QMessageBox.warning(
                self, "Contrôler un projet",
                "Choisissez d'abord le thconfig du projet.")
            return
        exe = self._th_executable()
        if not exe:
            return
        retenir("controle_projet", chemin)
        os.makedirs(self._ct_dossier, exist_ok=True)
        self.textLogControle.clear()
        self.progressControle.show()
        self._rs_lancer(
            lambda dire: fonction(chemin, exe, dire), fini,
            [self.btnRunControle, self.btnCtFaute, self.btnCtPhoto,
             self.btnCtComparer, self.btnCtChiffres], self.textLogControle,
            self.progressControle)

    # ── contrôler ───────────────────────────────────────────────────
    def _ct_controler(self):
        faire = dict(saisie=self.chkCtSaisie.isChecked(),
                     boucles=self.chkCtBoucles.isChecked(),
                     jonctions=self.chkCtJonctions.isChecked(),
                     dessins=self.chkCtDessins.isChecked())
        if not any(faire.values()):
            QtWidgets.QMessageBox.warning(self, "Contrôler un projet",
                                          "Cochez au moins un contrôle.")
            return
        pct, metres = self.spinCtPct.value(), self.spinCtM.value()
        retenir("controle%", pct)
        retenir("controlem", metres)
        couche = QgsProject.instance().mapLayer(
            self.comboCtMnt.currentData() or "")
        mnt = couche.source() if couche is not None else None
        dossier = self._ct_dossier

        def travail(chemin, exe, dire):
            dire("Lecture du projet…")
            P = Projet(chemin, exe, dire)
            R = dict(projet=P.nom, dossier=P.dossier, visees=len(P.lu.vraies()),
                     fichiers=len(P.lu.fichiers), constats=[], boucles=None,
                     jonctions=None, probleme="")
            M = None
            dire("Therion calcule le réseau…")
            try:
                M = P.calculer()
            except ErreurControle as e:
                # la saisie se contrôle quand même : c'est souvent la cause
                R["probleme"] = str(e)
                dire("⚠ " + str(e))
            if faire["saisie"]:
                dire("Contrôle de la saisie…")
                sol = None
                if mnt and M is not None and M.positions:
                    X = list(zip(*M.positions.values()))
                    sol = Grille(mnt, (min(X[0]), min(X[1]), max(X[0]),
                                       max(X[1])), P.epsg, 50, 8000)
                R["constats"] += saisie.controler(P, M, sol)
            if faire["dessins"] and P.lu.scraps:
                C, T = dessins.controler(P)
                R["constats"] += C
                chiffres.ecrire_csv(
                    os.path.join(dossier, "textes_des_dessins.csv"),
                    ("fichier", "ligne", "dessin", "type", "texte"), T)
            if faire["boucles"] and M is not None:
                dire("Boucles…")
                R["boucles"] = boucles.examiner(P, M, pct, metres)
            if faire["jonctions"] and M is not None and P.lu.raccords:
                dire("Jonctions entre cavités…")
                ouvertes = []
                for a, b, _t in lire_ecarts(pages.lire_reglages(os.path.join(
                        P.dossier, "Outputs")).get("ecarts", "")):
                    try:
                        ouvertes.append((P.lu.trouver(a), P.lu.trouver(b)))
                    except ValueError as e:
                        dire("⚠ " + str(e))
                R["jonctions"], R["gardes"] = jonctions.mesurer(P, ouvertes)
            _ecrire(dossier, R)
            return R
        self.grpCtResultat.hide()
        self._ct_lancer(travail, self._ct_montrer)

    def _ct_montrer(self, R):
        self._ct_racine = R["dossier"]
        t = self.treeCt
        t.clear()
        self.textCtExtrait.clear()
        par = collections.OrderedDict()
        for c in sorted(R["constats"], key=lambda c: (c.niveau, c.quoi)):
            par.setdefault((c.niveau, c.quoi), []).append(c)
        tetes = {}
        for (niveau, quoi), L in par.items():
            if niveau not in tetes:
                n = sum(len(q) for k, q in par.items() if k[0] == niveau)
                tetes[niveau] = self._ct_ligne(
                    t, "%s (%d)" % (saisie.NIVEAUX[niveau], n),
                    couleur=TEINTES.get(niveau), gras=True)
            g = self._ct_ligne(tetes[niveau], "%s (%d)" % (
                quoi[0].upper() + quoi[1:], len(L)))
            for c in L[:MAXI]:
                self._ct_ligne(g, c.detail or c.fichier, c.fichier, c.ligne)
            if len(L) > MAXI:
                self._ct_ligne(g, "… et %d autres, dans le tableau"
                               % (len(L) - MAXI))
        for niveau, item in tetes.items():
            item.setExpanded(niveau != saisie.INFO)
        if R["boucles"] is not None:
            self._ct_boucles(R["boucles"])
        if R["jonctions"]:
            self._ct_jonctions(R["jonctions"])
        n = collections.Counter(c.niveau for c in R["constats"])
        b = "<b>%s</b> : %s dans %s." % (
            R["projet"], _nombre(R["visees"], "visée", "visées"),
            _nombre(R["fichiers"], "fichier", "fichiers"))
        b += " %d à corriger, %d à vérifier." % (n[saisie.GRAVE],
                                                 n[saisie.VOIR])
        if R["probleme"]:
            b += "<br>⚠ %s Boucles et jonctions attendront." % R["probleme"]
        self.labCtBilan.setText(b)
        self._rs_devoiler(self.grpCtResultat)
        self.textLogControle.append("Terminé.")

    def _ct_ligne(self, parent, texte, fichier="", ligne=0, couleur=None,
                  gras=False):
        ou = "%s, ligne %d" % (fichier, ligne) if ligne else fichier
        # le nom suffit à l'écran ; le chemin est dans l'infobulle
        i = QtWidgets.QTreeWidgetItem(parent, [texte, os.path.basename(ou)])
        i.setToolTip(0, texte)
        i.setToolTip(1, ou)
        if fichier:
            i.setData(0, Qt.ItemDataRole.UserRole, (fichier, ligne))
        if couleur:
            i.setForeground(0, QtGui.QBrush(QtGui.QColor(couleur)))
        if gras:
            p = i.font(0)
            p.setBold(True)
            i.setFont(0, p)
        return i

    def _ct_boucles(self, B):
        if not B:
            self._ct_ligne(self.treeCt, "Aucune boucle : rien ne contrôle les "
                           "mesures", gras=True)
            return
        b = boucles.bilan(B)
        mauvaises = [q for q in B if q["suspecte"]]
        g = self._ct_ligne(
            self.treeCt, "Boucles : %d, erreur moyenne %s %% (%s %% en plan, "
            "%s %% en altitude)" % (
                b["nombre"], _m(b["moyenne"], 2), _m(b["horizontale"], 2),
                _m(b["verticale"], 2)), gras=True,
            couleur=TEINTES[saisie.VOIR] if mauvaises else None)
        for q in B:
            if boucles.trop_belle(q):
                self._ct_ligne(g, "0 %% sur %.0f m, depuis %s : une série "
                               "recopiée, ou reportée d'un plan ?" % (
                                   q["longueur"], court(q["stations"][0])),
                               couleur=TEINTES[saisie.VOIR])
        for q in B:
            i = self._ct_ligne(g, "%s m sur %.0f m (%s %%), dont %s m en "
                               "altitude : %s" % (
                                   _m(q["absolue"]), q["longueur"],
                                   _m(q["relative"]), _m(abs(q["dz"])),
                                   ", ".join(q["cavites"])),
                               couleur=TEINTES[saisie.GRAVE]
                               if q["suspecte"] else None)
            i.setToolTip(0, " – ".join(court(s) for s in q["stations"]))
            if q["suspecte"]:
                self._ct_hypotheses(i, q["hypotheses"])
        g.setExpanded(bool(mauvaises))

    def _ct_hypotheses(self, item, H):
        if H is None:
            self._ct_ligne(item, "Cheminement introuvable dans les fichiers.")
        elif not H:
            self._ct_ligne(item, "Aucune faute simple n'explique l'écart : "
                           "plusieurs fautes, ou une portion à relever.")
        for h in (H or [])[:15]:
            self._ct_ligne(item, *boucles.situer(h))

    def _ct_jonctions(self, J):
        pire = [j for j in J if j["part"] > jonctions.SEUIL]
        g = self._ct_ligne(
            self.treeCt, "Jonctions entre cavités : %d, dont %d au-delà de "
            "%.0f %% du parcours" % (len(J), len(pire), jonctions.SEUIL),
            gras=True, couleur=TEINTES[saisie.VOIR] if pire else None)
        for j in J:
            i = self._ct_ligne(
                g, "%s – %s : %s m en plan, %s m en altitude, %s %% de %.0f m%s"
                % (j["cavites"] + (_m(j["plan"]), _m(j["altitude"]),
                                   _m(j["part"]), j["parcours"],
                                   ", non raccordée" if j["ouverte"] else "")),
                j["fichier"], j["ligne"],
                TEINTES[saisie.GRAVE] if j["part"] > jonctions.SEUIL else None)
            i.setData(0, Qt.ItemDataRole.UserRole + 1, j["stations"])
            i.setToolTip(0, "%s = %s\nCliquez pour préparer la recherche de "
                         "faute, sous « Pour une synthèse »." % j["stations"])
        g.setExpanded(bool(pire))

    # ── la ligne en cause ───────────────────────────────────────────
    def _ct_extrait(self, item, _avant=None):
        d = item.data(0, Qt.ItemDataRole.UserRole) if item is not None else None
        stations = item.data(0, Qt.ItemDataRole.UserRole + 1) if item is not None else None
        if stations:
            self.editCtA.setText(stations[0])
            self.editCtB.setText(stations[1])
            self.lienCtSynthese.setChecked(True)
        self.textCtExtrait.clear()
        if not d:
            return
        chemin = os.path.join(self._ct_racine, d[0])
        try:
            lignes = tc.lire_texte(chemin)[0].split("\n")
        except OSError:
            return
        n = max(1, d[1])
        debut = max(1, n - 3)
        html = []
        for i in range(debut, min(len(lignes), n + 3) + 1):
            l = "%5d  %s" % (i, lignes[i - 1].replace("\t", "    "))
            l = l.replace("&", "&amp;").replace("<", "&lt;")
            html.append("<b>%s</b>" % l if i == n and d[1] else l)
        self.textCtExtrait.setHtml(
            "<pre style='font-family:Consolas,monospace'>%s</pre>"
            % "\n".join(html))

    def _ct_ouvrir(self, item, _colonne=0):
        d = item.data(0, Qt.ItemDataRole.UserRole)
        if d:
            self._th_ouvrir_fichier(os.path.join(self._ct_racine, d[0]))

    # ── une faute entre deux stations ───────────────────────────────
    def _ct_faute(self):
        a, b = self.editCtA.text().strip(), self.editCtB.text().strip()
        if not a or not b:
            QtWidgets.QMessageBox.warning(self, "Chercher une faute",
                                          "Écrivez les deux stations.")
            return

        def travail(chemin, exe, dire):
            dire("Therion calcule le réseau…")
            P = Projet(chemin, exe)
            return (P.dossier,) + boucles.chercher_faute(P, a, b)

        def fini(r):
            import math
            self._ct_racine, phrase, E, longueur, H = r
            n = math.sqrt(sum(x * x for x in E))
            self.treeCt.clear()
            self.labCtBilan.setText(
                "%s : <b>%s m d'écart</b> sur %.0f m (est %s, nord %s, haut "
                "%s)." % (phrase, _m(n), longueur, *(
                    ("+" if x > 0 else "") + _m(x) for x in E)))
            g = self._ct_ligne(
                self.treeCt, "Fautes qui expliqueraient l'écart", gras=True)
            self._ct_hypotheses(g, H)
            if len(H) > 1:
                self._ct_ligne(g, "Le calcul seul ne tranche pas : regardez le "
                               "carnet, le plan et la coupe.")
            g.setExpanded(True)
            self._rs_devoiler(self.grpCtResultat)
        self._ct_lancer(travail, fini)

    # ── avant, après ────────────────────────────────────────────────
    def _ct_photo(self):
        def travail(chemin, exe, dire):
            d = export.exporter(tc.Thconfig.lire(chemin), exe, dire)
            return deformation.photographier(d)

        def fini(n):
            self._ct_change()
            self.btnCtComparer.setEnabled(True)
            self.annoncer("Photo prise : %s." % _nombre(n, "dessin",
                                                        "dessins"))
        self._ct_lancer(travail, fini)

    def _ct_comparer(self):
        dossier = self._ct_dossier

        def travail(chemin, exe, dire):
            d = export.exporter(tc.Thconfig.lire(chemin), exe, dire)
            R, autres = deformation.comparer(deformation.dossier_photo(d),
                                             os.path.join(d, "plan"))
            chiffres.ecrire_csv(
                os.path.join(dossier, "deformation.csv"),
                ("dessin", "survey", "étirement moyen %",
                 "étirement 95e centile %", "déplacement moyen m",
                 "rotation °"), [tuple(r[k] for k in (
                     "nom", "survey", "etirement", "extreme", "deplacement",
                     "rotation")) for r in R])
            return R, autres

        def fini(r):
            R, autres = r
            self.treeCt.clear()
            bouge = [q for q in R if q["etirement"] > .5
                     or q["deplacement"] > .5]
            plies = [q for q in R if q["etirement"] > deformation.PLIE]
            self.labCtBilan.setText(
                "Depuis la photo : %s comparés, %d ont bougé, <b>%d pliés</b> "
                "(étirés de plus de %.0f %%)." % (
                    _nombre(len(R), "dessin", "dessins"), len(bouge),
                    len(plies), deformation.PLIE))
            for q in bouge[:MAXI]:
                self._ct_ligne(
                    self.treeCt, "%s : étiré de %s %% (jusqu'à %s %%), déplacé "
                    "de %s m, tourné de %s°" % (
                        q["nom"], _m(q["etirement"]), _m(q["extreme"]),
                        _m(q["deplacement"]), _m(q["rotation"])),
                    couleur=TEINTES[saisie.GRAVE]
                    if q["etirement"] > deformation.PLIE else None)
            if autres:
                g = self._ct_ligne(self.treeCt, "Ajoutés, retirés ou redessinés"
                                   " (%d)" % len(autres))
                for nom, _sv in autres[:MAXI]:
                    self._ct_ligne(g, nom)
            if not bouge and not autres:
                self._ct_ligne(self.treeCt, "Aucun dessin n'a bougé.")
            self._rs_devoiler(self.grpCtResultat)
        self._ct_lancer(travail, fini)

    # ── chiffres ────────────────────────────────────────────────────
    def _ct_chiffres(self):
        dossier = self._ct_dossier

        def travail(chemin, exe, dire):
            dire("Therion calcule le réseau…")
            P = Projet(chemin, exe)
            M = P.calculer()
            L = chiffres.tableau(P, M)
            chiffres.ecrire_csv(os.path.join(dossier, "tableau.csv"),
                                chiffres.ENTETE, L)
            f = chiffres.graphiques(P, M, dossier, L)
            dire("Tableau et %s." % _nombre(len(f), "graphique", "graphiques")
                 if f else "Tableau écrit. Pour les graphiques, il manque "
                 "matplotlib.")
            return L

        def fini(L):
            t = L[-1]
            self.annoncer("%s, dénivelé %s : tableau dans %s." % (
                pages.metres(t[2]), pages.metres(t[6]), dossier))
            self._rs_montrer(dossier)
        self._ct_lancer(travail, fini)


def _ecrire(dossier, R):
    """Les résultats en CSV, un fichier par contrôle."""
    chiffres.ecrire_csv(
        os.path.join(dossier, "controle.csv"),
        ("gravité", "problème", "fichier", "ligne", "détail"),
        [(saisie.NIVEAUX[c.niveau], c.quoi, c.fichier, c.ligne or "", c.detail)
         for c in R["constats"]])
    if R["boucles"]:
        chiffres.ecrire_csv(
            os.path.join(dossier, "boucles.csv"),
            ("cavités", "erreur %", "erreur m", "longueur m", "visées",
             "est m", "nord m", "haut m", "suspecte", "stations"),
            [(", ".join(b["cavites"]), b["relative"], b["absolue"],
              b["longueur"], b["visees"], b["dx"], b["dy"], b["dz"],
              "oui" if b["suspecte"] else "", " ".join(
                  court(s) for s in b["stations"])) for b in R["boucles"]])
    if R["jonctions"]:
        chiffres.ecrire_csv(
            os.path.join(dossier, "jonctions.csv"),
            ("cavité 1", "cavité 2", "écart en plan m", "écart d'altitude m",
             "parcours m", "% du parcours", "état", "station 1", "station 2"),
            [j["cavites"] + (j["plan"], j["altitude"], j["parcours"],
                             j["part"], "ouverte" if j["ouverte"]
                             else "raccordée") + j["stations"]
             for j in R["jonctions"]])
