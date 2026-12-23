---
title: Coupe de cavité
nav_order: 7
---

# Coupe de cavité

Dessine la coupe d'une cavité à partir d'une couche de visées 3D, et porte
au-dessus le **profil du terrain** pris dans le MNT. Therion ne sait pas le
faire : son manuel réserve le modèle numérique de terrain au modèle 3D, jamais
à un dessin de coupe.

## Deux coupes, deux statuts géométriques

Il faut les distinguer avant de choisir, parce qu'elles ne promettent pas la
même chose.

**La coupe projetée** est une vraie projection. Therion la calcule ainsi
(`thdb2d.cxx`), `a` étant une direction de visée :

```
x = cos(a)·(X − X_min) − sin(a)·(Y − Y_max)
y =         Z − Z_max
```

L'origine n'est donc pas une station : c'est le coin nord-ouest de l'emprise
des données, et le zéro des altitudes est la station la plus haute. Dans un
export pour SIG, Therion revient aux coordonnées réelles :
`x = cos(a)·E − sin(a)·N`. L'outil propose les deux façons de projeter : le
long d'une **trace** dessinée dans QGIS, ou selon un **azimut**, dans le repère
de Therion, pour se superposer à son dessin.

**La coupe développée** n'est pas une projection du tout. Son abscisse
s'accumule visée après visée (`thdb1d.cxx`) :

```
cxx += sens · hypot(dx, dy) · ratio
```

soit une somme de **longueurs horizontales**, signée par le sens de
déroulement, antennes à zéro, le ratio n'affectant que l'horizontale. C'est
une longueur de ruban : elle n'a aucune signification géographique, et il
n'existe donc pas de « ligne de terrain » à projeter au-dessus.

## Le profil de terrain d'une coupe développée

Chaque station garde ses vraies coordonnées. Le terrain au-dessus d'une coupe
développée, c'est donc **l'altitude du sol à l'aplomb de chaque station**,
portée en regard de son abscisse développée : non pas une approximation du
relief, mais l'épaisseur de roche au-dessus de la galerie, point par point.

Comme deux stations successives peuvent partir dans des directions opposées,
l'outil rend une **bande** — minimum, médiane et maximum du MNT dans un rayon
réglable — et non une courbe. Là où la bande est fine, le profil veut dire
quelque chose ; là où elle est large, il annonce lui-même que la galerie passe
sous un versant raide et qu'il ne faut pas lire l'épaisseur au mètre près.

Aux diffluences et aux stations dupliquées, le sol saute d'une branche à l'autre ; une
polyligne continue par-dessus serait un mensonge graphique. L'outil sépare donc :

- le **trajet principal**, une seule galerie suivie du départ jusqu'à la station la plus loin
  en abscisse. Il porte le trait épais et la bande ;
- les **autres galeries**, en traits fins, sans bande.

![Coupe développée avec le terrain](images/therion_coupe_terrain.png)

*Le Mauvernais, réseau du Grand Som (topographie B. Urruty et al., 2024-2026).*

## Notice d'utilisation

### Ce qu'il faut

Une couche de **visées en lignes 3D** — un export Therion (`shots3d`), un
export vectoriel d'un autre logiciel, ou une saisie maison. Un MNT est
facultatif : sans lui, la coupe sort sans profil de terrain.

**Avec Therion**, le plus simple est l'onglet [Therion](Therion.md), bouton
**Coupe + terrain…**, qui remplit tout. À la main, il faut `shots3d` et
`stations3d` (`export model -fmt esri`), et pour garder vos `extend`,
`lines2d` et `points2d` de la coupe (`export map -projection extended -fmt
esri`).

L'outil s'appelle depuis la boîte à outils Processing :
`SpeleoTools → 2. Avancé → Coupe de cavité (développée ou projetée)`.

### Les paramètres

- **Champs station de départ / d'arrivée** : devinés parmi les noms habituels
  (`FROM`/`TO`, `DE`/`VERS`…). S'il n'y en a pas, la topologie est
  reconstruite en rapprochant les extrémités qui coïncident à un centimètre
  près — une couche de visées porte toujours sa topologie dans sa géométrie.
  On perd alors les vrais noms, et avec eux le drapeau d'entrée.
  Sur un export Therion ces champs sont ignorés : `_FROM` et `_TO` sont des
  numéros internes, différents de part et d'autre d'un `equate`.
