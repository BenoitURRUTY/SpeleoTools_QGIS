---
title: Coupe géologique
nav_order: 15
---

# Coupe géologique

Construit une coupe géologique verticale le long d'une polyligne : profil
topographique, formations traversées, contacts descendus en profondeur avec leur
pendage, plis, failles et chevauchements, série propagée sous les affleurements à
partir d'une colonne stratigraphique, et projection des cavités et points 3D
situés à proximité du tracé.

![Coupe construite par le plugin sur une structure plissée et chevauchée](images/coupe_publiable.png)

*Coupe produite par le plugin sur une scène inventée : synclinal, chevauchement à
vergence ouest, réseau 3D projeté. Les traits noirs sont les pendages observés ; chaque
limite part bien de son contact. L'image est refaite par
`tests/figure_exemple_coupe_pub.py`.*

## Notice d'utilisation

### Ce qu'il faut

- un **tracé** : n'importe quelle polyligne déjà présente dans le projet (ligne
  dessinée à la main, cheminement, axe de tunnel) ;
- un **MNT** : il donne le profil et sert à estimer les pendages ;
- une **carte géologique**, dans l'un des deux formats :
  - une couche de **polygones** avec un champ portant le nom ou le code des
    formations (carte BRGM vectorielle, levé personnel) ;
  - une **image** géoréférencée ou un **flux WMS** (carte scannée, Infoterre) ;
- en complément, utiles mais facultatifs : une couche de **failles** (lignes), une
  couche de **mesures structurales** (points avec pendage et azimut), une couche de
  **cavités 3D** (polylignes, par exemple une centerline Therion exportée) et une
  couche de **points 3D** (entrées, sommets, forages, stations).

### Marche à suivre (En développement → Coupe géologique)

**Coupe.** Donner un nom — il sert aux couches, au groupe QGIS et aux fichiers —
et un dossier de sortie.

**① Tracé et profil**

1. **Cliquer la polyligne sur la carte** : l'entité linéaire la plus proche du clic
   est retenue, quelle que soit sa couche. Elle clignote en rouge, et son nom
   s'affiche à côté du bouton. Clic droit pour annuler.
2. Choisir le **MNT**, le **pas d'échantillonnage** du profil, la **profondeur**
   dessinée sous le point le plus bas, et l'**exagération verticale** de la figure
   (elle n'agit que sur le PNG et le SVG ; les couches restent à l'échelle 1:1).

**② Carte géologique**

Mode *Couche de polygones* : choisir la couche, puis le champ des formations — le
plugin propose `NOTATION`, `CODE`, `LEGENDE`… s'ils existent — et, si la couche en
porte un, le **champ de description** (`DESCR`, `LEGENDE`, `LIBELLE`…). La
description suit la formation partout : table de la colonne, couche `formations`,
CSV de la colonne. Ajouter si possible
la couche de failles et la couche de mesures structurales, avec leurs champs de
pendage et d'azimut. Les deux rayons de recherche décident de ce qui est utilisé
pour orienter chaque contact (voir la méthode).

La case **« N'utiliser que les interfaces de couche »** écarte complètement les
mesures structurales : les pendages ne viennent alors que des contacts
cartographiés drapés sur le MNT. C'est le bon réglage quand les indices
structuraux sont rares, douteux, ou mesurés sur une autre structure que celle que
suit la coupe — une schistosité, un joint, un flanc de pli voisin.

Mode *Image raster ou WMS* : choisir la carte, le pas d'échantillonnage des
couleurs, la quantification et la longueur minimale d'une bande. Au premier calcul,
un fichier CSV **couleur → formation** est écrit dans le dossier de sortie, avec une
ligne par teinte rencontrée ; le remplir une fois, puis relancer : les formations
portent alors leur vrai nom. Ce fichier se réutilise d'une coupe à l'autre sur la
même carte.

Dans les deux modes, les **couleurs** des formations sont reprises de la carte :
symbologie catégorisée si c'en est une, sinon la couleur que le rendu donne
réellement à chaque entité — ce qui couvre les styles par règles ou gradués des
cartes BRGM — sinon un champ d'attribut qui contient une couleur. Si rien n'est
exploitable, une palette est générée dans l'ordre de la colonne, de sorte que deux
termes superposés ne se ressemblent pas. Et si vous restylez la couche `formations`
dans QGIS, vos couleurs sont conservées au recalcul suivant et se retrouvent sur la
figure exportée.

