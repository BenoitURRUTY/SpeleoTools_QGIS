# -*- coding: utf-8 -*-
"""
SpeleoTools — catalogue des options d'un thconfig.

Toutes les options que Therion accepte dans son fichier de configuration, avec
leur syntaxe, leur valeur par défaut et une explication en français. Relevées
dans le manuel (`thbook`, chapitre 3) et contrôlées contre les mots-clés du
code source (`thlayout.h`, `thexpmap.h`, `thexpmodel.h`, `thexptable.h`,
`thexpdb.h`) : un test vérifie qu'il n'en manque aucune.

Il y en a beaucoup trop pour les montrer d'un bloc. Chacune porte un niveau :

* `ESSENTIEL` — affiché d'emblée dans l'onglet ;
* `COURANT`  — proposé en premier dans « Ajouter une option » ;
* `AVANCE`   — visible en cochant « Tout montrer », ou par la recherche.

Ce module ne dépend de rien et sert aussi à écrire `docs/Options_thconfig.md`.
"""

ESSENTIEL, COURANT, AVANCE = 1, 2, 3
NIVEAUX = {ESSENTIEL: "essentiel", COURANT: "courant", AVANCE: "avancé"}

OUI_NON = ("on", "off")


class Option:
    """Une option : où elle s'écrit, ce qu'elle attend, ce qu'elle fait."""

    __slots__ = ("nom", "niveau", "famille", "syntaxe", "defaut", "valeurs",
                 "aide", "exemple", "alias", "identite")

    def __init__(self, nom, niveau, famille, syntaxe, defaut, aide,
                 valeurs=(), exemple="", alias=(), identite=0):
        self.nom = nom
        self.niveau = niveau
        self.famille = famille
        self.syntaxe = syntaxe
        self.defaut = defaut
        self.aide = aide
        self.valeurs = tuple(valeurs)
        self.exemple = exemple or (defaut if defaut not in ("", "—") else "")
        self.alias = tuple(alias)
        #: nombre d'arguments qui distinguent deux lignes de même nom :
        #: `color map-fg …` et `color map-bg …` cohabitent. -1 : répétable.
        self.identite = identite

    def __repr__(self):
        return "<Option %s>" % self.nom


E, C, A = ESSENTIEL, COURANT, AVANCE
PLACES = ("n", "s", "e", "w", "ne", "nw", "se", "sw", "center")

# ═══════════════════════════════════════════════════════════════════════
#   1) DANS UN BLOC layout … endlayout
# ═══════════════════════════════════════════════════════════════════════

F_ECHELLE = "Échelle et orientation"
F_TITRE = "Titre, légende et textes"
F_APPARENCE = "Couleurs et transparence"
F_GRILLE = "Grille et coordonnées"
F_SYMBOLES = "Symboles"
F_CONTROLE = "Contrôle du dessin"
F_PAGE = "Pages et atlas"
F_PDF = "Propriétés du PDF"
F_PERSO = "Personnalisation"

