---
title: Convertir une topo
nav_order: 3.5
---

# Convertir une topo

Passe en Therion un relevé fait avec un autre logiciel, récent ou ancien : visées,
antennes, dimensions, dates, équipes, déclinaisons, coordonnées, et le dessin en plan de
TopoCalc'R. Dans l'autre sens, écrit un relevé ou un projet Therion pour Survex, Compass ou
Visual Topo.

![La page Convertir une topo](images/conversion.png)

## Notice d'utilisation

### Marche à suivre (Base → Convertir une topo)

1. **Choisir…** : un fichier, ou plusieurs d'un coup. Le format est reconnu à son contenu.
2. Lisez le résumé : format, nombre de visées, longueur, dénivelé, dates. Comparez-le à ce
   que donnait le logiciel d'origine. Les lignes ⚠ disent ce qui est à vérifier.
3. **Format** : un projet Therion, ou un [autre logiciel](#exporter-vers-un-autre-logiciel).
4. **Créer dans** : le dossier de vos topographies. Un sous-dossier est créé par fichier. Rien
   n'est jamais écrasé : si le dossier existe déjà, l'outil s'arrête.
5. **Convertir en Therion**, puis **Compiler dans QGIS…** pour voir la cavité sur la carte.

### Ce que vous obtenez

| Fichier | Contenu |
| --- | --- |
| `nom.th` | le relevé ; s'il y a plusieurs cavités, leur liste et leurs raccords |
| `Cavites/*.th` | un fichier par cavité, s'il y en a plusieurs |
| `*.th2` | le dessin en plan (TopoCalc'R, versions 500 et plus) |
| `nom.thconfig` | prêt à compiler : modèle 3D, base de données, couches pour QGIS |
| `Source/` | une copie du fichier d'origine, qui n'est jamais modifié |
| `CONVERSION.txt` | ce qui a été lu, supposé ou laissé de côté |
| `visees_sans_lien.th` | seulement s'il y en a : les visées que rien ne rattache au reste |

Gardez `CONVERSION.txt` et `Source/` : c'est la trace de l'origine des données.

### Les formats

| Logiciel | Fichiers | Contrôle |
| --- | --- | --- |
| Visual Topo 4 et 5 | `.tro` | vrais fichiers, versions 4.4 à 5.12 |
| Visual Topo 5.13 et plus | `.trox` | documentation |
| TopoCalc'R | `.cav`, export `.csv` | vrais fichiers, versions 19, 211, 224, 225, 508, 511 |
| TopoDroid | `.zip`, `survey.sql` | vrais fichiers, versions 4.1, 5.1, 6.4 |
| Compass, MapToDat | `.dat`, `.dat1`, `.mak`, `.clp` | vrais `.dat` ; `.mak` et `.clp` d'après la documentation |
| Therion | `.th`, `.thconfig` | vrais projets, comparé aux coordonnées de Therion |
| Survex | `.svx` | comparé aux résultats de `cavern` sur des exemples |
| Tableurs | `.xlsx`, `.xls`, `.ods`, `.csv`, `.txt` | vrais fichiers |
| Toporobot | `.Text`, `.Tab` | documentation |
| GHTopo | `.gtx` | documentation (sources du logiciel) |
| PocketTopo | `.top`, export `.txt` | documentation |
| Walls | `.srv`, `.wpj` | documentation |
| cSurvey | `.csx`, `.csz` | structure supposée, à contrôler de près |
| Survex, Compass calculés | `.3d`, `.plt` | lus par Therion lui-même ; plus de mesures dedans |

« Documentation » veut dire : écrit d'après la description du format et essayé sur une grotte
inventée, faute de vrai fichier. Vérifiez alors la longueur et la profondeur. Un fichier qui
résiste est bienvenu dans les
[tickets](https://github.com/BenoitURRUTY/SpeleoTools_QGIS/issues).

Ne sont pas lus : le `.xtb` de GHTopo (enregistrez en `.gtx` ou `.tab`), les croquis `.tdr`
de TopoDroid et ceux de PocketTopo, les dessins en coupe de TopoCalc'R, les `.dxf`, `.kml` et
`.lox`, qui ne contiennent plus les mesures.

### Exporter vers un autre logiciel

Choisissez **Survex**, **Compass** ou **Visual Topo** dans **Format**, puis **Exporter**. La source
peut être n'importe quel relevé lisible, y compris un projet Therion entier (`.thconfig`). Les
fichiers vont dans `nom_echange/`.

| | Survex `.svx` | Compass `.dat`, `.mak` | Visual Topo `.tro` |
| --- | --- | --- | --- |
| Cavités et raccords | gardés | un seul nom par station | un seul nom par station |
| Noms de stations | lettres, chiffres, `_`, `-` | 12 caractères | 12 caractères |
| Points connus | tous | tous, en UTM WGS84 | un par fichier |
| Morceaux sans lien | posés à l'origine | gardés | un fichier chacun |

- Quand un nom doit changer, `nom_noms_de_stations.csv` donne la correspondance.
- Les dessins ne partent pas : aucun de ces logiciels ne sait les relire.
- Une séance sans déclinaison reçoit celle du modèle IGRF à sa date ; Survex la calcule lui-même.
- Dans Visual Topo, une visée dont seule l'arrivée est déjà connue est retournée, et c'est écrit
  en commentaire.
- Si vous ouvrez le `.mak` dans Survex, il ignore la convergence des méridiens : prenez le `.svx`.

Contrôle : chaque export est relu et comparé à l'original. Sur 12 245 visées, toutes se
retrouvent, à moins d'1 mm dans Survex et de 3 cm dans Compass pour 95 % des stations. Les `.svx`
et `.mak` ont été calculés par Survex. Les `.dat` et `.tro` n'ont pas pu être ouverts dans Compass
et Visual Topo eux-mêmes : vérifiez la longueur à la première ouverture.

### Un tableau de mesures

Les colonnes sont devinées d'après leurs titres, même sur deux lignes. Sinon, dites en haut de
chaque colonne ce qu'elle contient. Il faut au moins le départ, l'arrivée, l'azimut, et la
longueur ou les deux lectures du topofil.

- **Pentes** : au clinomètre Vulcain, le zéro est au zénith. Une visée horizontale se lit 90°
  ou 100 grades.
- **Topofil** : l'étalonnage est la longueur de fil, en centimètres, par graduation. Un compteur
  qui repasse par 100 000 est géré.
- **Visés à l'envers** : cochez si la mesure a été prise de l'arrivée vers le départ.

Attention à Excel : il transforme volontiers la station « 1-21 » en « 21-janv ».

### Visual Topo : le piège de l'unité « Deg »

Dans Visual Topo, « Deg » veut dire **degrés-minutes** : 12.30 vaut 12°30', soit 12,5°. Les degrés
décimaux s'appellent « Degd ». Beaucoup de fichiers ont pourtant des valeurs décimales d'un
DistoX saisies en « Deg ». Dès qu'un angle a plus de 59 « minutes », l'outil lit tout le fichier
en décimal et vous le dit. Vous pouvez forcer l'une ou l'autre lecture.

## Méthode

### Un modèle commun

Chaque lecteur remplit la même structure : longueurs en mètres, angles en degrés, azimut tel que
lu à la boussole, dans le sens départ → arrivée. Un seul module écrit le Therion. Quand une
lecture a été transformée (topofil, Vulcain, visée inverse), l'original reste en commentaire au
bout de la ligne.

### Nord et déclinaison

La déclinaison n'est jamais ajoutée aux azimuts : elle est écrite dans chaque séance, et Therion
applique lui-même la convergence des méridiens.

- **Visual Topo** écrit la déclinaison en degrés-minutes-secondes (`1.4400` = 1°44').
- **TopoCalc'R** : la déclinaison de la séance est lue dans le fichier, puis contrôlée sur les
  coordonnées déjà calculées. Dans d'anciennes séances, TopoCalc'R n'a pas compté la convergence :
  la cavité tourne alors un peu par rapport au dessin d'origine, et le compte rendu le dit.
- **Toporobot** compte la déclinaison depuis le nord du quadrillage : la convergence y est ajoutée
  si le système de coordonnées est connu.
- Pas de déclinaison mais une date et des coordonnées : Therion la calcule.

### TopoCalc'R

Le format `.cav` n'est pas documenté. Il a été déduit de vrais fichiers. Le lecteur se contrôle
seul : chaque visée doit redonner le vecteur entre ses deux stations. C'est ainsi que sont
retrouvées les unités (degrés ou grades, qui peuvent différer entre azimut et pente) et les
visées inverses. Le nombre de visées qui tombent à moins de 5 cm est dans le compte rendu ; sur un
réseau bouclé il est plus faible, parce que TopoCalc'R a réparti les écarts.

**Le dessin en plan.** Les parois sont appariées par couleur de trait : mettez une couleur par
étage dans TopoCalc'R, c'est ce qui sépare les galeries superposées. Chaque galerie est fermée
entre ses parois, puis coupée en scraps de 40 stations au plus, dans une section étroite, à un
puits ou à un changement d'étage. Les raccords ajoutés sont des parois `-subtype invisible`. Dans
la map, un `break` sépare les scraps qui se superposent, de haut en bas.

- Une galerie dont les parois manquent ou sont trop ouvertes reste vide. Le compte rendu donne la
  part du cheminement remplie (89 % sur un réseau de 57 km) et le nombre de traits non repris.
- Un export SVG « Plani » posé à côté du `.cav`, sous le même nom ou avec `-Plani` à la fin,
  ajoute les flèches d'eau et d'air.
- Il faut le paquet Python **shapely**, version 2 (`Extensions → SpeleoTools → Vérifier les
  dépendances`). Sans lui, une méthode plus simple est employée, avec plus de reprises à la main.
- Compter deux minutes pour un réseau de 50 km, et plusieurs minutes de compilation ensuite.
  Décochez le dessin si vous ne voulez que la polygonale.

### TopoDroid

Les répétitions d'une visée sont moyennées comme des vecteurs. Les mesures supprimées, et celles
que TopoDroid a jugées aberrantes, sont écartées comme il le fait lui-même.

### Contrôles effectués

| Comparaison | Résultat |
| --- | --- |
| Visual Topo, 245 visées contre le KML calculé par Visual Topo | écart médian 1,2 cm |
| TopoCalc'R 225 et 508, visées contre coordonnées du fichier | toutes à moins de 5 cm |
| TopoCalc'R 211, 1 440 visées contre coordonnées du fichier | toutes à moins de 5 cm |
| TopoCalc'R sans boucle, coordonnées recalculées par Therion | écart médian de 0 à 5 cm |
| TopoCalc'R 511, 57 km avec 263 boucles, recalculé par Therion | écart de 0 à 5,6 m selon la cavité |
| TopoDroid contre le `.th` qu'il avait exporté | identiques à l'arrondi près |
| Compass contre `cavern` | 1 cm, 4 cm avec une boucle |
| La même grotte en `.zip`, `.dat` et `.tro` | 353,60, 353,62 et 353,59 m |

Une boucle qui ferme à plus de 2 m et 5 % est signalée : souvent, le même nom a servi à deux
stations.

### Sources

- Visual Topo : documentation 4.9 d'Éric David ; champs du `.trox` et zéro du Vulcain d'après les
  sources de [GHTopo](https://ghtopo.blog4ever.com/) (Jean-Pierre Cassou).
- Compass : [aide de Larry Fish](https://fountainware.com/compass/HTML_Help/Compass_Editor/surveyfileformat.htm).
- Toporobot : manuel du Groupe Toporobot-France (Baudouin Lismonde, 1998) et
  [importateur de Florian Hof](https://github.com/florianhof/ToporobotImporter).
- PocketTopo : « PocketTopo File Formats » (Beat Heeb, 2010).
- Walls : [aide de David McKenzie](https://vtluug.org/~echarlie/Walls_Help_HTML/format_of_survey_data.htm).
- Survex : [manuel](https://survex.com/docs/manual/datafile.htm).