**③ Objets 3D projetés** (facultatif)

Choisir la couche de **cavités** (lignes 3D) et la couche de **points 3D**, le champ
qui porte leur nom, et la **largeur de projection** : la demi-largeur du couloir
pris de part et d'autre du tracé. Tout ce qui est plus loin est ignoré ; ce qui est
dedans est reporté dans la coupe avec son altitude réelle, et son écart au tracé est
conservé en attribut. Si la géométrie n'a pas de Z, l'altitude est lue dans le champ
choisi, et à défaut prise sur le MNT.

**④ Construction**

Trois options, cochées par défaut :

- **Propager la série sous les affleurements** : dessine toute la série en profondeur. Sans
  elle, la coupe ne montre que les contacts qui affleurent, prolongés.
- **Passer par tous les contacts de la carte** : chaque limite passe par ses affleurements et
  suit les pendages ; les épaisseurs varient d'un contact à l'autre. Décochée, les épaisseurs
  sont constantes et toute la série est calée sur un seul contact
  ([méthode](#7-la-série-sous-les-affleurements)).
- **Habiller la figure** : barre d'échelle, orientation aux deux extrémités, étiquettes sur le
  PNG et le SVG.

**Construire la coupe** calcule tout et ouvre la fenêtre de correction. **Corriger la coupe…** la
rouvre.

### Corriger la coupe

![On tire le bout d'un pendage : la coupe suit](images/coupe_correction.png)

La coupe se corrige à la souris, et se recalcule pendant le geste.

| Geste | Effet |
| --- | --- |
| Tirer le **bout d'un trait de pendage** | la couche s'incline ; son point d'affleurement ne bouge pas. Avec Maj, de 5 en 5° |
| Tirer une **faille** | elle pivote autour de son affleurement |
| Tirer une **limite** | elle passe par où vous la lâchez : c'est un point de passage, un losange violet |
| **Double-clic** dans la coupe | pose un pendage, à incliner ensuite. Les couches s'y plient, sans contact |
| **Clic droit** | ne pas utiliser, reprendre la valeur calculée, chevauchement, ajouter un contact observé… |
| **Suppr** | retire ce que vous avez ajouté, met de côté le reste |
| Ctrl+Z, Ctrl+Y | annuler, rétablir |
| Molette, glisser dans le vide | zoom, déplacement |

En passant la souris sur un trait, on lit son pendage, son azimut et son origine ; ailleurs, le nom
de la formation. Un trait **pointillé** n'a pas de pendage connu, un trait **rouge** met les couches
les plus anciennes au-dessus : série renversée, ou pendage à corriger. Les petits traits gris sont
les mesures structurales proches du tracé.

**À droite**, l'objet choisi, avec ses valeurs au clavier : pendage, azimut, pendage dans la coupe ;
rejet ou déplacement d'une faille. En dessous, **la série**, de la plus récente à la plus ancienne :
glissez une ligne pour changer l'ordre, double-cliquez pour donner une épaisseur. « ? m » veut dire
que rien ne donne l'épaisseur : une valeur moyenne est supposée.

**En haut**, « Carte respectée à 100 % » est la part du profil où la coupe montre la même formation
que la carte. Moins de 100 %, cherchez pourquoi : ordre de la série, faille oubliée, pendage faux.
Les remarques (⚠) se lisent en y laissant la souris.

**Tableaux**, en bas, ouvre les mêmes valeurs en lignes : interfaces, failles, colonne, points de
passage. Ils servent à tout cocher ou décocher, et à **tout reprendre comme calculé**.

Les couches QGIS sont mises à jour par le bouton, ou quand vous fermez la fenêtre.

### Vos corrections sont gardées

Elles sont écrites à chaque changement dans le projet QGIS (enregistrez-le) et dans
`<nom>_interpretation.json`, à côté des sorties. À la construction suivante du même nom, elles
reviennent, même si le tracé a un peu bougé ou si la carte a changé : chacune retrouve son contact
sur le terrain. Celles qui n'ont plus leur place sont citées dans le journal.

### Failles : rejet ou chevauchement

- **rejet vertical** : le côté choisi est décalé du rejet, compté positivement vers le haut. Positif,
  c'est une faille inverse ; négatif, une faille normale ;
- **chevauchement** : le compartiment supérieur est transporté le long du plan de faille.

De chaque côté, ce sont les contacts observés qui placent la série. Le rejet ne sert donc que là où
un compartiment n'a aucun contact : il reprend la série du voisin, déplacée.

### Dépôts superficiels

Un éboulis, une moraine ou des alluvions recouvrent la série sans en faire partie. Le plugin les
reconnaît à leur notation (`Fz`, `Ez`, `Gy`…) ou à leur description, les dessine en couche mince et
laisse la série passer dessous. À corriger dans l'onglet *Colonne* des tableaux.

### Ce qui sort

Dans un groupe `Coupe géologique — <nom>`, des couches en **repère coupe**
(X = distance le long du tracé, Y = altitude), sans système de coordonnées, comme
les coupes de cavité :

| Couche | Contenu |
| --- | --- |
| `topographie` | le profil du terrain |
| `formations` | un polygone par terme présent, coloré comme la carte |
| `interfaces` | les contacts observés, avec pendage, azimut, pendage apparent, méthode, source |
| `failles` | la trace des failles, avec rejet, déplacement et type |
| `limites` | les limites de la colonne propagées en profondeur (si la propagation est active) |
| `cavites` | les galeries projetées, avec leur écart au tracé |
| `points` | les points 3D projetés, avec leur altitude et leur écart |

La couche `formations` porte aussi la **description** de chaque terme, quand la
carte en fournit une.

Et dans le dossier de sortie : `<nom>_canevas.svg` (le dessin à compléter, décrit
plus bas), `<nom>_coupe.gpkg` (toutes les couches),
`<nom>_interfaces.csv` (le tableau des interfaces, avec le commentaire qui
justifie chaque pendage), `<nom>_colonne.csv` (la colonne et les profondeurs
cumulées), `<nom>_projections.csv` (ce qui a été projeté et de combien il s'écarte
du tracé), `<nom>_coupe.png` et `<nom>_coupe.svg`.

### Le canevas SVG, pour dessiner la suite à la main

`<nom>_canevas.svg` est un fichier à part, écrit à chaque export et par le bouton
**Canevas SVG**. Il ne porte **que ce qui est observé** : cadre gradué, profil
topographique, position et pendage apparent de chaque contact (trait de pendage et
valeur), trace des failles — en tireté quand le pendage est inconnu — objets 3D
projetés, barre d'échelle et orientations. Aucune interface descendue en profondeur,
aucun polygone de formation : c'est voulu, un tracé déjà interprété gênerait plus
qu'il n'aiderait.

Au-dessus du profil, un **bandeau de description** donne, pour chaque terme
traversé, un bloc relié à son affleurement par un trait tireté :

```
▨ n4U
  34° vers 090° (E)
  apparent −34° · mesure
```

Le bloc reste court volontairement : sur une coupe qui traverse vingt bandes, une
description complète par bloc mange la feuille. La **légende, en pied de page**,
donne une fois par formation la vignette, le code et la description complète. Les
polygones voisins de même formation sont fusionnés avant tout le reste : deux
polygones accolés sur la carte ne sont pas un contact.

La vignette en tête de bloc est le **figuré de la carte lui-même**, pas un simple
aplat : le symbole de la couche est rendu en image et repris tel quel, hachures,
semis et remplissages SVG compris. Le canevas se lit donc à côté de la carte, et
reste reconnaissable à l'impression en noir et blanc. Quand la couche n'a pas de
style exploitable, la vignette est la couleur de la palette automatique. Les
polygones de la couche `formations` reprennent eux aussi le figuré de la carte —
sauf pour les formations dont vous avez changé la couleur à la main, qui gardent
la vôtre.

Le pendage réel et son azimut disent l'orientation de la couche dans l'espace ; le
pendage apparent dit l'angle à tracer sur la feuille. Les deux sont donnés côte à
côte parce qu'ils diffèrent dès que la coupe n'est pas perpendiculaire à la
direction des couches — les confondre est l'erreur classique du dessin de coupe. La
dernière ligne rappelle d'où vient la valeur, pour savoir ce qu'elle vaut.

Le dessin est **à l'échelle** (1:1000, 1:5000… choisie ronde selon la longueur), et
chaque ensemble est un **calque nommé** qui apparaît tel quel dans le panneau des
calques d'Inkscape : `cadre`, `topographie`, `formations`, `contacts`, `failles`,
`projections`, `habillage`, et un calque `interpretation` laissé vide, prêt à
recevoir votre dessin.

Le SVG se reprend dans Inkscape ou Illustrator pour l'habillage final ; le GPKG se
met en page dans QGIS, où il se superpose à une coupe de cavité produite par l'onglet Topo
ancienne, puisque les deux partagent le même repère.

## Méthode

Le calcul géométrique est dans `coupe_geol_core.py`, sans dépendance QGIS, donc
testable seul (`tests/test_coupe_geol_core.py`) ; l'onglet `coupe_geol_tab.py`
s'occupe des couches et des clics.

### 1. Profil topographique

Le tracé est reprojeté dans le système du MNT, puis échantillonné au pas demandé ;
chaque point reçoit la valeur du pixel qui le contient (plus proche voisin, sans
interpolation). Les points hors emprise du MNT sont écartés et comptés dans le
journal. L'abscisse X est la distance cumulée depuis le premier sommet du tracé.

### 2. Formations traversées

**Depuis une couche de polygones.** Chaque polygone qui intersecte le tracé est
découpé par lui ; les extrémités du segment obtenu sont ramenées à une distance le
long du tracé (`lineLocatePoint`). On obtient une suite de bandes
(x début, x fin, formation), triées, et les **contacts** sont les limites entre deux
bandes voisines de formations différentes. Les couleurs sont reprises de la
symbologie de la couche quand elle est catégorisée sur le même champ.

**Depuis une image ou un WMS.** La carte est *rendue* point par point le long du
tracé — c'est le rendu qui est lu, pas la donnée source, ce qui fait fonctionner le
WMS exactement comme un raster local. Les couleurs sont quantifiées (pas de 16
niveaux par défaut) pour absorber le bruit de compression JPEG et le
ré-échantillonnage, puis les lectures consécutives de même teinte sont regroupées en
bandes. Les bandes plus courtes que la longueur minimale sont fusionnées avec leur
plus grande voisine : ce sont les traits de contact, les figurés et les étiquettes,
pas des formations. Chaque teinte est ensuite nommée par la table CSV.

Un contact est **nommé par la paire de formations**, dans un ordre indépendant du
côté où chacune se trouve. C'est ce qui permet de reconnaître qu'un contact recoupé
sur les deux flancs d'un pli est un seul et même contact, et donc de le raccorder.
Un « contact » qui tombe sur la trace d'une faille est marqué **anormal** : c'est une
juxtaposition tectonique, pas une limite stratigraphique, et il ne sert ni à
ordonner la série, ni à mesurer une épaisseur, ni de référence à la propagation.

**Les couleurs.** Elles sont cherchées dans cet ordre : symbologie catégorisée sur
le champ des formations ; couleur effectivement rendue pour chaque entité, obtenue en
demandant son symbole au rendu de la couche (ce qui marche pour un style par règles,
gradué, ou piloté par expression) ; champ d'attribut contenant une couleur
(`#RRGGBB`, `r,g,b` ou un nom) ; enfin une palette générée. Celle-ci répartit les
teintes **dans l'ordre de la colonne stratigraphique**, avec saturation et valeur
alternées : deux termes voisins, donc superposés sur la coupe, ne peuvent pas tomber
sur des couleurs proches.

Le plugin retient les couleurs qu'il a lui-même posées sur la couche `formations`. Au
recalcul, il ne reprend donc que celles qui en diffèrent — c'est-à-dire celles que
vous avez changées à la main. Un restylage tient, sans figer pour autant les
formations dont vous n'avez pas touché la couleur.

### 3. Orientation de chaque contact

Trois sources, dans cet ordre.

**a) Mesure structurale.** Si une couche de points est fournie, la mesure la plus
proche du point d'intersection, dans le rayon donné, est reprise telle quelle. Elle
prime sur tout le reste : c'est une observation de terrain. La case
« N'utiliser que les interfaces de couche » supprime cette source : rien n'est alors
repris des indices structuraux, et l'orientation vient entièrement de la géométrie
des contacts.

**b) Plan ajusté sur le contact drapé sur le MNT.** À défaut de mesure, le plugin
récupère la ligne de contact entre les deux formations — l'intersection géométrique
des deux polygones — autour du point d'intersection (rayon réglable), donne à chacun
de ses sommets l'altitude du MNT, et ajuste un plan sur ce nuage de points 3D. C'est
la **méthode des trois points**, généralisée : la normale du plan est le vecteur
propre associé à la plus petite valeur propre de la matrice de covariance des points
centrés, c'est-à-dire le plan qui minimise la somme des carrés des distances. Le
pendage et l'azimut s'en déduisent directement.

Deux situations rendent cette estimation illusoire, et le plugin les signale au
lieu de livrer un chiffre rassurant :

- **contact rectiligne en plan** : une infinité de plans contiennent une droite,
  le pendage calculé n'est alors qu'un artefact du bruit ;
- **contact presque horizontal** : si le dénivelé des points est inférieur à 5 % de
  leur étendue, la trace suit une courbe de niveau et le pendage est très sensible à
  l'erreur du MNT.

Le RMS de l'ajustement et le nombre de points sont écrits dans la colonne
*Commentaire* et dans le CSV : un RMS de quelques mètres sur un contact de 300 m est
normal, un RMS de plusieurs dizaines de mètres signale que le contact cartographié
et le MNT ne décrivent pas la même surface.

C'est aussi pourquoi un **contact en V dans une vallée** donne un bon résultat : la
règle des V des géologues est précisément l'expression visuelle de ce calcul.

**c) Saisie.** Toute valeur corrigée prend la main et sa source devient `saisie`. Quand on
tire un trait, c'est le pendage **apparent** que l'on règle : le pendage réel en est déduit en
gardant la direction de la couche. Si la coupe suit presque cette direction, le plan est supposé
perpendiculaire à la coupe.