LAYOUT = [
    # ── essentiel ───────────────────────────────────────────────────
    Option("scale", E, F_ECHELLE, "<longueur dessin> <longueur réelle>",
           "1 200", "Échelle du plan ou de la coupe imprimés.",
           ("1 50", "1 100", "1 200", "1 250", "1 500", "1 1000", "1 2000")),
    Option("base-scale", E, F_ECHELLE, "<longueur dessin> <longueur réelle>",
           "—", "Échelle à laquelle le dessin a été fait. Therion agrandit "
           "ou réduit traits et symboles du rapport scale / base-scale, "
           "comme une photocopie.",
           ("1 50", "1 100", "1 200", "1 500"), "1 200"),
    Option("doc-title", E, F_PDF, "<texte>", "—",
           "Titre du document PDF.", exemple='"Ma cavité"'),
    Option("doc-author", E, F_PDF, "<texte>", "—",
           "Auteur du document PDF.", exemple='"Prénom Nom"'),
    Option("map-comment", E, F_TITRE, "<texte>", "—",
           "Commentaire affiché sous le titre : commune, département… "
           "Accepte <it>, <bf>, <ss>, <br>.",
           exemple='"Commune, département, pays"'),
    Option("legend", E, F_TITRE, "<on/off/all>", "off",
           "Légende des symboles : ceux du dessin (on) ou tous (all).",
           ("on", "off", "all")),
    Option("scale-bar", E, F_TITRE, "<longueur> <unité>", "—",
           "Longueur de l'échelle graphique.",
           ("5 m", "10 m", "20 m", "50 m", "100 m"), "20 m"),
    Option("grid", E, F_GRILLE, "<off/top/bottom>", "off",
           "Grille : sans, par-dessus ou par-dessous le dessin.",
           ("off", "bottom", "top")),
    Option("grid-size", E, F_GRILLE, "<x> <y> <z> <unité>",
           "celle de l'échelle graphique", "Pas de la grille.",
           ("1 1 1 m", "10 10 10 m", "50 50 50 m", "100 100 100 m"),
           "10 10 10 m"),
    Option("debug", E, F_CONTROLE,
           "<on/all/first/second/scrap-names/station-names/off>", "off",
           "Aide au dessin : noms des stations, noms des scraps, ou "
           "déformation appliquée par Therion.",
           ("off", "station-names", "scrap-names", "on", "all", "first",
            "second")),
    Option("copy", E, F_PERSO, "<nom d'un layout>", "—",
           "Reprend les réglages d'une autre mise en page. Ceux écrits ici "
           "l'emportent.", identite=-1),

    # ── courant ─────────────────────────────────────────────────────
    Option("rotate", C, F_ECHELLE, "<degrés>", "0",
           "Tourne le dessin.", exemple="90"),
    Option("north", C, F_ECHELLE, "<true/grid>", "true",
           "Nord en haut de la feuille : géographique ou de la grille.",
           ("true", "grid")),
    Option("map-header", C, F_TITRE, "<x> <y> <position>", "0 100 nw",
           "Place du cartouche, en pourcentage du dessin (0 0 en bas à "
           "gauche, 100 100 en haut à droite), puis le coin ancré.",
           ("0 100 nw", "0 0 sw", "100 100 ne", "100 0 se", "0 0 off")),
    Option("map-header-bg", C, F_TITRE, "<on/off>", "off",
           "Fond opaque sous le cartouche.", OUI_NON),
    Option("map-image", C, F_TITRE, "<x> <y> <position> <fichier>", "—",
           "Insère une image ou un PDF, par exemple la coupe sur la feuille "
           "du plan.", exemple="100 0 se Outputs/coupe.pdf", identite=-1),
    Option("legend-width", C, F_TITRE, "<largeur> <unité>", "14 cm",
           "Largeur de la légende.", ("14 cm", "20 cm", "25 cm")),
    Option("legend-columns", C, F_TITRE, "<nombre>", "2",
           "Colonnes de la légende.", ("1", "2", "3", "4")),
    Option("statistics", C, F_TITRE, "<élément> <réglage>", "hide",
           "Statistiques du cartouche. Éléments : topo-length (développement "
           "et dénivelé), explo-length, explo, topo, carto, copyright, "
           "carto-count, copyright-count. Réglages : on, hide, off, ou un "
           "nombre de noms.",
           ("topo-length on", "topo-length hide", "explo-length on",
            "explo-length off", "topo all", "explo all", "carto all",
            "copyright all"), "topo-length on", identite=1),
    Option("language", C, F_TITRE, "<code>", "—",
           "Langue des textes ajoutés par Therion.",
           ("fr", "en", "es", "it", "de"), "fr"),
    Option("units", C, F_TITRE, "<metric/imperial>", "metric",
           "Unités affichées.", ("metric", "imperial")),
    Option("transparency", C, F_APPARENCE, "<on/off>", "on",
           "Laisse voir les galeries sous-jacentes.", OUI_NON),
    Option("opacity", C, F_APPARENCE, "<0 à 100>", "70",
           "Opacité des galeries quand la transparence est active.",
           ("50", "70", "75", "90", "100")),
    Option("color", C, F_APPARENCE, "<élément> <couleur>", "—",
           "Couleur d'un élément : map-fg (galeries), map-bg (fond), "
           "preview-above, preview-below, labels. Gris 0-100, [R V B] ou "
           "[C M J N] en pourcentage, ou hexadécimal. map-fg accepte aussi "
           "altitude, scrap, map ; map-bg accepte transparent.",
           ("map-fg altitude", "map-fg scrap", "map-fg [100 100 80]",
            "map-bg transparent", "map-bg 85", "labels on"),
           "map-fg [100 100 80]", alias=("colour",), identite=1),
    Option("color-legend", C, F_APPARENCE, "<smooth/discrete/off/on>",
           "smooth", "Légende des couleurs quand les galeries sont colorées "
           "par altitude, scrap ou map.", ("smooth", "discrete", "off", "on"),
           alias=("colour-legend",)),
    Option("grid-coords", C, F_GRILLE, "<off/border/all>", "off",
           "Où écrire les coordonnées de la grille.",
           ("off", "border", "all")),
    Option("cs", C, F_GRILLE, "<système de coordonnées>", "—",
           "Système des coordonnées données à origin et grid-origin.",
           ("EPSG:2154", "UTM31", "UTM32", "long-lat"), "EPSG:2154"),
    Option("surface", C, F_APPARENCE, "<top/bottom/off>", "off",
           "Affiche l'image de surface au-dessus ou en dessous du dessin.",
           ("off", "bottom", "top")),
    Option("surface-opacity", C, F_APPARENCE, "<0 à 100>", "70",
           "Opacité de l'image de surface.", ("30", "50", "70", "100")),
    Option("symbol-set", C, F_SYMBOLES, "<jeu>", "UIS",
           "Jeu de symboles. Attention aux majuscules.",
           ("UIS", "ASF", "AUT", "BCRA", "NSS", "NZSS", "SBE", "SKBB")),
    Option("symbol-hide", C, F_SYMBOLES,
           "<point/line/area/group/special> <type>", "—",
           "Cache un symbole ou un groupe. Groupes : all, centerline, "
           "cave-centerline, surface-centerline, sections, water, "
           "speleothems, passage-fills, ice, sediments, equipment, text. "
           "point flag:entrance vise les stations marquées.",
           ("line survey", "point cave-station", "group centerline",
            "group surface-centerline", "group text"),
           "line survey", identite=2),
    Option("symbol-show", C, F_SYMBOLES,
           "<point/line/area/group/special> <type>", "—",
           "Montre un symbole ou un groupe caché par défaut.",
           ("line survey", "point cave-station", "group centerline",
            "point flag:continuation"), "group centerline", identite=2),
    Option("layers", C, F_PDF, "<on/off>", "on",
           "Calques dans le PDF, que l'on peut masquer à la lecture.",
           OUI_NON),
    Option("survey-level", C, F_CONTROLE, "<nombre/all>", "0",
           "Niveaux de survey écrits à côté du nom des stations.",
           ("0", "1", "2", "all")),
    Option("sketches", C, F_CONTROLE, "<on/off>", "off",
           "Affiche les croquis scannés, déformés comme le dessin.", OUI_NON),

    # ── avancé ──────────────────────────────────────────────────────
    Option("symbol-assign", A, F_SYMBOLES,
           "<point/line/area/group/special> <type> <jeu>", "—",
           "Prend un symbole précis dans un autre jeu.",
           exemple="point pillar AUT", identite=2),
    Option("symbol-color", A, F_SYMBOLES,
           "<point/line/area/group/special> <type> <couleur>", "—",
           "Couleur d'un symbole.",
           exemple="line water-flow [17 46 100]", alias=("symbol-colour",),
           identite=2),
    Option("min-symbol-scale", A, F_SYMBOLES, "<XS/S/M/L/XL>", "—",
           "Cache les points et lignes plus petits que cette taille.",
           ("XS", "S", "M", "L", "XL"), "M"),
    Option("fonts-setup", A, F_TITRE,
           "<minuscule> <petit> <normal> <grand> <énorme>",
           "selon l'échelle", "Tailles des textes, en points.",
           exemple="7 8 10 14 20"),
    Option("color-model", A, F_APPARENCE, "<cmyk/rgb/grayscale>", "cmyk",
           "Modèle de couleur : cmyk pour l'impression, rgb pour l'écran.",
           ("cmyk", "rgb", "grayscale"), alias=("colour-model",)),
    Option("color-profile", A, F_APPARENCE,
           "<cmyk/rgb/grayscale> <fichier>", "—",
           "Profil ICC appliqué au dessin.", alias=("colour-profile",),
           identite=1),
    Option("smooth-shading", A, F_APPARENCE, "<off/quick>", "quick",
           "Dégradé continu des couleurs d'altitude à l'intérieur d'un scrap.",
           ("quick", "off")),
    Option("grid-origin", A, F_GRILLE, "<x> <y> <z> <unité>", "—",
           "Coordonnées de l'origine de la grille.", exemple="0 0 0 m"),
    Option("origin", A, F_PAGE, "<x> <y> <z> <unité>", "—",
           "Origine du découpage en pages de l'atlas.", exemple="0 0 0 m"),
    Option("origin-label", A, F_PAGE, "<x> <y>", "0 0",
           "Repère de la page placée à l'origine (nombre ou lettre)."),
    Option("size", A, F_PAGE, "<largeur> <hauteur> <unité>", "18 22.2 cm",
           "Taille du dessin par page de l'atlas."),
    Option("overlap", A, F_PAGE, "<valeur> <unité>", "1 cm",
           "Recouvrement des pages de l'atlas, ou marge autour du plan."),
    Option("page-setup", A, F_PAGE,
           "<papier l h> <page l h> <marge gauche haut> <unité>",
           "21 29.7 20 28.7 0.5 0.5 cm", "Format du papier et marges."),
    Option("page-numbers", A, F_PAGE, "<on/off>", "on",
           "Numérote les pages de l'atlas.", OUI_NON),
    Option("page-grid", A, F_PAGE, "<on/off>", "off",
           "Dessine sur le plan le découpage de l'atlas.", OUI_NON),
    Option("exclude-pages", A, F_PAGE, "<on/off> <liste>", "—",
           "Saute des pages de l'atlas.", exemple="on 2,4-7,9"),
    Option("title-pages", A, F_PAGE, "<on/off>", "off",
           "Page de titre avant chaque chapitre de l'atlas.", OUI_NON),
    Option("own-pages", A, F_PAGE, "<nombre>", "0",
           "Pages ajoutées à la main avant l'atlas, pour la numérotation."),
    Option("nav-factor", A, F_PAGE, "<facteur>", "30",
           "Réduction du plan de navigation de l'atlas."),
    Option("nav-size", A, F_PAGE, "<x> <y>", "2 2",
           "Pages voisines montrées par le plan de navigation."),
    Option("doc-keywords", A, F_PDF, "<texte>", "—",
           "Mots-clés du document PDF.", exemple='"karst, topographie"'),
    Option("doc-subject", A, F_PDF, "<texte>", "—",
           "Sujet du document PDF.", exemple='"Topographie souterraine"'),
    Option("geospatial", A, F_PDF, "<on/off>", "on",
           "PDF géoréférencé, lisible dans QGIS. Therion 6.3 ou plus "
           "récent.", OUI_NON),
    Option("code", A, F_PERSO, "<metapost/tex-map/tex-atlas> … endcode", "—",
           "Bloc de code MetaPost ou TeX pour redéfinir symboles et "
           "cartouche. Se modifie dans l'onglet Texte.", identite=-1),
]

