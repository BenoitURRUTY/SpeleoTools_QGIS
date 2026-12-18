---
title: Prospection karstique
nav_order: 6
---

# Prospection karstique

Repère les cuvettes fermées d'un MNT, les mesure, les type, calcule leur bassin
d'alimentation et les **classe** par une note de prospection. La sortie est une
liste de points à aller voir, triée, avec le motif de chacun.

## Ce que l'outil est, et ce qu'il n'est pas

On ne détecte pas une cavité depuis un MNT. On détecte des **formes d'entrée**
et des **contextes favorables**. Deux conséquences, assumées dans toute la
conception :

- la sortie est un **classement**, pas un verdict. Sur un terrain où il y a une
  entrée par kilomètre carré et des milliers de cuvettes, un outil qui
  répondrait « oui » ou « non » aurait toujours tort ;
- la note **n'est pas une probabilité**. Elle se compare d'un candidat à
  l'autre, rien de plus, tant qu'elle n'a pas été calibrée sur des entrées
  connues.

## Notice d'utilisation

### Ce qu'il faut

Un MNT, et rien d'autre. Pas de SAGA, pas de GRASS : le comblement des
dépressions est calculé en interne. Le MNT doit être dans un système métrique —
un MNT en degrés est refusé, avec le motif.

L'outil s'appelle depuis la boîte à outils Processing :
`SpeleoTools → MNT → Prospection karstique (candidats)`. Il fonctionne donc
aussi en traitement par lot, dans un modèle graphique et en ligne de commande.

### Les paramètres

- **Profondeur minimale** : une cellule n'appartient à une cuvette que si le
  comblement l'a noyée d'au moins cette hauteur. C'est le filtre principal
  contre le bruit du MNT.
- **Surface minimale et maximale** : en m², pas en pixels. Une surface en
  pixels ne veut rien dire d'un MNT à l'autre.
- **Calculer les bassins d'alimentation** : coûte environ la moitié du temps
  total ; sans eux, le critère le plus fort du classement est absent.
- **Bassin minimal pour parler de perte** : au-delà, le candidat est marqué
  `perte = oui`.
- **Profil de recherche** (facultatif) : le fichier JSON qui dit ce qu'on
  cherche. Sans lui, un profil « karst de montagne » à poids posés à la main
  est utilisé.

### Ce qui sort

| Couche | Contenu |
| --- | --- |
| `candidats` | un point par cuvette, posé sur son point bas, avec toutes ses mesures, son type, sa note et les raisons de cette note |
| `emprises` | le contour exact de chaque cuvette |
| `bassins` | le bassin d'alimentation effectif des cuvettes qui drainent assez pour être des pertes |

Chaque entité porte le **nom et la version du profil** qui l'a notée : devant
une couche retrouvée six mois plus tard, on sait d'où viennent ses notes.

Le journal commence par la **limite de détection** du MNT fourni : à 5 m de
pixel, rien de fiable sous ~15 m de diamètre. Autant le savoir avant de
s'étonner d'une liste vide.

## Méthode

Le calcul est dans `karst_core.py`, sans dépendance QGIS, donc testable seul
(`tests/test_karst_core.py`) ; `karst_prospection.py` ne fait que lire le MNT
et écrire les couches.

### 1. Comblement des dépressions

Algorithme de **priority-flood** (Barnes, Lehman & Mulla 2014) : on part des
bords du MNT — et des cellules voisines des trous de données, qui sont des
bords eux aussi — et on avance toujours par la cellule non traitée la plus
basse, comme une montée des eaux. Chaque cellule atteinte reçoit l'altitude la
plus grande entre la sienne et celle par laquelle on l'a atteinte : une cuvette
se remplit donc exactement jusqu'au niveau de son déversoir.

C'est ce que font `fillsinks` de SAGA et `r.fill.dir` de GRASS. Le faire en
interne supprime une dépendance qui, jusqu'ici, bloquait tout l'onglet quand
elle n'était pas installée.

**Conséquence à connaître** : une cuvette qui touche le bord du MNT ou un trou
de données n'est pas comblée, puisque l'eau s'en échappe. Elle n'existe donc
pas pour l'outil. Et une cuvette *proche* du bord peut n'être fermée que parce
que la dalle s'arrête là : c'est pourquoi une marge, réglable, les écarte.

### 2. Profondeur et individualisation

La profondeur est la différence entre le MNT comblé et le MNT. Les cellules
plus profondes que le seuil sont regroupées en composantes connexes à huit
voisins. La frange moins profonde que le seuil est écartée, et c'est voulu :
sur un MNT bruité, c'est elle qui relie entre elles des cuvettes sans rapport.

### 3. Mesures

