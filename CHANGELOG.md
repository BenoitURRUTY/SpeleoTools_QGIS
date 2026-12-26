# Journal des versions

## 1.15

### Nouveau

- **Atlas PDF, « Plan et coupe ensemble »** : les deux dessins sur une feuille A3 (de A4 à A0 au
  choix), à la même échelle, avec une seule légende. La feuille se tourne et se partage toute seule
  pour donner la plus grande échelle.
- **Taille de la feuille** : A5 en plus, A5 et A2 pour l'atlas, et « Personnalisée… » pour une
  feuille à ses mesures (rouleau de traceur, panneau, pages en largeur).

- **Coupe géologique, tous les contacts** : chaque limite passe par ses affleurements et suit les
  pendages, avec des épaisseurs qui varient (méthode du champ de potentiel). Avant, la série était
  calée sur un seul contact par compartiment, et la coupe pouvait contredire la carte. La part du
  profil où elles s'accordent est affichée. L'ancienne construction reste disponible.
- **Coupe géologique à la souris** : on tire un trait de pendage, une faille ou une limite, et la
  coupe suit. Pendages posés n'importe où, clic droit, annuler et rétablir, série que l'on
  réordonne en glissant. matplotlib ne sert plus qu'à la figure exportée.
- **Coupe géologique, corrections gardées** dans le projet QGIS et à côté des sorties : elles
  reviennent quand on reconstruit la coupe, même si le tracé a un peu bougé.
- **Dépôts superficiels** (éboulis, moraines, alluvions) reconnus et posés sur la série.

### Corrigé

- **Coupe géologique** :
  - l'ordre de la série tenait compte du pendage seul : des couches horizontales sur un versant
    sortaient à l'envers. Il est maintenant comparé à la pente du terrain ;
  - dans un pli dissymétrique, les deux flancs recevaient le même pendage ;
  - un contact observé du côté mobile d'une faille était décalé de son affleurement ;
  - les raccords de Busk ne respectaient pas les pendages quand il fallait deux rayons ;
  - un champ `direction` de failles ou de mesures était lu comme un azimut de pendage ;
  - sur la figure, un nom de formation pouvait tomber dans la couche voisine.
- **Plan d'ensemble** : il n'est plus coupé en deux parties quand cela ne donne pas une plus grande
  échelle.

## 1.14.2

### Nouveau

- **QGIS 4** : le plugin y fonctionne comme dans QGIS 3, avec la même archive. Toutes les suites de
  tests passent dans QGIS 3.34 (Qt 5) et 4.4 (Qt 6).
- Une suite de tests de plus ouvre les fenêtres et clique vraiment dedans.

### Corrigé

- **Épaisseur de roche** : l'enregistrement dans un GeoPackage qui n'existait pas encore échouait,
  alors que le message annonçait un succès. Il marche, et un échec est maintenant dit.

## 1.14.1

### Corrigé

- **Atlas PDF, coupe** : seules les coupes développées étaient imprimées. Un projet dessiné en
  coupe projetée (`-projection [elevation 17]`) n'en montrait qu'un bout, ou rien. Le plugin
  prend maintenant la coupe qui a le plus de dessins ; s'il y en a deux sortes, on choisit.
- **Atlas PDF, planches** :
  - elles sont numérotées à partir de 1 ; la couverture, la légende et l'index sont en i, ii, iii,
    les petites cavités en A, B. Le lecteur de PDF affiche les mêmes numéros ;
  - elles se suivent le long du réseau, au lieu d'aller du nord au sud ;
  - deux planches voisines ne montrent plus presque la même chose ;
  - le renvoi en marge est du côté où la galerie sort.
- Un atlas fait avec une version plus ancienne est donc rangé à neuf la première fois.
- **Tableau d'assemblage** : une carte par secteur quand les cavités sont éloignées, et les
  numéros dans le coin des planches.
- **Coupe** : l'altitude est un dégradé continu, les lignes d'altitude sont plus discrètes, les
  noms plus gros sur les grandes feuilles.
- **Auteurs** : un nom écrit avec une espace de trop ne compte plus deux fois.

## 1.14

Une version pour simplifier : 13 pages au lieu de 14, et moins de choses sur chacune.

### Changé

- **Topo ancienne** commence par une question, *Qu'avez-vous ?*, et ne montre que la suite utile :
  un fichier d'ancien logiciel, un carnet, un plan et une coupe sans mesures, ou un plan dont les
  mesures sont déjà dans Therion.
- **Réunir des topos** et **Mettre à jour un projet** ne font plus qu'une page, **Réunir ou
  compléter**.
- **Contrôler un projet** : un fichier à choisir et un bouton. Les réglages et les outils de
  synthèse sont repliés.
- Le calage « 2 points de coordonnées connues » devient **Stations ou points de coordonnées
  connues** : autant de points que l'on veut, avec l'écart de chacun.

### Nouveau

- **Superposer un ancien plan et la topo** (Topo ancienne) : la polygonale calculée par Therion se
  pose sur le scan. L'écart est donné en mètres à chaque station cliquée, et un clic ou un nom
  faux est désigné. Le scan peut ensuite aller sur la carte.
- **Tableau vierge** pour recopier un carnet, que « Convertir une topo » relit sans réglage.

## 1.13

### Nouveau

- **Contrôler un projet** (Avancé), d'après la boîte à outils topo : trouve les erreurs d'un projet
  Therion, sans rien y modifier.
  - *Saisie* : unités, dates, visées en double, séries recopiées, topofil, fichiers oubliés,
    entrées et galeries comparées au MNT.
  - *Boucles* : pour chaque mauvaise boucle, les fautes de carnet qui l'expliqueraient, avec le
    fichier et la ligne.
  - *Jonctions* : chaque cavité recalculée depuis sa seule entrée.
  - *Faute* entre deux stations ou deux entrées au choix.
  - *Dessins* : ce qui manque, et ce qu'une modification a déformé.
  - *Chiffres* : tableau par cavité, rose des directions, étagement.
