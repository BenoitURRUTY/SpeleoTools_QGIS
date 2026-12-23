---
title: Import Therion
nav_order: 4
---

# Import des exports Therion

Transforme les shapefiles exportés par Therion en GeoPackages propres, stylés et
organisés dans le panneau des couches de QGIS.

Inspiré du script **pyThGIS** de Xavier Robert
(DOI : 10.5281/zenodo.15078040), réécrit ici avec les seuls outils de QGIS : depuis la
version 1.2, ni geopandas ni pandas ne sont nécessaires.

## Notice d'utilisation

### Préparer l'export dans Therion

Exporter la topographie en **Shapefile**, en 2D (plan) et en 3D (modèle), dans un
**même dossier** — l'onglet [Therion](Therion.md) le fait pour vous. Le plugin attend
les noms de fichiers produits par Therion ; il en faut au moins un, plan ou modèle 3D :

| Fichier | Rôle | Obligatoire |
| --- | --- | --- |
| `outline2d.shp` | contour de chaque scrap ; sans lui, pas de découpe | non |
| `lines2d.shp` | lignes du dessin (parois, écoulements, centerlines…) | non |
| `areas2d.shp` | surfaces (eau, éboulis…) | non |
| `points2d.shp` | symboles ponctuels | non |
| `stations3d.shp` | stations du cheminement | non |
| `shots3d.shp` | visées | non |
| `walls3d.shp` | maillage des parois | non |

### Marche à suivre (Base → Import Therion)

1. **Dossier SHP Therion** : le dossier d'export.
2. **Dossier sortie GPKG** : vide = sous-dossier `GPKG/` à côté de l'export.
3. **Styles** : les chemins vers les `.qml` fournis sont pré-remplis ; ils restent
   modifiables.
4. Options :
   - **Encodage des attributs** : « Détection automatique » convient dans presque
     tous les cas ; forcer une valeur si les accents ressortent en « Ã© » ou en « ? » ;
   - **Réparer les géométries** : passe les polygones par `native:fixgeometries`. Les
     points et les lignes n'y passent plus depuis la 1.8 : l'outil effaçait l'altitude
     des stations et supprimait les visées verticales, donc les puits ;
   - **Calculer altitude** : ajoute `_ALT`, `_EASTING`, `_NORTHING` aux points et aux
     stations ;
   - **Grouper les couches** : crée un groupe nommé, avec deux sous-groupes 2D et 3D.
5. **Importer les sorties Therion**.

### Ce qui sort

```
GPKG/
├── lines2dMasked.gpkg     # lignes découpées sur l'outline
├── areas2dMasked.gpkg     # aires découpées
├── points2dAlt.gpkg       # points + _ALT / _EASTING / _NORTHING
├── stations3dAlt.gpkg     # stations + mêmes champs
├── shots3d.gpkg           # visées
├── outline2d.gpkg         # contours
└── walls3d.shp (+ dbf, prj, shx)   # copié tel quel
```

Les couches sont chargées dans un groupe :

```
📁 Ma Grotte
  📁 2D    Points · Lignes · Aires · Outline
  📁 3D    Stations · Cheminements · Parois
```

Le groupe se pose en haut du panneau, les points au-dessus et l'outline en fond.

## Méthode

Tout l'enchaînement est dans `importer_therion()` (`speleo_tools.py`) et n'utilise
que des algorithmes natifs de QGIS, visibles dans la boîte à outils.

### 1. Lecture et réparation

Chaque shapefile est ouvert comme `QgsVectorLayer`. Si la réparation est demandée,
`native:fixgeometries` (méthode « structure ») produit une couche temporaire
corrigée : auto-intersections, anneaux mal orientés, doublons de sommets. Les exports
Therion en contiennent régulièrement, surtout sur les scraps complexes ; sans
réparation, les découpes échouent.

### 2. Découpe des lignes sur l'outline

C'est l'étape qui demande le plus d'explications, car elle applique une règle
métier de Therion.

**a) Ce qui ne doit jamais être découpé.** Une expression est construite d'après les
champs réellement présents dans la couche :

```
"_TYPE" IN ('centerline', 'water-flow', 'label', 'wall')  OR  "_CLIP" = 'off'
```

Les centerlines traversent les scraps, les écoulements et les étiquettes aussi, et
les parois forment le contour lui-même, et `_CLIP = off` est la consigne explicite de Therion « ne pas rogner ». Ces entités sont
mises de côté intactes (`native:extractbyexpression`).

**b) Le reste est découpé.** `native:intersection` croise les lignes avec les
outlines, en préfixant `ol_` les champs venus de l'outline. Chaque morceau porte donc
à la fois son `_SCRAP_ID` d'origine et l'`ol__ID` du scrap qui l'a découpé.

**c) Filtre par scrap.** On ne garde que `"_SCRAP_ID" = "ol__ID"` : une ligne n'est
conservée que là où elle tombe dans **son propre** scrap, pas dans celui du voisin.
Sans ce filtre, les zones de recouvrement entre scraps produiraient des doublons.

Les scraps sans contour n'ont rien à croiser : leurs dessins sont gardés entiers. Une
ligne réduite à un point, que QGIS juge invalide, n'arrête pas la découpe.

**d) Nettoyage et fusion.** Les champs `ol_*` sont supprimés
(`native:deletecolumn`) pour retrouver le schéma d'origine, puis les deux jeux
(non découpé + découpé) sont réunis par `native:mergevectorlayers`.