Un champ nommé `direction` ou `strike` est lu comme la ligne horizontale du plan, qui plonge à
90° à sa droite. Le journal le signale.

### 4. Du pendage réel au pendage apparent

Une coupe ne voit du pendage que sa composante dans son propre plan. Pour un plan de
pendage δ et d'azimut de pendage θ, recoupé par une coupe d'azimut α :

```
dz/dx = − tan(δ) · cos(θ − α)
```

Deux conséquences utiles : une coupe parallèle à la **direction** du plan
(θ − α = 90°) le montre horizontal, quel que soit son pendage réel ; et le pendage
apparent est toujours inférieur ou égal au pendage réel. Le pendage apparent est
recalculé à chaque modification, avec l'azimut du **segment** du tracé où tombe le
contact : une coupe brisée est traitée segment par segment.

### 5. Descente en profondeur, plis compris

**Interface plane.** Par défaut, chaque contact descend en ligne droite depuis son
affleurement, avec son pendage apparent, jusqu'aux bords de la coupe. C'est honnête
et suffisant pour une série monoclinale.

Ce qui suit ne sert que si « Passer par tous les contacts » est décoché.

**Arcs de Busk.** Quand un même contact est recoupé **plusieurs fois dans le même
compartiment**, c'est la signature d'un pli, et la méthode passe automatiquement à
`busk` : un arc de cercle entre deux points de contrôle voisins, ce qui suppose un pli
concentrique, à épaisseur conservée. Quand un seul cercle ne peut pas passer par les
deux points avec les deux pendages, il en faut deux, tangents l'un à l'autre. La courbe
passe exactement par les points et respecte les deux pendages.

