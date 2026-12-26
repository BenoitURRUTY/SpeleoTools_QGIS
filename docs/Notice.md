---
title: Notice
nav_order: 0
---

# SpeleoTools — notice d'utilisation

Notice complète du plugin, outil par outil. Chaque fiche comporte deux parties :
une **notice d'utilisation** (ce qu'il faut fournir, où cliquer, ce qui sort) et une
partie **méthode** qui détaille le calcul réellement effectué — formules, valeurs par
défaut, algorithmes appelés — pour qu'aucun résultat ne sorte d'une boîte noire.

## La fenêtre

![La fenêtre de SpeleoTools](images/fenetre.png)

À gauche, les outils, en trois familles : **Base**, **Avancé**, **En développement**. Un
clic sur le nom d'une famille l'ouvre ou la referme ; seule Base est ouverte au premier
lancement. À droite, l'outil choisi :

- **Notice**, en haut, ouvre sa fiche dans le navigateur ;
- les lignes qui commencent par ▸ cachent des réglages que l'on change rarement ;
- le bouton d'action reste en bas, toujours visible ;
- **Journal** montre la dernière ligne et s'ouvre de lui-même en cas d'erreur.

Le MNT choisi dans un outil l'est dans tous. Tant que vous n'avez rien choisi, le plugin
propose le raster dont le nom ressemble à un MNT ; les photos aériennes et les flux
d'images ne sont pas proposés.

## Les fiches

| Outil | Fiche |
| --- | --- |
| **Prise en main rapide** | [Prise_en_main.md](Prise_en_main.md) |
| Projets Therion : créer, régler, compiler, charger | [Therion.md](Therion.md) |
| — toutes les options du thconfig | [Options_thconfig.md](Options_thconfig.md) |
| Convertir un relevé d'un autre logiciel, ou vers un autre logiciel | [Conversion.md](Conversion.md) |
| Trouver les erreurs d'un projet Therion | [Controle.md](Controle.md) |
| Imprimer un plan, une coupe, un atlas | [Atlas.md](Atlas.md) |
| Réunir plusieurs relevés, compléter un projet Therion | [Reseau.md](Reseau.md) |
| Import des exports Therion | [Import_Therion.md](Import_Therion.md) |
| Épaisseur de roche | [Epaisseur_roche.md](Epaisseur_roche.md) |
| Visualisations MNT (prospection) | [Visualisations_MNT.md](Visualisations_MNT.md) |
| Prospection karstique | [Prospection.md](Prospection.md) |
| Prospection sur nuage de points | [Prospection_nuage.md](Prospection_nuage.md) |
| Coupe de cavité, avec le terrain | [Coupe_speleo.md](Coupe_speleo.md) |
| Réorienter des couches (boîte à outils) | [Reorienter.md](Reorienter.md) |
| Coupe géologique | [Coupe_geologique.md](Coupe_geologique.md) |
| Topo ancienne (fichier, carnet ou dessins) | [Topo_ancienne.md](Topo_ancienne.md) |
| — calage des scans (guide détaillé) | [Calage.md](Calage.md) |
| Boîte à outils Processing | [Processing.md](Processing.md) |

## 1. Installation et compléments

