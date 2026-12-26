# -*- coding: utf-8 -*-
"""
SpeleoTools — la fenêtre : navigation, présentation, habitudes.

Les outils restent dans leurs modules. Ici, on les range en trois familles
(`FAMILLES`), on les présente tous de la même façon — un titre, une phrase, les
réglages, le bouton d'action toujours visible en bas — et on retient ce que
l'utilisateur a choisi. Déplacer un outil d'une famille à l'autre, c'est déplacer
son nom dans `FAMILLES`, rien d'autre.
"""

from qgis.PyQt import QtCore, QtGui, QtWidgets
from qgis.PyQt.QtCore import Qt
from qgis.core import QgsProject, QgsRasterLayer

DOC = "https://github.com/BenoitURRUTY/SpeleoTools_QGIS/blob/main/docs/"

#: clé, titre, pages. `outil:x` ouvre l'algorithme de traitement `x`.
FAMILLES = (
    ("base", "Base", ("tabProspect", "tabConversion", "tabTherion",
                      "tabTopoAncienne")),
    ("avance", "Avancé", ("pageTherion", "tabControle", "tabAtlas",
                          "tabReunir", "outil:coupecavite", "tabThickness")),
    ("dev", "En développement", ("outil:prospectionkarst",
                                 "outil:prospectionnuage", "tabCoupeGeol")),
)

#: page : titre, une phrase, fiche de documentation, dessin.
PAGES = {
    "tabProspect": (
        "Traitement MNT", "Faire ressortir le relief d'un MNT : ombrages, "
        "vue du ciel, relief local.", "Visualisations_MNT.md", "relief"),
    "tabConversion": (
        "Convertir une topo", "Passer un relevé d'un logiciel à un autre : "
        "vers Therion, Survex, Compass ou Visual Topo.",
        "Conversion.md", "conversion"),
    "tabControle": (
        "Contrôler un projet", "Trouver les erreurs d'un projet Therion : "
        "saisie, boucles, dessins. Rien n'est modifié.",
        "Controle.md", "controle"),
    "tabAtlas": (
        "Atlas PDF", "Imprimer une cavité dessinée dans Therion : plan "
        "d'ensemble, coupe, atlas à feuilleter.", "Atlas.md", "atlas"),
    "tabReunir": (
        "Réunir ou compléter", "Faire un seul réseau de plusieurs relevés, ou "
        "ajouter à un projet les visées d'un relevé plus récent.",
        "Reseau.md", "reunir"),
    "tabTherion": (
        "Import Therion", "Charger dans QGIS les shapefiles produits par "
        "Therion : plan, modèle 3D, stations.", "Import_Therion.md", "import"),
    "tabTopoAncienne": (
        "Topo ancienne", "Reprendre une vieille topo : un fichier, un carnet, "
        "ou de simples dessins.", "Topo_ancienne.md", "papier"),
    "pageTherion": (
        "Therion dans QGIS", "Créer un projet, régler le thconfig, compiler et "
        "voir la cavité sur la carte.", "Therion.md", "engrenage"),
    "tabThickness": (
        "Épaisseur de roche", "Distance verticale entre la cavité et la "
        "surface.", "Epaisseur_roche.md", "epaisseur"),
    "outil:coupecavite": (
        "Coupe de cavité", "Coupe développée ou projetée, avec le profil du "
        "terrain au-dessus.", "Coupe_speleo.md", "coupe"),
    "outil:prospectionkarst": (
        "Prospection sur MNT", "Classer les cuvettes d'un MNT : gouffres, "
        "dolines, pertes et leurs bassins.", "Prospection.md", "loupe"),
    "outil:prospectionnuage": (
        "Prospection sur LiDAR", "Chercher dans le nuage de points des "
        "ouvertures trop petites pour le MNT.", "Prospection_nuage.md",
        "nuage"),
    "tabCoupeGeol": (
        "Coupe géologique", "Construire une coupe depuis une carte géologique "
        "et un MNT.", "Coupe_geologique.md", "couches"),
}

#: Ce que chaque outil de traitement demande, dit avant de l'ouvrir.
BESOINS = {
    "outil:coupecavite": (
        "les visées 3D de la cavité (couche Cheminements 3D)",
        "ses stations 3D, pour les noms et l'entrée",
        "un MNT, pour le terrain au-dessus (facultatif)"),
    "outil:prospectionkarst": (
        "un MNT de 0,5 à 2 m de résolution, en coordonnées métriques",),
    "outil:prospectionnuage": (
        "un nuage de points classé, en LAZ ou COPC",
        "une emprise de quelques hectares pour commencer"),
}

