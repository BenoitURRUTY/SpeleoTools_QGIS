---
title: Options du thconfig
nav_order: 3
---

# Toutes les options d'un thconfig

Cette fiche est produite depuis le catalogue du plugin (`therion_options.py`), lui-même contrôlé contre les mots-clés du code source de Therion. Dans l'onglet **Therion**, seules les options *essentielles* s'affichent d'emblée ; les autres se trouvent avec **Ajouter une option**.

59 options de mise en page, 14 options d'export et 19 commandes générales.

## Commandes générales

### Commandes générales : essentiel

| Option | Syntaxe | Par défaut | À quoi ça sert |
| --- | --- | --- | --- |
| `source` | `<fichier .th>` | — | Fichier de données à lire. Forme longue : source … endsource, avec des commandes Therion à l'intérieur. |
| `input` | `<fichier>` | — | Insère un autre fichier, par exemple config.thc. |
| `cs` | `<système de coordonnées>` | le premier trouvé dans les données | Système de coordonnées de **toutes** les sorties. En France : EPSG:2154 (Lambert-93). |
| `select` | `<survey ou map> [-recursive on/off] [-map-level n]` | tout | Limite l'export à une map ou un survey. Vaut pour **tous** les exports du fichier, avant comme après la ligne. |
| `export` | `<type> [options]` | — | Produit un fichier. Voir les options d'export. |
| `layout` | `<nom> … endlayout` | — | Mise en page des plans et coupes. Voir les options de mise en page. |

### Commandes générales : courant

| Option | Syntaxe | Par défaut | À quoi ça sert |
| --- | --- | --- | --- |
| `unselect` | `<survey ou map> [-recursive on/off]` | — | Retire un survey ou une map de la sélection. |
| `encoding` | `<encodage>` | — | Encodage de ce fichier, sur la première ligne. |
| `language` | `<code>` | — | Langue des textes de toutes les sorties. |
| `maps` | `<on/off>` | on | off ignore les maps et dessine tous les scraps : utile pour trouver une erreur dans une map. |
| `maps-offset` | `<on/off>` | on | off remet à leur place les galeries dessinées en décalé. |
| `log` | `extend` | — | Écrit dans therion.log le détail de la coupe développée. |

### Commandes générales : avancé

| Option | Syntaxe | Par défaut | À quoi ça sert |
| --- | --- | --- | --- |
| `text` | `<langue> <texte Therion> <mon texte>` | — | Remplace un texte de Therion par le vôtre. |
| `lookup` | `<type>[:<nom>] … endlookup` | — | Échelle de couleurs personnelle pour altitude, explo-date, topo-date, map ou scrap. |
| `scrap-sort` | `<on/off>` | on | Range les scraps par altitude quand aucune map n'existe. |
| `sketch-warp` | `<line/plaquette>` | line | Méthode de déformation des dessins. |
| `sketch-colors` | `<nombre>` | — | Réduit les couleurs des croquis pour alléger le PDF. |
| `setup3d` | `<mètres>` | — | Finesse des parois du modèle 3D. |
| `system` | `<commande>` | — | Lance une commande du système pendant la compilation, par exemple pour ouvrir le PDF. |

## Options d'une ligne export

### Options d'une ligne export : essentiel

| Option | Syntaxe | Par défaut | À quoi ça sert |
| --- | --- | --- | --- |
| `-projection` (ou `-proj`) | `<projection>` | plan | Ce qu'on dessine : plan, coupe développée (extended), coupe projetée dans une direction de visée ([elevation 45]), ou none. |
| `-fmt` (ou `-format`) | `<format>` | selon l'extension | Format du fichier produit. |
| `-o` (ou `-output`) | `<fichier>` | cave.<extension> | Fichier produit, ou dossier pour des shapefiles. Therion crée le dossier s'il manque. |
| `-layout` | `<nom>` | — | Mise en page à utiliser. |

### Options d'une ligne export : courant

| Option | Syntaxe | Par défaut | À quoi ça sert |
| --- | --- | --- | --- |
| `-layout-…` | `<option> <valeur>` | — | N'importe quelle option de mise en page, pour cet export seulement : -layout-scale 1 500. |
| `-enable` | `<éléments>` | — | Ajoute des éléments. Modèle : walls, centerline, cave-centerline, surface-centerline, splay-shots, entrances, surface, all. Plan en KML : entrances, all. |
| `-disable` | `<éléments>` | — | Retire des éléments, mêmes noms que -enable. |
| `-wall-source` | `<maps/centerline/splays/all>` | all | D'où viennent les parois : dessins, dimensions relevées ou antennes. |
| `-location` | `<on/off>` | off | Ajoute les coordonnées des entrées à la liste des cavités. |

### Options d'une ligne export : avancé

