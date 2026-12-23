---
title: Réorienter des couches
nav_order: 8
---

# Réorienter des couches (plan ou coupe)

Tourne et retourne un jeu de couches — un plan de cavité, une coupe, n'importe
quel dessin — pour qu'il tienne sur la planche.

## Pourquoi

Un plan de cavité se dessine rarement nord en haut. On le tourne pour ranger
le réseau sur la feuille, et on met une flèche de nord dans un coin : c'est ce
que font toutes les planches de club. Une coupe se retourne pour la même
raison, quand l'entrée tombe du mauvais côté.

QGIS sait déjà faire pivoter une carte dans un composeur d'impression, et
c'est la bonne méthode quand on imprime une seule carte. Cet outil répond à
l'autre besoin : avoir les géométries elles-mêmes à l'endroit voulu, pour les
assembler avec d'autres — un plan et sa coupe sur la même planche, comme sur
les documents anciens.

## Notice d'utilisation

Dans la boîte à outils : `SpeleoTools → 2. Avancé → Réorienter des couches (plan ou coupe)`.

Cet outil tourne des **couches vectorielles**. Pour tourner une **image**, un scan par
exemple, c'est le bouton **Tourner…** de [Topo ancienne](Topo_ancienne.md).

### Les paramètres

- **Couches à réorienter** : autant que nécessaire. Elles tournent
  **ensemble**, autour du même centre : le dessin reste cohérent, les
  étiquettes restent sur leurs galeries.
- **Orientation** : un angle donné, ou l'alignement d'une ligne de référence.
- **Angle** en degrés, **sens horaire**.
- **Ligne de référence** : le réglage le plus commode. Désignez la galerie
  principale, ou votre trace de coupe, et le dessin se range dessus. L'angle
  est calculé sur la **corde** de la ligne, c'est-à-dire sur sa direction
  générale : une polyligne sinueuse se couche sur sa tendance, pas sur son
  premier segment.
- **La référence doit partir vers** la droite ou la gauche.
- **Miroir** : aucun, horizontal (gauche-droite) ou vertical (haut-bas). Il
  s'applique **avant** la rotation, autour du même centre, donc le dessin ne
  se déplace pas.
- **Centre de rotation** : vide = le centre de l'emprise de toutes les
  couches.
- **Flèche de nord** : une couche d'un segment, qui porte l'azimut du nord sur
  la feuille.

### Ce qui sort

Un GeoPackage, une couche par couche d'entrée, plus la flèche de nord.
Chaque entité garde ses attributs d'origine et reçoit `rot_deg`, `miroir`,
`centre_x`, `centre_y`. Un dessin déjà tourné peut repasser : `rot_deg` et `miroir` disent
alors l'orientation **totale** depuis l'original. Deux couches de même nom sont
écrites côte à côte (`Lignes`, `Lignes_2`).

Les styles et les étiquettes ne sont pas repris.

## Ce qu'il faut savoir

**Un dessin tourné n'est plus géoréférencé.** Les longueurs, les angles entre
objets et les surfaces restent exacts — une rotation et un miroir ne déforment
rien — mais plus rien ne se superpose à une carte. Les couches sortent donc
sans code EPSG.

Elles sont néanmoins déclarées en **système cartésien indéfini**
(`srs_id = -1`), et non en « géographique indéfini » comme le ferait GDAL par
défaut. Ce détail compte : avec un système déclaré géographique, QGIS croit
lire des degrés et mesure les distances par un calcul ellipsoïdal, ce qui
donnerait des longueurs absurdes sur un dessin en mètres.

**Le nord se lit sur la flèche.** Le dessin tourne, pas le monde : après une
rotation horaire de `r` degrés, le nord pointe à l'azimut `r` sur la feuille.
C'est la valeur portée par la couche `nord`, et c'est elle qu'il faut donner à
la flèche du composeur — sans quoi la planche ment.

## Méthode

La rotation et le miroir sont une transformation affine appliquée à chaque
géométrie :

```
x' = cx + sx·cos(a)·(x − cx) + sy·sin(a)·(y − cy)
y' = cy − sx·sin(a)·(x − cx) + sy·cos(a)·(y − cy)
```

avec `sx = −1` pour un miroir horizontal, `sy = −1` pour un miroir vertical.
La matrice est écrite à la main à partir de cette formule, plutôt
qu'enchaînée par des `translate().rotate()` dont l'ordre de composition se
vérifie mal.

Pour l'alignement : tourner un dessin de `r` degrés dans le sens horaire
augmente de `r` l'azimut de tout ce qu'il contient. Pour qu'une ligne d'azimut
`A` parte vers la droite de la feuille — vers l'est, azimut 90° — il faut donc
`r = 90 − A`.
