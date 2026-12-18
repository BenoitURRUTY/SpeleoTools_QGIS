# Journal des versions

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