| Option | Syntaxe | Par défaut | À quoi ça sert |
| --- | --- | --- | --- |
| `-encoding` (ou `-enc`) | `<encodage>` | selon l'export | Encodage du texte produit. |
| `-cs` | `<système de coordonnées>` | celui du thconfig | Système de coordonnées de sortie de cet export. Absent du manuel et refusé par Therion 6.2 : préférer la commande cs. |
| `-attributes` (ou `-attr`) | `<on/off>` | on | Ajoute les attributs personnels à la liste. |
| `-filter` | `<on/off>` | on | Écarte les continuations sans commentaire. |
| `-surveys` | `<on/off>` | on | Montre la structure des surveys ; off donne la liste brute. |

## Options de mise en page (layout)

### Options de mise en page : essentiel

| Option | Syntaxe | Par défaut | À quoi ça sert |
| --- | --- | --- | --- |
| `scale` | `<longueur dessin> <longueur réelle>` | 1 200 | Échelle du plan ou de la coupe imprimés. |
| `base-scale` | `<longueur dessin> <longueur réelle>` | — | Échelle à laquelle le dessin a été fait. Therion agrandit ou réduit traits et symboles du rapport scale / base-scale, comme une photocopie. |
| `doc-title` | `<texte>` | — | Titre du document PDF. |
| `doc-author` | `<texte>` | — | Auteur du document PDF. |
| `map-comment` | `<texte>` | — | Commentaire affiché sous le titre : commune, département… Accepte &lt;it>, &lt;bf>, &lt;ss>, &lt;br>. |
| `legend` | `<on/off/all>` | off | Légende des symboles : ceux du dessin (on) ou tous (all). |
| `scale-bar` | `<longueur> <unité>` | — | Longueur de l'échelle graphique. |
| `grid` | `<off/top/bottom>` | off | Grille : sans, par-dessus ou par-dessous le dessin. |
| `grid-size` | `<x> <y> <z> <unité>` | celle de l'échelle graphique | Pas de la grille. |
| `debug` | `<on/all/first/second/scrap-names/station-names/off>` | off | Aide au dessin : noms des stations, noms des scraps, ou déformation appliquée par Therion. |
| `copy` | `<nom d'un layout>` | — | Reprend les réglages d'une autre mise en page. Ceux écrits ici l'emportent. |

### Options de mise en page : courant

| Option | Syntaxe | Par défaut | À quoi ça sert |
| --- | --- | --- | --- |
| `rotate` | `<degrés>` | 0 | Tourne le dessin. |
| `north` | `<true/grid>` | true | Nord en haut de la feuille : géographique ou de la grille. |
| `map-header` | `<x> <y> <position>` | 0 100 nw | Place du cartouche, en pourcentage du dessin (0 0 en bas à gauche, 100 100 en haut à droite), puis le coin ancré. |
| `map-header-bg` | `<on/off>` | off | Fond opaque sous le cartouche. |
| `map-image` | `<x> <y> <position> <fichier>` | — | Insère une image ou un PDF, par exemple la coupe sur la feuille du plan. |
| `legend-width` | `<largeur> <unité>` | 14 cm | Largeur de la légende. |
| `legend-columns` | `<nombre>` | 2 | Colonnes de la légende. |
| `statistics` | `<élément> <réglage>` | hide | Statistiques du cartouche. Éléments : topo-length (développement et dénivelé), explo-length, explo, topo, carto, copyright, carto-count, copyright-count. Réglages : on, hide, off, ou un nombre de noms. |
| `language` | `<code>` | — | Langue des textes ajoutés par Therion. |
| `units` | `<metric/imperial>` | metric | Unités affichées. |
| `transparency` | `<on/off>` | on | Laisse voir les galeries sous-jacentes. |
| `opacity` | `<0 à 100>` | 70 | Opacité des galeries quand la transparence est active. |
| `color` (ou `colour`) | `<élément> <couleur>` | — | Couleur d'un élément : map-fg (galeries), map-bg (fond), preview-above, preview-below, labels. Gris 0-100, [R V B] ou [C M J N] en pourcentage, ou hexadécimal. map-fg accepte aussi altitude, scrap, map ; map-bg accepte transparent. |
| `color-legend` (ou `colour-legend`) | `<smooth/discrete/off/on>` | smooth | Légende des couleurs quand les galeries sont colorées par altitude, scrap ou map. |
| `grid-coords` | `<off/border/all>` | off | Où écrire les coordonnées de la grille. |
| `cs` | `<système de coordonnées>` | — | Système des coordonnées données à origin et grid-origin. |
| `surface` | `<top/bottom/off>` | off | Affiche l'image de surface au-dessus ou en dessous du dessin. |
| `surface-opacity` | `<0 à 100>` | 70 | Opacité de l'image de surface. |
| `symbol-set` | `<jeu>` | UIS | Jeu de symboles. Attention aux majuscules. |
| `symbol-hide` | `<point/line/area/group/special> <type>` | — | Cache un symbole ou un groupe. Groupes : all, centerline, cave-centerline, surface-centerline, sections, water, speleothems, passage-fills, ice, sediments, equipment, text. point flag:entrance vise les stations marquées. |
| `symbol-show` | `<point/line/area/group/special> <type>` | — | Montre un symbole ou un groupe caché par défaut. |
| `layers` | `<on/off>` | on | Calques dans le PDF, que l'on peut masquer à la lecture. |
| `survey-level` | `<nombre/all>` | 0 | Niveaux de survey écrits à côté du nom des stations. |
| `sketches` | `<on/off>` | off | Affiche les croquis scannés, déformés comme le dessin. |

