# SpeleoTools

**Plugin QGIS pour la spéléologie** : reprendre une topo faite dans un autre logiciel, monter et
contrôler un projet Therion, imprimer plan, coupe et atlas, et lire le terrain au-dessus de la
cavité.

[Télécharger la dernière version](https://github.com/BenoitURRUTY/SpeleoTools_QGIS/releases/latest) ·
[Prise en main rapide](docs/Prise_en_main.md) ·
[Documentation en ligne](https://benoiturruty.github.io/SpeleoTools_QGIS/) ·
[Journal des versions](CHANGELOG.md)

![La fenêtre de SpeleoTools](docs/images/fenetre.png)

## Installation

1. Téléchargez le fichier ZIP de la
   [dernière version](https://github.com/BenoitURRUTY/SpeleoTools_QGIS/releases/latest), sans le
   décompresser.
2. Dans QGIS : `Extensions → Installer/Gérer les extensions → Installer depuis un ZIP`.
3. L'icône SpeleoTools apparaît dans la barre d'outils, et l'entrée dans le menu `Extensions`.

Il faut **QGIS 3.22 ou plus récent, QGIS 4 compris**. Le même ZIP sert pour les deux, mais chaque
version de QGIS a son propre dossier d'extensions : en passant de QGIS 3 à QGIS 4, réinstallez le
plugin.

Pour mettre à jour, installez le nouveau ZIP par-dessus l'ancien, puis redémarrez QGIS.

### Compléments

Aucun n'est obligatoire. Les paquets Python s'installent par
`Extensions → SpeleoTools → Vérifier les dépendances`.

| Complément | Sert à | Sans lui |
| --- | --- | --- |
| [Therion](https://therion.speleo.sk) | Compiler un projet, le contrôler, imprimer l'atlas | Les outils qui n'utilisent pas Therion fonctionnent |
| [rvt-py](https://pypi.org/project/rvt-py/) | Vue du ciel, ouverture, relief local, VAT | L'ombrage et la pente restent disponibles |
| scipy | Lissage du VAT | VAT non lissé |
| matplotlib | Figure de la coupe géologique | Les couches et le SVG sont produits quand même |
| [shapely](https://pypi.org/project/shapely/) 2 | Galeries fermées dans le dessin repris de TopoCalc'R | Méthode plus simple, dessin à reprendre davantage |

## Les outils

Le menu de gauche les range en trois familles. Chaque nom renvoie à sa fiche : une notice
d'utilisation, puis la méthode de calcul.

### Base

| Outil | Ce qu'il fait |
| --- | --- |
| [Traitement MNT](docs/Visualisations_MNT.md) | Fait ressortir le relief d'un MNT : ombrages, pente, vue du ciel (SVF), ouverture, relief local (SLRM), et le VAT qui en combine trois |
| [Convertir une topo](docs/Conversion.md) | Passe en Therion un relevé d'un autre logiciel, et exporte de Therion vers Survex, Compass et Visual Topo |
| [Import Therion](docs/Import_Therion.md) | Transforme les shapefiles exportés par Therion en GeoPackages, avec leurs styles et leurs altitudes |
| [Topo ancienne](docs/Topo_ancienne.md) | Reprend une vieille topo selon ce qu'il en reste : un fichier, un carnet, un plan, ou un plan et une coupe |

### Avancé

| Outil | Ce qu'il fait |
| --- | --- |
| [Therion dans QGIS](docs/Therion.md) | Crée un projet depuis un `.th`, règle le [thconfig](docs/Options_thconfig.md), compile, explique les erreurs et charge le résultat |
| [Contrôler un projet](docs/Controle.md) | Cherche les erreurs de saisie, les fautes probables dans les mauvaises boucles, les jonctions douteuses et les dessins incomplets |
| [Atlas PDF](docs/Atlas.md) | Imprime le plan et la coupe, séparés ou sur une même feuille, de A5 à A0 ou à vos mesures, et un atlas à feuilleter avec index et renvois cliquables |
| [Réunir ou compléter](docs/Reseau.md) | Fait un seul réseau de plusieurs relevés, ou ajoute à un projet Therion les visées d'un relevé plus récent |
| [Coupe de cavité](docs/Coupe_speleo.md) | Trace la coupe développée ou projetée, avec le profil du terrain au-dessus |
| [Épaisseur de roche](docs/Epaisseur_roche.md) | Calcule la distance verticale entre la cavité et la surface |

### En développement

Ces outils sont utilisables, mais leurs réglages et leurs résultats peuvent encore changer.
Vérifiez ce qu'ils donnent.

| Outil | Ce qu'il fait |
| --- | --- |
| [Prospection sur MNT](docs/Prospection.md) | Repère et classe les cuvettes, avec leur bassin d'alimentation |
| [Prospection sur LiDAR](docs/Prospection_nuage.md) | Cherche dans le nuage de points les ouvertures plus petites que la maille du MNT |
| [Coupe géologique](docs/Coupe_geologique.md) | Construit une coupe le long d'un tracé : contacts orientés, plis, failles, cavités projetées ; elle se corrige à la souris |

## En images

**Superposer un ancien plan scanné et la topo**, avec l'écart en mètres à chaque station cliquée
([Topo ancienne](docs/Topo_ancienne.md#superposer-un-plan-et-la-topo)) :

![La polygonale posée sur un ancien plan](docs/images/superposer.png)

**Feuilleter la cavité** : tableau d'assemblage et planches de l'[atlas PDF](docs/Atlas.md) :

![Tableau d'assemblage et deux planches](docs/images/atlas_planches.png)

**Voir la géologie** le long d'un tracé ([Coupe géologique](docs/Coupe_geologique.md)) :

![Une coupe géologique](docs/images/coupe_publiable.png)

## Formats lus

Visual Topo, TopoCalc'R, TopoDroid, Compass, MapToDat, Therion, Survex, Toporobot, GHTopo,
PocketTopo, Walls, cSurvey, et les tableurs (`.xlsx`, `.xls`, `.ods`, `.csv`).

Tous n'ont pas été essayés sur de vrais fichiers : certains ont été écrits d'après leur
documentation. La [fiche de conversion](docs/Conversion.md#les-formats) dit lesquels. Si l'un des
vôtres est mal lu, [signalez-le](https://github.com/BenoitURRUTY/SpeleoTools_QGIS/issues).

## Par où commencer

| Vous avez… | Commencez par |
| --- | --- |
| Un relevé dans un autre logiciel | [Convertir une topo](docs/Conversion.md), puis **Compiler dans QGIS…** |
| Un fichier `.th` ou un `.thconfig` | [Therion dans QGIS](docs/Therion.md) |
| Une vieille topo sur papier | [Topo ancienne](docs/Topo_ancienne.md) |
| Un MNT et une zone à prospecter | [Traitement MNT](docs/Visualisations_MNT.md) |

La [prise en main rapide](docs/Prise_en_main.md) suit une cavité du relevé à la carte. La
[notice générale](docs/Notice.md) donne les conventions communes à tous les outils.

## Boîte à outils de traitement

Sept traitements existent aussi dans la [boîte à outils](docs/Processing.md) de QGIS, pour les
lancer en lot, dans un modèle ou en Python :

| Traitement | Identifiant |
| --- | --- |
| Épaisseur de roche | `speleotools:epaisseurroche` |
| Visualisations MNT | `speleotools:visualisationsmnt` |
| Prospection sur MNT | `speleotools:prospectionkarst` |
| Prospection sur nuage de points | `speleotools:prospectionnuage` |
| Coupe de cavité | `speleotools:coupecavite` |
| [Réorienter des couches](docs/Reorienter.md) | `speleotools:reorienter` |
| Draper une polyligne sur le MNT | `speleotools:drapagemnt` |

```python
processing.run("speleotools:epaisseurroche",
               {"DEM": mnt, "CAVITE": cavite, "DEDUP": True,
                "OUTPUT": "TEMPORARY_OUTPUT"})
```

## Signaler un problème, contribuer

Écrivez dans les [tickets GitHub](https://github.com/BenoitURRUTY/SpeleoTools_QGIS/issues).
Joignez la version de QGIS, le contenu du **Journal** de l'outil et, si possible, un petit jeu de
données qui reproduit le problème. Les tickets sont publics : n'y mettez pas les coordonnées
d'une cavité que vous ne voulez pas divulguer.

Les corrections et les retours d'usage sont les bienvenus, surtout sur les formats anciens.

### Le code

| Où | Quoi |
| --- | --- |
| `speleo_tools.py`, `interface.py`, `speleo_dialog.ui` | La fenêtre et ses familles d'outils |
| `*_tab.py` | Les pages les plus fournies, une par fichier |
| `conversion/` | Lecture et écriture des formats de topo, réunion de relevés |
| `controle/` | Contrôles d'un projet Therion |
| `atlas/` | Plan, coupe et atlas en PDF |
| `therion_core.py`, `therion_options.py`, `gabarits_therion/` | Projets, thconfig, modèles |
| `calage.py`, `calage_fenetre.py`, `topo_image.py`, `topo_ancienne_core.py` | Scans et topos anciennes |
| `coupe_speleo_*.py`, `coupe_geol_*.py` | Coupes de cavité et coupes géologiques |
| `karst_*.py` | Prospection sur MNT et sur nuage |
| `speleo_utils.py`, `speleo_provider.py` | MNT, épaisseur, import, boîte à outils de traitement |
| `speleo_compat.py` | Différences entre QGIS 3 et QGIS 4 |
| `docs/` | Les fiches, publiées sur le site |
| `tests/` | `test_*.py` sans QGIS, `run_qgis_*.py` dans un vrai QGIS |

```bash
python3 -m pytest -q tests
QT_QPA_PLATFORM=offscreen python3 tests/run_qgis_interface_tests.py
```

La seconde commande demande un Python qui connaît QGIS. Écrivez les constantes Qt en entier
(`Qt.CursorShape.WaitCursor`) : c'est ce qui fait marcher le même code dans QGIS 3 et QGIS 4.

## Auteur, licence et sources

**Benoît Urruty**. Licence
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/deed.fr) : vous pouvez
partager et adapter le plugin en citant l'auteur, sans usage commercial, et sous la même licence.
Les termes sont dans [LICENSE](LICENSE).

L'import Therion s'inspire de [pyThGIS](https://github.com/robertxa/pyThGIS), de Xavier Robert :
Robert X. (2025), *pyThGIS, a Python code to clean the shp Therion output*,
DOI [10.5281/zenodo.15078040](https://doi.org/10.5281/zenodo.15078040).
