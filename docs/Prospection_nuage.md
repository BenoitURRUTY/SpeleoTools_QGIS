---
title: Prospection sur nuage de points
nav_order: 12
---

# Prospection sur nuage de points

Cherche les ouvertures **directement dans le nuage**, avant toute grille.
Sortent les trous du semis sol — la signature d'un puits — les cuvettes plus
petites que n'importe quelle maille, les échos venus de sous le terrain, et un
MNT à la résolution que la densité autorise vraiment.

## Pourquoi ne pas se contenter du MNT

Le LiDAR HD de l'IGN vise 10 impulsions au m², ce qui donne un semis sol à
environ 32 cm en terrain découvert. La règle tenue dans tout le plugin — trois
pixels en travers du fond pour qu'une cuvette existe, cinq pour que sa forme
veuille dire quelque chose — fixe alors le plancher de détection d'un MNT à
1 m autour de **3 m de diamètre**. Or une entrée de gouffre fait souvent moins
d'un mètre de large.

Ce n'est pas que le mètre « ne voit rien » : à 1 m, une cuvette d'un mètre
garde une cellule basse, puisqu'un MNT échantillonné depuis un TIN ne moyenne
pas, il pique. Ce qui disparaît, c'est la **forme** — et sans forme, aucun
critère de circularité, d'allongement ou de rapport profondeur/diamètre n'a
plus de sens. Un pixel bas qu'on ne peut ni confirmer ni écarter.

Pire : le MNT livré par l'IGN est construit pour lisser exactement ce qu'on
cherche. Son descriptif précise qu'il ne retient que le point sol **le plus
haut** de chaque carré de 50 cm, et qu'il écarte les points les plus bas dans
les zones de dévers. Travailler sur le nuage n'est donc pas un raffinement,
c'est la seule façon de voir les petites cuvettes.

## Ce que l'outil cherche, et ce qu'il ne peut pas trouver

Un puits ne renvoie pas d'écho de sol : son ouverture est un **trou** dans le
semis, que la triangulation enjambe par de grands triangles. C'est une
signature géométrique, avec une surface et une forme, là où une grille ne
donnerait qu'un compte de pixels sans donnée.

Deux limites à connaître avant de lancer quoi que ce soit.

**Les points sous le terrain n'existent pas dans le LiDAR HD classé.** Le
descriptif de contenu est explicite : « les points issus de fautes de mesures,
appelés "artéfacts" sont retirés », et il cite ceux situés « au-dessus et
au-dessous du terrain ». Ils sont supprimés à la production, pas classés — ni
la classe 7 de LAS 1.4 (point bas), ni la classe 65 « artefact », retirée de la
spécification en septembre 2024, n'existent dans le produit courant. Sur ce
produit, la trace d'un puits est donc l'**absence** de points, jamais un écho
au fond. Le sondage des trous reste écrit, parce qu'il vaut sur un nuage brut
ou sur un levé maison, drone ou scanner au-dessus d'une entrée connue, où rien
n'a été nettoyé.

**La méthode suppose un semis régulier.** Sur un semis aléatoire de même
densité, les amas et les clairières du hasard fabriquent des trous d'un à trois
mètres carrés qu'aucun critère géométrique ne distingue d'une ouverture
(mesuré : treize faux trous sur seize ares). Elle tient parce qu'un levé
aéroporté a un motif de balayage, pas parce que le critère est malin. Sous
couvert dense, l'espacement du semis sol grimpe, les seuils grimpent avec lui,
et les entrées sub-métriques sortent du domaine : c'est de la physique, pas du
code.

## Notice d'utilisation

### Ce qu'il faut

Une couche de nuage de points chargée dans QGIS : **COPC**, **EPT** ou **VPC**
se lisent sans rien installer ; un `.laz` simple passe par le fournisseur PDAL
livré avec les installateurs officiels. Le nuage doit être dans un système
métrique — un nuage en degrés est refusé, avec le motif.