- **Stations** : donne les noms et les drapeaux (entrée, continuation, point
  fixe). Sans elle, pas d'entrée connue, donc un départ choisi sur un
  cul-de-sac.
- **Coupe développée de Therion, lignes et points** (mode développé) : les
  couches `lines2d` et `points2d` de sa coupe. Le départ, la gauche et la
  droite sont alors les siens.
- **Fond XVI de la coupe développée** : le fond de dessin que Therion prépare
  pour xtherion. **À donner dès que la cavité a des dessins** : la coupe pour SIG
  ne contient alors que les stations dessinées, le XVI toute la polygonale. Il
  passe avant les lignes ; les points servent encore à le caler sur le dessin.
- **Mode** : développée, projetée sur une trace, ou projetée selon un azimut.
- **Direction de visée** (mode azimut) : l'angle de `[elevation α]`. Le terrain
  y est une bande : le plus bas et le plus haut sol rencontrés sur toute la
  profondeur de la cavité dans cette direction.
- **Trace** (mode projeté) : la polyligne de coupe, qui peut être **brisée** —
  trois ou quatre segments qui suivent la direction générale du réseau, là où
  Therion n'offre qu'un plan unique.
- **Demi-largeur du couloir** : les visées qui en sortent sont coupées, pas
  étirées. Une galerie qui s'éloigne puis revient donne deux tronçons, et non
  un trait passant par un point qu'elle n'a jamais occupé.
- **Station de départ** (mode développé) : vide = la règle de Therion.
- **Rayon d'échantillonnage du terrain** : 15 m par défaut.
- **Exagération verticale** : étire l'ordonnée. Une coupe développée se
  dessine couramment avec une échelle verticale distincte de l'horizontale —
  la planche de la grotte de la Folatière (Spéléo Club de Savoie, 1978) porte
  « échelle horizontale 1/5 000, échelle verticale 1/2 500 », soit ×2. Sur une
  cavité de 300 m de développement et 30 m de dénivelé, sans exagération le
  dessin est un trait plat.
- **Origine des ordonnées** : altitudes réelles, ou zéro à l'entrée. La
  seconde est la convention des planches de club — « niveau de l'entrée
  ± 0 m » — et les cotes se lisent alors en +35, +70, +122. L'entrée est la
  station portant le drapeau `ent`, la plus haute s'il y en a plusieurs ; à
  défaut la station de départ, et le journal le dit.

Les deux réglages sont **inscrits dans chaque entité** (`exageration`,
`z_origine_m`), et l'altitude réelle de chaque station reste dans sa table
(`z_m`, plus `z_relatif_m`). Une ordonnée exagérée est une mesure fausse si
l'on ignore le facteur, et une cote comptée depuis l'entrée n'est pas une
altitude : les planches anciennes l'écrivaient à la main dans un coin, ici
l'information voyage avec la géométrie.

### La station de départ

Sans directive, Therion applique une cascade de priorités et, à égalité,
retient **la station la plus haute**. L'outil fait pareil, et dit dans le
journal laquelle il a prise et pourquoi :

1. une station imposée ;
2. une station d'**entrée** (drapeau `ent`) ;
3. un cul-de-sac (une seule visée) ;
4. n'importe quelle station.

### Ce qui sort

| Couche | Repère | Contenu |
| --- | --- | --- |
| **Galeries** | coupe | les visées, avec longueur, dénivelé, pente, brin |
| **Terrain** | coupe | par galerie, trois lignes (`niveau` : `min`, `mediane`, `max`), dont seule la médiane est affichée ; `trajet` vaut `principal` ou `autre` |
| **Bande de terrain** | coupe | la surface entre le sol le plus bas et le plus haut, sur le trajet principal |
| **Liaisons** | coupe | les traits entre exemplaires d'une station dupliquée |
| **Stations** | **réel** | nom, abscisse, altitude, brin, épaisseur de roche médiane et minimale, amplitude du relief (`relief_m`) ; en projection, distance au plan de coupe (`ecart_m`) |