# ═══════════════════════════════════════════════════════════════════════
#   2) SUR UNE LIGNE export
# ═══════════════════════════════════════════════════════════════════════

#: Types d'export, avec leurs formats. Le premier format est celui par défaut.
EXPORTS = {
    "map": ("Plan ou coupe",
            ("pdf", "svg", "xhtml", "dxf", "esri", "kml", "survex", "xvi",
             "bbox", "th2")),
    "model": ("Modèle 3D",
              ("loch", "survex", "esri", "kml", "dxf", "vrml", "compass",
               "3dmf", "xtherion")),
    "atlas": ("Atlas en plusieurs pages", ("pdf",)),
    "database": ("Base de données", ("sql", "csv")),
    "cave-list": ("Liste des cavités", ("html", "txt", "kml", "dbf")),
    "survey-list": ("Liste des surveys", ("html", "txt", "dbf")),
    "continuation-list": ("Liste des continuations",
                          ("html", "txt", "kml", "dbf")),
}

#: Ce que chaque format donne, en une ligne.
FORMATS = {
    "pdf": "document à imprimer", "svg": "dessin vectoriel",
    "xhtml": "SVG dans une page web, avec légende",
    "dxf": "DAO", "esri": "shapefiles pour QGIS (un dossier)",
    "kml": "Google Earth", "survex": "fichier .3d pour Aven",
    "xvi": "fond de dessin pour xtherion", "bbox": "emprise du dessin",
    "th2": "scraps au format Therion", "loch": "modèle .lox pour Loch",
    "vrml": "3D générique", "compass": "Compass (.plt)",
    "3dmf": "QuickDraw 3D", "xtherion": "aperçu pour xtherion",
    "sql": "base SQL", "csv": "tableau",
    "html": "page web", "txt": "texte", "dbf": "table dBase",
}

