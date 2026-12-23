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

*Coupe produite par le plugin sur une scène synthétique (synclinal, chevauchement
à vergence ouest, réseau 3D projeté). Elle est régénérée par
`tests/figure_exemple_coupe_pub.py`, à partir d'une structure dont les épaisseurs
et le déplacement sont connus : ce que l'on voit est bien ce que le plugin
calcule.*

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

### Marche à suivre (onglet ⛰ Coupe géologique)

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

Deux options, cochées par défaut :

- **Propager les formations sous les affleurements** : descend toute la série en
  profondeur à partir des épaisseurs de la colonne stratigraphique. Sans elle, la
  coupe ne montre que les contacts qui affleurent.
- **Habiller la figure** : barre d'échelle, orientation aux deux extrémités,
  étiquettes des formations et des failles sur le PNG et le SVG.

Le bouton calcule tout et ouvre la seconde fenêtre.

### La seconde fenêtre : l'interprétation

Quatre onglets, puis un aperçu qui se met à jour à chaque *Appliquer*.

*Interfaces* : une ligne par contact recoupé. Le pendage et l'azimut sont
modifiables ; la colonne **Source** dit d'où vient la valeur proposée (mesure
structurale, plan ajusté sur le MNT, saisie, défaut), et **Pendage apparent** montre
ce que cela donne dans le plan de la coupe — c'est cette valeur qui se voit sur le
dessin. La colonne **Méthode** choisit entre `planaire` et `busk`. La colonne
**Écart colonne** donne la distance verticale entre le contact observé et la limite
que la colonne propagée place au même endroit : c'est le contrôle de cohérence de
toute la construction. Décocher **Actif** retire une interface du dessin.

*Failles* : position, pendage, azimut — avec la colonne **Source**, qui dit si
l'orientation vient des champs de la couche, d'un plan ajusté sur la trace de la
faille drapée sur le MNT, ou de la valeur par défaut (verticale) — puis le **type** :

- `verticale` : la faille découpe les interfaces et décale le compartiment choisi
  du **rejet** saisi, compté positivement vers le haut. Un rejet positif remonte le
  compartiment — faille inverse, série redoublée en profondeur ; un rejet négatif
  l'abaisse, comme une faille normale.
- `chevauchement` : le compartiment supérieur est transporté le long du plan de
  faille du **déplacement** saisi. Le compartiment mobile est déterminé par le
  pendage (`automatique`), ou forcé à droite ou à gauche.

*Colonne* : la série, du terme le plus récent (ordre 1) au plus ancien, avec son
**épaisseur**. Les épaisseurs mesurables sur les affleurements sont déjà remplies,
et marquées `affleurement` ; les autres sont à saisir. Une épaisseur laissée à 0
veut dire *inconnue* : aux deux bouts de la colonne, le terme est simplement
prolongé jusqu'au bord de la coupe ; à l'intérieur, la propagation s'arrête de part
et d'autre, et le journal le dit. Le menu **Interface de référence** choisit le
contact sur lequel toute la série est calée.

*Charnières* : des points de contrôle imposés à la main — un contact, une position
`x`, une altitude `z`, un pendage apparent. C'est ce qui permet de dessiner un pli
là où aucun affleurement ne le répète : un sondage, une galerie recoupée, ou une
hypothèse assumée. Deux points de contrôle sur un même contact sont raccordés par un
arc concentrique.

**Les boutons sous les onglets** agissent sur l'onglet affiché :

- **Tout cocher / Tout décocher** : active ou désactive toutes les lignes. Décocher
  tout sert à repartir d'une coupe vide et à ne rallumer que ce dont on est sûr.
- **Réinitialiser les valeurs** : rend à l'onglet ses valeurs calculées — pendages
  d'origine et source d'origine pour les interfaces, rejets et déplacements nuls
  pour les failles, épaisseurs mesurées sur les affleurements pour la colonne, et
  suppression des charnières.
- **Ajouter une observation** : saisit un contact que la carte ne porte pas — vu en
  galerie, recoupé par un sondage, relevé sur le terrain — avec sa position le long
  du tracé, son altitude (libre : une observation souterraine se place à sa
  profondeur réelle), son pendage et son azimut. Il entre ensuite dans la
  construction comme les autres contacts : il contraint le pli, il compte dans
  l'ordre de la série et il peut servir de référence à la propagation. Sa position
  reste modifiable dans la table. Sur l'onglet *Charnières*, le même bouton ajoute
  un point de contrôle.
- **Tracer les failles** : ouvre la fenêtre de tracé décrite ci-dessous.
- **Canevas SVG** : écrit le fichier de dessin décrit plus bas.

**Appliquer et redessiner** recalcule et met à jour les couches QGIS.
**Exporter** écrit en plus les fichiers.

### Tracer les failles une par une

Quand la couche ne porte pas de pendage et que la trace de la faille est trop
rectiligne pour qu'un plan s'y ajuste, aucune valeur n'est défendable : le plugin
laisse la faille verticale et la marque `defaut`. Le bouton **Tracer les failles**
ouvre une fenêtre qui les parcourt une par une : on clique **deux points** dans la
coupe, et la pente du segment devient le pendage apparent de la faille. Seule la
pente est retenue — le point d'affleurement, lui, est observé, et reste à
l'abscisse où la carte le place. Le pendage apparent peut aussi être tapé
directement. La faille en cours est en surbrillance, et sa source passe à
`saisie`.