Au-delà du premier et du dernier point de contrôle, la courbe est prolongée par sa
**tangente**, pas par l'arc : prolonger l'arc refermerait le pli sans aucune donnée
pour le justifier.

**Points de passage.** Ils entrent dans cette construction au même titre qu'un affleurement, avec le pendage
apparent donné. Un contact qui n'affleure qu'une fois mais qui porte un point de passage
est donc tracé en arc : c'est ce qui permet de dessiner une flexure interprétée. La
différence entre les deux est conservée : la source d'un contact reste `mesure` ou
`mnt`, et un point de passage reste marqué sur la figure, visible comme tel.

### 6. Failles, chevauchements et compartiments

Chaque faille recoupant le tracé donne une trace dans la coupe, construite avec son
pendage apparent. L'orientation est cherchée comme pour un contact : les champs
`pendage` / `azimut` de la couche s'ils existent ; sinon un **plan ajusté sur la
trace de la faille drapée sur le MNT**, par la même méthode des trois points
généralisée — une faille est un plan comme un autre, et si elle est inclinée, sa
trace dessine un V dans les vallées, ce qui suffit à retrouver son pendage et son
azimut. La ligne est densifiée avant d'être drapée, sans quoi une faille dessinée en
deux sommets n'aurait aucun point intermédiaire à échantillonner.