Pour chaque cuvette : surface, périmètre, diamètre équivalent, profondeur
maximale et moyenne, volume, altitude du fond et du déversoir, pente interne
(percentile 90, pour ne pas dépendre d'un seul pixel), **circularité**
(4πA/P², 1 pour un disque) et **allongement** (rapport des axes principaux du
nuage de pixels, avec l'azimut du grand axe).

Deux remarques honnêtes. Le périmètre est compté en côtés de pixels exposés :
un contour en escalier est plus long qu'une courbe, donc la circularité est
légèrement pessimiste — de la même façon pour toutes les cuvettes, donc
comparable. Et la profondeur mesurée est celle du **déversoir** : un cône posé
sur un versant déborde par l'aval avant d'être plein, et sa profondeur
apparente est inférieure à son creusement réel.

### 4. Écoulement et bassins

Les directions d'écoulement sont calculées en D8 sur un MNT comblé **avec une
pente minimale** : sans elle, l'eau s'arrête dans la première cuvette venue et
aucun réseau ne se forme.

Deux bassins sont alors calculés, et l'écart entre les deux dit comment le
secteur fonctionne :

- le **bassin effectif** : chaque cellule est attribuée à la première cuvette
  absorbante rencontrée en descendant son chemin d'écoulement. Une doline amont
  prélève donc sa part avant que l'eau n'atteigne la perte située plus bas.
  C'est le comportement du karst, et il se calcule en une seule passe ;
- le **bassin topographique** : tout l'amont, comme si les cuvettes
  intermédiaires n'absorbaient rien. Calculé seulement pour les cuvettes qui
  drainent déjà quelque chose, le parcours amont coûtant cher.

**Ce sont des bassins de surface.** En karst, l'alimentation réelle franchit
les crêtes, et seul un traçage tranche. L'outil produit une hypothèse
d'alimentation, utile pour hiérarchiser des pertes et préparer un traçage, pas
un bassin d'alimentation.

### 5. Typage

Quatre familles, examinées dans cet ordre : **gouffre** (creux pour sa largeur
et petit), **effondrement** (parois raides et forme compacte), **uvala**
(grande), **doline** (compacte). Ce qui ne ressemble à rien reste
« indéterminé » plutôt que d'être rangé de force.

La qualité de **perte** est un attribut séparé, pas un type : une perte n'est
pas une forme mais une fonction, et une cuvette de n'importe quelle allure qui
avale un bassin en est une.

### 6. Le profil de recherche

Un fichier JSON qui porte tout ce qui change d'une cible à l'autre : les
réglages de détection, les seuils de typage, et les **critères de notation**.
Chaque critère est une variable, une forme et un poids :

- `rampe` : plus c'est grand, mieux c'est, entre deux bornes ;
- `rampe_inverse` : l'inverse ;
- `fenetre` : il y a une plage plausible, et on retombe à zéro de part et
  d'autre.

Trois formes suffisent à exprimer ce qu'on sait dire honnêtement. La note est
la moyenne pondérée des critères, donc bornée entre 0 et 1, et **chaque
candidat porte le détail de son calcul** : quelle variable a rapporté quoi.
C'est ce qui permet de corriger un profil plutôt que de le subir.

Une variable absente ne compte pas comme un zéro : un bassin non calculé n'est
pas un bassin nul, et la note ne s'effondre pas pour autant. Les variables
manquantes sont signalées.

Le profil déclare aussi son **domaine de validité** — résolution maximale,
contexte — et l'outil prévient quand on en sort, en disant ce qui se dégrade.

Le format accepte des poids posés à la main, sans aucun apprentissage : c'est
ce qui rend l'outil utilisable dès maintenant. Un profil appris viendra au même
format, sans rien changer à la mécanique.

### 7. Ce que la méthode ne sait pas faire

- Une entrée horizontale, un porche, un surplomb : invisibles dans un MNT, qui
  ne représente qu'une surface. Il faut le nuage de points pour cela.
- Une diaclase plus étroite que trois pixels.
- Une cavité sous éboulis, sous couvert dense, ou rebouchée.
- Distinguer une cuvette karstique d'une mare, d'une ancienne carrière ou d'un
  affaissement minier : cela demande des couches d'exclusion qui ne sont pas
  encore branchées.
- Donner une probabilité. Tant qu'aucune calibration n'a été faite sur des
  entrées connues, la note est un ordre, pas une chance.

## Contrôles à faire

- lire la limite de détection au début du journal, et la comparer à la taille
  des objets cherchés ;
- vérifier sur un secteur connu que les entrées déjà répertoriées ressortent
  dans les premiers candidats. C'est le seul contrôle qui compte vraiment, et
  il demande une vérité terrain ;
- regarder les raisons d'un candidat avant de monter le voir : une note élevée
  portée uniquement par la profondeur n'a pas la même valeur qu'une note portée
  par la profondeur **et** un bassin ;
- comparer bassin effectif et bassin topographique : un gros écart signale des
  cuvettes absorbantes en amont, donc un secteur où l'eau se perd avant
  d'arriver ;
- refaire le calcul avec un seuil de profondeur plus haut : ce qui disparaît
  d'un coup était du bruit.