EXTENSIONS = {
    "pdf": ".pdf", "svg": ".svg", "xhtml": ".xhtml", "dxf": ".dxf",
    "esri": "", "kml": ".kml", "survex": ".3d", "xvi": ".xvi",
    "bbox": ".txt", "th2": ".th2", "loch": ".lox", "vrml": ".wrl",
    "compass": ".plt", "3dmf": ".3dmf", "xtherion": ".xth", "sql": ".sql",
    "csv": ".csv", "html": ".html", "txt": ".txt", "dbf": ".dbf",
}

CARTES = ("map", "atlas")
LISTES = ("cave-list", "survey-list", "continuation-list")
TOUS = tuple(EXPORTS)

#: Options d'export : `alias` donne les autres orthographes admises.
#: `famille` sert ici à dire à quels types d'export l'option s'applique.
EXPORT = [
    Option("-projection", E, CARTES, "<projection>", "plan",
           "Ce qu'on dessine : plan, coupe développée (extended), coupe "
           "projetée dans une direction de visée ([elevation 45]), ou none.",
           ("plan", "extended", "[elevation 0]", "none"), alias=("-proj",)),
    Option("-fmt", E, TOUS, "<format>", "selon l'extension",
           "Format du fichier produit.", alias=("-format",)),
    Option("-o", E, TOUS, "<fichier>", "cave.<extension>",
           "Fichier produit, ou dossier pour des shapefiles. Therion crée le "
           "dossier s'il manque.", alias=("-output",)),
    Option("-layout", E, CARTES, "<nom>", "—",
           "Mise en page à utiliser."),
    Option("-layout-", C, CARTES, "<option> <valeur>", "—",
           "N'importe quelle option de mise en page, pour cet export "
           "seulement : -layout-scale 1 500.", exemple="scale 1 500",
           identite=-1),
    Option("-enable", C, ("model", "map"), "<éléments>", "—",
           "Ajoute des éléments. Modèle : walls, centerline, "
           "cave-centerline, surface-centerline, splay-shots, entrances, "
           "surface, all. Plan en KML : entrances, all.",
           ("walls", "centerline", "splay-shots", "entrances", "surface",
            "all"), "splay-shots", identite=1),
    Option("-disable", C, ("model", "map"), "<éléments>", "—",
           "Retire des éléments, mêmes noms que -enable.",
           ("walls", "centerline", "surface-centerline", "splay-shots",
            "entrances", "surface", "all"), "surface-centerline", identite=1),
    Option("-wall-source", C, ("model",), "<maps/centerline/splays/all>",
           "all", "D'où viennent les parois : dessins, dimensions relevées "
           "ou antennes.", ("all", "maps", "centerline", "splays", "scans")),
    Option("-encoding", A, TOUS, "<encodage>", "selon l'export",
           "Encodage du texte produit.", ("UTF-8", "ISO8859-1", "CP1252"),
           "UTF-8", alias=("-enc",)),
    Option("-cs", A, TOUS, "<système de coordonnées>", "celui du thconfig",
           "Système de coordonnées de sortie de cet export. Absent du "
           "manuel et refusé par Therion 6.2 : préférer la commande cs.",
           ("EPSG:2154", "UTM31", "UTM32"), "EPSG:2154"),
    Option("-attributes", A, LISTES, "<on/off>", "on",
           "Ajoute les attributs personnels à la liste.", OUI_NON,
           alias=("-attr",)),
    Option("-filter", A, LISTES, "<on/off>", "on",
           "Écarte les continuations sans commentaire.", OUI_NON),
    Option("-location", C, LISTES, "<on/off>", "off",
           "Ajoute les coordonnées des entrées à la liste des cavités.",
           OUI_NON),
    Option("-surveys", A, LISTES, "<on/off>", "on",
           "Montre la structure des surveys ; off donne la liste brute.",
           OUI_NON),
]