Une faille **rectiligne en plan** ne dit rien : toute inclinaison passe par une
droite. `fit_plane` le signale, et la faille reste alors verticale plutôt que de
recevoir un chiffre inventé ; le journal et la colonne *Source* le disent.

**Rejet vertical.** Les interfaces sont coupées à la traversée de la faille, et le
compartiment choisi est décalé verticalement du rejet saisi. Un contact observé reste
où il a été observé : s'il est du côté qui bouge, c'est l'autre côté qui est décalé. C'est le rejet qui se
lit sur une coupe. Pour un jeu décrochant, cette représentation n'a pas de sens — un
décrochement déplace des blocs perpendiculairement au plan de la coupe, et le contact
qui réapparaît de l'autre côté n'est pas le même objet.

**Chevauchement.** Le compartiment **supérieur** — celui qui est au-dessus du plan,
c'est-à-dire du côté vers lequel la faille plonge — est translaté le long du plan de
faille, vers le haut : c'est le sens du raccourcissement. Le déplacement est un
vecteur porté par la trace de la faille, pas un décalage vertical, et c'est
précisément ce qui fait **redoubler la série** : la série du compartiment chevauchant
vient se placer au-dessus de celle du compartiment chevauché, sans qu'on ait eu à la
dessiner deux fois.

