---
title: Contrôler un projet
nav_order: 3.5
---

# Contrôler un projet Therion

Therion dit si un projet compile, pas s'il est juste. Cette page cherche ce qui cloche : une
unité oubliée, une série recopiée deux fois, une visée notée à l'envers qui fausse une boucle, un
raccord qui plie un dessin. **Rien n'est modifié dans le projet.**

![La page Contrôler un projet](images/controle.png)

## Notice d'utilisation

### Contrôler (Avancé → Contrôler un projet)

1. **Choisir…** le `.thconfig`. Celui qui est ouvert dans « Therion dans QGIS » est proposé.
2. **Contrôler**. Quelques secondes suffisent, même pour 50 km.
3. Cliquez sur un constat : la ligne en cause s'affiche dessous. Double-cliquez pour ouvrir le
   fichier.

**Réglages** est replié : on y choisit les contrôles, le seuil d'une boucle suspecte, et un MNT
chargé dans QGIS pour comparer les entrées au terrain.

| Contrôle | Ce qu'il cherche |
| --- | --- |
| Saisie | fichier appelé introuvable ou jamais appelé, azimut au-dessus de 360, pente au-dessus de 90°, visée saisie deux fois, `duplicate` oublié, série recopiée, séance sans date, série sans dénivelé, compteur topofil mal lu, série non reliée, entrée loin du sol, galerie au-dessus du sol, galeries superposées |
| Boucles | l'écart de chaque boucle, et les fautes simples qui l'expliqueraient |
| Jonctions | l'écart entre deux cavités, chacune calculée depuis sa seule entrée |
| Dessins | symbole sans orientation, texte vide, dessin absent des maps ou mal calé |

Si le projet ne compile pas, la saisie est contrôlée quand même : c'est souvent là qu'est la
cause.

Les résultats sont aussi en CSV pour Excel, dans `Outputs/controle` du projet. Fermez ces
fichiers avant de relancer.

### Lire les fautes proposées

Pour une mauvaise boucle, le plugin essaie sur chaque visée les fautes de carnet courantes :
visée à l'envers, azimut à 180°, chiffres permutés, erreur ronde de 10, 20, 50 ou 100, signe de la
pente, visée oubliée ou en trop. Il essaie aussi des séries entières : à l'envers, ou en grades
notés en degrés. Il garde celles qui font presque disparaître l'écart.

**Il y en a souvent plusieurs, et le calcul ne prouve rien.** Regardez le carnet, le plan et la
coupe à l'endroit indiqué. Si rien ne tranche, laissez l'écart ouvert et montrez-le.

Une boucle à 0 % n'est pas une bonne boucle : c'est une série recopiée, ou reportée d'un plan.

## Pour une synthèse

Ces trois outils sont repliés sous **Pour une synthèse**, en bas de la page.

### Chercher une faute entre deux stations

Pour deux stations qui devraient se rejoindre, ou deux entrées dont les coordonnées sont sûres.
Un clic sur une jonction du tableau remplit les deux cases. Si le projet les raccorde déjà, le
raccord est défait le temps du calcul.

### Avant et après une modification

1. **Prendre une photo** du plan.
2. Raccordez, corrigez, changez une déclinaison.
3. **Comparer à la photo** : pour chaque dessin, l'étirement, le déplacement et la rotation.

Un dessin étiré de plus de 5 % après un raccord : retirez le raccord, l'écart cache une faute.

### Les chiffres de la cavité

**Tableau et graphiques** écrit, par cavité et par réseau, le développement, le dénivelé, les
années et les topographes, puis trois figures : rose des directions, étagement des galeries,
développement par cavité.

### Ordre conseillé pour une synthèse

1. La saisie : corrigez tout ce qui est « à corriger ».
2. Les boucles : notez l'état de départ.
3. Les jonctions : au-delà de 3 % du parcours, cherchez la faute avant de raccorder.
4. Une photo, le raccord, la comparaison.
5. Les dessins, puis l'[Atlas PDF](Atlas.md).

## Méthode

**Lecture.** Les `.th` sont relus en suivant les `input`, en gardant pour chaque visée son fichier,
sa ligne et ses valeurs écrites. Unités, étalonnages, visées inverses, topofil, plongée et données
cartésiennes suivent les règles de Therion : des essais comparent les vecteurs à ceux qu'il
calcule.

**Calcul.** Therion reçoit une copie du projet sans dessins ni antennes, dans un dossier
temporaire. Les boucles viennent de son journal.

**Fautes.** Les visées brutes sont remises dans le repère du calcul par la rotation médiane de
chaque séance, qui contient la déclinaison et la convergence. Une hypothèse est retenue si elle
laisse moins de 35 % de l'écart, ou de 1 % du parcours sans dépasser la moitié de l'écart. Elles
sont classées par reste, avec une pénalité pour les moins courantes.

**Jonctions.** Tous les raccords entre deux cavités sont défaits, sauf ceux d'une cavité qui n'a pas
d'entrée positionnée. L'écart est rapporté au plus court chemin depuis l'entrée, de chaque côté.
Les jonctions déclarées « ouvertes » dans l'Atlas PDF sont mesurées aussi.

**Séries recopiées.** Au moins quatre visées qui se suivent avec la même longueur, le même azimut
et la même pente à deux endroits, quelques visées refaites au milieu étant tolérées.

**Terrain.** L'altitude du sol est interpolée entre quatre mailles du MNT. L'écart signalé dépasse
8 m. En falaise, le MNT se trompe : une entrée signalée n'est pas forcément mal placée.

**Ce qu'il ne fait pas.** Il ne corrige rien. Il ne voit pas une faute dans une galerie sans boucle ni
second point fixe : rien ne la contrôle. `import` n'est pas relu.
