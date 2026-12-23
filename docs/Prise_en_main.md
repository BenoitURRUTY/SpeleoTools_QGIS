---
title: Prise en main rapide
nav_order: 1
---

# Prise en main rapide

Du relevé de terrain à la coupe avec le terrain au-dessus, en six étapes. Comptez dix
minutes la première fois.

**Il vous faut** : QGIS 3.22 ou plus récent, [Therion](https://therion.speleo.sk)
installé, un relevé `.th` (export TopoDroid par exemple), et si possible un MNT du
secteur.

## 0. Installer le plugin

Dans QGIS : `Extensions → Installer/Gérer les extensions → Installer depuis un ZIP`,
choisir le fichier `SpeleoTools_1.9.zip`, puis cliquer sur l'icône SpeleoTools de la
barre d'outils. Dans le menu de gauche, ouvrez
**Avancé**, puis **Therion dans QGIS**.

Laissez **Options** sur *Essentielles*, en haut à droite.

## 1. Créer le projet

![Fenêtre Nouveau projet](images/therion_nouveau.png)

1. Cliquez sur **Nouveau projet…**
2. Choisissez votre relevé `.th`. Le nom, le titre et les stations se remplissent
   tout seuls.
3. Choisissez le dossier où vous rangez vos topographies.
4. Cochez **Coordonnées de l'entrée** : tapez-les, ou prenez **Cliquer sur la carte**.
   Sans coordonnées, la cavité sortira autour du point (0, 0).
5. **Créer le projet**.

Votre fichier d'origine n'est pas modifié : le plugin travaille sur une copie.

## 2. Compiler

Cliquez sur **Compiler**. Au bout de quelques secondes le bas de la fenêtre dit si tout
va bien.

![Résultat de la compilation](images/therion_exports.png)

- **En vert** : c'est réussi. Les PDF, le modèle 3D et les couches sont dans le dossier
  `Outputs` du projet.
- **En orange** : un avertissement, ou une boucle qui ferme mal.
- **En rouge** : une erreur, expliquée en français. Double-cliquez pour ouvrir le
  fichier en cause.

La première fois, QGIS peut demander où se trouve `therion.exe`.

## 3. Voir la cavité sur la carte

Cliquez sur **Charger dans QGIS**. Le plan, le modèle 3D et la coupe arrivent dans un
groupe au nom de la cavité, et la carte se place dessus.

La coupe est décochée : ce n'est pas une carte, elle s'affiche à part.

## 4. Mettre le terrain au-dessus de la coupe

1. Chargez votre MNT dans QGIS.
2. Cliquez sur **Coupe + terrain…** Les couches sont déjà choisies.
3. Vérifiez le MNT, puis **Exécuter**.
4. Dans le panneau des couches, clic droit sur *Terrain* → **Zoomer sur la couche**.

![Coupe développée avec le terrain](images/therion_coupe_terrain.png)

La bande montre le sol le plus bas et le plus haut autour de chaque station. **Fine**,
l'épaisseur de roche se lit ; **large**, la galerie passe sous une pente raide et il ne
faut rien lire au mètre près.

## 5. Régler le plan

Page **Mise en page** : échelle, titre, légende, grille. Chaque ligne dit à quoi elle
sert. Changez une valeur, puis **Compiler** de nouveau.

Pour autre chose, **Ajouter une option…** et tapez un mot : *couleur*, *nord*, *atlas*.

## 6. Dessiner

1. Passez **Options** sur *Courantes*.
2. Page **Données** → **Créer les scraps** : les stations sont placées, prêtes à
   habiller.
3. Dessinez dans xtherion les fichiers `-plan.th2` et `-coupe.th2` du dossier `Data`.
4. **Compiler**, puis **Charger dans QGIS** : vos dessins arrivent sur la carte.

## Si ça ne marche pas

| Ce que vous voyez | Quoi faire |
| --- | --- |
| La cavité est au milieu de l'océan | Il manque les coordonnées de l'entrée, ou le système dans **Coordonnées** (EPSG:2154 en France) |
| « Nom refusé » | Pas d'accent ni d'espace dans les noms de survey, de map ou de scrap |
| « Fichier introuvable » | Page **Données** : les fichiers manquants sont en rouge |
| « La station n'est reliée à rien » | Il manque une visée, un `equate` ou un `fix` |
| **Charger dans QGIS** reste gris | Page **Exports** → **Préparer pour QGIS**, puis compilez |
| Une boucle ferme mal | Double-cliquez dessus : elle s'affiche en rouge sur la carte. **Chercher la cause** propose les visées à relire |
| J'ai fait une bêtise dans le thconfig | L'original est à côté, dans le fichier `.bak` |

## Pour aller plus loin

- [L'onglet Therion en détail](Therion.md) : décaler les longueurs, vos propres
  gabarits, compiler tout un dossier
- [Toutes les options du thconfig](Options_thconfig.md)
- [La coupe de cavité](Coupe_speleo.md) et ce qu'elle veut dire
- [Les autres outils du plugin](Notice.md) : épaisseur de roche, prospection,
  topographies anciennes, coupe géologique