**Compartiments.** Les failles actives découpent la coupe en compartiments, chacun
étant un polygone délimité par les plans de faille et par le relief. Ce découpage est
fait **avant** toute construction d'interface, et il change deux choses :

- deux occurrences d'un même contact de part et d'autre d'une faille ne sont plus
  prises pour les deux flancs d'un pli ; les raccorder par un arc n'aurait aucun
  sens ;
- chaque compartiment est reconstruit à partir d'un contact qui lui appartient.
  Un compartiment sans contact exploitable — entièrement dans une seule formation,
  par exemple — hérite de la série du compartiment de référence, translatée du
  déplacement cumulé des failles franchies. Le journal dit, pour chaque
  compartiment, sur quel contact sa série est calée et si elle est héritée.

### 7. La série sous les affleurements

C'est ce qui sépare une coupe de travail d'une coupe dessinée jusqu'au fond.

**L'ordre de la série.** Il n'est pas donné par la carte. Chaque contact le dit
pourtant à lui seul, en comparant la pente de la couche à celle du **terrain** : la
formation qui est au-dessus est la plus récente. Le pendage seul ne suffit pas : des
couches horizontales montrent les plus récentes en haut du versant. Chaque contact vote,
d'autant plus fort que son pendage est sûr et que l'angle avec le sol est net, et l'ordre
est obtenu par **tri topologique** de ces votes. S'ils se contredisent (contact anormal,
pendage faux), la relation la moins étayée est retirée. Une série renversée, elle, ne se
devine pas : l'ordre proposé reste à vérifier.

**Passer par tous les contacts.** C'est la méthode du **champ de potentiel**
(Lajaunie, Courrioux et Manuel, *Mathematical Geology*, 1997), dans le plan de la coupe.
On cherche une fonction lisse T(x, z), la profondeur dans la série, telle que :

