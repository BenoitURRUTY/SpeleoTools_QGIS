---
title: Prise en main rapide
nav_order: 1
---

# Prise en main rapide

Les outils de la famille **Base**, un par un, puis un projet Therion complet. Chaque
partie se lit seule : allez droit à celle qu'il vous faut.

| Vous avez… | Vous voulez… | Outil |
| --- | --- | --- |
| un MNT | repérer dolines, gouffres et ruptures de pente | [Traitement MNT](#traitement-mnt) |
| un fichier Visual Topo, TopoCalc'R, TopoDroid, Compass, un vieux tableau… | le passer en Therion | [Convertir une topo](#convertir-une-topo) |
| un relevé ou un projet Therion | l'envoyer à quelqu'un qui a Survex, Compass ou Visual Topo | [Convertir une topo](#envoyer-à-un-autre-logiciel) |
| plusieurs relevés d'un même réseau | en faire un seul, sans doublon | [Réunir ou compléter](Reseau.md) |
| un projet Therion et un relevé plus récent | ajouter ce qui manque | [Réunir ou compléter](Reseau.md) |
| un dossier exporté par Therion | voir la cavité sur la carte | [Import Therion](#import-therion) |
| un projet Therion | y trouver les erreurs | [Contrôler un projet](Controle.md) |
| un projet Therion dessiné | imprimer un plan et un atlas | [Atlas PDF](Atlas.md) |
| une vieille topo sur papier : carnet, plan, coupe | la reprendre | [Topo ancienne](#topo-ancienne) |
| un scan couché, à l'envers ou penché | le remettre droit | [Topo ancienne, Tourner…](#un-scan-couché-ou-penché--tournez-le) |
| un relevé `.th` | faire le projet de bout en bout | [Projet Therion](#un-projet-therion-complet) |

## Installer et ouvrir

Il faut QGIS 3.22 ou plus récent, QGIS 4 compris. Dans QGIS : `Extensions → Installer/Gérer les
extensions → Installer depuis un ZIP`, choisissez `SpeleoTools_1.14.2.zip`, puis cliquez
sur l'icône SpeleoTools de la barre d'outils.

Avant de commencer, réglez le **système de coordonnées du projet** (en bas à droite de
QGIS) : EPSG:2154 en France. Les outils s'en servent.

![Fenêtre de SpeleoTools, page Traitement MNT](images/fenetre.png)

Partout, c'est la même chose :

- le **bouton plein**, en bas à droite, lance le travail ;
- **Journal**, en bas à gauche, raconte ce qui s'est passé ;
- **Notice**, en haut à droite, ouvre la fiche complète ;
- le MNT choisi dans un outil l'est aussi dans les autres.

## Traitement MNT

**À quoi ça sert.** Transformer un MNT en images où les formes karstiques sautent aux
yeux, même sous la forêt.

**Il vous faut** un MNT du **sol nu**, à 1 m de résolution ou mieux. Les dalles LiDAR HD de
l'IGN conviennent. Un MNS, qui contient les arbres, ne convient pas.

### Pas à pas

1. Chargez le MNT dans QGIS et vérifiez qu'il est choisi dans **MNT**.
2. Choisissez un **Dossier de sortie**. Si vous le laissez vide, les images vont dans le
   dossier temporaire de l'ordinateur, et vous risquez de les perdre.
3. Laissez cochées les trois images conseillées, ou cochez **Tous**.
4. **Lancer l'analyse MNT**.

Les images se rangent dans un groupe **Traitement MNT**, juste au-dessus du MNT. Votre MNT
n'est pas modifié.

![Le même terrain vu par six images](images/mnt_images.png)

*Lapiaz du Grand Som, en Chartreuse, MNT à 1 m. Les points sombres de la vue du ciel sont les
gouffres et les creux à aller voir.*

### Quelle image pour quoi

| Image | Fichier | Ce qu'on y cherche |
| --- | --- | --- |
| **Ombrage multidirectionnel** (conseillé) | `…_multidh.tif` | la lecture générale du relief, sans zone cachée |
| **Vue du ciel, SVF** (conseillée) | `SVF_….tif` | tout ce qui est creux est sombre : gouffres, dolines, entrées |
| **VAT** (conseillé) | `…_vat.tif` | vue du ciel, ombrage et pente en une image, pour balayer vite un secteur |
| Ombrage | `…_hillshade.tif` | un éclairage unique ; ce qui est parallèle à la lumière disparaît |
| Pente | `…_slope.tif` | bords de dolines, ressauts, falaises |
| Ouverture | `OpenPos_….tif` | crêtes et bosses claires, petits creux sombres, sans effet de pente |
| Relief local, SLRM | `…_slrm.tif` | les petites formes, une fois la pente générale retirée |

Commencez par la vue du ciel, notez les taches sombres, puis vérifiez sur l'ombrage que ce
n'est ni un talus de route, ni une carrière.

### Les réglages utiles

Cliquez sur **Réglages** pour les voir. Ils conviennent presque toujours tels quels.

- **Rayon max (px)** de la vue du ciel : il se compte en **pixels**. 10 pixels font 5 m sur
  un MNT à 50 cm, 10 m sur un MNT à 1 m. Montez à 20 ou 30 pour de grandes dolines ; le
  calcul sera plus long.
- **Rayon lissage (px)** du relief local : la taille des formes à garder. Petit pour des
  entrées, grand pour des dolines.
- **Ouverture négative aussi** : une image de plus, très lisible sur les dépressions.
- **Azimuts hillshade custom** : plusieurs ombrages d'un coup, par exemple `0,45,90,135`.
- **Facteur Z** : exagère le relief. À garder à 1 en montagne.

La vue du ciel, l'ouverture, le relief local et le VAT demandent le paquet **rvt-py**. S'il
manque : menu `Extensions → SpeleoTools → Vérifier les dépendances`. L'ombrage et la pente
marchent sans lui.

[Fiche complète](Visualisations_MNT.md)

## Convertir une topo

Passe en Therion un relevé fait avec un autre logiciel : Visual Topo, TopoCalc'R, TopoDroid,
Compass, Toporobot, GHTopo, PocketTopo, Survex, Walls, cSurvey, ou un simple tableau.

![La page Convertir une topo](images/conversion.png)

### Pas à pas

1. **Choisir…** : prenez un fichier, ou plusieurs d'un coup. Le format est reconnu tout seul.
2. **Lisez le résumé** : nombre de visées, longueur, dénivelé, dates. Comparez avec ce que donnait
   le logiciel d'origine. Les lignes ⚠ disent ce qui est à vérifier.
3. **Format** : laissez « Un projet Therion ».
4. **Créer dans** : le dossier de vos topographies. Un sous-dossier sera créé, rien n'est écrasé.
5. **Convertir en Therion**.
6. **Compiler dans QGIS…** ouvre le projet : **Compiler**, puis **Charger dans QGIS**.

Le dossier créé contient le relevé `.th`, un thconfig prêt à compiler, une copie de votre
fichier dans `Source` et `CONVERSION.txt`, le compte rendu à garder.

### Envoyer à un autre logiciel

Prenez un relevé, ou le `.thconfig` d'un projet. Dans **Format**, choisissez **Survex**,
**Compass** ou **Visual Topo**, puis **Exporter**. Les dessins restent chez vous. Si des noms de
stations ont dû changer, un tableau donne la correspondance.

### Un vieux tableau de mesures

L'outil devine les colonnes d'après leurs titres. S'il n'y arrive pas, dites en haut de chaque
colonne ce qu'elle contient : départ, arrivée, longueur, azimut, pente. Réglez aussi :

- **Azimuts** et **Pentes** : degrés ou grades. Avec un clinomètre Vulcain, le zéro est au zénith ;
- **Topofil** : la longueur de fil, en centimètres, pour une graduation du compteur ;
- **Visés à l'envers** : si la mesure a été prise de l'arrivée vers le départ.

### À savoir

- Dans Visual Topo, « Deg » veut dire degrés-minutes. Si le fichier contient en fait des degrés
  décimaux, l'outil le voit et vous le dit.
- Le dessin en plan de TopoCalc'R est repris lui aussi. Installez pour cela le paquet **shapely** :
  `Extensions → SpeleoTools → Vérifier les dépendances`.
- Certains formats sont lus d'après leur seule documentation : le résumé l'indique. Vérifiez
  alors la longueur et la profondeur.
- Les croquis de TopoDroid ne sont pas convertis : exportez-les en `.th2` depuis TopoDroid.

[Fiche complète](Conversion.md)

## Import Therion

**À quoi ça sert.** Mettre sur la carte ce que Therion a exporté : le plan dessiné et la
topographie en 3D, avec les bonnes couleurs et les bons symboles.

**Il vous faut** le dossier des shapefiles : `outline2d`, `lines2d`, `areas2d`, `points2d`
pour le plan, `shots3d`, `stations3d`, `walls3d` pour le modèle. L'un des deux suffit. Dans
le thconfig, ce sont ces deux lignes qui les produisent :

```
export map -projection plan -fmt esri -o Outputs/SHP
export model -fmt esri -o Outputs/SHP
```

Vous compilez depuis le plugin, avec **Therion dans QGIS** ? Son bouton **Charger dans
QGIS** fait déjà cet import. Cette page sert surtout pour les exports qu'on vous donne, ou
que vous avez faits ailleurs.

### Pas à pas

1. **Dossier SHP Therion** : le dossier des shapefiles.
2. **Dossier de sortie GPKG** : laissez vide pour un dossier `GPKG` à côté du premier.
3. Dans **Options d'import**, donnez un **nom de groupe**, celui de la cavité.
4. **Importer les sorties Therion**.

![Le groupe créé et la cavité sur la carte](images/import_therion.png)

*L'Arlésienne, réseau du Grand Som, avec les styles fournis (topographie B. Urruty, 2024). Les
traits rouges sont les antennes qui dépassent du dessin.*

### Ce que vous obtenez

- **2D** : *Points* (symboles), *Lignes* (parois, ressauts, écoulements), *Aires* (eau,
  éboulis) et *Outline*, le fond de la galerie. Les dessins sont rognés au contour de leur
  scrap, comme dans le PDF.
- **3D** : *Stations*, *Cheminements* (les visées) et *Parois*. Les stations portent leur
  altitude (`_ALT`) et leurs coordonnées (`_EASTING`, `_NORTHING`).

Les visées 3D sont ce que demandent **Épaisseur de roche** et **Coupe de cavité**.

### Les options

- **Styles des couches** : remplacez les styles fournis par vos propres `.qml`.
- **Encodage des attributs** : ne le changez que si les accents sont mal affichés.
- **Réparer les géométries** : à laisser coché. Therion produit parfois des contours qui se
  croisent.

Pour réimporter la même cavité, supprimez d'abord son groupe : sinon elle y sera en double,
et QGIS peut bloquer les fichiers ouverts.

[Fiche complète](Import_Therion.md)

## Topo ancienne

**À quoi ça sert.** Reprendre une vieille topo. La page demande d'abord ce que vous en avez :

| Vous avez… | Ce que fait le plugin |
| --- | --- |
| un fichier d'un ancien logiciel | il ouvre [Convertir une topo](#convertir-une-topo) |
| un carnet de mesures | il crée un tableau vierge : recopiez une visée par ligne, puis convertissez-le |
| un plan, et ses mesures déjà dans Therion | il superpose les deux |
| un plan et une coupe, sans les mesures | il reconstruit une polygonale 3D |

Le tableau vierge a une feuille « Mode d'emploi » : grades, topofil, antennes. Ses colonnes de
stations sont en format texte, pour qu'Excel ne change pas « 1-21 » en « 21-janv ».

### Superposer un plan et la topo

![La polygonale posée sur un ancien plan](images/superposer.png)

1. Choisissez le **projet Therion** (`.thconfig`) et le **plan scanné**, puis **Superposer…**.
2. Cliquez sur le scan une station dont vous lisez le nom, tapez ce nom, Entrée. La roulette
   grossit, glisser déplace.
3. Dès la deuxième, la polygonale apparaît et le nom de la station la plus proche est proposé.
   Cliquez-en trois ou plus, bien écartées.
4. Lisez l'**écart** de chacune, en mètres. En rouge, celle qui contredit les autres : un clic à
   côté, un mauvais nom, ou une vraie divergence.
5. **Placer le scan sur la carte**, ou **Enregistrer l'image**.

Le plan n'est jamais déformé : ce qui dépasse est une vraie différence.

### Un plan et une coupe, sans les mesures

Vous retracez le cheminement sur les deux dessins, le plugin lit l'altitude de chaque station
sur la coupe.

**Il vous faut** :

- le **plan** scanné, avec sa barre d'échelle et sa flèche du nord ;
- la **coupe** scannée, avec sa barre d'échelle ;
- les **coordonnées et l'altitude de l'entrée**.

Choisissez **Un plan et une coupe, sans les mesures**, puis descendez de haut en bas : Cavité,
① à ⑤. Les étapes ④ et ⑤ sont repliées, on s'en passe le plus souvent.

### Un scan couché ou penché ? Tournez-le

![Avant et après, dans la fenêtre Tourner l'image](images/tourner_image.png)

À côté de **Charger**, le bouton **Tourner…** remet l'image droite :

1. **90° à gauche**, **90° à droite** ou **180°** pour un scan couché ou à l'envers.
2. Encore un peu penché ? **2 clics sur l'image** : cliquez les deux bouts d'une ligne qui
   doit être horizontale, la barre d'échelle par exemple. Le quadrillage aide à juger.
3. **Retourner gauche-droite** si la feuille a été scannée à travers, côté verso.
4. **Enregistrer et charger**.

Une copie `…_tourne` est écrite à côté de l'original, qui ne change pas. Pour corriger,
cliquez de nouveau sur **Tourner…** : le réglage est gardé.

Ce n'est pas obligatoire : le calage remet déjà le plan au nord grâce à la flèche, et la coupe
à plat grâce à la barre. Tournez l'image surtout pour la lire et cliquer à l'aise.

### Caler les deux dessins (① et ②)

![Où cliquer sur le plan et sur la coupe](images/ancienne_clics.png)

*L'Arlésienne sert d'exemple : on fait comme s'il ne restait que ces deux dessins. Les numéros
sont ceux des clics ci-dessous.*

Remplissez d'abord **Cavité** : le nom sert à tous les fichiers, la date et les auteurs
vont dans les métadonnées. Puis, pour le **plan** :

1. **Scan du plan** : choisissez l'image, puis **Charger**.
2. Gardez la méthode **Entrée connue + barre d'échelle + flèche nord**.
3. Tapez **Entrée X / Y** et **Altitude entrée**. Si l'entrée existe déjà dans une couche,
   **Station existante** les prend d'un clic.
4. **Entrée → Cliquer** : clic 1.
5. **Barre d'échelle → 2 clics** : clics 2 et 3, puis tapez la **Longueur barre** (20 m ici).
6. **Flèche nord → base → pointe** : clics 4 et 5, dans cet ordre.
7. **La flèche indique** : sur un vieux plan, c'est presque toujours le **nord magnétique**.
   Tapez la déclinaison de l'année du levé, puis **Calculer**.
8. **Caler le plan**.

Pour la **coupe** :

1. **Scan de la coupe**, puis **Charger**.
2. **Développée** si la coupe est déroulée, le cas le plus courant ; **Projetée** si elle est
   vue selon une direction, à donner dans **Azimut α**.
3. **Barre d'échelle** : clics 6 et 7, et sa longueur.
4. **Point de référence** : clic 8, sur l'entrée. Son altitude est déjà remplie.
5. **Caler la coupe**.

Zoomez avant de cliquer, et prenez la barre la plus longue : une erreur de 2 % sur la barre,
c'est 2 % sur toute la cavité. Vos images ne sont pas modifiées.

### Retracer (③)

1. **Tracer sur le plan** : un clic par station, en partant de l'entrée. Clic droit à la fin
   de la galerie. Une galerie latérale est une nouvelle **branche**, qui part d'une station
   déjà posée.
2. **Tracer sur la coupe** : les mêmes galeries, dans le même sens, avec le **même numéro de
   branche**. Il ne faut pas forcément le même nombre de points.
3. **Terminer le tracé**. **Plan** et **Coupe**, avec la loupe, passent d'un dessin à l'autre.
4. **Tables des stations** : donnez le **même `nom`** à une station sur le plan et sur la
   coupe. Faites-le au moins pour l'entrée, le **haut** et le **bas** de chaque puits. C'est
   ce qui raccorde les deux dessins.
5. Dans la table du plan, tapez dans `z_plan` les altitudes écrites sur le dessin. Une cote
   relative comme « -30 » se convertit : altitude de l'entrée moins 30.

### Calculer et contrôler (④ et ⑤)

Cliquez sur **Calculer la polygonale 3D**.

![Résultat sur le plan et sur la coupe](images/ancienne_resultat.png)

La couleur d'une station dit d'où vient son altitude. **Orange ou rouge, ce n'est pas une
mesure** : le plugin a supposé une pente régulière. Sur la coupe, les stations calculées doivent tomber
sur la galerie. Si elles s'en écartent, il manque un nom commun entre plan et coupe.

Si une partie de la cavité a été relevée récemment, **Comparer les stations reconstruites**
donne l'écart station par station.

Dans le dossier `SpeleoTools_<nom>`, à côté du plan :

| Fichier | Contenu |
| --- | --- |
| `…_topo3d.gpkg` | stations, visées et polygonale en 3D |
| `…_visees_3d.csv` | les visées, pour un tableur |
| `…_ancienne.th` | la topographie pour Therion |
| `…_metadonnees.txt` | document, calage et origine de chaque altitude |
| `…_numerisation.gpkg` | vos tracés, à reprendre plus tard |

[Fiche complète](Topo_ancienne.md) · [Caler un scan difficile](Calage.md)

## Un projet Therion complet

Du relevé de terrain à la coupe avec le terrain au-dessus, en six étapes. Comptez dix
minutes la première fois. Il faut [Therion](https://therion.speleo.sk) installé et un relevé
`.th`, un export TopoDroid par exemple.

Dans le menu de gauche, ouvrez **Avancé**, puis **Therion dans QGIS**. Laissez **Options**
sur *Essentielles*, en haut à droite.

### 1. Créer le projet

![Fenêtre Nouveau projet](images/therion_nouveau.png)

1. Cliquez sur **Nouveau projet…**
2. Choisissez votre relevé `.th`. Le nom, le titre et les stations se remplissent
   tout seuls.
3. Choisissez le dossier où vous rangez vos topographies.
4. **Coordonnées de l'entrée** : la case reste vide si le relevé les contient déjà, comme
   ici. Sinon cochez-la et tapez-les, ou prenez **Cliquer sur la carte**. Sans coordonnées,
   la cavité sortira autour du point (0, 0).
5. **Créer le projet**.

Votre fichier d'origine n'est pas modifié : le plugin travaille sur une copie.

### 2. Compiler

Cliquez sur **Compiler**. Au bout de quelques secondes le bas de la fenêtre dit si tout
va bien.

![Résultat de la compilation](images/therion_exports.png)

- **En vert** : c'est réussi. Les PDF, le modèle 3D et les couches sont dans le dossier
  `Outputs` du projet.
- **En orange** : un avertissement, ou une boucle qui ferme mal.
- **En rouge** : une erreur, expliquée en français. Double-cliquez pour ouvrir le
  fichier en cause.

La première fois, QGIS peut demander où se trouve `therion.exe`.

### 3. Voir la cavité sur la carte

Cliquez sur **Charger dans QGIS**. Le plan, le modèle 3D et la coupe arrivent dans un
groupe au nom de la cavité, et la carte se place dessus.

La coupe est décochée : ce n'est pas une carte, elle s'affiche à part.

### 4. Mettre le terrain au-dessus de la coupe

1. Chargez votre MNT dans QGIS.
2. Cliquez sur **Coupe + terrain…** Les couches sont déjà choisies.
3. Vérifiez le MNT, puis **Exécuter**.
4. Dans le panneau des couches, clic droit sur *Terrain* → **Zoomer sur la couche**.

![Coupe développée avec le terrain](images/therion_coupe_terrain.png)

*Le Mauvernais, réseau du Grand Som (topographie B. Urruty et al., 2024-2026).*

- **Trait brun épais** : le sol au-dessus de la galerie principale, celle qui va le plus loin.
- **Bande claire** : autour de ce trait, le sol le plus bas et le plus haut à la ronde.
  **Fine**, l'épaisseur de roche se lit ; **large**, la galerie passe sous une pente raide et
  il ne faut rien lire au mètre près.
- **Traits bruns fins** : le sol au-dessus des autres galeries, que la coupe déroule
  par-dessus la première.
- **Pointillés gris** : une même station, dessinée à deux endroits.

### 5. Régler le plan

Page **Mise en page** : échelle, titre, légende, grille. Chaque ligne dit à quoi elle
sert. Changez une valeur, puis **Compiler** de nouveau.

Pour autre chose, **Ajouter une option…** et tapez un mot : *couleur*, *nord*, *atlas*.

### 6. Dessiner

1. Passez **Options** sur *Courantes*.
2. Page **Données** → **Créer les scraps** : les stations sont placées, prêtes à
   habiller.
3. Dessinez dans xtherion les fichiers `-plan.th2` et `-coupe.th2` du dossier `Data`.
4. **Compiler**, puis **Charger dans QGIS** : vos dessins arrivent sur la carte.

## Si ça ne marche pas

| Ce que vous voyez | Quoi faire |
| --- | --- |
| Traitement MNT ne sort que l'ombrage et la pente | Il manque rvt-py : `Extensions → SpeleoTools → Vérifier les dépendances` |
| Un import Therion annonce que le système de coordonnées manque | Donnez au projet le système de votre topographie, puis recommencez l'import |
| Topo ancienne : le plan est tourné de quelques degrés | Mauvais nord, ou déclinaison oubliée : corrigez **La flèche indique**, puis **Caler le plan** |
| Topo ancienne : des altitudes absurdes après un puits | Nommez pareil le haut et le bas du puits sur le plan et sur la coupe |
| La cavité est au milieu de l'océan | Il manque les coordonnées de l'entrée, ou le système dans **Coordonnées** (EPSG:2154 en France) |
| « Nom refusé » | Pas d'accent ni d'espace dans les noms de survey, de map ou de scrap |
| « Fichier introuvable » | Page **Données** : les fichiers manquants sont en rouge |
| « La station n'est reliée à rien » | Il manque une visée, un `equate` ou un `fix` |
| **Charger dans QGIS** reste gris | Page **Exports** → **Préparer pour QGIS**, puis compilez |
| Une boucle ferme mal | Double-cliquez dessus : elle s'affiche en rouge sur la carte. **Chercher la cause** propose les visées à relire |
| J'ai fait une bêtise dans le thconfig | L'original est à côté, dans le fichier `.bak` |

## La suite

- [L'onglet Therion en détail](Therion.md) : décaler les longueurs, vos propres
  gabarits, compiler tout un dossier
- [Toutes les options du thconfig](Options_thconfig.md)
- [La coupe de cavité](Coupe_speleo.md) et ce qu'elle veut dire
- [Les autres outils du plugin](Notice.md) : épaisseur de roche, prospection, coupe
  géologique
