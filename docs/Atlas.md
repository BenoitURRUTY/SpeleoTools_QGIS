---
title: Atlas PDF
nav_order: 3.7
---

# Atlas PDF

Imprimer une cavité dessinée dans Therion : un **plan d'ensemble**, une **coupe**, ou les
**deux sur la même feuille**, de A5 à A0 ou à vos mesures, et un **atlas** à feuilleter, avec tableau
d'assemblage, index des lieux et renvois d'une page à l'autre.

Therion fait déjà un atlas, découpé selon une grille fixe. Celui-ci place chaque page là où il y
a des galeries, pour en avoir le moins possible, et range les noms pour qu'ils ne se
chevauchent pas.

![Tableau d'assemblage et deux planches](images/atlas_planches.png)

## Notice d'utilisation

### Atlas PDF (Avancé → Atlas PDF)

**Il vous faut** un projet Therion qui compile, avec des dessins en plan (`.th2`). Sans dessin,
seul le cheminement est tracé.

![La page Atlas PDF](images/atlas.png)

1. **Choisir…** le `.thconfig` de la cavité. Celui qui est ouvert dans « Therion dans QGIS » est
   proposé tout seul. Son `select` décide de ce qui est imprimé.
2. **Lire** : Therion calcule le réseau, et la page remplit le titre et les auteurs.
3. Corrigez les **textes**. Les auteurs viennent des `team` et `explo-team` du projet, du plus
   présent au moins présent.
4. Pour avoir le relief sous le plan, chargez un MNT dans QGIS. S'il couvre la cavité, il est
   choisi tout seul.
5. **Créer les PDF**. Ils vont dans le dossier `Outputs` du projet. Fermez-les avant de
   recommencer : Windows refuse de remplacer un PDF ouvert.

| Réglage | Effet |
| --- | --- |
| Feuille, échelle « Automatique » | le plan prend la plus petite feuille qui donne une échelle lisible ; l'atlas est au 1/200, 1/500 ou 1/750 selon la longueur du réseau |
| Feuille | de A5 à A0 pour le plan et la coupe, de A5 à A2 pour l'atlas, ou [à vos mesures](#une-feuille-à-vos-mesures) |
| Coupe | les dessins en coupe développée (`-projection extended`) ou projetée (`[elevation 17]`), avec les lignes d'altitude. Si le projet a les deux, celle qui a le plus de dessins est prise ; après **Lire**, une liste permet de choisir l'autre |
| Plan et coupe ensemble | les deux dessins sur une feuille A3, [à la même échelle](#plan-et-coupe-sur-une-feuille) |
| Note | un texte libre, sous les auteurs du plan |
| Jonctions ouvertes | une par ligne, `12@riviere ; 45@affluent ; écart 85 m` : un trait rouge entre deux stations qui devraient se rejoindre |
| Garder les numéros de planche | les galeries nouvelles vont sur des planches ajoutées à la fin. Décochez pour tout ranger et numéroter à neuf |
| Couleur des galeries | une par réseau (ou par cavité), un dégradé selon l'altitude, ou une seule |
| Police | celle de tous les textes ; elle est incluse dans le PDF |

Vos réglages et les planches sont gardés dans `Outputs/atlas_speleotools.json`. Le dossier
`Outputs/atlas_donnees` contient l'export de Therion : on peut l'effacer, il sera refait.
Rien d'autre ne change dans le projet.

![Le plan d'ensemble](images/atlas_plan.png)

![La coupe développée](images/atlas_coupe.png)

### Plan et coupe sur une feuille

![Le plan et la coupe d'une cavité sur une feuille A3](images/atlas_plan_coupe.png)

Le plan et la coupe sont à la **même échelle**, avec une seule légende, une seule barre d'échelle
et un seul tableau. Le plugin essaie la feuille en largeur et en hauteur, les dessins côte à côte
et l'un sous l'autre, et garde ce qui donne la plus grande échelle.

L'**A3** est proposé : plié en deux, il se range avec des feuilles A4, et il se photocopie partout.
Ce qu'on peut en attendre :

| Cavité | Échelle sur un A3 |
| --- | --- |
| moins de 100 m | 1/250 |
| 300 à 400 m | 1/500 à 1/1000 |
| 1 à 2 km | 1/1500 à 1/3000 |
| au-delà | 1/3000 ou plus petit : prenez l'A2, ou un plan et une coupe séparés |

Au-delà du 1/1500, les symboles ne sont plus dessinés. « Automatique » choisit la plus petite
feuille qui donne une échelle lisible, souvent plus grande que l'A3.

### Une feuille à vos mesures

Au bout de la liste des feuilles, **Personnalisée…** demande la largeur et la hauteur en
millimètres, de 140 à 5000. La feuille sort dans ce sens, sans être tournée ; les formats A, eux, se
tournent tout seuls pour gagner de la place.

| Pour | Mettez |
| --- | --- |
| un traceur | la largeur du rouleau (610, 914 mm…), et la longueur que vous voulez |
| un panneau d'exposition | ses dimensions exactes |
| un atlas à lire à l'écran | 297 × 210 : des pages A4 en largeur |

La taille des textes suit celle de la feuille. Une page d'atlas fait au moins 140 mm de large et
170 mm de haut. Votre taille est gardée avec les réglages du projet.

### L'ordre des planches

La première planche porte le numéro 1. La couverture, le tableau d'assemblage, la légende et
l'index qui la précèdent sont en i, ii, iii ; les petites cavités isolées, à la fin, en A, B. Le
lecteur de PDF affiche ces mêmes numéros.

Les planches suivent le réseau : chacune est à côté de la précédente. On part de l'ouest si le
réseau est plus large que haut, du nord sinon. En marge, « pl. 4 » dit où continue la galerie.

Les coupes sont imprimées à leur vraie place. Un décalage écrit dans une map
(`MC-FT@FT [150 0 m] below`) n'est pas repris : deux galeries superposées en coupe le restent.

### Réseaux et cavités

Les noms, les couleurs et le tableau des développements suivent les `survey` du projet et leur
`-title` :

```
survey reseau -title "Réseau des Bestioles"
  survey Haut -title "Réseau du Haut"          une couleur
    survey Merle -title "Gouffre du Merle"     une ligne du tableau
    survey Pinson -title "Grotte du Pinson"
```

S'il n'y a qu'un étage de `survey`, chaque cavité a sa couleur. Une cavité mal nommée se corrige
donc par son `-title`.

### Les étiquettes

Leur texte se corrige dans les `.th2`. Un nom qui commence par `<bf>` est un nom de cavité : il
passe avant les autres. Une cavité que personne n'a nommée sur le dessin l'est à son entrée.
Un nom qui ne trouve pas de place est signalé dans le journal, avec sa planche.

### Courants d'air et eau

Les symboles sont ceux de l'UIS, comme dans Therion. Un courant d'air porte un flocon bleu en
hiver (`air-draught:winter`), un soleil rouge en été (`:summer`). Ses barbules disent l'intensité :
une pour `-scale xs`, trois pour `m`, cinq pour `xl`. [Contrôler un projet](Controle.md) liste ceux
à qui il manque la saison ou l'intensité.

Au-delà du 1/1500, le plan ne montre plus que les parois, l'eau, les entrées et les noms
importants : les symboles se toucheraient. La légende suit.

### À vérifier avant d'imprimer

- **Les chiffres** sont ceux de Therion. Une visée marquée `duplicate` n'est pas comptée ; un
  levé fait deux fois et non marqué l'est deux fois.
- **Les auteurs** : un nom écrit de deux façons donne deux personnes.
- **Les entrées** : le plan avec relief les situe sur le terrain. Pour une cavité sensible,
  choisissez « Aucun » relief.

## Méthode

**Export.** Le plugin fait écrire à Therion le plan et le modèle 3D en shapefile, et la base de
données (`export database`). Les dessins sont donc déjà ajustés à la polygonale. L'export n'est
refait que si un fichier du projet a changé.

**Symboles.** Leur orientation vient du champ `_TYPEFCR` de l'export, qui tient compte de la
rotation du dessin. Les hauteurs de puits, les cotes et l'intensité, absentes de l'export, sont relues dans les
`.th2` : Therion écrit les points dans l'ordre inverse du dessin, et l'appariement est contrôlé
par les positions, à une rotation et une échelle près. En cas de doute, la valeur n'est pas
imprimée. Un type de point sans dessin propre est montré par un losange et cité dans le journal.

**Dessin.** Les scraps sont peints du plus profond au plus haut, à 90 % d'opacité. Les symboles
ont une taille fixe en millimètres. Une visée dont le milieu est à plus de 4 m de tout contour
est tracée en tireté : elle est levée, mais pas dessinée.

**Étiquettes.** De la plus importante à la moins importante, on essaie huit directions et des
distances croissantes, et l'on garde la position la moins coûteuse : distance au point, plus
surface de galerie cachée. Deux textes ne se chevauchent jamais. Un nom posé sur deux galeries
superposées est relié par un point à la sienne.

**Planches.** Le dessin est échantillonné, et l'on cherche le plus petit nombre de planches qui
contient tous les points, avec une marge. C'est un problème de couverture : une première
solution est construite de proche en proche, puis améliorée par programmation linéaire en
nombres entiers (`scipy.optimize.milp`, une minute au plus). Sans SciPy 1.9, on garde la première
solution, avec jusqu'à 40 % de planches en plus. Les planches sont ensuite écartées pour se
recouvrir le moins possible sans couper le réseau en long, puis rangées par un chemin court qui
passe par toutes. Les petites cavités à l'écart sont
réunies à quatre par page.

**Plan.** Un réseau long est coupé en deux à quatre bandes si l'échelle y gagne nettement. Des
grottes minuscules et lointaines sont laissées hors du cadre quand cela fait gagner une échelle,
et citées sur la feuille.

**Relief.** Ombrage à trois directions (315°, 270° et 0°, soleil à 48°) et courbes de niveau, de 2
à 100 m selon l'échelle.

**Coupe.** Therion la déroule. Il décale parfois toutes les altitudes d'une constante : elle est
retrouvée sur les stations du dessin.

**Ce qu'il ne fait pas.** Ni sections, ni modification à la souris de la place d'un nom.
Les lignes et les aires inhabituelles sont tracées d'un trait simple ou en gris.