#: Dessins au trait, sur une grille de 24.
DESSINS = {
    "relief": "M2 19 L9 7 L13 13 L16 9 L22 19 Z",
    "import": "M12 3 V14 M7.5 10 L12 14.5 L16.5 10 M4 16 V20 H20 V16",
    "conversion": "M3 8 H18 M14 4 L18 8 L14 12 M21 16 H6 M10 12 L6 16 "
                  "L10 20",
    "reunir": "M5 4 V8 C5 13 12 12 12 17 V21 M19 4 V8 C19 13 12 12 12 17 "
              "M9 18 L12 21 L15 18",
    "controle": "M5 4 H19 V20 H5 Z M8 9 L9.5 10.5 L12 7.5 M14 9 H16.5 "
                "M8 15 L9.5 16.5 L12 13.5 M14 15 H16.5",
    "atlas": "M12 6 C9.5 4 6 4 3 5 V19 C6 18 9.5 18 12 20 C14.5 18 18 18 21 "
             "19 V5 C18 4 14.5 4 12 6 Z M12 6 V20 M6 9 L8 11 L6.5 14 "
             "M15 14 L17 12 L16 9",
    "papier": "M6 3 H15 L19 7 V21 H6 Z M15 3 V7 H19 M9 12 L12 10 L15 13 "
              "L13 17 L9 16",
    "engrenage": "M12 8.5 A3.5 3.5 0 1 0 12 15.5 A3.5 3.5 0 1 0 12 8.5 "
                 "M12 2.5 V5.5 M12 18.5 V21.5 M2.5 12 H5.5 M18.5 12 H21.5 "
                 "M5.3 5.3 L7.4 7.4 M16.6 16.6 L18.7 18.7 M18.7 5.3 L16.6 7.4 "
                 "M7.4 16.6 L5.3 18.7",
    "epaisseur": "M2 7 C6 3 9 9 13 6 S19 5 22 7 M4 19 C8 16 14 21 20 18 "
                 "M12 9 V16 M9.8 11 L12 8.8 L14.2 11 M9.8 14 L12 16.2 L14.2 14",
    "coupe": "M2 5 C7 2 10 7 14 4 S20 4 22 5 M4 10 H9 V15 H14 V20 H20",
    "loupe": "M10.5 4 A6.5 6.5 0 1 0 10.5 17 A6.5 6.5 0 1 0 10.5 4 "
             "M15.2 15.2 L21 21",
    "nuage": "M5 7 h.01 M10 5 h.01 M15 7 h.01 M20 6 h.01 M4 12 h.01 M8 11 h.01 "
             "M17 11 h.01 M21 12 h.01 M6 17 h.01 M10 19 h.01 M15 18 h.01 "
             "M20 17 h.01",
    "couches": "M2 8 C7 4 9 12 14 8 S20 6 22 7 M2 13 C7 9 9 17 14 13 S20 11 22 "
               "12 M2 18 C7 14 9 22 14 18 S20 16 22 17",
}


def reglage(nom, defaut=None):
    return QtCore.QSettings().value("SpeleoTools/interface/" + nom, defaut)


def retenir(nom, valeur):
    QtCore.QSettings().setValue("SpeleoTools/interface/" + nom, valeur)


def dessin(nom, couleur, taille=20):
    """Une icône au trait, dans la couleur demandée."""
    icone = QtGui.QPixmap(taille * 2, taille * 2)
    icone.fill(Qt.GlobalColor.transparent)
    try:
        from qgis.PyQt.QtSvg import QSvgRenderer
    except ImportError:                              # pragma: no cover
        return QtGui.QIcon()
    epais = "3" if nom == "nuage" else "1.7"
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
           '<path d="%s" fill="none" stroke="%s" stroke-width="%s" '
           'stroke-linecap="round" stroke-linejoin="round"/></svg>'
           % (DESSINS[nom], couleur, epais))
    peintre = QtGui.QPainter(icone)
    peintre.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QtCore.QByteArray(svg.encode())).render(peintre)
    peintre.end()
    icone.setDevicePixelRatio(2.0)
    return QtGui.QIcon(icone)