L'outil s'appelle depuis la boîte à outils Processing :
`SpeleoTools → 3. En développement → Prospection karstique sur nuage de points`.

### Les paramètres

- **Emprise à traiter** : vide = tout le nuage. Dessinez-la sur la carte pour
  essayer sur un secteur avant de lancer une dalle entière.
- **Côté des blocs** (250 m par défaut) : le nuage est lu et triangulé bloc par
  bloc, avec un recouvrement de 10 m. Un trou n'est retenu que si son centre
  tombe dans le cœur du bloc, sinon une ouverture à cheval sortirait deux fois.
- **Taille d'un vide, en multiples de l'espacement** (1,5) : le critère est
  local et sans unité, donc il s'élargit tout seul là où le semis est pauvre.
  À 32 cm d'espacement, 1,5 répond à partir d'un vide d'environ un mètre de
  diamètre. Descendre à 1,2 attrape plus petit, au prix de faux trous.
- **Surface minimale d'un trou** (0,5 m²) : le premier filtre à utiliser si la
  sortie est trop bavarde. Sur un semis à 32 cm, les vrais signaux sont
  au-dessus de 1,5 m².
- **Profondeur d'écho pour parler de vide** (1 m) : au-delà, le trou est typé
  `vide_profond`. Sans écho — le cas général sur le LiDAR HD — il reste
  `vide_net` ou `trou_irregulier`.
- **Creux minimal d'un minimum local** (0,15 m) : à laisser au-dessus du bruit
  vertical du levé. La REMQZ du LiDAR HD ne doit pas dépasser 10 cm, donc rien
  n'est crédible sous 30 cm de creux.
- **Points lus d'un coup** (3 millions) : la lecture passe par une couche
  mémoire, une entité par point. Au-delà, l'emprise est relue en quatre parts,
  autant de fois qu'il le faut : aucun point n'est perdu. Jusqu'à la 1.7, le
  surplus était abandonné et des trous manquaient.
- **Résolution du MNT fin** (0 = déduite de la densité).

### Ce qui sort

| Couche | Contenu |
| --- | --- |
| **Trous du semis** | un polygone par ouverture : surface, diamètre équivalent, périmètre, circularité, altitude et dénivelé de la lèvre, échos tombés dedans, classe masquante, type |
| **Minima sous la maille** | les points du semis plus bas que tous leurs voisins, avec leur creux |
| **Échos sous le sol** | les retours situés sous la surface interpolée, avec de combien et de quelle classe |
| **MNT fin** | le TIN échantillonné à la résolution utile, **sans combler les trous** |

Le type d'un trou est le premier verdict lisible :

- `vide_profond` — des échos nettement sous la lèvre : l'ouverture franche, le
  meilleur candidat que le nuage puisse donner ;
- `vide_net` — aucun écho, lèvre régulière, contour rond : ce que donne une
  ouverture étroite sur un produit nettoyé ;
- `vide_sous_couvert` — la même forme, avec des échos de feuillage au-dessus et
  rien dedans : un puits sous un arbre, ou un houppier assez dense pour cacher
  le sol. À vérifier sur place ;
- `trou_irregulier` — lèvre en dents de scie ou contour déchiqueté : un
  bosquet, un bloc, une ombre de vol ;
- `bati`, `eau`, `pont`, `sursol` — la classification explique le trou, inutile
  d'aller voir ;
- `non_mesure` — grand trou sans écho et sans forme : surface d'eau ou zone non
  couverte.

### Les échos sous le sol attrapent deux choses

Un porche, où le laser passe sous la ligne de sol reconstruite — la seule trace
possible d'un vide dans une fonction z = f(x, y). Et le fond d'un puits, qui
est lui aussi sous la surface interpolée. Les deux sortent par le même canal,
et c'est voulu : ce sont deux façons, pour le laser, d'avoir vu sous le
terrain. L'écart les sépare — un mètre ou deux pour un porche, dix ou plus pour
un puits.