Le plugin s'installe depuis le ZIP : `Extensions → Installer/Gérer les extensions →
Installer depuis un ZIP`. Il ouvre une fenêtre à onglets (icône dans la barre d'outils
ou menu `Extensions → SpeleoTools`) et ajoute un groupe **SpeleoTools** à la boîte à
outils de traitement.

Seul **numpy** est nécessaire, et il est fourni avec QGIS. Les autres paquets sont
optionnels et s'installent par `Extensions → SpeleoTools → Vérifier les dépendances` :

| Complément | Sert à | Sans lui |
| --- | --- | --- |
| [Therion](https://therion.speleo.sk) | onglet Therion | les autres onglets fonctionnent |
| rvt-py | SVF, ouverture, SLRM, VAT | ombrage et pente restent calculés par GDAL |
| scipy | lissage du VAT | VAT non lissé |
| matplotlib | figure de la coupe géologique | couches, SVG et GPKG produits quand même |
| shapely 2 | galeries fermées dans le dessin converti de TopoCalc'R | méthode plus simple, à reprendre davantage |

L'installation se fait dans l'interpréteur Python de QGIS
(`python -m pip install <paquet>`), ce qui peut demander de redémarrer QGIS.

## 2. Conventions communes

**Systèmes de coordonnées.** Le plugin travaille dans le SCR du projet et reprojette
ce qui doit l'être : la couche cavité vers le MNT pour l'épaisseur, la polyligne vers
le MNT pour le drapage, la couche de référence vers le projet pour la comparaison.
Les reprojections sont écrites dans le journal. Un MNT en coordonnées géographiques
(degrés) reste déconseillé : les distances horizontales n'y sont pas métriques.

**Altitudes.** Une altitude peut venir de trois endroits : la coordonnée Z de la
géométrie, un champ d'attribut (`elev`, `z`, `alt`, `altitude`, `depth`, `_ALT`), ou un
échantillonnage du MNT. Chaque outil dit lequel il utilise, et dans quel ordre.

**Échantillonnage d'un raster.** Toujours au plus proche voisin, par
`QgsRasterDataProvider.sample()` : la valeur rendue est celle du pixel contenant le
point, sans interpolation bilinéaire. Un NoData ou un NaN renvoie « pas de valeur » et
n'est jamais confondu avec un zéro.

**Encodage du texte.** Les shapefiles Therion sont lus avec l'encodage détecté ou
choisi (voir [Import_Therion.md](Import_Therion.md)) ; tout ce que le plugin écrit
est en UTF-8, sauf les fichiers CSV, écrits avec une marque d'ordre des octets pour
qu'Excel affiche correctement les accents. Le `.th` produit par l'onglet Topo
ancienne déclare `encoding utf-8` et n'a volontairement pas de marque d'ordre des
octets, que Therion refuserait.

**Journal.** Chaque onglet a sa fenêtre noire de journal : paramètres retenus, nombre
d'entités traitées, avertissements, chemins des fichiers écrits. C'est la première
chose à lire quand un résultat surprend. Les messages plus techniques vont dans
`Vue → Panneaux → Messages du journal`, onglet *SpeleoTools* ou *Speleo*.

**Fichiers de sortie.** Quand un dossier de sortie est laissé vide, les fichiers vont
dans le dossier temporaire du système et disparaissent au redémarrage. Les couches
écrites sur disque sont rechargées depuis le disque, pour que ce qui est affiché soit
exactement ce qui a été écrit.

**Ce que le plugin ne fait pas.** Il ne compense pas les bouclages (c'est le travail
de Therion ou de Survex), ne corrige pas les erreurs de levé, et ne remplace pas le
Géoréférenceur de QGIS pour les documents déformés.

## 3. Où est le code

La notice renvoie aux fonctions réelles ; le code est lisible et commenté.

| Fichier | Contenu |
| --- | --- |
| `speleo_tools.py` | fenêtre à onglets, enchaînement des traitements, import Therion |
| `therion_core.py` | thconfig, projets, longueurs, journal de Therion (sans QGIS) |
| `therion_options.py` | catalogue des options du thconfig, d'où vient la fiche |
| `therion_tab.py` | onglet Therion |
| `conversion/` | lecteurs de chaque format, modèle commun, écriture Therion et exports, comparaison de relevés (sans QGIS) |
| `conversion_tab.py` | page Convertir une topo |
| `reseau_tab.py` | page Réunir ou compléter |
| `controle/` | contrôle d'un projet : lecture avec les lignes, saisie, boucles, jonctions, dessins, déformation, chiffres (sans QGIS) |
| `controle_tab.py` | page Contrôler un projet |
| `atlas/` | plan et atlas en PDF : export et lecture, dessin, étiquettes, découpage en planches |
| `atlas_tab.py` | page Atlas PDF |
| `gabarits_therion/` | modèles de projet |
| `coupe_speleo_core.py`, `coupe_speleo_qgis.py`, `coupe_speleo_style.py` | coupe de cavité : calcul, couches, habillage |
| `karst_nuage.py`, `karst_nuage_qgis.py` | prospection sur nuage : calcul, puis lecture et couches |
| `topo_image.py` | rotation d'un scan : calcul et fenêtre |
| `calage.py`, `calage_fenetre.py` | caler un scan sur des stations ou des points connus : calcul, puis fenêtre |
| `dessin_reorienter.py` | rotation et miroir d'un dessin |
| `speleo_utils.py` | calculs sans interface : épaisseur, échantillonnage, visualisations MNT, drapage |
| `karst_core.py` | calculs de la prospection karstique (sans QGIS, donc testables seuls) |
| `karst_prospection.py` | prospection karstique : lecture du MNT, écriture des couches |
| `coupe_geol_core.py` | calculs de la coupe géologique (sans QGIS, donc testables seuls) |
| `coupe_geol_champ.py`, `coupe_geol_serie.py` | la série qui passe par tous les contacts : le calcul, puis les polygones |
| `coupe_geol_etat.py` | corrections gardées, annuler et rétablir |
| `coupe_geol_vue.py` | la coupe que l'on corrige à la souris |
| `coupe_geol_tab.py` | onglet coupe géologique : tracé, contacts, fenêtre de correction |
| `topo_ancienne_core.py` | calculs de la topo ancienne (sans QGIS, donc testables seuls) |
| `topo_ancienne_tab.py` | onglet topo ancienne : clics, couches, sorties |
| `speleo_provider.py` | algorithmes de la boîte à outils Processing |
| `speleo_compat.py` | compatibilité QGIS 3 / QGIS 4 : types de champs, alignements |
| `speleo_encoding.py` | détection de l'encodage des attributs d'un shapefile |
| `tests/` | `pytest` hors QGIS, scripts de bout en bout dans QGIS, et de vrais exports Therion |

Les tests servent aussi de documentation exécutable : ils montrent, sur des données
fabriquées dont on connaît la réponse, ce que chaque fonction est censée rendre.