### Options de mise en page : avancé

| Option | Syntaxe | Par défaut | À quoi ça sert |
| --- | --- | --- | --- |
| `symbol-assign` | `<point/line/area/group/special> <type> <jeu>` | — | Prend un symbole précis dans un autre jeu. |
| `symbol-color` (ou `symbol-colour`) | `<point/line/area/group/special> <type> <couleur>` | — | Couleur d'un symbole. |
| `min-symbol-scale` | `<XS/S/M/L/XL>` | — | Cache les points et lignes plus petits que cette taille. |
| `fonts-setup` | `<minuscule> <petit> <normal> <grand> <énorme>` | selon l'échelle | Tailles des textes, en points. |
| `color-model` (ou `colour-model`) | `<cmyk/rgb/grayscale>` | cmyk | Modèle de couleur : cmyk pour l'impression, rgb pour l'écran. |
| `color-profile` (ou `colour-profile`) | `<cmyk/rgb/grayscale> <fichier>` | — | Profil ICC appliqué au dessin. |
| `smooth-shading` | `<off/quick>` | quick | Dégradé continu des couleurs d'altitude à l'intérieur d'un scrap. |
| `grid-origin` | `<x> <y> <z> <unité>` | — | Coordonnées de l'origine de la grille. |
| `origin` | `<x> <y> <z> <unité>` | — | Origine du découpage en pages de l'atlas. |
| `origin-label` | `<x> <y>` | 0 0 | Repère de la page placée à l'origine (nombre ou lettre). |
| `size` | `<largeur> <hauteur> <unité>` | 18 22.2 cm | Taille du dessin par page de l'atlas. |
| `overlap` | `<valeur> <unité>` | 1 cm | Recouvrement des pages de l'atlas, ou marge autour du plan. |
| `page-setup` | `<papier l h> <page l h> <marge gauche haut> <unité>` | 21 29.7 20 28.7 0.5 0.5 cm | Format du papier et marges. |
| `page-numbers` | `<on/off>` | on | Numérote les pages de l'atlas. |
| `page-grid` | `<on/off>` | off | Dessine sur le plan le découpage de l'atlas. |
| `exclude-pages` | `<on/off> <liste>` | — | Saute des pages de l'atlas. |
| `title-pages` | `<on/off>` | off | Page de titre avant chaque chapitre de l'atlas. |
| `own-pages` | `<nombre>` | 0 | Pages ajoutées à la main avant l'atlas, pour la numérotation. |
| `nav-factor` | `<facteur>` | 30 | Réduction du plan de navigation de l'atlas. |
| `nav-size` | `<x> <y>` | 2 2 | Pages voisines montrées par le plan de navigation. |
| `doc-keywords` | `<texte>` | — | Mots-clés du document PDF. |
| `doc-subject` | `<texte>` | — | Sujet du document PDF. |
| `geospatial` | `<on/off>` | on | PDF géoréférencé, lisible dans QGIS. Therion 6.3 ou plus récent. |
| `code` | `<metapost/tex-map/tex-atlas> … endcode` | — | Bloc de code MetaPost ou TeX pour redéfinir symboles et cartouche. Se modifie dans l'onglet Texte. |

## Types et formats d'export

| Type | Ce que c'est | Formats |
| --- | --- | --- |
| `map` | Plan ou coupe | `pdf`, `svg`, `xhtml`, `dxf`, `esri`, `kml`, `survex`, `xvi`, `bbox`, `th2` |
| `model` | Modèle 3D | `loch`, `survex`, `esri`, `kml`, `dxf`, `vrml`, `compass`, `3dmf`, `xtherion` |
| `atlas` | Atlas en plusieurs pages | `pdf` |
| `database` | Base de données | `sql`, `csv` |
| `cave-list` | Liste des cavités | `html`, `txt`, `kml`, `dbf` |
| `survey-list` | Liste des surveys | `html`, `txt`, `dbf` |
| `continuation-list` | Liste des continuations | `html`, `txt`, `kml`, `dbf` |

| Format | Ce que ça donne |
| --- | --- |
| `pdf` | document à imprimer |
| `svg` | dessin vectoriel |
| `xhtml` | SVG dans une page web, avec légende |
| `dxf` | DAO |
| `esri` | shapefiles pour QGIS (un dossier) |
| `kml` | Google Earth |
| `survex` | fichier .3d pour Aven |
| `xvi` | fond de dessin pour xtherion |
| `bbox` | emprise du dessin |
| `th2` | scraps au format Therion |
| `loch` | modèle .lox pour Loch |
| `vrml` | 3D générique |
| `compass` | Compass (.plt) |
| `3dmf` | QuickDraw 3D |
| `xtherion` | aperçu pour xtherion |
| `sql` | base SQL |
| `csv` | tableau |
| `html` | page web |
| `txt` | texte |
| `dbf` | table dBase |