- **Atlas PDF** : coupe développée ; symboles UIS pour l'air et l'eau, avec l'intensité ; jonctions
  non raccordées en rouge ; note libre ; une cavité levée en morceaux n'a plus qu'une couleur.

### Corrigé

- **Lecture Therion et Survex** : l'unité `mils` vaut un grade, comme dans ces deux logiciels.
  Elle était lue comme un mil d'artillerie.
- **Atlas PDF** : la légende d'un plan à petite échelle ne montre plus des symboles qui n'y sont
  pas dessinés.

## 1.12

### Nouveau

- **Atlas PDF** (Avancé) : imprime une cavité dessinée dans Therion.
  - *Plan d'ensemble*, de A4 à A0, avec le relief d'un MNT, la légende des seuls symboles
    présents, le tableau des développements et les auteurs. Un réseau long est coupé en bandes.
  - *Atlas* A4 ou A3 : couverture, tableau d'assemblage, index des lieux, planches avec renvois
    et vignette de situation. Liens et signets cliquables.
  - Les planches suivent les galeries, pour en avoir le moins possible. D'une version à
    l'autre, les pages gardent leur numéro.
  - Développements, dénivelés, noms et équipes viennent de Therion : rien à recopier.
  - Rien à installer.

## 1.11.1

### Corrigé

- **Lecture des projets Therion** : `units` et `calibrate` valent aussi pour les visées inverses,
  et le zéro d'un étalonnage est lu dans l'unité des mesures. Un clinomètre Vulcain noté
  `calibrate clino 90` ou `100` donnait des pentes fausses de 90°, donc de fausses contradictions
  dans « Réunir » et « Mettre à jour ». Contrôlé sur 32 réglages compilés par Therion.
- **Lecture Survex** : même correction pour le zéro d'un étalonnage.

## 1.11

### Nouveau

- **Convertir une topo** écrit aussi pour Survex (`.svx`), Compass (`.dat`, `.mak`) et Visual
  Topo (`.tro`), depuis tous les formats lus. Un projet Therion entier peut servir de source.
- **Réunir des topos** (Avancé) : un seul projet Therion depuis plusieurs relevés. Les visées
  communes sont reconnues d'après les mesures, même si les stations ont d'autres noms.
  Contradictions, erreurs d'unité, raccords incompatibles, jonctions possibles et galeries levées
  deux fois sont signalés. `PROVENANCE.csv` donne l'origine de chaque visée.
- **Mettre à jour un projet** (Avancé) : ajoute à un projet Therion les seules visées nouvelles
  d'un relevé plus récent, avec leur dessin. Un seul fichier du projet change, d'une ligne, après
  une copie.
- Déclinaison IGRF hors ligne, de 1900 à 2025, pour les séances qui n'en ont pas.

### Corrigé

- **Survex** : une déclinaison écrite en clair est rapportée au quadrillage, comme le fait
  `cavern`. La cavité tournait de la convergence des méridiens (2° en Savoie).
- **Dessin TopoCalc'R** : une erreur de géométrie ne fait plus passer toute la cavité à la
  méthode simple.

## 1.10

### Nouveau

- **Convertir une topo** (famille Base) : passe en Therion les fichiers de Visual Topo
  (`.tro`, `.trox`), TopoCalc'R (`.cav`, `.csv`), TopoDroid (`.zip`), Compass (`.dat`, `.mak`,
  `.clp`), Toporobot (`.Text`, `.Tab`), GHTopo (`.gtx`), PocketTopo (`.top`, `.txt`), Survex
  (`.svx`), Walls (`.srv`, `.wpj`), cSurvey (`.csx`, `.csz`) et des tableurs (`.xlsx`, `.xls`,
  `.ods`, `.csv`, `.txt`).
- Un ou plusieurs fichiers à la fois ; un dossier par fichier, avec thconfig, copie de
  l'original et compte rendu. Rien n'est écrasé.
- Anciennes mesures : topofil étalonné, clinomètre Vulcain, grades, degrés-minutes, visées
  inverses.
- **TopoCalc'R** : toutes les versions rencontrées depuis 2011, avec dates, équipes et
  déclinaison de chaque séance. Le dessin en plan est converti à partir de la version 500 :
  galeries fermées entre leurs parois, une couleur de trait par étage, scraps superposés
  rangés de haut en bas, flèches d'eau et d'air reprises d'un export SVG.
- Dans un tableur, les colonnes sont devinées ou désignées dans un aperçu.

## 1.9.4

### Modifié

- **Coupe de cavité** : les couches arrivent habillées. Un trait épais pour le sol au-dessus de
  la galerie principale, une bande claire entre le sol le plus bas et le plus haut, des traits
  fins pour les autres galeries. Avant, trois lignes de la même couleur faisaient croire à
  trois terrains.
- Nouvelle sortie **Bande de terrain**, et champ `trajet` (`principal` ou `autre`) dans la
  couche Terrain. Le terrain est découpé par trajet et non plus par brin.
- **Topo ancienne** : les scans sont lissés à l'affichage, les traits fins ne se hachent plus
  quand on dézoome.

### Corrigé

- **Image VAT** : un seul pixel vide dans le MNT rendait blanche presque toute l'image.

### Documentation

- La notice est illustrée avec le réseau du Grand Som, en Chartreuse.

## 1.9.3

