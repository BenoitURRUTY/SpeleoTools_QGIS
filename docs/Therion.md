---
title: Therion dans QGIS
nav_order: 2
---

# Therion dans QGIS

Crée un projet Therion depuis un relevé, règle le thconfig, compile, explique les
erreurs et charge le résultat, sans quitter QGIS. Le dessin des scraps se fait toujours
dans xtherion.

Pour commencer vite, voir la [prise en main rapide](Prise_en_main.md).

## Notice d'utilisation

### Les options affichées

| Options | Pages visibles | Options proposées d'emblée |
| --- | --- | --- |
| **Essentielles** | Exports, Mise en page | les essentielles |
| **Courantes** | + Données | + les courantes |
| **Toutes** | + Texte | toutes |

Ce choix, en haut à droite, ne change que l'affichage. Il est retenu d'une fois sur
l'autre, et la recherche d'options trouve toujours tout.

### Nouveau projet

À partir d'un `.th`, crée cette arborescence :

```
Ma_Cavite/
├── Ma_Cavite.thconfig     # ce qu'il faut produire
├── Ma_Cavite-tot.th       # assemble les données ; coordonnées de l'entrée
├── Ma_Cavite-maps.th      # assemble les scraps
├── config.thc             # symboles, couleurs, cartouche
├── Data/
│   ├── Ma_Cavite.th       # copie de votre relevé
│   ├── Ma_Cavite-plan.th2
│   └── Ma_Cavite-coupe.th2
└── Outputs/               # PDF, modèle 3D, couches pour QGIS
```

- Le relevé est **copié**. La copie ne change que si Therion la refuserait — TopoDroid
  écrit `survey Mine_de_Brûlée`, or un nom n'accepte pas d'accent — ou si vous demandez
  un décalage des longueurs.
- Des coordonnées laissées en commentaire par TopoDroid (`# fix 0 5.75 45.05 540`) sont
  proposées : vérifiez-les, un GPS de téléphone à l'entrée d'un trou se trompe souvent.
- Les coordonnées sont écrites dans `-tot.th`, pas dans le relevé.
- Un dossier existant et non vide est refusé : rien n'est jamais écrasé.
- Sans `.th`, le projet est créé avec un relevé vide à remplir.