- T a la même valeur en tous les affleurements d'un même contact ;
- son gradient, de norme 1, est perpendiculaire à la couche partout où un pendage est
  connu : contacts, mesures le long du tracé, pendages posés à la main ;
- T reste entre les deux limites d'une formation partout où la carte la montre.

Une limite est une courbe de niveau de T. L'interpolation est faite par la fonction r³
avec une tendance linéaire : c'est la surface la moins courbée qui respecte les données.
Un pendage saisi est respecté exactement, une mesure à très peu près, un plan ajusté sur
le MNT avec plus de souplesse, encore plus quand il est signalé douteux. Un contact sans
pendage connu ne donne que sa position. Le code est dans `coupe_geol_champ.py`.

L'épaisseur affichée dans la série est l'écart de T entre deux limites qui affleurent dans le
même compartiment. Elle ne sert qu'à placer les limites qui n'affleurent pas. Le premier et le
dernier terme restent ouverts : rien ne dit où ils s'arrêtent.

Sur quatre structures inventées dont la réponse est connue (synclinal et anticlinal
concentriques, série inclinée, série horizontale), la surface est celle de la carte, et la
formation est la bonne sur 95 à 99 % des 500 premiers mètres. Plus bas, ou loin du dernier
contact, l'erreur grandit : c'est une extrapolation.

**À épaisseurs constantes.** Si vous décochez l'option, la série est construite autrement, comme
décrit dans la suite de cette partie.

**Les épaisseurs.** Entre deux contacts qui affleurent et encadrent une formation,
l'épaisseur vraie se mesure : ce sont deux droites parallèles, de pente égale au
pendage apparent, et leur distance perpendiculaire vaut

```
e = |(z₂ − z₁) − pente·(x₂ − x₁)| / √(1 + pente²)
```

L'effet du relief y est inclus, puisque z₁ et z₂ sont les altitudes réelles des deux
affleurements. Les formations dont un seul contact est visible restent à saisir.

**La propagation.** Chaque limite de la colonne est tracée comme une **courbe
parallèle** à l'interface de référence, décalée de la somme des épaisseurs qui les
sépare. L'hypothèse est celle du pli concentrique : épaisseurs conservées, mesurées
perpendiculairement à la stratification. Elle a une conséquence géométrique
inévitable, et c'est elle qui limite la profondeur d'une coupe : **à l'intérieur d'un
pli, la parallèle cesse d'exister au centre de courbure**. Au-delà, elle se
refermerait sur elle-même. Ces boucles sont supprimées — un point dont la distance à
la courbe d'origine est inférieure au décalage demandé est à l'intérieur d'une
boucle, et le rayon de courbure local donne le même verdict — si bien que la limite
s'interrompt d'elle-même là où la construction cesse d'être tenable. C'est le signal
qu'il faudrait changer de style de pli en profondeur (plis disharmoniques,
décollement) : le plugin ne le fait pas à votre place, il s'arrête et le dit.

Une formation n'est dessinée que là où les **deux** limites qui l'encadrent existent.
Là où la construction s'interrompt, le dessin s'interrompt aussi, plutôt que de
prolonger un terme sous un toit imaginaire.

**Le contrôle.** La propagation part d'un seul contact, l'*interface de référence*. Tous
les autres deviennent donc des vérifications : la colonne *Écart* des tableaux donne, pour
chacun, la différence d'altitude entre le contact cartographié et la limite propagée.
Un écart de quelques dizaines de mètres est le bruit normal des épaisseurs et des
pendages ; un écart de plusieurs centaines de mètres veut dire que la série n'est pas
constante le long de la coupe, qu'une faille manque, ou que l'ordre de la colonne est
faux.

### 8. Rognage par la topographie et polygones

Une interface n'existe pas au-dessus du relief : la roche y a été enlevée par
l'érosion. Chaque courbe est donc coupée à chaque traversée du profil topographique,
le point d'intersection étant trouvé par dichotomie, et seuls les tronçons situés
sous le terrain sont conservés — pour les contacts, les limites propagées et les
failles.