## Méthode

### 1. Lecture

QGIS donne accès aux points par `QgsPointCloudLayerExporter` : sur une version
qui n'a pas cette classe, l'outil n'apparaît pas, et le reste du plugin
fonctionne. On lui demande les points d'une
emprise sous forme de couche mémoire, et on les reprend en tableaux numpy.
C'est le seul chemin disponible partout, et il impose sa contrainte — chaque
point devient une entité le temps de la lecture — d'où la découpe en blocs.

### 2. Classification : ce qu'on garde, ce qu'on jette

Le nuage classé du LiDAR HD porte onze classes (descriptif de contenu, § 2.2.8,
révision juillet 2026) :

| Code | Classe | Rôle ici |
| --- | --- | --- |
| 1 | non classé | échos exploitables — c'est là que tombent les retours venus de l'intérieur d'un puits |
| 2 | sol | le TIN, et rien d'autre |
| 3, 4, 5 | végétation basse (0-50 cm), moyenne (50 cm-1,50 m), haute (+1,50 m) | échos ; n'expliquent jamais un trou |
| 6 | bâtiment | masquante |
| 9 | eau | masquante |
| 17 | tablier de pont | masquante |
| 64 | sursol pérenne | masquante |
| 66 | points virtuels | **jetée d'office** |
| 67 | divers - bâtis | rend un trou douteux, ne l'explique pas |

Trois décisions méritent leur justification.

**Les points virtuels (66) sont fabriqués par l'IGN** : points de rupture de
pente saisis sous les ponts, et grille de 50 cm sur les cours d'eau de la
BD TOPO larges de plus de 5 m, dont l'altitude est interpolée depuis les points
sol des berges. Les laisser passer, c'est accepter un fond de puits inventé ou
une vasque transformée en plateau parfaitement plat. Le descriptif impose que
leur écho, leur intensité et leur temps GPS soient **tous à zéro** : aucune
mesure réelle n'a ces valeurs à la fois, ce qui permet de les reconnaître même
quand leur classe ment. Le critère n'est appliqué que si le nombre d'échos est
renseigné : beaucoup de fichiers laissent l'intensité et le GPS vides, et tout
le nuage passerait alors pour virtuel.

**Les classes masquantes remplacent la BD Topo.** Un toit, un plan d'eau, un
tablier ou un pylône laissent chacun un trou de semis très convaincant : rond,
lèvre franche. On compte les classes des échos tombés dans le trou ; au-delà de
la moitié, le trou est typé par sa cause. L'avantage sur une couche extérieure
est double : rien à tenir à jour, et le terrain tel qu'il était au moment du
vol plutôt qu'un millésime de base de données.

**La classe 67 n'est pas masquante.** Elle contient des points bâtis « avec un
degré de certitude inférieur », mais la spécification y range aussi
explicitement les **rochers et les zones de ruptures de pente** — un lapiaz. En
faire une classe masquante reviendrait à effacer le karst au motif qu'il
ressemble à une cabane.

À retenir aussi, parce que aucun critère de forme ne le corrigera : la classe
« sol » contient l'herbe, les dépôts agricoles, les tas de terre, les carrières
et les zones de travaux. Une cuvette de chantier a exactement la signature
d'une doline.

### 3. Résolution utile, mesurée et non choisie

L'espacement local est pris sur le TIN, par un **quantile bas** des distances
aux voisins. Le quantile n'est pas un détail : un point posé sur la lèvre d'un
trou a la moitié de ses voisins de l'autre côté du trou, donc loin. Sa médiane
est tirée vers le haut par le trou lui-même, le seuil de détection monte juste
là où il ne faut pas, et le trou se cache tout seul.