def couleurs(palette):
    """Les teintes de la fenêtre, déduites du thème de QGIS, clair ou sombre."""
    fond = palette.color(QtGui.QPalette.ColorRole.Window)
    sombre = fond.lightness() < 128
    if sombre:
        return dict(sombre=True, accent="#4FB3BF", survol="#6CC5CF",
                    sur_accent="#0B2226", carte=fond.lighter(118).name(),
                    menu=fond.darker(112).name(), trait=fond.lighter(165).name(),
                    choisi=fond.lighter(140).name(), texte="#ECEFF1",
                    discret="#A9B4B9", alerte="#FFB74D", fond_alerte="#4A3A1E")
    return dict(sombre=False, accent="#14717C", survol="#0F5A63",
                sur_accent="#FFFFFF", carte="#FFFFFF", menu="#EAF0F1",
                trait="#CFD9DB", choisi="#D3E6E8", texte="#1D2B2E",
                discret="#5B6B6F", alerte="#8A5200", fond_alerte="#FFF1D9")


def feuille_de_style(c):
    return """
#menuOutils { background:%(menu)s; border:none;
    border-right:1px solid %(trait)s; outline:0; padding:6px 0; }
#menuOutils::item { padding:6px 8px 6px 4px; border:none;
    border-left:3px solid transparent; color:%(texte)s; }
#menuOutils::item:selected { background:%(choisi)s; color:%(texte)s;
    border-left:3px solid %(accent)s; }
#menuOutils::item:hover:!selected { background:%(choisi)s; }
#menuOutils::branch { background:transparent; border-image:none; image:none; }
#pagesOutils::pane { border:none; }
#entetePage { border-bottom:1px solid %(trait)s; }
#titrePage { color:%(texte)s; }
#phrasePage { color:%(discret)s; }
#pastilleDev { background:%(fond_alerte)s; color:%(alerte)s;
    border-radius:9px; padding:2px 10px; }
#piedPage { border-top:1px solid %(trait)s; }
#derniereLigne { color:%(discret)s; }
QGroupBox { background:%(carte)s; border:1px solid %(trait)s;
    border-radius:6px; margin-top:20px; padding:8px 6px 6px 6px; }
QGroupBox::title { subcontrol-origin:margin; subcontrol-position:top left;
    left:2px; padding:0 0 3px 0; color:%(accent)s; background:transparent; }
QGroupBox QGroupBox { background:transparent; }
QGroupBox[role="nu"] { margin-top:0; }
QPushButton[role="principal"] { background:%(accent)s; color:%(sur_accent)s;
    border:none; border-radius:5px; padding:8px 18px; font-weight:bold; }
QPushButton[role="principal"]:hover { background:%(survol)s; }
QPushButton[role="principal"]:disabled { background:%(trait)s;
    color:%(discret)s; }
QPushButton[role="etape"] { border:1px solid %(accent)s; color:%(accent)s;
    background:%(carte)s; border-radius:4px; padding:4px 10px; }
QPushButton[role="etape"]:hover { background:%(choisi)s; }
QPushButton[role="etape"]:disabled { border-color:%(trait)s;
    color:%(discret)s; }
QToolButton[role="pli"], QToolButton[role="lien"] { border:none;
    background:transparent; color:%(accent)s; padding:4px 0; }
QToolButton[role="pli"]:hover, QToolButton[role="lien"]:hover {
    text-decoration:underline; }
QLabel[role="aide"] { color:%(discret)s; background:transparent; border:none; }
QTextEdit[role="journal"] { background:%(carte)s; color:%(texte)s;
    border:1px solid %(trait)s; border-radius:5px; }
QProgressBar[role="fine"] { border:none; background:%(trait)s;
    border-radius:3px; max-height:6px; min-height:6px; }
QProgressBar[role="fine"]::chunk { background:%(accent)s; border-radius:3px; }
""" % c


class _Suiveur(QtCore.QObject):
    """Cache un groupe dès qu'il est désactivé : on ne montre que l'utile."""

    def eventFilter(self, objet, evenement):
        if evenement.type() == QtCore.QEvent.Type.EnabledChange:
            objet.setVisible(objet.isEnabledTo(objet.parentWidget()))
        return False