Les polygones de formations sont ensuite refermés, compartiment par compartiment :
chaque terme occupe ce qui est sous sa limite supérieure et au-dessus de sa limite
inférieure, le tout découpé par le polygone du compartiment et par le relief. Sans
propagation, le plugin retombe sur la construction élémentaire : une bande verticale
par formation traversée, entre les deux contacts qui l'encadrent et le fond de la
coupe.

### 9. Projection des cavités et des points 3D

La projection est **orthogonale au plan de coupe** : chaque sommet est reporté à
l'abscisse de son pied de perpendiculaire, son altitude inchangée. Deux
conséquences, qu'il faut avoir en tête en lisant la figure :

- une galerie oblique est **raccourcie** sur la coupe, d'autant plus qu'elle est
  oblique ; deux points éloignés l'un de l'autre peuvent se superposer ;
- un objet à 200 m du tracé est dessiné comme s'il y était ; si la structure change
  latéralement, il n'y est pas.

C'est pourquoi l'**écart au tracé est conservé** comme attribut de chaque galerie
(`ecart_min`, `ecart_max`) et de chaque point (`ecart`), et exporté dans le CSV des
projections : il permet de pondérer ce qu'on lit, et de symboliser dans QGIS les
objets lointains autrement que les proches.

Les lignes sont **densifiées avant projection** : sans cela, un long segment oblique
serait reporté par une corde, alors que son abscisse varie de façon non linéaire dès
que le tracé n'est pas rectiligne. Les portions qui sortent du couloir sont retirées,
avec interpolation du point de sortie, et la galerie est rendue en tronçons : une
galerie qui s'éloigne puis revient donne deux traits, et non un trait continu passant
par un point qu'elle n'a jamais occupé.

Les altitudes viennent de la géométrie 3D ; à défaut, du champ d'altitude choisi, et
en dernier recours du MNT — auquel cas c'est l'altitude du sol, pas celle de l'objet,
et le journal compte les sommets concernés.

### 10. Ce que la méthode ne sait pas faire

- Un pli entièrement enfoui, sans affleurement répété, ni pendage, ni point de passage, ne
  peut pas être deviné : avec un seul point et un seul pendage, la seule construction
  défendable est un plan.
- Les surfaces axiales ne sont pas calculées, et la coupe n'est pas **équilibrée** au
  sens de la restauration structurale : rien ne vérifie que les longueurs ou les
  surfaces se conservent.
- Le style de pli n'est pas choisi : la méthode donne la forme la plus lisse. Un pli
  disharmonique ou un décollement se dessinent avec des points de passage.
- Une discordance n'est pas reconnue : elle est traitée comme une limite de la série. Le journal
  signale les formations qui manquent entre deux voisines.
- Une faille à jeu décrochant ne peut pas être représentée fidèlement.

## Contrôles à faire

- comparer le pendage apparent affiché avec ce que montre la carte : sur un flanc
  régulier, l'écartement des contacts en plan doit être cohérent avec le pendage ;
- vérifier la colonne *Source*, pour les contacts comme pour les failles : une coupe
  dont tous les pendages viennent de `defaut` n'est qu'un dessin, et une faille
  laissée verticale par défaut n'est pas une faille verticale observée ;
- lire le commentaire d'ajustement (nombre de points, RMS, avertissements) avant de
  croire un pendage estimé sur le MNT ;
- lire « Carte respectée » et les remarques : moins de 100 % veut dire que la série, les
  failles ou les pendages ne peuvent pas expliquer la carte ;
- vérifier l'ordre de la série : un ordre entièrement renversé donne une coupe cohérente et
  fausse ;
- comparer les épaisseurs d'un bout à l'autre : si elles varient du simple au double, un
  pendage ou une faille est à revoir ;
- recouper avec un sondage, une galerie ou une cavité connue : la projection des
  cavités 3D sert exactement à cela, et l'onglet Épaisseur de roche comme l'onglet
  Topo ancienne produisent des couches dans le même repère ;
- regarder l'écart des objets projetés avant de conclure quoi que ce soit d'une
  galerie reportée de loin ;
- refaire la coupe selon un azimut un peu différent : si l'allure change du tout au
  tout, c'est que les pendages sont mal contraints.
