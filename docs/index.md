---
title: Accueil
nav_order: 0
---

# SpeleoTools

**Plugin QGIS pour la spéléologie** — projets Therion de A à Z, épaisseur de roche, coupes
de cavité avec le terrain, prospection sur MNT et nuage LiDAR, numérisation de
topographies anciennes (plan + coupe → polygonale 3D).

[Télécharger la dernière version](https://github.com/BenoitURRUTY/SpeleoTools_QGIS/releases/latest){: .btn }
[Prise en main rapide](Prise_en_main.md){: .btn }
[Code source](https://github.com/BenoitURRUTY/SpeleoTools_QGIS){: .btn }

![La fenêtre de SpeleoTools](images/fenetre.png)

## Ce que fait le plugin

### Base

| Outil | En deux mots |
| --- | --- |
| [Visualisations MNT](Visualisations_MNT.md) | ombrage, SVF, ouverture, SLRM, VAT pour la prospection |
| [Convertir une topo](Conversion.md) | Visual Topo, TopoCalc'R, TopoDroid, Compass, Toporobot, Survex, tableurs… vers Therion, et de Therion vers Survex, Compass, Visual Topo |
| [Import Therion](Import_Therion.md) | shapefiles Therion → GeoPackages découpés, stylés, groupés |
| [Topo ancienne](Topo_ancienne.md) | reprendre une vieille topo selon ce qu'il en reste : fichier, carnet, dessins seuls, ou plan à comparer à la topo |

### Avancé

| Outil | En deux mots |
| --- | --- |
| [Therion](Therion.md) | créer un projet depuis un `.th`, régler le [thconfig](Options_thconfig.md), compiler, charger, contrôler les boucles |
| [Contrôler un projet](Controle.md) | erreurs de saisie, boucles et fautes probables, jonctions, dessins incomplets, chiffres et graphiques |
| [Atlas PDF](Atlas.md) | plan d'ensemble, coupe et atlas à feuilleter d'une cavité dessinée dans Therion, avec index et renvois |
| [Réunir ou compléter](Reseau.md) | un seul réseau depuis plusieurs relevés, ou ajouter à un projet Therion les visées d'un relevé plus récent |
| [Épaisseur de roche](Epaisseur_roche.md) | distance verticale entre la cavité et la surface |
| [Coupe de cavité](Coupe_speleo.md) | coupe développée ou projetée, avec le profil du terrain au-dessus |

### En développement

| Outil | En deux mots |
| --- | --- |
| [Prospection karstique](Prospection.md) | cuvettes typées, bassins d'alimentation, candidats classés |
| [Prospection sur nuage de points](Prospection_nuage.md) | trous du semis LiDAR, ouvertures plus petites que la maille d'un MNT |
| [Coupe géologique](Coupe_geologique.md) | coupe verticale le long d'un tracé, contacts orientés, plis, chevauchements, série propagée, cavités 3D projetées |

Tous les traitements existent aussi dans la [boîte à outils Processing](Processing.md) : en
lot, en modèle ou en ligne de commande.

Chaque fiche comporte une **notice d'utilisation** et une partie **méthode** qui
détaille le calcul réellement effectué : formules, valeurs par défaut, algorithmes
appelés. Rien n'est laissé en boîte noire.

## Coupe géologique

![Coupe géologique construite par le plugin](images/coupe_publiable.png)

Le tracé se choisit d'un clic sur la carte ; les contacts sont orientés
automatiquement — mesure structurale si elle existe, sinon plan ajusté sur le contact
drapé sur le MNT — puis corrigés dans une seconde fenêtre. Les plis sont construits
en arcs concentriques quand un même contact est recoupé plusieurs fois, les failles
coupent et décalent les interfaces, et un chevauchement transporte son compartiment
supérieur le long du plan de faille, ce qui redouble la série. À partir des épaisseurs
de la colonne stratigraphique, toute la série est propagée sous les affleurements, et
la construction s'interrompt d'elle-même là où le pli se referme. Les cavités et les
points 3D situés dans un couloir réglable autour du tracé sont projetés dans la coupe,
avec leur écart au tracé. La carte géologique peut être vectorielle ou une simple
image raster ou WMS.

## Installation

1. Télécharger le ZIP depuis la [page des versions](https://github.com/BenoitURRUTY/SpeleoTools_QGIS/releases/latest).
2. Dans QGIS : `Extensions → Installer/Gérer les extensions → Installer depuis un ZIP`.
3. Le plugin apparaît dans la barre d'outils et dans le menu `Extensions`, et ajoute un
   groupe **SpeleoTools** à la boîte à outils de traitement.

QGIS 3.22 ou plus récent suffit, QGIS 4 compris. En passant de QGIS 3 à QGIS 4, réinstallez le
plugin : chaque version a son propre dossier d'extensions. Therion n'est nécessaire que pour son onglet. rvt-py, scipy, matplotlib et shapely
ne servent qu'à certaines fonctions et restent optionnels — voir la
[notice générale](Notice.md).

## Numériser une topographie ancienne

Les outils existants qui reconstruisent une polygonale 3D à partir d'un plan et d'une
coupe laissent le calage altimétrique manuel, station par station. SpeleoTools combine
les deux vues automatiquement : on retrace la polygonale sur chaque document, et
l'altitude de chaque station est déduite — jonction, cote écrite sur le plan, lecture
sur la coupe, ou interpolation à pente constante — en gardant la trace de son origine.

Le [guide de calage](Calage.md) détaille les méthodes, leurs budgets d'erreur et les
contrôles à faire.

## Licence et citation

Licence [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/deed.fr).

L'import Therion s'inspire de **pyThGIS** de Xavier Robert :
Robert X. (2025), *pyThGIS, a Python code to clean the shp Therion output*,
DOI [10.5281/zenodo.15078040](https://doi.org/10.5281/zenodo.15078040).

## Signaler un problème

Les retours passent par les
[tickets GitHub](https://github.com/BenoitURRUTY/SpeleoTools_QGIS/issues) : joindre la
version de QGIS, le contenu du journal de l'onglet concerné et, si possible, un jeu de
données minimal permettant de reproduire.
