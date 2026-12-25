# SpeleoTools — Plugin QGIS pour la Spéléologie

Plugin QGIS complet pour l'analyse, la visualisation et la cartographie de données spéléologiques. SpeleoTools intègre des outils avancés pour l'import de données Therion, l'analyse de MNT, le calcul d'épaisseur de roche et la prospection.

## 📋 Table des matières

- [Description](#description)
- [Fonctionnalités](#fonctionnalités)
- [Prérequis](#prérequis)
- [Installation](#installation)
  - [Méthode 1 : Installation manuelle](#méthode-1--installation-manuelle)
- [Utilisation](#utilisation)
  - [Therion](#therion)
  - [Import Therion](#import-therion-1)
  - [Épaisseur de roche](#épaisseur-de-roche-1)
  - [Analyse MNT](#analyse-mnt-prospection)
  - [Topo ancienne](#topo-ancienne)
  - [Coupe géologique](#coupe-géologique-1)
- [Structure du projet](#structure-du-projet)
- [Auteur](#auteur)
- [Licence](#licence)
- [Contributions](#contributions)

## 📖 Notice

Site : **<https://benoiturruty.github.io/SpeleoTools_QGIS/>**

**Pour commencer : [prise en main rapide](docs/Prise_en_main.md).**

La documentation complète est dans [`docs/`](docs/) : une fiche par outil, chacune avec
une **notice d'utilisation** et une partie **méthode** qui détaille le calcul réellement
effectué (formules, paramètres, algorithmes appelés).

- [Notice générale](docs/Notice.md) — installation, conventions, où est le code
- [Onglet Therion](docs/Therion.md) et [toutes les options du thconfig](docs/Options_thconfig.md)
- [Convertir une topo](docs/Conversion.md) d'un autre logiciel vers Therion, ou l'inverse
- [Contrôler un projet](docs/Controle.md) : erreurs de saisie, boucles, jonctions, dessins
- [Atlas PDF](docs/Atlas.md) : plan d'ensemble et atlas d'une cavité dessinée dans Therion
- [Réunir des topos ou compléter un projet](docs/Reseau.md)
- [Import Therion](docs/Import_Therion.md) · [Épaisseur de roche](docs/Epaisseur_roche.md)
- [Visualisations MNT](docs/Visualisations_MNT.md)
- [Topo ancienne](docs/Topo_ancienne.md) et son [guide de calage](docs/Calage.md)
- [Prospection karstique](docs/Prospection.md) sur MNT et [sur nuage de points](docs/Prospection_nuage.md)
- [Coupe géologique](docs/Coupe_geologique.md) · [Coupe de cavité](docs/Coupe_speleo.md) · [Réorienter des couches](docs/Reorienter.md)
- [Boîte à outils Processing](docs/Processing.md)

## Description

**SpeleoTools** est un plugin QGIS conçu pour faciliter le travail des spéléologues, topographes de cavités et géologues. Il automatise de nombreuses tâches d'analyse spatiale liées à l'exploration souterraine.

### Pourquoi SpeleoTools ?

- ✅ **Therion depuis QGIS** : créer un projet depuis un `.th`, régler le thconfig, compiler, comprendre les erreurs, charger plan, 3D et coupe
- ✅ **Conversion vers Therion** : Visual Topo, TopoCalc'R, TopoDroid, Compass, Toporobot, GHTopo, PocketTopo, Survex, Walls, cSurvey et tableurs, anciens formats compris
- ✅ **Export** d'un relevé ou d'un projet Therion vers Survex, Compass et Visual Topo
- ✅ **Réunion de plusieurs relevés** en un seul réseau : visées communes, contradictions, jonctions, origine de chaque visée
- ✅ **Mise à jour d'un projet Therion** depuis un relevé plus récent, sans toucher au travail fait à la main
- ✅ **Contrôle d'un projet Therion** : erreurs de saisie, fautes probables dans les mauvaises boucles, écart de chaque jonction, dessins incomplets ou déformés
- ✅ **Plan, coupe et atlas en PDF** d'une cavité dessinée dans Therion : relief, légende, index des lieux, pages liées entre elles
- ✅ **Coupe + terrain** : le profil du sol au-dessus de la coupe développée ou projetée
- ✅ **Import Therion facilité** : conversion automatique SHP → GPKG avec styles
- ✅ **Épaisseur de roche** au-dessus de la cavité
- ✅ **Analyse MNT** : hillshade, SVF, VAT pour la prospection
- ✅ **Prospection** : cuvettes du MNT et trous du nuage LiDAR, classés
- ✅ **Coupe géologique** : coupe verticale le long d'un tracé, contacts orientés automatiquement
- ✅ **Topographies anciennes** : calage plan + coupe, retracé de la polygonale, reconstruction 3D

## La fenêtre

![La fenêtre de SpeleoTools](docs/images/fenetre.png)

Les outils sont rangés en trois familles, dans le menu de gauche comme dans la boîte à
outils de traitement :

| Famille | Outils |
| --- | --- |
| **Base** | Traitement MNT, Convertir une topo, Import Therion, Topo ancienne |
| **Avancé** | Therion dans QGIS, Contrôler un projet, Atlas PDF, Réunir ou compléter, Coupe de cavité, Épaisseur de roche |
| **En développement** | Prospection sur MNT, Prospection sur LiDAR, Coupe géologique |

Un clic sur le nom d'une famille l'ouvre ou la referme. La fenêtre rouvre là où vous
l'avez laissée. Le MNT choisi dans un outil l'est dans tous.

« En développement » veut dire : utilisable, mais les réglages et les résultats peuvent
encore changer, et sont à vérifier.

## Fonctionnalités

### 🗺️ Import Therion
basé sur le script développé par Xavier Robert : https://github.com/robertxa/pyThGIS

- Import des exports Therion (Shapefile) → GeoPackage
- Conversion automatique des couches 2D et 3D :
  - **2D** : points, lignes, aires, outline
  - **3D** : stations, cheminements (shots), parois (walls)
- Application de styles prédéfinis (QML)
- Organisation en groupes hiérarchiques (2D / 3D)
- Réparation automatique des géométries invalides
- Calcul d'altitude depuis MNT pour points et stations

### 📏 Épaisseur de roche

- Calcul automatique de l'épaisseur de roche au-dessus d'une cavité
- Échantillonnage du MNT pour chaque point/sommet
- Export GeoPackage avec attributs :
  - `src_elev` : altitude de surface (MNT)
  - `cave_elev` : altitude de la cavité
  - `thickness` : épaisseur calculée (m)
  - `fid_src` : identifiant source

### 🏔️ Analyse MNT

**Produits dérivés pour la prospection spéléologique :**

- **Hillshade** : ombrage du relief (azimut et angle configurables)
- **SVF (Sky View Factor)** : facteur de visibilité du ciel
- **VAT (Variance Angular Threshold)** : variance angulaire micro-relief

### ⛰ Coupe géologique

![Exemple de coupe](docs/images/coupe_publiable.png)

- Tracé choisi d'un clic sur la carte, profil extrait du MNT
- Carte géologique **vectorielle** (polygones + champ de formation) ou **image raster / WMS**
  (lecture des couleurs le long du tracé, table couleur → formation réutilisable)
- Orientation de chaque contact : mesure structurale si disponible, sinon plan ajusté
  sur le contact drapé sur le MNT (méthode des trois points généralisée), puis correction
  à la main dans une seconde fenêtre
- Plis : arcs concentriques de Busk quand un même contact est recoupé plusieurs fois,
  et **charnières imposées** à la main là où aucun affleurement ne répète le contact
- Failles : pendage et azimut lus dans la couche ou **estimés sur le MNT** (plan
  ajusté sur la trace drapée) ; rejet vertical, ou **chevauchement** transporté le long du plan de faille,
  qui redouble la série ; chaque compartiment est reconstruit à partir de ses propres
  affleurements
- **Propagation de la série** sous les affleurements à partir des épaisseurs de la
  colonne stratigraphique (courbes parallèles), avec arrêt automatique là où le pli
  se referme, et contrôle de l'écart à chaque contact observé
- **Projection des cavités et points 3D** dans un couloir de largeur réglable autour
  du tracé, écart au tracé conservé en attribut
- **Canevas SVG** à l'échelle (surface, contacts, failles seulement), en calques
  Inkscape, pour dessiner la suite à la main ; tracé manuel des failles dont le
  pendage est indéterminable ; ajout d'observations de terrain ou de galerie
- Couleurs reprises de la carte quelle que soit sa symbologie (catégories, règles,
  champ de couleur), palette générée à défaut, restylage manuel conservé
- Interfaces rognées par la topographie, formations refermées en polygones
- Sorties : GPKG en repère coupe (topographie, formations, interfaces, failles,
  limites propagées, cavités et points projetés), CSV des interfaces, de la colonne
  et des projections, figure PNG/SVG habillée (échelle, orientations, étiquettes)

### 📜 Numérisation de topographies anciennes

Les outils existants qui reconstruisent une polygonale 3D à partir d'un plan et d'une coupe (MapToDat, Topo Calc'R) laissent le calage altimétrique manuel, station par station. Cet onglet combine les deux vues automatiquement et garde la trace de l'origine de chaque altitude (voir *Synthèse topographique de grands réseaux karstiques : méthodologie et retour d'expérience du Clot d'Aspres*).

- Calage du scan du **plan** : déjà géoréférencé, stations ou points connus (avec l'écart de chacun), ou méthode « historique » (entrée + barre d'échelle + flèche nord)
- La flèche nord peut indiquer le nord de la grille, le nord géographique ou le nord magnétique : le plugin calcule la convergence des méridiens et applique la déclinaison de l'époque
- Calage du scan de la **coupe** (développée ou projetée) : barre d'échelle (redresse un scan penché, ou graduation verticale si la coupe est exagérée) + point de référence (X, Z)
- Les images sources ne sont jamais modifiées : le calage produit des VRT
- Retracé de la polygonale en polyligne sur le plan et sur la coupe (un sommet = une station, une polyligne par branche)
- Altitude de chaque station, par ordre de priorité : **jonction** > **cote lue sur le plan** > **coupe** > **interpolation à pente constante** (ou extrapolation avec la pente du dernier tronçon connu)
- Rattachement à une station existante (clic sur une couche de stations, ex. import Therion : X, Y, Z et `nom@survey`)
- Jonctions automatiques : une station non nommée posée sur une station déjà calculée est fusionnée avec elle
- Contrôle visuel sur la coupe : verticale de chaque station du plan et position 3D obtenue
- Traçabilité : chaque station garde la source de son altitude et l'écart cote plan − coupe ; fichier de métadonnées (documents sources, date, auteurs, paramètres de calage), repris en tête du `.th`
- Sorties : stations 3D, visées 3D, polygonale 3D (GPKG), CSV des visées, centerline Therion (`.th`) en coordonnées cartésiennes ou en visées normales (longueur, azimut, pente)
- Contrôle : comparaison des stations reconstruites avec un levé de référence (écarts par station, statistiques, couche de vecteurs d'écart)

## Prérequis

### Logiciels

- **QGIS 3.22 ou plus récent, QGIS 4 compris** ([télécharger](https://qgis.org/)) — rien d'autre n'est indispensable :
  l'import Therion n'utilise plus geopandas ni pandas, seulement QGIS et GDAL.

### Selon les fonctions utilisées

| Complément | Nécessaire pour | Sans lui |
| --- | --- | --- |
| [Therion](https://therion.speleo.sk) | Onglet Therion | Les autres onglets fonctionnent |
| [rvt-py](https://pypi.org/project/rvt-py/) (`pip install rvt-py`) | SVF, ouverture, SLRM, VAT | Ombrage et pente restent disponibles via GDAL |
| scipy | Lissage du VAT | VAT non lissé |
| matplotlib | Aperçu et figure de la coupe géologique | Couches, SVG et GPKG produits quand même |
| [shapely](https://pypi.org/project/shapely/) 2 | Galeries fermées dans le dessin converti de TopoCalc'R | Méthode plus simple, à reprendre davantage |

Tout est optionnel sauf numpy, fourni avec QGIS. Les paquets Python s'installent par
`Extensions → SpeleoTools → Vérifier les dépendances`.

## Boîte à outils Processing

Les traitements sont aussi publiés comme algorithmes QGIS, dans le groupe
**SpeleoTools** de la boîte à outils. Ils s'utilisent alors en traitement par lot,
dans les modèles graphiques, depuis la console ou avec `qgis_process`, et
s'exécutent en tâche de fond (barre de progression et bouton Annuler) :

| Algorithme | Identifiant |
| --- | --- |
| Épaisseur de roche | `speleotools:epaisseurroche` |
| Visualisations MNT (prospection) | `speleotools:visualisationsmnt` |
| Prospection karstique (candidats) | `speleotools:prospectionkarst` |
| Prospection karstique sur nuage de points | `speleotools:prospectionnuage` |
| Coupe de cavité (développée ou projetée) | `speleotools:coupecavite` |
| Réorienter des couches (plan ou coupe) | `speleotools:reorienter` |
| Draper une polyligne sur le MNT (3D) | `speleotools:drapagemnt` |

```python
processing.run("speleotools:epaisseurroche",
               {"DEM": mnt, "CAVITE": cavite, "DEDUP": True,
                "OUTPUT": "TEMPORARY_OUTPUT"})
```

## Installation

### Méthode 1 : Installation manuelle

**1. Télécharger le plugin**

Téléchargez le ZIP et décompressez-le.

**2. Activer le plugin dans QGIS**

- Ouvrez QGIS
- `Extensions` → `Installer/Gérer les extensions`
- Onglet `Installer une extension à partir d'un zip`

### Therion

1. **Nouveau projet…** : choisir un `.th` de terrain ; le plugin crée l'arborescence, le
   thconfig et les fichiers d'assemblage. Ou **Ouvrir un thconfig…** existant.
2. Régler les exports et la mise en page, puis **Compiler**.
3. **Charger dans QGIS**, puis **Coupe + terrain…**.

La liste **Options** (essentielles, courantes, toutes) dose ce qui s'affiche. Détails :
[prise en main rapide](docs/Prise_en_main.md) et [fiche complète](docs/Therion.md).

### Import Therion

Convertit les exports Therion (Shapefile) en GeoPackage avec styles.

#### Prérequis

Exporter votre topographie depuis Therion en format **Shapefile** 2D (plan) et 3D (model) dans un même et unique dossier.

#### Utilisation

**1. Chemins des données**

- **Dossier SHP Therion** : chemin vers le dossier contenant les `.shp`
- **Dossier sortie GPKG** : où sauvegarder les GeoPackage

**2. Styles (optionnel)**

Le plugin pré-remplit automatiquement les chemins vers les fichiers `.qml` du dossier `styles_therion/`.

Vous pouvez personnaliser chaque style :
- Aires 2D
- Lignes 2D
- Points 2D
- Outline 2D
- Cheminements 3D
- Stations 3D
- Parois 3D

**3. Options**

- ☑ **Réparer les géométries** : corrige automatiquement les géométries invalides
- ☑ **Calculer altitude depuis MNT** : ajoute l'altitude Z aux points/stations
- ☑ **Grouper les couches** : organise en groupes 2D/3D (nom personnalisable)

**4. Lancer l'import**

Cliquez sur **"Importer Therion"**

Le plugin :
1. ✅ Lit les fichiers SHP
2. ✅ Répare les géométries si demandé
3. ✅ Fusionne les lignes/aires par type
4. ✅ Calcule les altitudes depuis le MNT
5. ✅ Convertit en GPKG
6. ✅ Applique les styles
7. ✅ Ajoute les couches à QGIS

**Résultat :**

```
Outputs/
├── areas2dMasked.gpkg     # Aires 2D découpées sur l'outline
├── lines2dMasked.gpkg     # Lignes 2D découpées sur l'outline
├── points2dAlt.gpkg       # Points 2D avec altitude
├── outline2d.gpkg         # Contour 2D
├── shots3d.gpkg           # Cheminements 3D
├── stations3dAlt.gpkg     # Stations 3D avec altitude
└── walls3d.shp            # Parois 3D (maillage — pas de conversion GPKG)
```

Les couches sont organisées dans un groupe QGIS :

```
📁 Ma Grotte
  📁 2D
    • Points 2D
    • Lignes 2D
    • Aires 2D
    • Outline 2D
  📁 3D
    • Stations 3D
    • Cheminements 3D
    • Parois 3D
```

### Épaisseur de roche

Calcule l'épaisseur de roche au-dessus d'une cavité.

#### Utilisation

**1. Sélectionner les couches**

- **MNT (DEM)** : modèle numérique de terrain (surface)
- **Couche cavité** : géométrie 3D de la cavité (points, lignes)

**2. Fichier de sortie (optionnel)**

- Chemin du GeoPackage de sortie
- Si vide : couche mémoire temporaire

**3. Nom de la couche**

Nom de la couche de sortie (défaut : "Thickness")

**4. Lancer le calcul**

Cliquez sur **"Calculer épaisseur"**

**Résultat :**

Une couche de points avec :
- `src_elev` : altitude de surface (m)
- `cave_elev` : altitude de la cavité (m)
- `thickness` : épaisseur de roche (m)
- `fid_src` : ID de l'entité source

### Analyse MNT (Prospection)

Génère des produits dérivés pour faciliter la détection d'indices karstiques.

**1. Sélectionner le MNT**

**2. Dossier de sortie**

Où sauvegarder les rasters générés.

**3. Choisir les analyses**

- ☑ **Hillshade** : ombrage du relief
  - Azimut : 315° (NW)
  - Altitude : 45°

- ☑ **SVF (Sky View Factor)** : visibilité du ciel (détecte dolines)
  - Directions : 16
  - Rayon : 10 pixels

- ☑ **VAT (Variance Angular Threshold)** : variance micro-relief
  - Lissage : 5

- ☑ **Hillshade + VAT** : combinaison optimale

**4. Lancer l'analyse**

Cliquez sur **"Analyser MNT"**

**Résultat :**

```
Outputs/
├── NomMNT_hillshade.tif
├── NomMNT_svf.tif
├── NomMNT_vat.tif
└── NomMNT_multidh.tif
```

**Utilisation :**

- **SVF** : zones sombres = dépressions potentielles (dolines)
- **VAT** : variations micro-topographiques
- **Hillshade + VAT** : meilleur contraste pour prospection

### Topo ancienne

La page demande d'abord ce que l'on a :

- **un fichier d'un ancien logiciel** → « Convertir une topo » ;
- **un carnet sur papier** → un tableau vierge à remplir, puis « Convertir une topo » ;
- **un plan, et ses mesures déjà dans Therion** → la polygonale se pose sur le scan, avec l'écart en mètres à chaque station cliquée ;
- **un plan et une coupe, sans les mesures** → la reconstruction d'une polygonale 3D, décrite ci-dessous.

**0. Cavité** — nom (fichiers, groupes QGIS, survey Therion), date et auteurs du levé d'origine (`date` / `team` Therion), références des documents numérisés, dossier de sortie (par défaut `SpeleoTools_<nom>/` à côté du scan du plan). Ces informations sont conservées dans les métadonnées : les documents d'origine en sont souvent dépourvus.

**① Plan**

1. Choisir le scan puis **Charger** : un scan non géoréférencé s'affiche en coordonnées image.
2. Choisir la méthode de calage :
   - **Déjà géoréférencé** : rien à faire (le scan est chargé tel quel).
   - **Stations ou points connus** : cliquer chaque point sur le scan, puis donner le nom d'une station chargée dans QGIS ou ses coordonnées. Deux points suffisent ; à partir de trois, l'écart de chacun est donné.
   - **Entrée + échelle + nord** : cliquer l'entrée, les 2 extrémités de la barre d'échelle, puis la base et la pointe de la flèche nord. Saisir X/Y de l'entrée et la longueur de la barre, puis indiquer **ce que représente la flèche** et cliquer **🧭 Calculer** :

     | La flèche indique | Azimut appliqué |
     | --- | --- |
     | le nord de la grille | `0` |
     | le nord géographique | `−γ` |
     | le nord magnétique | `D − γ` |

     γ est la convergence des méridiens, calculée par le plugin à la position de l'entrée (quel que soit le SCR) ; `D` est la déclinaison à la date du levé, à saisir — le [calculateur du NCEI](https://www.ngdc.noaa.gov/geomag/calculators/magcalc.shtml) couvre 1590-2029.
3. **Station de rattachement** : nom donné à la 1re station du tracé. **📍 Station existante** : cliquer sur un point d'une couche de stations (ex. `Stations 3D` de l'import Therion) récupère X, Y, Z et le nom (`nom@survey`). Dans ce cas, le `.th` n'écrit pas de `fix` : la reconstruction se raccorde à la cavité existante.
4. **Caler le plan** → `plan_<nom>_cale.vrt` (échelle et rotation dans le journal).

Clic droit pendant une saisie : annuler.

**② Coupe**

1. Charger le scan de la coupe (affiché à gauche du plan tant qu'il n'est pas calé).
2. Type : **développée** (abscisse = longueur horizontale cumulée) ou **projetée** (azimut α, même convention que Therion `-projection [elevation α]`, axe horizontal orienté à α + 90°).
3. Cliquer la barre d'échelle (si elle est horizontale, elle sert aussi à redresser le scan ; décocher la case pour utiliser une graduation verticale d'altitudes, indispensable si la coupe a une exagération verticale), puis le point de référence et saisir son X et son Z (l'altitude de l'entrée, en général ; ce champ suit l'altitude de l'entrée tant qu'on ne le modifie pas).
4. **Caler la coupe** : la coupe calée s'affiche **sous le plan** (environ 10 km plus bas) : `X affiché = X + X entrée`, `Y affiché = Z + Y entrée − 10 000`. Les boutons 🔍 Plan / 🔍 Coupe passent de l'un à l'autre.

**③ Tracé**

1. **Tracer sur le plan** : l'outil d'ajout de ligne de QGIS s'active dans `<nom>_numerisation.gpkg|trace_plan`. Un clic par station, clic droit pour finir une branche. Le champ `branche` s'incrémente tout seul.
2. **Tracer sur la coupe** : même chose, en suivant les **mêmes numéros de branche**.
3. **Terminer le tracé** : enregistre et génère `stations_plan` / `stations_coupe` (un point par sommet).
4. **Tables des stations** : renseigner
   - `nom` : un nom identique sur le plan et sur la coupe **apparie** les deux stations. C'est indispensable en haut et en bas des puits, car en plan les deux sont presque au même endroit.
   - `z_plan` : les cotes d'altitude écrites sur le plan.

   Si un tracé est modifié, **Mettre à jour les stations** conserve les noms et les cotes déjà saisis.

📖 **[docs/Calage.md](docs/Calage.md)** détaille chaque méthode de calage : ce qu'elle exige du document, les budgets d'erreur (pointé, longueur de la flèche, orientation), le choix du nord, les coupes sans barre d'échelle ou avec exagération verticale, et les contrôles à faire après calage.

**⑤ Contrôle**

Choisir une couche de stations d'un levé fiable et cliquer **📏 Comparer les stations
reconstruites** : les stations de même nom sont appariées, et le plugin produit les
écarts par station (`<nom>_ecarts_reference.csv`), une couche de vecteurs d'écart et,
dans le journal, la moyenne, le maximum et le RMS en plan comme en altitude. C'est la
figure de contrôle d'une reconstruction.

**④ Calcul**

Pour chaque branche (dans l'ordre des numéros) :

1. **Appariement** plan ↔ coupe par noms. S'il n'y a aucun nom commun et que le nombre de sommets est le même, l'appariement se fait par ordre. Sinon, seules les deux entrées sont appariées.
2. **Abscisse** de chaque station sur la coupe :
   - coupe développée : longueur cumulée, recalée par morceaux entre stations appariées ;
   - coupe projetée : projection sur l'axe de coupe, ajustée par moindres carrés sur les stations appariées. Un coefficient négatif ou une échelle incohérente est signalé dans le journal.
3. **Lecture de Z sur la ligne de coupe**, entre les deux stations appariées qui encadrent la station. Pour lever l'ambiguïté des verticales, on prend la position dont l'avancement le long du tracé est le plus proche de celui du plan.
4. **Jonctions** : une station sans nom située à moins de la tolérance « Jonction auto » (10 cm par défaut) d'une station déjà calculée prend son nom et son altitude. L'accrochage (snapping) de QGIS pendant le tracé rend ces jonctions exactes.
5. **Fusion des sources** : jonction (station du même nom déjà calculée dans une branche précédente) > `z_plan` > coupe.
6. Stations restées **sans altitude** : interpolation linéaire en fonction de la distance horizontale (pente constante) entre les stations connues voisines. Au-delà de la dernière station connue, extrapolation avec la pente du dernier tronçon connu.

**Sorties :**

```
SpeleoTools_<nom>/
├── <nom>_numerisation.gpkg   # trace_plan, trace_coupe, stations_plan, stations_coupe
├── plan_<scan>_cale.vrt      # plan calé
├── coupe_<scan>_calee.vrt    # coupe calée (repère X/Z décalé)
├── <nom>_topo3d.gpkg         # stations_3d (PointZ), visees_3d, polygonale_3d (LineStringZ)
├── <nom>_visees_3d.csv       # de ; vers ; longueur ; azimut ; pente ; z ; sources
├── <nom>_ancienne.th         # centerline Therion (métadonnées, date, team, data cartesian, fix)
└── <nom>_metadonnees.txt     # documents, date, auteurs, calages, origine des altitudes
```

Si l'option est cochée, le groupe **contrôle coupe** superpose à la coupe calée la verticale de chaque station du plan et le point 3D obtenu, coloré selon sa source. On voit ainsi immédiatement si la reconstruction suit le dessin d'origine.

`stations_3d` contient `source_z` (plan / jonction / coupe / interp / extrap / defaut), `z_plan`, `z_coupe` et `dz_plan_coupe`. La symbologie colore les stations selon la source de leur altitude. Les couches 3D peuvent être passées directement à l'onglet **Épaisseur de roche**.

### Coupe géologique

Voir la fiche détaillée : **[docs/Coupe_geologique.md](docs/Coupe_geologique.md)** —
notice pas à pas, méthode (pendage apparent, ajustement de plan, arcs de Busk,
propagation par courbes parallèles, chevauchements, projection 3D) et limites.

## Structure du projet

```
SpeleoTools/
│
├── __init__.py                  # Point d'entrée du plugin
├── speleo_tools.py              # Classe principale et interface
├── speleo_utils.py              # Fonctions utilitaires
├── speleo_dialog.ui             # Interface Qt Designer
├── install_dependencies.py      # Gestionnaire de dépendances
├── docs/                        # Notice : une fiche par outil (usage + méthode)
│   ├── Notice.md                # Sommaire, installation, conventions
│   ├── Prise_en_main.md         # Pour commencer, en six étapes
│   ├── Therion.md
│   ├── Options_thconfig.md      # Produite par therion_options.py
│   ├── Import_Therion.md
│   ├── Epaisseur_roche.md
│   ├── Visualisations_MNT.md
│   ├── Prospection.md, Prospection_nuage.md
│   ├── Coupe_speleo.md, Reorienter.md, Coupe_geologique.md
│   ├── Topo_ancienne.md
│   ├── Calage.md                # Méthodes de calage plan / coupe en détail
│   └── Processing.md
│
├── therion_core.py              # Therion : thconfig, projets, journal (sans QGIS)
├── therion_options.py           # Catalogue des options du thconfig
├── therion_tab.py               # Onglet Therion
├── interface.py                 # Fenêtre : familles d'outils, présentation, habitudes
├── gabarits_therion/            # Modèles de projet Therion
├── speleo_compat.py             # Compatibilité QGIS 3/4 (QVariant ↔ QMetaType)
├── speleo_provider.py           # Algorithmes Processing
├── topo_ancienne_core.py        # Topo ancienne : calculs (sans QGIS, testable)
├── topo_image.py                # Tourner un scan : calcul et fenêtre
├── calage.py                    # Caler un scan sur des points connus (sans QGIS)
├── calage_fenetre.py            # La fenêtre de calage et de superposition
├── dessin_reorienter.py         # Réorientation d'un dessin : liaison QGIS
├── coupe_speleo_core.py         # Coupe de cavité : calculs (sans QGIS, testable)
├── coupe_speleo_qgis.py         # Coupe de cavité : liaison QGIS
├── coupe_speleo_style.py        # Coupe de cavité : habillage des couches
├── karst_nuage.py               # Nuage de points : calculs (sans QGIS, testable)
├── karst_nuage_qgis.py          # Nuage de points : liaison QGIS
├── coupe_geol_core.py           # Coupe géologique : calculs (sans QGIS, testable)
├── coupe_geol_tab.py            # Coupe géologique : onglet et seconde fenêtre
├── topo_ancienne_tab.py         # Topo ancienne : logique de l'onglet
│
├── tests/
│   ├── test_*.py                # pytest (hors QGIS)
│   ├── run_qgis_*.py            # de bout en bout, dans un vrai QGIS
│   └── donnees_therion/         # vrais exports Therion, et de quoi les refaire
│
├── CHANGELOG.md                 # Journal des versions
├── LICENSE                      # CC BY-NC-SA 4.0
│
├── metadata.txt                 # Métadonnées QGIS
├── icon.png                     # Icône du plugin
│
├── styles_therion/              # Styles QML Therion
│   ├── Style_Area2D.qml
│   ├── Style_Ligne2D.qml
│   ├── Style_Point2D.qml
│   ├── Style_Outline2D.qml
│   ├── Style_Shots3D.qml
│   ├── Style_Stations3D.qml
│   └── Style_Wall3D.qml
│
└── README.md                    # Ce fichier
```

## Auteur

**Benoît Urruty**

- Scripts Python pour QGIS
- Interface graphique Qt
- Algorithmes d'analyse MNT et karstologie
- Intégration Therion

## Licence

### Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International (CC BY-NC-SA 4.0)

Ce projet est sous licence **CC BY-NC-SA 4.0**.

![CC BY-NC-SA 4.0](https://licensebuttons.net/l/by-nc-sa/4.0/88x31.png)

#### Vous êtes autorisé à :

- **Partager** — copier, distribuer et communiquer le matériel par tous moyens et sous tous formats
- **Adapter** — remixer, transformer et créer à partir du matériel

#### Selon les conditions suivantes :

- **Attribution** — Vous devez créditer l'œuvre, intégrer un lien vers la licence et indiquer si des modifications ont été effectuées.
- **Pas d'Utilisation Commerciale** — Vous n'êtes pas autorisé à faire un usage commercial de cette œuvre.
- **Partage dans les Mêmes Conditions** — Toute œuvre dérivée doit être diffusée sous la même licence.

#### Texte complet de la licence :
[https://creativecommons.org/licenses/by-nc-sa/4.0/legalcode.fr](https://creativecommons.org/licenses/by-nc-sa/4.0/legalcode.fr)

#### Résumé de la licence :
[https://creativecommons.org/licenses/by-nc-sa/4.0/deed.fr](https://creativecommons.org/licenses/by-nc-sa/4.0/deed.fr)

## Source

Robert X. (2025), pyThGIS, a Python code to clean the shp Therion output. DOI:10.5281/zenodo.15078040

## Contributions

Les contributions sont les bienvenues !

**Types de contributions :**

- 🐛 Rapporter des bugs
- 💡 Suggérer des fonctionnalités
- 📝 Améliorer la documentation
- 🔧 Corriger des bugs
- ✨ Ajouter des fonctionnalités

**Bonne cartographie ! 🗺️🔦**
