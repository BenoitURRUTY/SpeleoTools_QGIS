---
title: Coupe de cavité
nav_order: 9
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
des données, et le zéro des altitudes est la station la plus haute. Notre
version prend son abscisse le long d'une trace dessinée dans QGIS et garde les
altitudes réelles ; `coupe_speleo_core.elevation_therion()` reproduit la
formule de Therion pour qui veut se caler sur un dessin existant.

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

La bande est tracée **brin par brin**. Aux diffluences et aux stations
dupliquées, le sol saute d'une branche à l'autre ; une polyligne continue
par-dessus serait un mensonge graphique.

## Notice d'utilisation

### Ce qu'il faut

Une couche de **visées en lignes 3D** — un export Therion (`shots3d`), un
export vectoriel d'un autre logiciel, ou une saisie maison. Un MNT est
facultatif : sans lui, la coupe sort sans profil de terrain.

L'outil s'appelle depuis la boîte à outils Processing :
`SpeleoTools → Coupes → Coupe de cavité (développée ou projetée)`.

### Les paramètres

- **Champs station de départ / d'arrivée** : devinés parmi les noms habituels
  (`FROM`/`TO`, `DE`/`VERS`…). S'il n'y en a pas, la topologie est
  reconstruite en rapprochant les extrémités qui coïncident à un centimètre
  près — une couche de visées porte toujours sa topologie dans sa géométrie.
  On perd alors les vrais noms, et avec eux le drapeau d'entrée.
- **Stations** : couche facultative qui apporte les drapeaux de Therion
  (`ent` entrée, `spr` source, `sin` perte, `dol` doline, `dig`
  désobstruction, `air` courant d'air, `ove` surplomb, `arc` arche). Sans
  elle, pas de drapeau d'entrée, donc un départ choisi sur un cul-de-sac.
- **Mode** : développée ou projetée.
- **Trace** (mode projeté) : la polyligne de coupe, qui peut être **brisée** —
  trois ou quatre segments qui suivent la direction générale du réseau, là où
  Therion n'offre qu'un plan unique.
- **Demi-largeur du couloir** : les visées qui en sortent sont coupées, pas
  étirées. Une galerie qui s'éloigne puis revient donne deux tronçons, et non
  un trait passant par un point qu'elle n'a jamais occupé.
- **Station de départ** (mode développé) : vide = la règle de Therion.
- **Rayon d'échantillonnage du terrain** : 15 m par défaut.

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
| **Terrain** | coupe | trois lignes par brin : minimum, médiane, maximum |
| **Liaisons** | coupe | les traits entre exemplaires d'une station dupliquée |
| **Stations** | **réel** | nom, abscisse, altitude, brin, épaisseur de roche médiane et minimale, amplitude du relief |

Les trois premières sont dans le repère de la coupe — x une abscisse en
mètres, y une altitude — et sortent **sans système de coordonnées**. C'est
volontaire : leur en attribuer un laisserait croire qu'elles se superposent à
une carte. La couche des stations, elle, est en coordonnées réelles ; c'est
elle qui porte l'épaisseur de roche, et la seule des quatre qui se
cartographie. Symbolisée sur `epaisseur_min_m`, elle montre directement où la
voûte est la plus mince.

## Méthode

### 1. Déroulement

Parcours du graphe depuis la station de départ, en cumulant les longueurs
horizontales. Les antennes et les visées de surface sont écartées : elles ne
décrivent pas la galerie et fausseraient aussi bien le déroulement que le
comptage des culs-de-sac. Un puits n'avance donc le ruban d'aucun mètre, et
garde son dénivelé intact.

Les sens et les ratios se règlent visée par visée, avec la sémantique de
Therion — `gauche`, `droite`, `inverse`, `vertical`, ratio de 0 à 2 sur la
seule horizontale — et, comme chez lui, une consigne vaut pour la visée **puis
pour toute la suite de la branche**.

Une seule différence assumée : **à une jonction, c'est la branche la plus
longue qui continue tout droit**. Therion prend la première rattachée au
départ, ce qui hache souvent la galerie principale en morceaux.

Une boucle duplique la station de fermeture, comme chez Therion, et la
duplication est rendue à l'appelant pour qu'on trace le trait de liaison
plutôt que de faire semblant.

### 2. Ce que les exports ne transportent pas

Ni l'export SQL de Therion (`export database -fmt sql`, quatre tables utiles :
STATION, STATION_FLAG, SHOT, SHOT_FLAG) ni un export vectoriel ne portent les
directives `extend`. Le déroulement est donc le nôtre, et les sens s'imposent
depuis QGIS. Retrouver un dessin Therion à l'identique demanderait de lire les
fichiers `.th` eux-mêmes.

`coupe_speleo_core.lire_sql()` lit cet export SQL, avec un vrai analyseur :
Therion double les apostrophes et écrit `NULL` pour une chaîne vide, si bien
qu'un découpage sur les virgules casserait sur un nom comme
`Trou d'Aval, bas`.

### 3. Échantillonnage du terrain

Le MNT est lu une fois en mémoire et interpolé bilinéairement : une coupe
interroge le terrain des milliers de fois. Autour de chaque station, on
échantillonne le centre et une couronne du rayon demandé, puis on garde le
minimum, la médiane et le maximum.

L'épaisseur minimale est calculée avec le **plus bas** point du terrain
alentour : c'est la valeur à retenir quand on cherche où la voûte est la plus
mince, par exemple pour une désobstruction par le haut. À l'entrée, elle passe
sous zéro — et c'est correct : dans les quinze mètres autour d'une entrée, le
sol descend plus bas qu'elle.