- **Topo ancienne, Tourner…** : un bouton à côté de *Charger*, pour le plan et pour la coupe,
  remet droit un scan couché, à l'envers ou penché. Quarts de tour, angle libre, ou deux clics
  sur une ligne à redresser, avec aperçu. L'original n'est pas modifié.
- **Réorienter un dessin** quitte la page Topo ancienne : il ne tournait que des couches
  vectorielles. Il reste dans la boîte à outils, « 2. Avancé », sous le nom « Réorienter des
  couches » et avec le même identifiant.

## 1.9.2

### Corrigé

- **Import Therion** : le contour se plaçait au-dessus des lignes, des aires et des points et
  les cachait. L'ordre est rétabli, et le groupe se pose en haut du panneau.
- **Import Therion** : quand Therion n'écrit pas de `.prj`, les couches arrivaient dans un
  système géographique indéfini, donc nulle part sur la carte. Elles prennent celui du
  projet, avec un message pour le vérifier.
- **Import Therion** : un dossier de sortie tapé à la main et pas encore créé était ignoré,
  et les fichiers partaient dans `GPKG`. Il est créé.
- **Traitement MNT** : les images se rangeaient sous le MNT, donc cachées. Elles se posent
  juste au-dessus.

### Documentation

- **Prise en main** : une partie détaillée et illustrée pour chaque outil de base.

## 1.9.1

### Retiré

- **Dolines** (page et algorithme `speleotools:dolines`). **Prospection sur MNT** trouve les
  mêmes dépressions fermées, les type, les classe, et n'a besoin ni de SAGA ni de GRASS.
- **Profils** (page et algorithme `speleotools:profildeveloppe`). **Coupe de cavité** et
  **Coupe + terrain** tracent la ligne de sol avec la cavité. Pour une ligne de sol seule :
  `speleotools:drapagemnt`.

Un modèle ou un script qui appelle l'un de ces deux algorithmes ne marchera plus. La
version 1.8.3 les contient encore.

### Déplacé

- **Réorienter un dessin** s'ouvre par un bouton de la page Topo ancienne, et passe dans le
  groupe « 1. Base » de la boîte à outils. L'identifiant `speleotools:reorienter` ne
  change pas.

### Corrigé

- Quatre fiches indiquaient l'ancien emplacement des outils dans la boîte à outils.

## 1.9

### La fenêtre, refaite

- **Trois familles d'outils** dans un menu à gauche : Base, Avancé, En développement. La
  boîte à outils de traitement suit le même rangement ; les identifiants des algorithmes
  n'ont pas changé, vos modèles et scripts marchent toujours.
- Coupe de cavité, Réorienter et les deux Prospections, jusqu'ici cachées dans la boîte à
  outils, ont leur page et s'ouvrent avec les couches déjà choisies.
- Même présentation partout, accordée au thème clair ou sombre de QGIS : le bouton
  d'action toujours visible en bas, les réglages rares repliés, le journal réduit à sa
  dernière ligne, un lien vers la notice.

### Moins de clics

- Le **MNT choisi dans un outil l'est dans tous**. Au départ, le plugin propose celui dont
  le nom ressemble à un MNT, et la polygonale 3D pour l'épaisseur de roche.
- **Traitement MNT** : les trois images conseillées sont déjà cochées.
- Les messages de réussite passent dans la barre de QGIS, sans fenêtre à fermer.
- Dernier outil, familles ouvertes et taille de la fenêtre sont retenus.

### Corrigé

- La fenêtre dépassait des petits écrans, et la page Coupe géologique débordait en largeur.

## 1.8.3

Essais sur un réseau de 10 500 visées, 88 000 avec les antennes, et un MNT de 0,5 m.

### Ajouté

- **Prospection sur MNT** : les marches de falaise sont reconnues (type `falaise`, champ
  `inclinaison`) et mises en fin de classement. Elles en occupaient la tête.
- Deuxième mesure sur des entrées connues, dans la fiche [Prospection](docs/Prospection.md).
- **Therion** : quand une mise en page manque, le plugin dit quel fichier `.thc` appeler.
  Un `equate` vers une station inexistante est expliqué.

### Modifié

- **Prospection** : huit fois plus rapide, avec les mêmes mesures. 11 s au lieu de 89 pour
  9 millions de cellules.
- **Therion** : l'ouverture d'un projet qui contient un gros MNT (`surface`) passe de 5,7 s
  à moins d'une seconde.
- **Chercher la cause** des boucles ne fige plus QGIS, et va huit fois plus vite.

### Corrigé

- MNT dont le système n'a pas de code EPSG : les couches de sortie d'Épaisseur, de
  Profils et de l'import perdaient leur système de coordonnées.
- Coupe de cavité : un point fixe souterrain n'est plus signalé comme une entrée mal
  placée.

## 1.8.2

Essais sur un réseau de 6 100 visées et 50 thconfig, compilé avec Therion 6.4.0.

### Ajouté