# ═══════════════════════════════════════════════════════════════════════
#   3) AU PREMIER NIVEAU DU FICHIER
# ═══════════════════════════════════════════════════════════════════════

F_DONNEES = "Données"
F_REGLAGE = "Réglages généraux"

GENERAL = [
    Option("source", E, F_DONNEES, "<fichier .th>", "—",
           "Fichier de données à lire. Forme longue : source … endsource, "
           "avec des commandes Therion à l'intérieur.",
           exemple="macavite-tot.th", identite=-1),
    Option("input", E, F_DONNEES, "<fichier>", "—",
           "Insère un autre fichier, par exemple config.thc.",
           exemple="config.thc", identite=-1),
    Option("cs", E, F_REGLAGE, "<système de coordonnées>",
           "le premier trouvé dans les données",
           "Système de coordonnées de **toutes** les sorties. En France : "
           "EPSG:2154 (Lambert-93).",
           ("EPSG:2154", "UTM31", "UTM32", "UTM30"), "EPSG:2154"),
    Option("select", E, F_DONNEES,
           "<survey ou map> [-recursive on/off] [-map-level n]", "tout",
           "Limite l'export à une map ou un survey. Vaut pour **tous** les "
           "exports du fichier, avant comme après la ligne.",
           exemple="macarte@macavite", identite=-1),
    Option("unselect", C, F_DONNEES, "<survey ou map> [-recursive on/off]",
           "—", "Retire un survey ou une map de la sélection.",
           exemple="macarte@macavite", identite=-1),
    Option("export", E, F_DONNEES, "<type> [options]", "—",
           "Produit un fichier. Voir les options d'export.", identite=-1),
    Option("layout", E, F_REGLAGE, "<nom> … endlayout", "—",
           "Mise en page des plans et coupes. Voir les options de mise en "
           "page.", identite=-1),
    Option("encoding", C, F_REGLAGE, "<encodage>", "—",
           "Encodage de ce fichier, sur la première ligne.",
           ("utf-8", "ISO8859-1", "CP1252"), "utf-8"),
    Option("language", C, F_REGLAGE, "<code>", "—",
           "Langue des textes de toutes les sorties.",
           ("fr", "en", "es", "it", "de"), "fr"),
    Option("maps", C, F_REGLAGE, "<on/off>", "on",
           "off ignore les maps et dessine tous les scraps : utile pour "
           "trouver une erreur dans une map.", OUI_NON),
    Option("maps-offset", C, F_REGLAGE, "<on/off>", "on",
           "off remet à leur place les galeries dessinées en décalé.",
           OUI_NON),
    Option("log", C, F_REGLAGE, "extend", "—",
           "Écrit dans therion.log le détail de la coupe développée.",
           ("extend",), "extend"),
    Option("text", A, F_REGLAGE, "<langue> <texte Therion> <mon texte>", "—",
           "Remplace un texte de Therion par le vôtre.",
           exemple='fr "point station" "station"', identite=2),
    Option("lookup", A, F_REGLAGE, "<type>[:<nom>] … endlookup", "—",
           "Échelle de couleurs personnelle pour altitude, explo-date, "
           "topo-date, map ou scrap.", identite=1),
    Option("scrap-sort", A, F_REGLAGE, "<on/off>", "on",
           "Range les scraps par altitude quand aucune map n'existe.",
           OUI_NON),
    Option("sketch-warp", A, F_REGLAGE, "<line/plaquette>", "line",
           "Méthode de déformation des dessins.", ("line", "plaquette")),
    Option("sketch-colors", A, F_REGLAGE, "<nombre>", "—",
           "Réduit les couleurs des croquis pour alléger le PDF.",
           ("16", "64", "256"), "64"),
    Option("setup3d", A, F_REGLAGE, "<mètres>", "—",
           "Finesse des parois du modèle 3D.", exemple="1"),
    Option("system", A, F_REGLAGE, "<commande>", "—",
           "Lance une commande du système pendant la compilation, par "
           "exemple pour ouvrir le PDF.", identite=-1),
]