**Vos propres gabarits** (options courantes) : indiquez votre dossier `Templates`. Il doit
contenir `CAVENAME.thconfig` ; tous les autres fichiers sont copiés, et `<CAVENAME>`,
`<CAVENAME-BIS>`, `<CAVENAME-LABEL>` sont remplacés dans les noms et les textes. Ce sont
les conventions de
[Scripts-for-Therion](https://github.com/BenoitURRUTY/Scripts-for-Therion).

### Page Exports

Une ligne par fichier produit. La case de gauche met la ligne en commentaire ou la
rétablit. La projection, le format, le fichier et la mise en page se changent sur
place ; changer le format change aussi l'extension.

- **Coordonnées** : le système de toutes les sorties (`cs`).
- **Dessiner** : tout, ou une map ou un survey (`select`). Vaut pour tous les exports,
  même ceux écrits avant : c'est la règle de Therion.
- **Ajouter** : des exports tout prêts.
- **Préparer pour QGIS** : ajoute ce qui manque pour charger plan, modèle 3D et coupe,
  avec le fond XVI de la coupe qui porte la polygonale non dessinée.
- **Options…** (options courantes) : antennes dans le modèle 3D, réglage propre à un export…

### Page Mise en page

Les options essentielles y sont toujours, en gris quand le fichier n'en dit rien.
Effacer une valeur, ou **Retirer**, met la ligne en commentaire. **Ajouter une option…**
ouvre le catalogue, avec recherche et explication. La liste entière est dans
[Options du thconfig](Options_thconfig.md).

![Page Mise en page](images/therion_mise_en_page.png)

Une mise en page peut en reprendre d'autres (`copy`). Les valeurs affichées sont celles
écrites dans ce fichier : un réglage hérité de `config.thc` n'apparaît pas.

### Page Données

La liste des fichiers appelés (en rouge s'ils manquent), des surveys, des maps et des
scraps.

- **Décaler les longueurs…** : ajoute la même valeur à toutes les longueurs d'un `.th`.
  Voir plus bas.
- **Créer les scraps** : lit les fonds `Data/<nom>-map.xvi` et `-coupe.xvi`, donc après
  une première compilation, et prépare des scraps de dix stations. Un `.th2` qui
  contient déjà un scrap n'est pas touché.
- **Nettoyer les dessins** : retire les lignes et aires vides des `.th2`.
- **Compiler un dossier…** : compile tous les thconfig d'une arborescence et dresse le
  bilan.

### Page Texte

Le fichier entier. Ce qu'on y tape se retrouve dans les tableaux, et l'inverse.

### Compiler, charger, couper

- **Compiler** enregistre d'abord. L'original est gardé dans `<nom>.thconfig.bak`, une
  fois par ouverture. Si xtherion ou un autre programme a changé le fichier entre-temps,
  le plugin demande avant d'écraser.
- **Charger dans QGIS** remplace les couches déjà chargées et garde les styles que vous
  leur avez donnés.
- **Coupe + terrain…** ouvre la [coupe de cavité](Coupe_speleo.md) avec les bonnes
  couches.
- Double-clic sur une **boucle** : les boucles s'affichent en rouge, avec leur erreur
  dans la table.
- Double-clic sur **Chercher la cause** : relit les mesures et propose, pour chaque
  boucle qui ferme à plus d'un mètre, ce qui peut l'expliquer (voir plus bas).

### Décaler toutes les longueurs

Pour un distancemètre réglé sur la mauvaise face, ou un topofil mal étalonné. Une valeur
positive allonge.

| Méthode | Ce qui est écrit | À savoir |
| --- | --- | --- |
| **`calibrate length`** (conseillée) | une ligne avant les mesures | les valeurs du terrain restent lisibles, la correction s'annule en retirant la ligne ; vaut aussi pour les antennes |
| **Réécrire les valeurs** | chaque longueur | permet d'épargner les antennes, mais le relevé d'origine n'est plus que dans le `.bak` |

Une correction déjà présente est complétée, pas remplacée : deux fois +5 cm font +10 cm.

## Méthode

### Le thconfig n'est jamais réécrit

`Thconfig` (`therion_core.py`) garde le texte du fichier et y repère chaque mot, avec sa
position. Changer l'échelle remplace les caractères de l'ancienne valeur, et rien
d'autre : commentaires, code MetaPost, alignement, encodage et fins de ligne restent. Un
test vérifie qu'un clic ne change qu'une ligne.

Ce que l'analyse prend en compte, vérifié avec Therion 6.2.0 ou dans son code source :

- quand une option figure deux fois dans un layout, **la dernière gagne** : c'est elle
  qui est affichée et modifiée ;
- `color map-fg` et `color map-bg` sont deux réglages distincts, `copy` se répète ;
- le contenu d'un bloc `code … endcode` n'est pas interprété ;
- une ligne terminée par `\` continue sur la suivante.

### Compilation

Therion est lancé dans le dossier du thconfig, comme à la main. Deux précautions : les
dossiers des fichiers à produire sont créés avant, car Therion ne crée que le dernier
niveau ; et son entrée est fermée, sans quoi il attendrait « Press ENTER to exit! »
après une erreur.

Les boucles sont lues dans `therion.log`, qui donne pour chacune l'erreur relative et
absolue et la liste des stations.

### Cause d'une boucle qui ferme mal

Les couches exportées contiennent des visées déjà corrigées par la fermeture. Pour
retrouver les mesures, le plugin lance Therion une seconde fois dans un dossier
temporaire, avec les mêmes `source` et un seul `export database`. Rien n'est écrit dans
votre projet, et QGIS reste utilisable pendant ce temps (20 s pour 10 500 visées). Trois causes sont cherchées :

- **des visées sans aucun dénivelé**, au moins trois à la suite. C'est souvent un relevé
  repris d'un vieux plan : la pente manque et le fichier dit 0. Therion les croit
  horizontales, puis répartit l'erreur sur toute la boucle, y compris sur les visées
  bien mesurées ;
- **deux points fixés** : la boucle va d'une entrée à une autre, et leurs coordonnées
  sont en cause autant que les visées ;
- **une seule visée fautive** : pente de signe contraire, visée notée à l'envers, azimut
  retourné de 180°. Une visée est citée quand sa correction ferait tomber l'erreur sous
  15 %.

**Si la pente manque**, dites-le à Therion dans le centreline de ces visées, avant
`data` :

```
sd clino 60 degrees        # data normal
sd depth 30 meters         # data cylpolar … depthchange
```

L'erreur se porte alors sur elles, et le reste du relevé garde ses altitudes. Sur une
vraie boucle de 42 visées qui fermait à 186 m, quatre visées sans pente déplaçaient de
176 m en altitude une galerie pourtant bien levée ; avec `sd`, elle est revenue à moins
de 10 cm de son cheminement mesuré.

**Ce que vaut la recherche d'une visée fautive.** Sur une boucle réelle de 58 visées
qui ferme parfaitement, une faute de 3 m ou plus introduite sur chaque visée tour à tour
est toujours dans les trois proposées (162 essais), en tête deux fois sur cinq. C'est un
cas favorable. À l'inverse, des erreurs tirées au sort trouvent une fausse coupable
moins d'une fois sur dix. Les visées citées sont donc à relire dans le carnet, pas à
corriger d'office.

### Noms de stations

À l'export pour SIG, Therion convertit les noms qui ressemblent à des nombres : `1.1` et
`1.10` deviennent tous deux `1.100000`, `01` devient `1`. L'import le signale. La coupe de
cavité retrouve les vrais noms dans le fond XVI ; la couche **Stations 3D** garde ceux de
Therion.

### Le repère des coupes

Therion n'écrit pas les coupes dans le même repère selon qu'il y a des dessins ou non.
Sans scrap, l'ordonnée est l'altitude. **Avec** des scraps, elle est décalée d'une
constante qui mêle la coordonnée nord et l'altitude maximale (`rshift_y`, `thdb2d.cxx`) :
on lit 6 479 067 au lieu de 1 768. L'altitude réelle figure à côté, dans la mesure M des
stations. `recalage_dessin()` en tire le décalage et l'enlève, si bien que la coupe
chargée est toujours en altitudes réelles.

### Longueurs

Therion calcule `mesure = (valeur lue − zéro) × échelle`. Allonger de 5 cm s'écrit donc
`calibrate length -0.05`, dans l'unité de longueur en vigueur (`-5` en centimètres). Une
ligne est posée par bloc `centreline`, avant le premier `data`. Un bloc sans longueur
mesurée, comme `data cartesian`, est laissé tel quel et signalé.

### Limites

- L'onglet ne lit que les options écrites dans le thconfig, pas celles des fichiers
  qu'il inclut.
- Les textes de Therion ne sont traduits que pour les erreurs les plus courantes ; le
  message d'origine est toujours là, en dessous.
- Les scraps créés sont des points d'accroche, pas un découpage réfléchi : regroupez les
  stations selon vos galeries avant de dessiner.
- Therion 6.2.0 n'écrit pas de `.prj` avec un code EPSG. Le plugin prend alors le
  système indiqué dans **Coordonnées**.

### Crédits

L'arborescence, la création des scraps, le nettoyage et la compilation en masse
reprennent [Scripts-for-Therion](https://github.com/BenoitURRUTY/Scripts-for-Therion) de
Benoît Urruty. `config.thc` est de **Xavier Robert** (CC BY-NC-SA 4.0), repris tel quel.