Les aires suivent le même chemin, sans l'étape (a).

Si l'intersection échoue — géométries irréparables, champs absents — le journal le
dit et les entités brutes sont conservées : mieux vaut un dessin non rogné qu'un
dessin perdu.

### 3. Encodage du texte

**La cause du problème.** Therion écrit les attributs en UTF-8, mais laisse
l'octet 29 de l'en-tête DBF — le *language driver ID* — à `0x57`, c'est-à-dire
« ANSI ». Le fichier ment donc sur son contenu. QGIS, qui croit la déclaration, lit
les octets UTF-8 comme du Windows-1252 : « é » (0xC3 0xA9) devient « Ã© ». Aucun
réglage de QGIS ne corrige cela durablement, puisque le défaut est dans le fichier.
Cela se voit sur les noms de stations, les étiquettes `_TEXT` et les commentaires.

**La règle appliquée : le contenu prime sur la déclaration.** Un texte réellement
encodé en Windows-1252 avec des accents n'est presque jamais une séquence UTF-8
valide (`0xE9` doit y être suivi de deux octets de continuation), alors qu'un texte
UTF-8 est toujours lisible — mal — comme du Windows-1252. Le test « ces octets
sont-ils du UTF-8 valide ? » tranche donc dans le bon sens, et il permet d'écarter
une déclaration fausse.

`detect_dbf_encoding()` (`speleo_encoding.py`) procède ainsi :

1. **les octets du `.dbf` sont-ils du UTF-8 valide, avec au moins un caractère non
   ASCII ?** → UTF-8, quelles que soient les déclarations. C'est le cas Therion, et le
   journal le signale : « encodage UTF-8 (octets valides en UTF-8 — déclaration
   ignorée : en-tête DBF annonçait cp1252) » ;
2. sinon, **le fichier `.cpg`** s'il existe, après normalisation des graphies
   courantes (`utf8`, `65001`, `ANSI`, `1252`…). Un `.cpg` qui annonce de l'UTF-8 alors
   que le contenu n'en est pas est écarté à son tour ;
3. sinon, **l'octet 29 de l'en-tête** : `0x03` et `0x57` désignent Windows-1252,
   d'autres valeurs les pages de code DOS ;
4. sinon, **Windows-1252**, encodage des vieux exports Windows.

Si le fichier ne contient aucun caractère non ASCII, la question ne se pose pas et la
fonction répond UTF-8.

L'encodage retenu est appliqué avec `setProviderEncoding()` avant toute lecture, et
**écrit dans le journal avec sa justification**. La réparation des géométries reçoit
la couche déjà ouverte, et non le chemin du fichier, pour que le texte déjà décodé
soit conservé.

Le choix manuel de l'onglet (UTF-8, Windows-1252, ISO-8859-1, système) court-circuite
la détection : utile pour un export exotique, ou pour vérifier une hypothèse.

En sortie, la question disparaît : le GeoPackage est **toujours en UTF-8**, par
définition du format. Les fichiers annexes du shapefile `walls3d`, copié tel quel,
incluent désormais le `.cpg` s'il existe.

Trois cas sont vérifiés par les tests (`tests/run_qgis_plugin_tests.py`) : shapefile
UTF-8 avec `.cpg`, shapefile Windows-1252 sans `.cpg`, et shapefile UTF-8 dont
l'en-tête déclare ANSI — la configuration exacte des exports Therion.

### 4. Altitudes des points et des stations

`_therion_add_alt_fields()` recopie la couche en mémoire et ajoute trois champs
calculés depuis la **géométrie**, pas depuis un MNT :

- `_ALT` : la coordonnée Z du premier sommet, arrondie à l'entier et stockée en
  texte (le format attendu par les étiquettes Therion) ; vide si la géométrie n'est
  pas 3D ;
- `_EASTING`, `_NORTHING` : X et Y du même sommet.

Ces champs servent à étiqueter les stations et à les exploiter en tableur.

### 5. Conversion et copie

Chaque couche est écrite en GeoPackage (`QgsVectorFileWriter`, encodage UTF-8, un
fichier par couche pour rester lisible). `walls3d.shp` est **copié tel quel** avec ses
fichiers annexes : ce maillage 3D (multipatch) ne se convertit pas proprement en
GeoPackage.

### 6. Chargement et styles

Les couches sont ajoutées au projet, éventuellement dans un groupe, et reçoivent leur
style QML (`loadNamedStyle`). Comme QGIS insère chaque nouvelle couche **en haut** du
groupe, l'ajout se fait dans l'ordre inverse de l'affichage souhaité : outline,
aires, lignes, points.

### Limites

- les noms de fichiers sont ceux de Therion : un export renommé n'est pas reconnu ;
- la découpe suppose la présence de `_SCRAP_ID` et `_ID` ; sans eux, les lignes sont
  seulement intersectées avec l'ensemble des outlines, sans filtre par scrap ;
- la détection raisonne sur l'ensemble du `.dbf` : un fichier qui mélangerait deux
  encodages, ce qui n'arrive qu'après bricolage, serait lu comme du Windows-1252 ;
- l'import ne recalcule rien : il met en forme. La géométrie reste celle que Therion
  a calculée, avec ses bouclages déjà compensés.