- **Therion → Chercher la cause** d'une boucle qui ferme mal : visées sans dénivelé,
  points fixés en cause, ou visée à relire (pente de signe contraire, visée à l'envers).
- Explications en français : relevés sans date, station fixée deux fois, titre sans
  `-title`, image de surface introuvable. Pour un fichier introuvable, le plugin dit où il
  en a vu un du même nom.
- Les avertissements de l'import s'affichent aussi dans le panneau de résultat.

### Corrigé

- **Import Therion** : une seule ligne réduite à un point suffisait à annuler toute la
  découpe des dessins, sans autre signe qu'une ligne du journal.
- **Import Therion** : les parois et les écoulements ne sont plus rognés, et les scraps
  sans contour ne perdent plus leurs dessins.
- **Coupe de cavité** : les stations nommées `1.1` ou `1.10`, que Therion exporte sous la
  forme `1.100000`, sont reconnues ; les visées de longueur nulle ne comptent plus comme
  manquantes.

## 1.8.1

Essais sur de vraies données : des cavités de Chartreuse compilées avec
Therion 6.4.0, un MNT de 1 m et une dalle LiDAR HD.

### Ajouté

- **Coupe de cavité** : lit le fond XVI de la coupe. Quand une cavité a des dessins, la
  coupe exportée par Therion s'arrête aux stations dessinées ; le XVI porte tout.
- **Contrôle des entrées** : une entrée ou un point fixe hors des altitudes du terrain
  alentour est signalé.
- Première mesure de la prospection sur des entrées connues, dans les fiches
  [Prospection](docs/Prospection.md) et [Nuage](docs/Prospection_nuage.md).
- Explications en français : contour de scrap mal fermé, image introuvable, PDF ouvert,
  modèle magnétique dépassé.

### Modifié

- **Prospection sur MNT** : seuils par défaut à 0,5 m et 4 m² au lieu de 1 m et 20 m².
  Les anciens écartaient 12 entrées connues sur 13. Il y a en échange plus de candidats.

### Corrigé

- Visées manquantes dans la coupe quand une station porte plusieurs noms (`equate`).
- Nuage : les échos sous le sol en « végétation moyenne » n'étaient pas écrits dans un
  GeoPackage (nom de classe trop long).
- Nuage dense : plus de double lecture des blocs qui dépassent la limite.
- Plan et modèle 3D exportés dans deux dossiers : le second chargement n'efface plus le
  premier.

## 1.8

### À refaire si vous avez utilisé une version précédente

- **`.th` produits par Topo ancienne en style « cartesian »** (le style par défaut) :
  Therion faisait tourner le réseau de la déclinaison magnétique et de la convergence
  des méridiens, 5,6° en Savoie pour un levé de 1972. À exporter de nouveau. Le style
  « normal » était juste.
- **Import Therion avec « Réparer les géométries »** (coché par défaut) : les stations 3D
  perdaient leur altitude et les visées verticales disparaissaient. À réimporter.
- **Épaisseur de roche dans les puits** : l'épaisseur pouvait être celle du fond.

### Ajouté

- **Onglet Therion** : créer un projet complet depuis un `.th`, régler le thconfig sans
  toucher au reste du fichier, compiler, lire les erreurs en français, montrer les boucles
  sur la carte, charger le plan, le modèle 3D et la coupe. Trois niveaux d'affichage.
- **Catalogue de toutes les options** du thconfig, avec recherche, et sa fiche
  `docs/Options_thconfig.md`.
- **Décaler toutes les longueurs** d'un `.th`, par `calibrate length` ou en réécrivant les
  valeurs, avec ou sans les antennes.
- **Créer les scraps** depuis les fonds XVI, **nettoyer les dessins**, **compiler un
  dossier entier** : repris de Scripts-for-Therion. Les stations comme `8-1` ne sont plus
  oubliées.
- **Coupe de cavité** : reprend la coupe développée de Therion avec son départ et ses
  `extend`, et projette selon un azimut dans le repère de Therion.
- [Prise en main rapide](docs/Prise_en_main.md).

### Corrigé

- **Coupe de cavité** inutilisable sur un vrai export Therion : antennes et visées de
  surface dessinées, entrée non reconnue, sous-topographies reliées par `equate` perdues
  sans message. Les morceaux non reliés sont maintenant dessinés et signalés.
- MNT, visées et trace dans des systèmes différents : reprojetés au lieu d'être
  mal lus.
- **Import Therion** : accepte un modèle 3D sans dessin ; accents détectés
  quelle que soit la taille du fichier.
- **Prospection sur nuage** : plus de troncature au-delà de la limite de points ; un GPS vide
  ne condamne plus le nuage ; nouveau type `vide_sous_couvert` ; MNT fin écrit par blocs.
- **Profil développé** : la sélection ne s'applique plus quand la case est décochée, et
  reste juste après reprojection.
- **Angle lu dans le thconfig** : toutes les écritures de Therion sont comprises.
- **Réorienter** : deux passages se cumulent, deux couches de même nom ne s'écrasent
  plus, une écriture ratée est signalée.
- Listes de couches : une couche supprimée en sort.
- Visualisations MNT par Processing : plus de couches invisibles dans le projet.
- Installation des paquets : utilise le Python de QGIS sous Windows, ne met plus numpy à
  jour, et n'interrompt plus le démarrage pour un paquet facultatif.
- Documentation : portée d'`extend`, outils manquants, versions de QGIS.

### Plus rapide

- Recherche des triangles sous les échos du nuage : 69 s → 1 s sur 768 000 points en
  vrac, même résultat.

### À savoir

- QGIS **3.22** au minimum (la 3.10 annoncée ne pouvait pas charger le plugin).
- Dans la coupe projetée, l'écart au plan est dans `ecart_m` ; `relief_m` le contenait
  par erreur.

## 1.7

### Ajouté

- **Réorienter un dessin** (`SpeleoTools → Coupes → Réorienter un dessin`),
  qui vaut pour un plan comme pour une coupe :
  - rotation par un **angle donné**, ou par **alignement d'une ligne de
    référence** sur l'horizontale — on désigne la galerie principale ou la
    trace de coupe, et le dessin se range dessus ; l'angle est pris sur la
    corde de la ligne, donc sur sa direction générale ;
  - **miroir** horizontal ou vertical, appliqué avant la rotation et autour du
    même centre, de sorte que le dessin ne se déplace pas ;
  - toutes les couches tournent **ensemble**, autour du même centre : le plan
    et ses étiquettes restent solidaires ;
  - **flèche de nord** produite avec l'azimut qu'elle doit porter sur la
    feuille ;
  - `rot_deg`, `miroir`, `centre_x` et `centre_y` inscrits dans chaque entité.
- Fiche `docs/Reorienter.md` et suite `tests/run_qgis_reorienter_tests.py`
  (6 contrôles).

### À savoir

- Un dessin tourné n'est plus géoréférencé : les couches sortent sans code
  EPSG, mais **déclarées en système cartésien indéfini** (`srs_id = -1`) et
  non en « géographique indéfini » comme GDAL le ferait par défaut. Sans cette
  correction, QGIS croit lire des degrés et mesure les distances par un calcul
  ellipsoïdal — des longueurs absurdes sur un dessin en mètres.

## 1.6.1

### Ajouté

- **Échelle verticale de la coupe de cavité.** Deux réglages, qui manquaient
  pour reproduire une planche de club :
  - **exagération verticale** (×0,1 à ×20), l'équivalent d'une échelle
    verticale distincte de l'horizontale — la planche de la grotte de la
    Folatière (Spéléo Club de Savoie, 1978) porte « échelle horizontale
    1/5 000, échelle verticale 1/2 500 », soit ×2 ;
  - **origine des ordonnées** : altitudes réelles, ou **zéro à l'entrée**,
    convention des planches de club (« niveau de l'entrée ± 0 m »), qui fait
    lire les cotes en +35, +70, +122.
  Les deux sont inscrits dans chaque entité (`exageration`, `z_origine_m`) et
  l'altitude réelle reste en attribut (`z_m`, `z_relatif_m`) : une ordonnée
  exagérée est une mesure fausse si l'on ignore le facteur.

## 1.6

Les deux modules de calcul de la 1.5.1 sont **branchés sur l'interface** :
deux algorithmes de plus dans la boîte à outils, huit en tout.

### Ajouté

- **Prospection karstique sur nuage de points**
  (`SpeleoTools → MNT → Prospection karstique sur nuage de points`), qui
  travaille sur le nuage avant toute grille :
  - lecture des couches COPC, EPT, VPC et LAZ par emprise, découpée en blocs
    de 250 m avec recouvrement — un trou n'est retenu que si son centre tombe
    dans le cœur du bloc ;
  - **trous du semis sol** rendus en polygones, avec surface, diamètre,
    circularité, dénivelé de lèvre, échos tombés dedans et type
    (`vide_profond`, `vide_net`, `trou_irregulier`, `bati`, `eau`, `pont`,
    `sursol`, `non_mesure`) ;
  - **minima sous la maille** et **échos sous la surface du sol**, qui
    attrapent aussi bien un porche qu'un fond de puits ;
  - **MNT fin** facultatif, à la résolution que la densité autorise (45 cm à
    10 pts/m² au lieu du mètre d'usage), et qui **ne comble pas les puits** ;
  - filtrage par la seule classification du nuage, sans BD Topo : un toit, un
    plan d'eau, un tablier ou un pylône expliquent un trou ; la classe 67, qui
    contient « rochers et zones de ruptures de pente », ne fait que le rendre
    douteux.
- **Coupe de cavité** (`SpeleoTools → Coupes → Coupe de cavité`), développée
  ou projetée, avec le **profil du terrain au-dessus** — ce que Therion ne
  sait pas faire :
  - en développée, abscisse cumulant les longueurs horizontales et station de
    départ choisie comme le fait Therion, le journal disant laquelle et
    pourquoi ; terrain rendu en **bande** (minimum, médiane, maximum dans un
    rayon réglable), tracée brin par brin ;
  - en projetée, trace **brisée** possible et couloir de projection réglable,
    là où Therion n'offre qu'un plan unique ;
  - quatre couches en sortie, dont celle des **stations en coordonnées
    réelles**, qui porte l'épaisseur de roche médiane et minimale : la seule
    cartographiable, et celle qui montre où la voûte est la plus mince.
- Fiches `docs/Prospection_nuage.md` et `docs/Coupe_speleo.md`.
- `tests/fabriquer_ept.py`, qui fabrique un vrai nuage EPT lisible par QGIS, et
  `tests/run_qgis_nuage_tests.py` (16 contrôles de bout en bout).

### Corrigé

- **Triangulation en coordonnées projetées.** En Lambert-93, un semis à 30 cm
  vit autour de 6 500 000 m : la précision relative tombe à 5·10⁻⁸ et Qhull
  rendait une triangulation dégénérée **sans rien signaler** — l'espacement
  local se figeait à une valeur unique et plus aucun trou ne sortait. Les
  coordonnées sont désormais recentrées, et un test rejoue la scène aux
  coordonnées réelles d'une dalle IGN. Le défaut ne pouvait pas se voir sur
  les scènes de test centrées sur zéro ; il a fallu un nuage EPT pour
  l'attraper.

### À savoir

- La lecture du nuage passe par `QgsPointCloudLayerExporter`, une entité par
  point le temps de la lecture : d'où les blocs et la limite de points, qui
  est annoncée dans le journal quand elle mord.
- Les couches de coupe sortent **sans système de coordonnées**, parce qu'une
  abscisse de coupe n'est pas une coordonnée.

## 1.5.1

Deux modules de calcul nouveaux, **pas encore branchés sur l'interface** :
rien ne change dans QGIS tant que la glu n'est pas écrite. Ils sont livrés
testés pour que le travail soit relisible et repris sans attendre.

### Ajouté

- `karst_nuage.py` — lecture du **nuage de points** pour la prospection, sans
  PDAL, 37 tests (`tests/test_karst_nuage.py`) :
  - la **résolution de travail est mesurée, pas choisie** : pas
    d'échantillonnage local sur le TIN, densité du côté pauvre du semis, puis
    `taille = √(2/densité)`. 45 cm à 10 pts/m², 1,40 m sous couvert dense ;
  - **trous du semis sol** (signature de vide d'un puits) : triangles dont le
    rayon circonscrit dépasse 1,5 fois l'espacement local, triangles en lame
    de couteau écartés, extension par hystérésis pour ne pas sortir une
    ouverture en miettes. Chaque trou porte surface, diamètre équivalent,
    circularité, dénivelé de lèvre ;
  - **minima locaux** du semis — la cuvette plus petite que la maille — et
    **échos sous la surface du sol**, seule trace d'un porche dans un nuage
    aéroporté ;
  - **classification du LiDAR HD** tenue à jour sur le descriptif de contenu
    officiel (révision juillet 2026) : onze classes, dont 64 sursol pérenne,
    66 points virtuels et 67 divers-bâtis. Les points virtuels, **fabriqués**
    par l'IGN, sont écartés d'office, et reconnus même mal classés (écho,
    intensité et temps GPS tous à zéro). Un toit, un plan d'eau, un tablier ou
    un pylône expliquent un trou sans recours à la BD Topo ; la classe 67, qui
    contient « rochers et zones de ruptures de pente », le rend seulement
    douteux — en faire une classe masquante reviendrait à effacer le karst ;
  - MNT fin depuis le TIN qui **ne comble pas les puits**, et découpe en blocs
    avec recouvrement (1 M de points en 12 s, 800 Mo).
- `coupe_speleo_core.py` — **coupes de cavité**, 30 tests
  (`tests/test_coupe_speleo_core.py`) :
  - lecture de l'**export SQL de Therion** et d'un export vectoriel de visées ;
  - **coupe développée** : abscisse cumulant les longueurs horizontales,
    station de départ choisie comme le fait Therion (station imposée, puis
    entrée, puis cul-de-sac, et à égalité la plus haute), sens et ratios
    réglables avec propagation, stations dupliquées et ruptures rendues ;
  - **profil de terrain en bande** au-dessus de la coupe — minimum, médiane et
    maximum du MNT dans un rayon donné, tracé brin par brin — et épaisseur de
    roche au-dessus de la galerie, médiane et minimale ;
  - `elevation_therion()` reproduit à l'identique la projection `elevation`
    de Therion, pour se caler sur un dessin existant.
- Figure d'exemple `tests/figure_exemple_coupe_speleo.py`.

### À savoir

- Les directives `extend` de Therion ne passent ni par l'export SQL ni par un
  export vectoriel : le déroulement est le nôtre, et les sens s'imposeront
  depuis QGIS. Seule la lecture des `.th` permettrait de retrouver un dessin
  Therion à l'identique.
- Sur le LiDAR HD classé, **les points sous le terrain sont supprimés à la
  production** (« les points issus de fautes de mesures, appelés artéfacts
  sont retirés »). La trace d'un puits y est donc l'absence de points, pas un
  écho au fond. Le sondage des trous reste utile sur un nuage brut ou un levé
  maison.

## 1.5

### Ajouté

- **Prospection karstique** (`SpeleoTools → MNT → Prospection karstique`), qui
  sort des candidats classés plutôt qu'une liste de dolines :
  - **comblement des dépressions interne** (priority-flood) : plus besoin de
    SAGA ni de GRASS, dont l'absence bloquait jusqu'ici toute la détection ;
  - cuvettes individualisées et mesurées — surface, volume, profondeur au
    déversoir, circularité, allongement et azimut du grand axe, pente
    interne — puis **typées** : gouffre, effondrement, uvala, doline ;
  - **bassin d'alimentation effectif**, où chaque cuvette amont prélève sa
    part, et **bassin topographique**, qui compte tout l'amont ; l'écart entre
    les deux renseigne sur le fonctionnement du secteur. La qualité de
    **perte** est un attribut, pas un type : c'est une fonction, pas une forme ;
  - **profil de recherche** : un fichier JSON qui porte les réglages, les
    seuils de typage et les critères de notation, avec son domaine de validité
    et sa version. Chaque candidat porte le détail de sa note — quelle variable
    a rapporté quoi — et le nom du profil qui l'a notée ;
  - paramètres en **unités physiques** (m, m²) et non en pixels, limite de
    détection annoncée dans le journal, MNT en coordonnées géographiques
    refusé avec son motif.
- `karst_core.py` (sans QGIS) et `karst_prospection.py`, avec 28 tests
  `tests/test_karst_core.py` et une scène de bout en bout
  `tests/run_qgis_karst_tests.py`.
- Fiche `docs/Prospection.md` (notice et méthode).

### À savoir

La note classe les candidats entre eux ; **ce n'est pas une probabilité**, et
rien n'a encore été calibré sur des entrées connues. Les scènes de test sont
synthétiques : elles prouvent que le calcul fait ce qui est écrit, pas qu'il
trouve des cavités.

## 1.4

### Ajouté

- **Propagation de la série sous les affleurements** (onglet Coupe géologique) :
  - colonne stratigraphique construite automatiquement — ordre déduit du sens des
    pendages par **tri topologique** des votes de chaque contact, épaisseurs mesurées
    entre deux contacts qui affleurent — puis corrigeable dans un nouvel onglet
    « Colonne » ;
  - chaque limite de la colonne est tracée comme une **courbe parallèle** à une
    interface de référence, décalée de la somme des épaisseurs (hypothèse du pli
    concentrique) ;
  - la construction **s'interrompt d'elle-même au centre de courbure** du pli, là où
    la parallèle cesserait d'exister, au lieu de dessiner une boucle sans sens ;
  - la colonne « Écart colonne » confronte la série propagée à chaque contact observé
    qui n'a pas servi à la caler.
- **Chevauchements** : un type de faille au choix, `verticale` (rejet) ou
  `chevauchement` (déplacement le long du plan de faille). Le compartiment supérieur
  est transporté suivant le plan, ce qui redouble la série sans la dessiner deux fois.
- **Compartiments** : les failles découpent la coupe avant toute construction. Deux
  occurrences d'un même contact de part et d'autre d'une faille ne sont plus prises
  pour les deux flancs d'un pli, et chaque compartiment est reconstruit à partir de
  ses propres affleurements, ou hérite de la série voisine translatée.
- **Charnières imposées** : nouvel onglet où l'on saisit des points de contrôle
  (x, z, pendage apparent) pour dessiner un pli là où aucun affleurement ne le répète.
- **Projection d'objets 3D** : cavités (lignes 3D, centerline Therion) et points 3D
  reportés dans la coupe, dans un couloir de **largeur réglable** autour du tracé.
  Projection orthogonale, altitudes conservées, lignes densifiées avant projection et
  coupées en tronçons à la sortie du couloir, écart au tracé conservé en attribut.
- **Couleurs des formations** prises là où elles se trouvent : symbologie
  catégorisée, sinon couleur réellement rendue par la couche (styles par règles,
  gradués, pilotés par expression — le cas des cartes BRGM), sinon champ d'attribut
  contenant une couleur, sinon **palette générée dans l'ordre de la colonne** pour
  que deux termes superposés ne se ressemblent pas. Un restylage manuel de la couche
  `formations` dans QGIS est conservé au recalcul et se retrouve sur la figure.
- **Pendage et azimut des failles estimés sur le MNT** quand la couche ne les porte
  pas : plan ajusté sur la trace de la faille drapée sur le MNT (même méthode que
  pour un contact, trace densifiée avant échantillonnage). Une faille rectiligne en
  plan reste verticale, et la colonne *Source* dit d'où vient chaque valeur.
- **Canevas SVG** `<nom>_canevas.svg` : dessin à l'échelle ne portant que
  l'observé — surface, nom des formations, pendage des contacts, traces de failles
  (tiretées quand le pendage est inconnu), objets projetés, échelle et orientations —
  en calques nommés lisibles dans Inkscape, avec un calque `interpretation` vide
  prêt à recevoir le dessin à la main.
- **Bandeau de description du canevas** : au-dessus du profil, un bloc par terme
  traversé — vignette du figuré, code, lithologie, pendage réel et son azimut,
  pendage apparent dans la coupe, origine de la valeur — relié à son affleurement
  par un trait tireté.
- **Légende du canevas** en pied de page : vignette, code et description complète,
  une fois par formation ; les blocs du bandeau sont réduits au code et aux angles.
- **Fusion des bandes voisines de même formation** : deux polygones accolés sur la
  carte ne créent plus un faux contact, un doublon dans la colonne ni deux blocs
  dans le bandeau.
- **Reprise du figuré de la carte** : le symbole de chaque formation (hachures,
  semis, remplissage SVG) est rendu en vignette dans le canevas et appliqué aux
  polygones de la couche `formations`, au lieu d'un simple aplat de couleur.
- **Tracé manuel des failles**, une par une : on clique deux points dans la coupe
  pour donner son inclinaison à une faille dont le pendage n'a pas pu être
  déterminé ; seule la pente est retenue, l'affleurement reste où la carte le place.
- **Description des formations** lue dans un champ de la carte (`DESCR`, `LEGENDE`…)
  et portée jusque dans la table de la colonne, la couche `formations` et le CSV.
- **Case « N'utiliser que les interfaces de couche »** : écarte les mesures
  structurales et n'oriente les contacts que sur la géométrie cartographiée.
- **Boutons de la fenêtre d'interprétation** : tout cocher, tout décocher,
  réinitialiser les valeurs de l'onglet, et **ajouter une observation** — un contact
  vu en galerie ou en sondage, placé à sa profondeur réelle, qui entre ensuite dans
  la construction comme les autres.
- **Habillage de la figure** : barre d'échelle, orientation aux deux extrémités,
  étiquettes des formations, des failles et des points, légende sous la coupe.
- Nouvelles couches et sorties : `limites`, `cavites`, `points`, CSV de la colonne et
  CSV des projections.
- Tests : `tests/run_qgis_coupe3d_tests.py` (colonne propagée vérifiée sur une
  épaisseur connue, chevauchement, charnière, couloir de projection, palette
  automatique, pendage de faille retrouvé sur le MNT) et 25 cas
  supplémentaires dans `tests/test_coupe_geol_core.py`.
- `tests/figure_exemple_coupe_pub.py` : figure de documentation produite par le
  plugin lui-même sur une structure synthétique plissée et chevauchée.

### Corrigé

- Une valeur de pendage relue telle que la table l'affiche (arrondie au dixième)
  ne marque plus l'interface comme « saisie à la main ».
- La vignette de style ouvre le bloc du bandeau même quand celui-ci bascule à
  gauche de son trait de rappel, en bout de feuille.

### Changé

- Un contact est nommé par la **paire de formations**, indépendamment du côté : les
  deux flancs d'un pli sont ainsi reconnus comme un seul contact et raccordés.
- Un « contact » tombant sur la trace d'une faille est marqué **anormal** et exclu de
  l'ordre de la série, des épaisseurs et du choix de la référence.
- La figure ne trace plus chaque contact observé en droite d'un bord à l'autre quand
  la propagation est active : il ne reste qu'un **trait de pendage** à
  l'affleurement, et ce sont les limites propagées qui portent le dessin.
- Fiche `docs/Coupe_geologique.md` complétée (propagation, chevauchements,
  projection 3D, limites assumées).

## 1.3

### Ajouté

- Onglet **⛰ Coupe géologique** : coupe verticale le long d'une polyligne choisie
  d'un clic sur la carte.
  - carte géologique **vectorielle** (polygones + champ de formation) ou **image
    raster / WMS** : dans ce second cas, les couleurs sont lues le long du tracé et
    nommées par une table CSV couleur → formation, réutilisable d'une coupe à l'autre ;
  - orientation de chaque contact : mesure structurale si elle existe, sinon plan
    ajusté sur le contact drapé sur le MNT (méthode des trois points généralisée,
    avec signalement des cas où l'estimation n'est pas fiable), puis correction à la
    main dans une seconde fenêtre ;
  - plis construits en arcs concentriques (méthode de Busk) quand un même contact est
    recoupé plusieurs fois par le tracé ;
  - failles : découpe des interfaces et décalage du compartiment choisi, un rejet
    positif redoublant la série comme sur une faille inverse ;
  - interfaces et failles rognées par la topographie, formations refermées en
    polygones, couleurs reprises de la symbologie de la carte ;
  - sorties : GPKG en repère coupe, CSV des interfaces et figure PNG/SVG.
- Fiche détaillée `docs/Coupe_geologique.md` (notice et méthode) et figure d'exemple.
- Tests : `tests/test_coupe_geol_core.py` (31 cas hors QGIS) et
  `tests/run_qgis_coupe_tests.py` (scène synthétique dont le pendage est connu).

### Changé

- Les listes de champs suivent désormais la couche choisie même quand l'index du
  menu ne change pas (cas d'une seule couche candidate).
- Les traits de séparation horizontaux ont été retirés de la documentation.

## 1.2

### Ajouté

- Onglet **📜 Topo ancienne** : numérisation d'une topographie papier (plan + coupe)
  en polygonale 3D — calage des scans, retracé de la polygonale, altitude de chaque
  station (jonction › cote du plan › coupe › interpolation à pente constante),
  sorties GPKG, CSV, Therion et métadonnées.
- Notice complète dans `docs/` : une fiche par outil, avec une partie usage et une
  partie méthode (formules, paramètres et algorithmes réellement utilisés), plus le
  guide détaillé des méthodes de calage `docs/Calage.md`.
- **Fournisseur Processing** « SpeleoTools » : épaisseur de roche, visualisations MNT,
  détection de dolines, profil développé et drapage d'une polyligne sur le MNT sont
  utilisables en traitement par lot, dans les modèles et avec `qgis_process`.
- Comparaison des stations reconstruites avec un levé de référence : écarts par
  station, statistiques (moyenne, max, RMS) et couche de vecteurs d'écart.
- Export Therion au choix en coordonnées cartésiennes ou en visées normales
  (longueur, azimut, pente ; azimuts rapportés au nord géographique).
- Choix du nord de la flèche (grille, géographique, magnétique) avec calcul
  automatique de la convergence des méridiens.
- Icône du plugin, `metadata.txt` complet (dépôt QGIS), `LICENSE`, ce journal.
- Tests : `tests/test_topo_ancienne_core.py` (hors QGIS) et
  `tests/run_qgis_integration.py` (bout en bout dans QGIS).

### Corrigé

- **Épaisseur de roche** : le MNT était échantillonné en supposant la couche cavité
  dans le SCR du projet ; les points sont désormais reprojetés depuis le SCR de la
  couche, et la reprojection est signalée dans le journal.
- Le dédoublonnage des sommets se fait bien sur une grille de 10 cm (elle était de
  1 cm) et dans le SCR du MNT : en coordonnées géographiques, l'arrondi confondait
  des points distants de plusieurs kilomètres.
- Les signaux du projet sont débranchés et la fenêtre détruite au déchargement du
  plugin : plus de dialogue fantôme après un rechargement.
- Onglet Profils : le champ « Espacement » était superposé à la case
  « Utiliser la sélection » dans la grille du formulaire.
- Suppression de 330 lignes de code mort dupliqué en fin de `speleo_tools.py`.

### Changé

- **Encodage des exports Therion** : Therion écrit ses attributs en UTF-8 mais
  déclare ANSI dans l'en-tête du `.dbf` (octet 29 à 0x57) ; QGIS lisait donc « Ã© » à
  la place de « é ». L'encodage est maintenant déterminé d'après le contenu réel du
  fichier — une déclaration contredite par les octets est écartée et signalée dans le
  journal — ou choisi à la main dans l'onglet. Le `.cpg` de
  `walls3d` est copié avec le shapefile, le `.thconfig` est lu en essayant UTF-8 puis
  les encodages Windows, et les CSV sont écrits avec une marque d'ordre des octets
  pour Excel.

- **geopandas et pandas ne sont plus nécessaires** : l'import Therion utilise les
  algorithmes natifs de QGIS. Seul numpy reste requis ; rvt-py, scipy et matplotlib
  sont optionnels.
- La détection de dolines cherche l'algorithme de comblement disponible (SAGA ou
  GRASS) et affiche un message explicite s'il manque.
- Code portable Qt5/Qt6 : plus d'import direct de `PyQt5`, types de champs via
  `speleo_compat` (`QMetaType` sur QGIS ≥ 3.38, `QVariant` avant).

## 1.1

- Import Therion, profils projeté et développé, détection de dolines,
  visualisations MNT (RVT), épaisseur de roche.