Toutes sauf la dernière sont dans le repère de la coupe — x une abscisse en
mètres, y une altitude — et sortent **sans système de coordonnées**. C'est
volontaire : leur en attribuer un laisserait croire qu'elles se superposent à
une carte. La couche des stations, elle, est en coordonnées réelles ; c'est
elle qui porte l'épaisseur de roche, et la seule qui se
cartographie. Symbolisée sur `epaisseur_min_m`, elle montre directement où la
voûte est la plus mince.

## Méthode

### 1. Déroulement

Parcours du graphe depuis la station de départ, en cumulant les longueurs
horizontales. Les antennes et les visées de surface sont écartées : elles ne
décrivent pas la galerie et fausseraient aussi bien le déroulement que le
comptage des culs-de-sac. Un puits n'avance donc le ruban d'aucun mètre, et
garde son dénivelé intact.

Sans la coupe de Therion, tout se déroule vers la droite. À une jonction, c'est
la **branche la plus longue** qui continue tout droit ; Therion, lui, suit
l'ordre des visées dans les données.

Un réseau en plusieurs morceaux sans visée commune est déroulé morceau par
morceau, côte à côte, et le journal le dit.

Une boucle duplique la station de fermeture, comme chez Therion, et la
duplication est rendue à l'appelant pour qu'on trace le trait de liaison
plutôt que de faire semblant.

### 2. Reprendre la coupe de Therion

Ni l'export 3D ni l'export SQL ne portent les directives `extend`. En revanche
Therion sait exporter sa coupe développée elle-même, où tout est déjà réglé.
Reste à savoir quelle station est à chaque bout de chaque trait, pour aller
chercher le sol à son aplomb : les traits n'ont pas de nom.

`coupe_depuis_therion()` rapproche chaque trait d'une visée par les altitudes
de ses deux bouts, puis par sa longueur horizontale, et départage les visées
jumelles par le nom des stations dessinées. Le journal donne le compte :
« 366 visées sur 366 reprises ».

Dès qu'il y a des scraps, l'export pour SIG s'arrête aux stations dessinées : sur
un gouffre dont la coupe n'est dessinée qu'en partie, il ne porte que 126 visées
sur 366. Le fond XVI les a toutes. Il compte en pixels :
`lire_coupe_xvi()` le convertit par sa grille, le cale en altitude par le nom des
stations et en abscisse sur le dessin. Les deux tombent d'accord au centimètre.

Le journal compare aussi l'altitude des entrées et des points fixes à tout le
terrain alentour, et signale celles qui en sortent de plus d'un mètre.

Portée d'un `extend`, vérifiée avec Therion 6.2.0 :

| Écriture | Portée |
| --- | --- |
| `extend left` | les visées suivantes du fichier |
| `extend left 3` | la visée qui arrive à la station 3 **et toute la suite** |
| `extend left 2 3` | la visée 2-3 **seulement** |

Jusqu'à la version 1.7, cette fiche disait à tort que la consigne posée sur une
visée se propageait.

`coupe_speleo_core.lire_sql()` lit l'export SQL de Therion pour qui veut s'en
servir en Python ; aucun outil du plugin ne l'utilise. En 6.2.0 cet export ne
signale pas les antennes.

### 3. Échantillonnage du terrain

Le MNT est lu une fois en mémoire et interpolé bilinéairement : une coupe
interroge le terrain des milliers de fois. S'il est dans un autre système de
coordonnées que les visées, les points sont reprojetés. Autour de chaque station, on
échantillonne le centre et une couronne du rayon demandé, puis on garde le
minimum, la médiane et le maximum.

L'épaisseur minimale est calculée avec le **plus bas** point du terrain
alentour : c'est la valeur à retenir quand on cherche où la voûte est la plus
mince, par exemple pour une désobstruction par le haut. À l'entrée, elle passe
sous zéro — et c'est correct : dans les quinze mètres autour d'une entrée, le
sol descend plus bas qu'elle.