### Ce qui sort

Dans un groupe `Coupe géologique — <nom>`, des couches en **repère coupe**
(X = distance le long du tracé, Y = altitude), sans système de coordonnées, comme
les profils de l'onglet Profils :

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
`<nom>_interfaces.csv` (le tableau de la seconde fenêtre, avec le commentaire qui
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
met en page dans QGIS, où il se superpose au profil topographique de l'onglet
Profils et à une coupe de cavité produite par l'onglet Topo ancienne, puisque les
trois partagent le même repère.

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

**c) Saisie.** Toute valeur modifiée dans la seconde fenêtre prend la main et sa
source devient `saisie` — de même pour un contact ajouté par *Ajouter une
observation*, qui n'a pas d'autre origine que ce que vous avez vu.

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

**Arcs de Busk.** Quand un même contact est recoupé **plusieurs fois dans le même
compartiment**, c'est la signature d'un pli, et la méthode passe automatiquement à
`busk`. Entre deux points de contrôle voisins, le centre de courbure est
l'intersection des **normales à la stratification** en chacun des deux points :
c'est la construction de Busk, qui suppose un pli concentrique, à épaisseur
conservée. Quand les deux rayons diffèrent — les deux points ne sont pas
rigoureusement sur un même cercle — le rayon varie linéairement avec l'angle, de
sorte que la courbe passe exactement par les deux points tout en restant tangente
aux deux pendages. Si les deux pendages sont égaux, le raccord est une droite.

Au-delà du premier et du dernier point de contrôle, la courbe est prolongée par sa
**tangente**, pas par l'arc : prolonger l'arc refermerait le pli sans aucune donnée
pour le justifier.

**Charnières imposées.** Les points de contrôle saisis dans l'onglet *Charnières*
entrent dans cette construction au même titre qu'un affleurement, avec le pendage
apparent donné. Un contact qui n'affleure qu'une fois mais qui porte une charnière
est donc tracé en arc : c'est ce qui permet de dessiner une flexure interprétée. La
différence entre les deux est conservée : la source d'un contact reste `mesure` ou
`mnt`, et une charnière reste un point marqué sur la figure, visible comme tel.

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
compartiment choisi est décalé verticalement du rejet saisi. C'est le rejet qui se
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

### 7. Propagation de la colonne sous les affleurements

C'est ce qui sépare une coupe de travail d'une coupe dessinée jusqu'au fond.

**L'ordre de la série.** Il n'est pas donné par la carte. Chaque contact le dit
pourtant à lui seul : du côté vers lequel l'interface plonge, on monte dans la série.
Chaque contact vote donc pour la formation qui le surmonte, et l'ordre est obtenu par
**tri topologique** de ces votes — et non par un classement d'après le pendage moyen,
qui s'annule dans un pli. Si les votes se contredisent (contact anormal, pendage
faux), la relation la moins étayée est retirée pour rompre le cycle, et l'ordre
proposé reste à vérifier dans l'onglet *Colonne*.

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

**Le contrôle.** La propagation part d'un seul contact. Tous les autres contacts
observés deviennent donc des vérifications : la colonne *Écart colonne* donne, pour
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

- Un pli entièrement enfoui, sans affleurement répété ni charnière saisie, ne peut
  pas être deviné : avec un seul point et un seul pendage, la seule construction
  défendable est un plan.
- Les surfaces axiales ne sont pas calculées, et la coupe n'est pas **équilibrée** au
  sens de la restauration structurale : rien ne vérifie que les longueurs ou les
  surfaces se conservent.
- Le style de pli est unique : concentrique. Un pli semblable, un pli disharmonique,
  un décollement ne sont pas construits — la limite propagée s'arrête plutôt que de
  les simuler.
- Une faille à jeu décrochant ne peut pas être représentée fidèlement.
- Les variations latérales d'épaisseur ne sont pas prises en compte : la colonne est
  la même sur toute la longueur de la coupe.

## Contrôles à faire

- comparer le pendage apparent affiché avec ce que montre la carte : sur un flanc
  régulier, l'écartement des contacts en plan doit être cohérent avec le pendage ;
- vérifier la colonne *Source*, pour les contacts comme pour les failles : une coupe
  dont tous les pendages viennent de `defaut` n'est qu'un dessin, et une faille
  laissée verticale par défaut n'est pas une faille verticale observée ;
- lire le commentaire d'ajustement (nombre de points, RMS, avertissements) avant de
  croire un pendage estimé sur le MNT ;
- lire la colonne *Écart colonne* : c'est le contrôle le plus parlant de la coupe,
  puisqu'il confronte la série propagée à tous les contacts qui n'ont pas servi à la
  caler ;
- vérifier l'ordre proposé dans l'onglet *Colonne* avant de croire la propagation :
  un ordre faux donne une coupe parfaitement cohérente et entièrement fausse ;
- recouper avec un sondage, une galerie ou une cavité connue : la projection des
  cavités 3D sert exactement à cela, et l'onglet Épaisseur de roche comme l'onglet
  Topo ancienne produisent des couches dans le même repère ;
- regarder l'écart des objets projetés avant de conclure quoi que ce soit d'une
  galerie reportée de loin ;
- refaire la coupe selon un azimut un peu différent : si l'allure change du tout au
  tout, c'est que les pendages sont mal contraints.
