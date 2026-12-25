---
title: Réunir ou compléter
nav_order: 3.6
---

# Réunir des topos ou compléter un projet

Un réseau se topographie à plusieurs, sur des années, avec des logiciels différents. Le même
levé existe alors en trois exemplaires, avec d'autres noms de stations, et personne ne sait plus
lequel est à jour. Cette page compare les relevés visée par visée. Dites d'abord ce que vous
voulez faire.

- **Réunir** : plusieurs relevés, de n'importe quel logiciel, deviennent un seul projet
  Therion. Une visée présente partout n'y est qu'une fois.
- **Compléter** : un relevé plus récent complète un projet Therion existant. Seules
  les visées nouvelles sont ajoutées, à part. Votre travail à la main reste en place.

## Notice d'utilisation

### Réunir plusieurs relevés (Avancé → Réunir ou compléter)

![Réunir plusieurs relevés](images/reunir.png)

1. **Ajouter…** les relevés : `.cav`, `.tro`, `.zip`, `.dat`, `.svx`, `.th`, `.thconfig`…
2. Rangez-les du plus sûr au moins sûr avec **Monter** et **Descendre**. Quand deux relevés se
   contredisent, le plus haut l'emporte.
3. **Comparer** remplit le tableau, sans rien écrire. *Communes* : déjà dans un relevé plus haut.
   *Contredites* : même visée, autre mesure.
4. Lisez les lignes ⚠, corrigez ou changez l'ordre au besoin, puis **Réunir**.

| Option | Effet |
| --- | --- |
| Relier les stations de même nom à moins d'un mètre | ajoute l'`equate`, si les deux relevés ont des coordonnées |
| Ne compter qu'une fois les galeries levées deux fois | le second levé reste, hors développement |
| Convertir aussi les dessins | un scrap déjà dessiné par un relevé plus haut n'est pas repris |

### Compléter un projet (Avancé → Réunir ou compléter)

![Compléter un projet avec un relevé plus récent](images/mise_a_jour.png)

1. **Projet Therion** : le `.thconfig` ou le `.th` principal. Il peut avoir été fait à la main.
2. **Nouveau relevé** : par exemple le dernier `.cav` du réseau.
3. **Comparer** : le nombre de visées nouvelles, et ce qui a changé.
4. **Ajouter au projet**.

Les nouveautés vont dans `Ajouts/<nom>/`, à côté du projet. Un seul de vos fichiers change : le
`.th` principal reçoit une ligne `input`, après une copie en `.bak`. Décochez **Appeler les
ajouts** pour la mettre vous-même.

Une mesure corrigée dans le nouveau relevé est signalée, jamais remplacée. Une visée du projet
absente du nouveau relevé est comptée dans le compte rendu, jamais retirée.

### Ce que vous obtenez

| Fichier | Contenu |
| --- | --- |
| `PROVENANCE.csv` | chaque visée, sa source, sa séance, ce qu'elle est devenue et sa jumelle |
| `CONVERSION.txt`, `MISE_A_JOUR.txt` | contradictions, jonctions faites ou possibles, points à vérifier |
| `Source/` | les relevés d'origine |

Dans les `.th`, une mesure écartée reste en commentaire, avec la raison.

### Ce que l'outil repère

- **Contradiction** : même visée, mesures différentes. Souvent une faute de frappe ou un signe.
- **Unité** : toute une séance en grades d'un côté, en degrés de l'autre.
- **Raccord à un autre endroit** : une galerie accrochée à deux stations différentes, ou un même
  nom donné à deux stations.
- **Jonction possible** : deux stations à moins de 50 cm, de noms différents. À vous de décider.
- **Même galerie, deux levés** : la longueur compterait deux fois.
- **Point connu** à plus de 5 m de sa place : il n'est pas utilisé.

### Ce que cela ne fait pas

- Un relevé sans coordonnées ni visée commune ne peut pas être placé. Il est écrit, son `input`
  est en commentaire : ajoutez un `equate`, puis enlevez le `#`.
- Deux visées isolées qui se ressemblent ne sont pas fusionnées, mais signalées.
- Les croquis TopoDroid et les dessins en coupe ne sont pas repris.

## Méthode

### Reconnaître une visée

On ne se fie pas aux noms. Chaque visée devient un vecteur, avec et sans déclinaison, dans les
deux sens. Deux visées se ressemblent si leurs vecteurs diffèrent de moins de
4 cm + 0,9 % de la longueur, ce qui couvre les arrondis et les moyennes de chaque logiciel.

Une ressemblance seule ne prouve rien. À partir de chaque paire, on avance de station en station
dans les deux réseaux à la fois. La correspondance est retenue si elle tient sur au moins quatre
visées et 6 m ; sur deux visées et 2 m si 70 % des noms concordent ; sur une seule de plus d'un
mètre si les noms sont tous égaux.

Ensuite seulement, autour de ce qui est reconnu, une visée de mêmes noms mais de mesure
différente est une contradiction.

Essai sur un réseau de 58 km : 12 032 visées de TopoCalc'R comparées à un projet Therion fait
depuis TopoDroid. 11 628 sont communes et 4 contredites. En remplaçant tous les noms de stations
par des numéros, il en retrouve encore 11 611. Le calcul prend moins de 10 secondes.

### Placer les relevés

Les positions sont calculées avec les boucles compensées par moindres carrés. Une séance sans
déclinaison reçoit celle du modèle IGRF à sa date, tirée d'une table calculée avec Survex
(écart en France : moins de 0,06°). Sur le même réseau, les 12 413 stations sont à 0,6 m en
médiane, et 2,5 m au plus, de celles que calcule Therion. Sur un réseau dont les boucles ferment
très mal (5,5 % en moyenne), l'écart est réparti autrement que dans Therion, et les positions
peuvent différer de quelques dizaines de mètres.

Ces positions servent à comparer. Le projet écrit garde les mesures d'origine, et c'est Therion
qui fait le calcul final.

### Raccords et dessins

Une station écrite dans plusieurs cavités reçoit un `equate`. Le dessin d'une galerie dont les
visées viennent d'un autre relevé reste accroché de la même façon ; Therion affiche alors
l'avertissement « equate used to define new station », sans conséquence.