La densité en est déduite du côté pauvre du semis, puis la résolution
conseillée vaut `√(2/densité)` — deux points par cellule, en dessous de quoi un
MNT est troué et bruité. À 10 pts/m² cela donne 45 cm, à 1 pt/m² 1,40 m.

### 4. Trous du semis

Le critère de base : un triangle dont le rayon circonscrit dépasse 1,5 fois
l'espacement local de ses sommets, à l'intérieur du maillage — un triangle du
pourtour enjambe le vide extérieur au semis, pas un vide du terrain.

Deux raffinements font tout le travail.

**Écarter les triangles en lame de couteau.** Delaunay fabrique partout des
triangles de trois points presque alignés, dont le cercle circonscrit est
énorme alors qu'il n'y a aucun vide. Leur centre circonscrit tombe hors du
triangle, et c'est ce qui les distingue d'un triangle qui enjambe vraiment une
ouverture. Sur un semis régulier, ce seul filtre supprime la totalité des faux
trous.

**Étendre par hystérésis.** Les triangles du bord du trou sont à cheval sur la
lèvre et passent sous le seuil : sans extension, une ouverture d'un mètre sort
en miettes dont aucune n'a la surface d'un vide. Les triangles au-dessus du
seuil servent donc de graines, puis on avance de proche en proche sur tous ceux
qui dépassent 90 % du seuil.

### 5. Un recentrage qui n'est pas cosmétique

Les coordonnées sont recentrées avant d'être triangulées. En Lambert-93, un
semis à 30 cm vit autour de 6 500 000 m, soit une précision relative de
5·10⁻⁸ — à la limite de ce qu'un double peut tenir. Sans recentrage, Qhull rend
une triangulation dégénérée **sans rien signaler** : les voisinages deviennent
faux, l'espacement local se fige à une valeur unique, et plus aucun trou n'est
détecté. Le symptôme est discret, la cause ne l'est pas ; un test rejoue la
scène aux coordonnées réelles d'une dalle IGN en Savoie.

### 6. Coût

Un million de points : 12 secondes et 800 Mo, dont 7 secondes de triangulation
(mesure de la version 1.5).

Chercher dans quel triangle tombe chaque écho était le plus lent quand les
points arrivent en vrac : `find_simplex` repart du point précédent et traverse
le bloc à chaque fois. Les points sont maintenant rangés par cellules de 2 m
avant la recherche. Sur 768 000 points en ordre aléatoire, elle passe de 69 à
1 seconde, pour le même résultat.

Le MNT fin est écrit bloc par bloc, dans une grille unique.
Une dalle d'un km² en porte une dizaine de millions, d'où les blocs de 250 m.

## Première mesure sur des entrées connues

Même massif, une fenêtre de 350 × 500 m,
dalle LiDAR HD de 52 points par m², en lapiaz, falaises et forêt. Vérité terrain :
10 entrées relevées au GPS. « Hasard » est la part de points tirés au sort entre 40
et 120 m des entrées qui tomberaient aussi près d'un candidat.

| Sortie | Candidats | Entrées à moins de 5 m | Hasard |
| --- | --- | --- | --- |
| **Minima sous la maille, creux ≥ 0,5 m** | 1 216 | 5 sur 10 | 4 % |
| Minima, tous | 1 860 | 7 sur 10 | 12 % |
| Trous `vide_profond` ≥ 2 m² | 1 188 | 5 sur 10 | 28 % |
| Trous `trou_irregulier` | 4 240 | 9 sur 10 | 74 % |
| Trous `vide_net` | 16 | 0 sur 10 | 1 % |

Dans ce terrain, **les minima sont la sortie à regarder**. Les trous du semis sont
partout : la falaise et les blocs cachent le sol au laser autant qu'un puits.
`vide_net`, présenté plus haut comme un bon indice, n'a trouvé aucune des entrées.

Dix points, un seul secteur : c'est un premier repère, pas une calibration. Il
faudrait un secteur prospecté à fond, où l'on sait aussi où il n'y a **rien**.