class InterfaceMixin:
    """À appeler en dernier, quand tous les onglets existent."""

    # ── assemblage ──────────────────────────────────────────────────
    def _ui_init(self):
        self._ui_couleurs = couleurs(self.palette())
        self._ui_items = {}
        self._ui_pages = {}
        self._ui_suiveur = _Suiveur(self)
        onglets = self.tabWidget
        onglets.setObjectName("pagesOutils")
        contenus = {k: getattr(self, k) for k in PAGES if not
                    k.startswith("outil:") and hasattr(self, k)}
        while onglets.count():
            onglets.removeTab(0)
        onglets.tabBar().hide()
        onglets.setDocumentMode(True)

        self._ui_simplifier()
        menu = self.menuOutils = QtWidgets.QTreeWidget()
        menu.setObjectName("menuOutils")
        menu.setHeaderHidden(True)
        menu.setRootIsDecorated(False)
        menu.setIndentation(0)
        menu.setFixedWidth(206)
        menu.setIconSize(QtCore.QSize(20, 20))
        menu.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        menu.setExpandsOnDoubleClick(False)
        for cle, titre, pages in FAMILLES:
            famille = QtWidgets.QTreeWidgetItem(menu)
            famille.setData(0, Qt.ItemDataRole.UserRole, "famille:" + cle)
            famille.setData(0, Qt.ItemDataRole.UserRole + 1, titre)
            famille.setFlags(Qt.ItemFlag.ItemIsEnabled)
            police = QtGui.QFont(self.font())
            police.setBold(True)
            police.setPointSizeF(max(7.0, police.pointSizeF() * 0.88))
            famille.setFont(0, police)
            famille.setForeground(0, QtGui.QBrush(QtGui.QColor(
                self._ui_couleurs["discret"])))
            for page in pages:
                if page.startswith("outil:"):
                    contenu = self._ui_page_outil(page)
                    if contenu is None:
                        continue
                elif page in contenus:
                    contenu = contenus[page]
                else:
                    continue
                titre_page, phrase, _doc, icone = PAGES[page]
                habillee = self._ui_habiller(page, contenu, cle == "dev")
                self._ui_pages[page] = habillee
                onglets.addTab(habillee, titre_page)
                it = QtWidgets.QTreeWidgetItem(famille, [titre_page])
                it.setData(0, Qt.ItemDataRole.UserRole, page)
                it.setIcon(0, dessin(icone, self._ui_couleurs["accent"]))
                it.setToolTip(0, phrase)
                self._ui_items[page] = it
            ouverte = str(reglage("ouvert_" + cle, cle == "base")).lower()
            famille.setExpanded(ouverte == "true")
            self._ui_titre_famille(famille)
        menu.itemClicked.connect(self._ui_clic)
        menu.currentItemChanged.connect(self._ui_change)

        self.mainVLayout.removeWidget(onglets)
        ligne = QtWidgets.QHBoxLayout()
        ligne.setSpacing(0)
        ligne.addWidget(menu)
        ligne.addWidget(onglets, 1)
        self.mainVLayout.addLayout(ligne)
        self.mainVLayout.setContentsMargins(0, 0, 0, 0)
        self.setStyleSheet(feuille_de_style(self._ui_couleurs))
        self.setMinimumSize(720, 480)
        geometrie = reglage("geometrie")
        if not (geometrie and self.restoreGeometry(geometrie)):
            self.resize(960, 760)
        self.ouvrir_page(reglage("page", "") or FAMILLES[0][2][0])

    def _ui_titre_famille(self, famille):
        famille.setText(0, "%s  %s" % (
            "▾" if famille.isExpanded() else "▸",
            famille.data(0, Qt.ItemDataRole.UserRole + 1).upper()))

    def _ui_clic(self, item, _colonne=0):
        cle = item.data(0, Qt.ItemDataRole.UserRole)
        if cle.startswith("famille:"):
            item.setExpanded(not item.isExpanded())
            self._ui_titre_famille(item)
            retenir("ouvert_" + cle[8:], item.isExpanded())

    def _ui_change(self, item, _avant=None):
        page = item.data(0, Qt.ItemDataRole.UserRole) if item is not None else ""
        if page in self._ui_pages:
            self.tabWidget.setCurrentWidget(self._ui_pages[page])
            retenir("page", page)
            if page == "tabAtlas":
                self._at_visible()
            elif page == "tabControle":
                self._ct_visible()
            elif page == "tabTopoAncienne":
                self._ta_montrer()

    def ouvrir_page(self, page):
        """Va à une page, en dépliant sa famille au besoin."""
        item = self._ui_items.get(page) or self._ui_items[FAMILLES[0][2][0]]
        famille = item.parent()
        if not famille.isExpanded():
            famille.setExpanded(True)
            self._ui_titre_famille(famille)
        self.menuOutils.setCurrentItem(item)

    # ── une page ────────────────────────────────────────────────────
    #: page : (bouton principal, barre de progression, journal)
    _PIEDS = {
        "tabProspect": (("btnRunProspect",), "progressProspect", "textLog"),
        "tabConversion": (("btnRunConversion",), "progressConversion",
                          "textLogConversion"),
        "tabControle": (("btnRunControle",), "progressControle",
                        "textLogControle"),
        "tabAtlas": (("btnRunAtlas",), "progressAtlas", "textLogAtlas"),
        "tabReunir": (("btnRunReunir", "btnRunMiseAJour"), "progressReunir",
                      "textLogReunir"),
        "tabTherion": (("btnRunTherion",), "progressTherion",
                       "textLogTherion"),
        "tabTopoAncienne": (("btnTaRun",), "progressTa", "textLogTa"),
        "tabThickness": (("btnRunThickness",), "progressThickness", None),
        "tabCoupeGeol": (("btnCgRun", "btnCgEditer"), "progressCg",
                         "textLogCg"),
    }

    def _ui_habiller(self, page, contenu, en_developpement):
        titre, phrase, doc, _icone = PAGES[page]
        cadre = QtWidgets.QWidget()
        cadre.setObjectName("page_" + page.replace("outil:", ""))
        v = QtWidgets.QVBoxLayout(cadre)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        entete = QtWidgets.QFrame()
        entete.setObjectName("entetePage")
        h = QtWidgets.QHBoxLayout(entete)
        h.setContentsMargins(18, 12, 18, 10)
        textes = QtWidgets.QVBoxLayout()
        textes.setSpacing(2)
        haut = QtWidgets.QHBoxLayout()
        nom = QtWidgets.QLabel(titre)
        nom.setObjectName("titrePage")
        police = QtGui.QFont(self.font())
        police.setPointSizeF(police.pointSizeF() * 1.45)
        police.setBold(True)
        nom.setFont(police)
        haut.addWidget(nom)
        if en_developpement:
            pastille = QtWidgets.QLabel("En développement : à vérifier")
            pastille.setObjectName("pastilleDev")
            haut.addSpacing(8)
            haut.addWidget(pastille)
        haut.addStretch(1)
        textes.addLayout(haut)
        detail = QtWidgets.QLabel(phrase)
        detail.setObjectName("phrasePage")
        detail.setWordWrap(True)
        textes.addWidget(detail)
        h.addLayout(textes, 1)
        aide = QtWidgets.QToolButton()
        aide.setText("Notice")
        aide.setProperty("role", "lien")
        aide.setCursor(Qt.CursorShape.PointingHandCursor)
        aide.setToolTip("Ouvre la fiche de cet outil dans le navigateur")
        aide.clicked.connect(lambda _=False, d=doc: QtGui.QDesktopServices
                             .openUrl(QtCore.QUrl(DOC + d)))
        h.addWidget(aide, 0, Qt.AlignmentFlag.AlignTop)
        v.addWidget(entete)

        # un contenu qui défile déjà, ou qui remplit sa page, reste tel quel
        contenu.show()
        if page == "pageTherion" or contenu.findChildren(
                QtWidgets.QScrollArea, options=Qt.FindChildOption.FindDirectChildrenOnly):
            for zone in contenu.findChildren(
                    QtWidgets.QScrollArea, options=Qt.FindChildOption.FindDirectChildrenOnly):
                zone.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
                self._ui_aerer(zone.widget().layout())
            if page == "pageTherion":
                contenu.layout().setContentsMargins(18, 10, 18, 12)
            v.addWidget(contenu, 1)
        else:
            self._ui_aerer(contenu.layout())
            zone = QtWidgets.QScrollArea()
            zone.setWidgetResizable(True)
            zone.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
            zone.setWidget(contenu)
            v.addWidget(zone, 1)
        if page in self._PIEDS:
            pied = self._ui_pied(*self._PIEDS[page])
            v.addWidget(pied)
            if page == "tabTopoAncienne":
                self.piedTopoAncienne = pied
        return cadre

    @staticmethod
    def _ui_aerer(disposition):
        disposition.setContentsMargins(18, 6, 18, 12)
        disposition.setSpacing(8)
        if isinstance(disposition, QtWidgets.QVBoxLayout):
            disposition.addStretch(1)

    def _ui_pied(self, boutons, barre, journal):
        pied = QtWidgets.QFrame()
        pied.setObjectName("piedPage")
        v = QtWidgets.QVBoxLayout(pied)
        v.setContentsMargins(18, 10, 18, 10)
        v.setSpacing(6)
        ligne = QtWidgets.QHBoxLayout()
        if journal:
            texte = getattr(self, journal)
            pli = QtWidgets.QToolButton()
            pli.setProperty("role", "pli")
            pli.setCheckable(True)
            pli.setCursor(Qt.CursorShape.PointingHandCursor)
            derniere = QtWidgets.QLabel("")
            derniere.setObjectName("derniereLigne")
            derniere.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored,
                                   QtWidgets.QSizePolicy.Policy.Preferred)
            ligne.addWidget(pli)
            ligne.addWidget(derniere, 1)
            texte.setProperty("role", "journal")
            texte.setStyleSheet("")
            texte.setReadOnly(True)
            texte.setMinimumHeight(0)
            texte.setFixedHeight(170)

            def montrer(ouvert, b=pli, t=texte):
                b.setText("▾ Journal" if ouvert else "▸ Journal")
                t.setVisible(ouvert)

            def suivre(t=texte, d=derniere, b=pli):
                lignes = [x for x in t.toPlainText().split("\n") if x.strip()]
                d.setText(lignes[-1].strip() if lignes else "")
                if lignes and ("❌" in lignes[-1]
                               or lignes[-1].lower().startswith("erreur")):
                    b.setChecked(True)
            pli.toggled.connect(montrer)
            texte.textChanged.connect(suivre)
            montrer(False)
            suivre()
        else:
            texte = None
            ligne.addStretch(1)
        for i, nom in enumerate(boutons):
            b = getattr(self, nom)
            b.setStyleSheet("")
            b.setProperty("role", "etape" if nom == "btnCgEditer" else "principal")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setText(b.text().replace("▶", "").strip())
            ligne.addWidget(b)
        v.addLayout(ligne)
        if barre:
            p = getattr(self, barre)
            p.setProperty("role", "fine")
            p.setTextVisible(False)
            p.setVisible(False)
            p.valueChanged.connect(
                lambda n, p=p: p.setVisible(0 < n < p.maximum()))
            v.addWidget(p)
        if texte is not None:
            v.addWidget(texte)
        return pied

    # ── les traitements de la boîte à outils ────────────────────────
    def _ui_page_outil(self, page):
        from .speleo_provider import NUAGE_DISPONIBLE
        if page == "outil:prospectionnuage" and not NUAGE_DISPONIBLE:
            return None
        contenu = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(contenu)
        cadre = QtWidgets.QGroupBox("Il vous faut")
        dedans = QtWidgets.QVBoxLayout(cadre)
        for besoin in BESOINS[page]:
            etiquette = QtWidgets.QLabel("•  " + besoin)
            etiquette.setWordWrap(True)
            dedans.addWidget(etiquette)
        v.addWidget(cadre)
        bouton = QtWidgets.QPushButton("Ouvrir l'outil…")
        bouton.clicked.connect(lambda _=False, p=page: self._ui_lancer(p))
        nom = "btnOutil_" + page.split(":")[1]
        setattr(self, nom, bouton)
        self._PIEDS = dict(self._PIEDS, **{page: ((nom,), None, None)})
        return contenu

    def _ui_lancer(self, page):
        """Ouvre le traitement, avec les couches que l'on devine."""
        import processing
        nom = page.split(":")[1]
        parametres = {}
        mnt = self.get_layer_by_combo(self.comboDEM)
        if mnt is not None and nom in ("coupecavite", "prospectionkarst"):
            parametres["MNT" if nom == "coupecavite" else "DEM"] = mnt.id()
        if nom == "coupecavite":
            for cle, debut in (("VISEES", "Cheminements 3D"),
                               ("STATIONS", "Stations 3D")):
                couches = [c for c in QgsProject.instance().mapLayers().values()
                           if c.name().startswith(debut)]
                if couches:
                    parametres[cle] = couches[-1].id()
        processing.execAlgorithmDialog("speleotools:" + nom, parametres)

    # ── moins de choses à l'écran ───────────────────────────────────
    def _ui_simplifier(self):
        """Replie ce que l'on ne règle presque jamais, unifie le reste."""
        for nom in ("lblThicknessInfo", "lblProspectInfo",
                    "lblTherionInfo", "lblTaInfo", "lblCgInfo"):
            getattr(self, nom).hide()               # la phrase d'en-tête suffit
        for nom in ("lblTaDrawHint", "lbl_auto_19", "lbl_auto_23"):
            e = getattr(self, nom, None)
            if e is not None:
                e.setStyleSheet("")
                e.setProperty("role", "aide")
        for nom in ("btnTaLoadPlan", "btnTaCalibPlan", "btnTaTournerPlan",
                    "btnTaTournerCoupe",
                    "btnTaLoadCoupe", "btnTaCalibCoupe", "btnCgPickLine"):
            b = getattr(self, nom)
            b.setStyleSheet("")
            b.setProperty("role", "etape")
        self.btnThCompiler.setStyleSheet("")
        self.btnThCompiler.setProperty("role", "principal")
        for groupe, titre in ((self.grpTherionStyles, "Styles des couches"),
                              (self.grpTherionOptions, "Options d'import"),
                              (self.grpCtReglages, "Réglages")):
            self._ui_plier(groupe, titre)
        self._ta_plis = {g: self._ui_plier(g, t) for g, t in (
            (self.grpTaCalc, "④ Réglages du calcul"),
            (self.grpTaControl, "⑤ Comparer à un levé de référence"))}
        self.lienCtSynthese = self._ui_plier(
            self.grpCtSynthese, "Pour une synthèse : faute entre deux "
            "stations, avant et après, chiffres")
        for nom in ("grpTaPlanNorth", "grpCgVecteur", "grpCgRaster"):
            g = getattr(self, nom)
            g.installEventFilter(self._ui_suiveur)
            g.setVisible(g.isEnabledTo(g.parentWidget()))
        self.chkCgContacts = QtWidgets.QCheckBox()
        self.chkCgContacts.setChecked(True)
        self.chkCgContacts.setToolTip(
            "Les couches passent par tous les contacts de la carte et suivent "
            "les pendages ; leur épaisseur varie d'un contact à l'autre. "
            "Décoché : épaisseurs constantes, à partir d'un seul contact.")
        v = self.chkCgPropager.parentWidget().layout()
        v.insertWidget(v.indexOf(self.chkCgPropager) + 1, self.chkCgContacts)
        self.chkCgPropager.toggled.connect(self.chkCgContacts.setEnabled)
        self.btnCgEditer.setText("Corriger la coupe…")
        self.btnCgEditer.setToolTip(
            "Ouvre la coupe : pendages, failles et limites se corrigent à la "
            "souris.")
        for nom, court in (
                ("chkCgContacts", "Passer par tous les contacts de la carte"),
                ("chkCgSansMesures", "Ignorer les mesures structurales"),
                ("chkCgPropager", "Propager la série sous les affleurements"),
                ("chkCgHabillage", "Habiller la figure")):
            case = getattr(self, nom)
            if not case.toolTip():
                case.setToolTip(case.text())
            case.setText(court)
        self.lineOutput.setPlaceholderText("Vide : couche temporaire")
        self._ui_produits()
        self._ui_mnt()

    def _ui_plier(self, groupe, titre, ouvert=False):
        """Remplace le titre d'un groupe par un lien qui l'ouvre."""
        lien = QtWidgets.QToolButton()
        lien.setProperty("role", "pli")
        lien.setCheckable(True)
        lien.setCursor(Qt.CursorShape.PointingHandCursor)
        groupe.setTitle("")
        groupe.setProperty("role", "nu")
        parent = groupe.parentWidget().layout()
        parent.insertWidget(parent.indexOf(groupe), lien)

        def montrer(oui):
            lien.setText(("▾ " if oui else "▸ ") + titre)
            groupe.setVisible(oui)
        lien.toggled.connect(montrer)
        lien.setChecked(ouvert)
        montrer(ouvert)
        return lien

    def _ui_produits(self):
        """Traitement MNT : une liste à cocher, les réglages à la demande."""
        groupe = self.grpProspectProducts
        cases = [self.chkHillshade, self.chkMultiHillshade, self.chkSlope,
                 self.chkSVF, self.chkOpenness, self.chkSLRM, self.chkVAT]
        conseil = {self.chkMultiHillshade, self.chkSVF, self.chkVAT}
        reglages = [w for w in groupe.findChildren(
            QtWidgets.QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly)
            if w not in cases and not isinstance(w, QtWidgets.QLayout)]
        barre = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(barre)
        h.setContentsMargins(0, 6, 0, 0)
        groupe.setTitle("")
        groupe.setProperty("role", "nu")
        h.addWidget(QtWidgets.QLabel("Images à calculer :"))
        for case, texte in zip(cases, (
                "Ombrage", "Ombrage multidirectionnel", "Pente",
                "Vue du ciel (SVF) : creux et ouvertures", "Ouverture",
                "Relief local (SLRM) : bosses et creux fins",
                "VAT : ombrage, pente et vue du ciel combinés")):
            case.setText(texte)

        def cocher(lesquelles):
            for c in cases:
                c.setChecked(c in lesquelles)
        for texte, choix in (("Conseillés", conseil), ("Tous", set(cases)),
                             ("Aucun", set())):
            b = QtWidgets.QPushButton(texte)
            b.setProperty("role", "etape")
            b.clicked.connect(lambda _=False, x=choix: cocher(x))
            h.addWidget(b)
        h.addStretch(1)
        lien = QtWidgets.QToolButton()
        lien.setProperty("role", "pli")
        lien.setCheckable(True)
        lien.setCursor(Qt.CursorShape.PointingHandCursor)
        h.addWidget(lien)
        parent = groupe.parentWidget().layout()
        parent.insertWidget(parent.indexOf(groupe), barre)
        reglages += [self.lbl_auto_3, self.spinZFactor]

        def montrer(oui):
            lien.setText("▾ Réglages" if oui else "▸ Réglages")
            for w in reglages:
                w.setVisible(oui)
        lien.toggled.connect(montrer)
        montrer(False)
        if not any(c.isChecked() for c in cases):
            cocher(conseil)

    # ── le MNT, choisi une fois pour toutes ─────────────────────────
    def _ui_combos_mnt(self):
        return [self.comboProspectDEM, self.comboDEM, self.comboCgDEM]

    def _ui_mnt(self):
        self._mnt_choisi = False
        for combo in self._ui_combos_mnt():
            combo.activated.connect(
                lambda _i, c=combo: self._ui_mnt_partout(c.currentData()))

    def _ui_mnt_partout(self, identifiant):
        """Le MNT choisi dans un outil l'est dans tous."""
        if not identifiant:
            return
        self._mnt_choisi = True
        for combo in self._ui_combos_mnt():
            rang = combo.findData(identifiant)
            if rang >= 0 and rang != combo.currentIndex():
                combo.setCurrentIndex(rang)

    # ── habitudes ───────────────────────────────────────────────────
    def _ui_retenir_fenetre(self):
        retenir("geometrie", self.saveGeometry())

    def annoncer(self, message, alerte=False):
        """Une réussite se dit en passant, sans fenêtre à fermer."""
        try:
            barre = self.iface.messageBar()
            (barre.pushWarning if alerte else barre.pushSuccess)(
                "SpeleoTools", message)
        except Exception:                             # pragma: no cover
            self.log(message)


# ── listes de couches ───────────────────────────────────────────────────

_NOMS_MNT = ("mnt", "dem", "dtm", "alti", "lidarhd", "rge")
_PAS_MNT = ("ombr", "hillshade", "pente", "slope", "svf", "vat", "slrm",
            "openness", "ortho", "scan", "mns", "dsm", "hs_")


def peut_etre_mnt(couche):
    """Un raster d'altitudes : une seule bande, et pas un flux d'images."""
    return (isinstance(couche, QgsRasterLayer) and couche.bandCount() == 1
            and couche.providerType() != "wms")


def meilleur_mnt(couches):
    """Celui que l'on propose d'abord, d'après son nom."""
    def note(couche):
        nom = couche.name().lower()
        return (any(m in nom for m in _NOMS_MNT)
                - 2 * any(m in nom for m in _PAS_MNT))
    candidats = [c for c in couches if peut_etre_mnt(c)]
    return max(candidats, key=note) if candidats else None