def par_nom(catalogue, nom):
    """L'option de ce nom, alias compris, ou None."""
    for option in catalogue:
        if nom == option.nom or nom in option.alias:
            return option
    if catalogue is EXPORT and nom.startswith("-layout-"):
        return par_nom(EXPORT, "-layout-")
    return None


def filtrer(catalogue, texte="", niveau=AVANCE, sauf=()):
    """Options jusqu'à un niveau, ou toutes celles que `texte` retrouve.

    Une recherche ignore le niveau : quand on tape un mot, on veut trouver.
    """
    texte = texte.strip().lower()
    sortie = []
    for option in catalogue:
        if option.nom in sauf:
            continue
        if texte:
            foin = " ".join((option.nom, option.aide, str(option.famille),
                             " ".join(option.valeurs))
                            + option.alias).lower()
            if all(mot in foin for mot in texte.split()):
                sortie.append(option)
        elif option.niveau <= niveau:
            sortie.append(option)
    return sorted(sortie, key=lambda o: (o.niveau, str(o.famille), o.nom))


def fiche_markdown():
    """Texte de `docs/Options_thconfig.md`, généré pour rester à jour."""
    def tableau(options):
        lignes = ["| Option | Syntaxe | Par défaut | À quoi ça sert |",
                  "| --- | --- | --- | --- |"]
        for o in options:
            nom = "`%s`" % o.nom
            if o.nom == "-layout-":
                nom = "`-layout-…`"
            if o.alias:
                nom += " (ou %s)" % ", ".join("`%s`" % a for a in o.alias)
            lignes.append("| %s | `%s` | %s | %s |" % (
                nom, o.syntaxe.replace("|", "\\|"),
                o.defaut, o.aide.replace("|", "\\|").replace("<", "&lt;")))
        return lignes

    t = ["---", "title: Options du thconfig", "nav_order: 3", "---", "",
         "# Toutes les options d'un thconfig", "",
         "Cette fiche est produite depuis le catalogue du plugin "
         "(`therion_options.py`), lui-même contrôlé contre les mots-clés du "
         "code source de Therion. Dans l'onglet **Therion**, seules les "
         "options *essentielles* s'affichent d'emblée ; les autres se "
         "trouvent avec **Ajouter une option**.", "",
         "%d options de mise en page, %d options d'export et %d commandes "
         "générales." % (len(LAYOUT), len(EXPORT), len(GENERAL)), ""]
    for titre, catalogue in (("Commandes générales", GENERAL),
                             ("Options d'une ligne export", EXPORT),
                             ("Options de mise en page (layout)", LAYOUT)):
        t += ["## " + titre, ""]
        for niveau in (ESSENTIEL, COURANT, AVANCE):
            choix = [o for o in catalogue if o.niveau == niveau]
            if choix:
                t += ["### %s : %s" % (titre.split(" (")[0],
                                       NIVEAUX[niveau]), ""]
                t += tableau(choix) + [""]
    t += ["## Types et formats d'export", "",
          "| Type | Ce que c'est | Formats |", "| --- | --- | --- |"]
    for nom, (libelle, formats) in EXPORTS.items():
        t.append("| `%s` | %s | %s |" % (
            nom, libelle, ", ".join("`%s`" % f for f in formats)))
    t += ["", "| Format | Ce que ça donne |", "| --- | --- |"]
    t += ["| `%s` | %s |" % kv for kv in FORMATS.items()]
    return "\n".join(t) + "\n"
