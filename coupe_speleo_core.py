# -*- coding: utf-8 -*-
"""
SpeleoTools — coupes de cavité : cœur de calcul.

Module sans dépendance QGIS (Python pur, numpy facultatif), donc testable
seul : voir `tests/test_coupe_speleo_core.py`.

Il répond à une question simple à poser et moins simple à traiter : mettre le
**profil du terrain au-dessus de la coupe d'une cavité**, dans QGIS. Therion
ne sait pas le faire — son manuel est net, le modèle numérique de terrain
n'est utilisable que dans le modèle 3D, jamais dans un dessin de coupe.

Deux coupes, deux statuts géométriques
--------------------------------------

**La coupe projetée** est une vraie projection. Therion la calcule ainsi
(`thdb2d.cxx`), `a` étant une **direction de visée** :

    x = cos(a)·(X − X_min) − sin(a)·(Y − Y_max)
    y =         Z − Z_max
    profondeur = sin(a)·(X − X_min) + cos(a)·(Y − Y_max)

L'origine n'est donc pas une station : c'est le coin nord-ouest de l'emprise
des données, et le zéro des altitudes est la station la plus haute. C'est
reproduit ici par `elevation_therion`, pour pouvoir se caler sur un dessin
existant ; mais nos propres coupes prennent leur abscisse le long de la trace
dessinée dans QGIS, ce qui autorise une **trace brisée** — plusieurs segments
qui suivent la direction générale du réseau — là où Therion n'offre qu'un
plan unique.

**La coupe développée** n'est pas une projection du tout. Son abscisse
s'accumule visée après visée (`thdb1d.cxx`) :

    cxx += sens · hypot(dx, dy) · ratio

soit une somme de **longueurs horizontales de visées**, signée par le sens de
déroulement, avec les antennes à zéro et un ratio qui n'affecte que
l'horizontale. C'est une longueur de ruban déroulé : elle n'a aucune
signification géographique, et il n'existe donc pas de « ligne de terrain » à
projeter au-dessus.

En revanche chaque station garde ses vraies coordonnées. Le profil du terrain
au-dessus d'une coupe développée, c'est donc **l'altitude du sol à l'aplomb de
chaque station**, portée en regard de son abscisse développée : non pas une
approximation du relief, mais l'épaisseur de roche au-dessus de la galerie,
point par point. Comme deux stations successives peuvent partir dans des
directions opposées, on rend une **bande** (minimum, médiane, maximum du MNT
dans un rayon donné) plutôt qu'une courbe : là où la bande est fine le profil
veut dire quelque chose, là où elle est large il annonce lui-même qu'il ne
faut pas lire l'épaisseur au mètre près.

Conventions
-----------
* Les coordonnées des stations sont en mètres dans un CRS projeté.
* Les abscisses développées sont en mètres de ruban, origine à la station de
  départ ; les altitudes restent les altitudes réelles, jamais décalées.
* Rien n'est deviné en silence : le choix de la station de départ, les
  duplications de stations et les ruptures de parcours sont rendus à
  l'appelant pour qu'il puisse les tracer et les expliquer.
"""

import math
import re


# ═══════════════════════════════════════════════════════════════════════
#   1) VOCABULAIRE DE THERION
# ═══════════════════════════════════════════════════════════════════════
#
# Codes de l'export SQL (`export database -fmt sql`), relevés dans
# `thexpdb.cxx`. Ce sont les seuls drapeaux que l'export transporte : les
# directives `extend` n'y figurent pas, pas plus que dans un export
# vectoriel. Le déroulement calculé ici est donc le nôtre, pas celui de
# Therion ; les sens imposés se règlent dans QGIS, visée par visée.

DRAPEAUX_STATION = {
    "ent": "entrée",
    "con": "continuation",
    "fix": "point fixe",
    "spr": "source",
    "sin": "perte",
    "dol": "doline",
    "dig": "désobstruction",
    "air": "courant d'air",
    "ove": "surplomb",
    "arc": "arche",
}

DRAPEAUX_VISEE = {
    "srf": "surface",
    "dpl": "doublon",
    "apx": "approximative",
    "spl": "antenne",
    "art": "artificielle",
}

#: Visées qui ne déroulent rien : une antenne ne fait pas avancer le ruban.
VISEES_SANS_AVANCE = ("spl",)

#: Visées écartées du dessin par défaut : elles ne décrivent pas la galerie.
VISEES_ECARTEES = ("srf", "spl")


def libelle_station(code):
    return DRAPEAUX_STATION.get(code, code)


def libelle_visee(code):
    return DRAPEAUX_VISEE.get(code, code)


# ═══════════════════════════════════════════════════════════════════════
#   2) LECTURE DE L'EXPORT SQL
# ═══════════════════════════════════════════════════════════════════════

_DEBUT_INSERT = re.compile(r"insert\s+into\s+(\w+)\s+values\s*\(",
                           re.IGNORECASE)


def _instructions(texte):
    """Rend les couples `(table, contenu des parenthèses)` d'un export SQL.

    Un simple `split(';')` ou une expression régulière gloutonne ne suffisent
    pas : un nom de station peut contenir une parenthèse ou un point-virgule,
    et Therion écrit tout l'export sur une ligne par enregistrement. On
    avance donc caractère par caractère en suivant les apostrophes et la
    profondeur de parenthèses.
    """
    for debut in _DEBUT_INSERT.finditer(texte):
        table = debut.group(1)
        i = debut.end()
        profondeur = 1
        dans_chaine = False
        morceaux = []
        while i < len(texte) and profondeur > 0:
            c = texte[i]
            if dans_chaine:
                if c == "'":
                    if i + 1 < len(texte) and texte[i + 1] == "'":
                        morceaux.append("''")
                        i += 2
                        continue
                    dans_chaine = False
            elif c == "'":
                dans_chaine = True
            elif c == "(":
                profondeur += 1
            elif c == ")":
                profondeur -= 1
                if profondeur == 0:
                    break
            morceaux.append(c)
            i += 1
        if profondeur == 0:
            yield table, "".join(morceaux)


def _valeurs(texte):
    """Découpe la liste de valeurs d'un `insert`, apostrophes comprises.

    Therion échappe les apostrophes en les doublant (`thdecode_sql`) et écrit
    `NULL` pour une chaîne vide : il faut donc un vrai découpage, pas un
    `split(',')` qui couperait au milieu d'un nom de station.
    """
    sortie = []
    courant = []
    dans_chaine = False
    i = 0
    while i < len(texte):
        c = texte[i]
        if dans_chaine:
            if c == "'":
                if i + 1 < len(texte) and texte[i + 1] == "'":
                    courant.append("'")
                    i += 2
                    continue
                dans_chaine = False
            else:
                courant.append(c)
        elif c == "'":
            dans_chaine = True
            courant.append("\0")          # marque : c'est une chaîne
        elif c == ",":
            sortie.append("".join(courant).strip())
            courant = []
        else:
            courant.append(c)
        i += 1
    sortie.append("".join(courant).strip())

    valeurs = []
    for brut in sortie:
        if brut.startswith("\0"):
            valeurs.append(brut[1:])
        elif brut.upper() == "NULL":
            valeurs.append(None)
        else:
            try:
                valeurs.append(float(brut) if ("." in brut or "e" in brut.lower())
                               else int(brut))
            except ValueError:
                valeurs.append(brut)
    return valeurs


def lire_sql(texte):
    """Construit un réseau depuis l'export SQL de Therion.

    Ne lit que ce qui sert à la coupe : STATION, STATION_FLAG, SHOT et
    SHOT_FLAG. Les tables de personnes, de séances et de scraps sont ignorées
    sans bruit.
    """
    stations = {}
    visees = []
    par_id = {}
    for table, corps in _instructions(texte):
        table = table.upper()
        v = _valeurs(corps)
        if table == "STATION" and len(v) >= 6:
            stations[int(v[0])] = dict(
                id=int(v[0]), nom=v[1] or "", releve=v[2],
                x=float(v[3]), y=float(v[4]), z=float(v[5]), drapeaux=set())
        elif table == "STATION_FLAG" and len(v) >= 2:
            st = stations.get(int(v[0]))
            if st is not None:
                st["drapeaux"].add(str(v[1]))
        elif table == "SHOT" and len(v) >= 4:
            idv = int(v[0])
            par_id[idv] = len(visees)
            visees.append(dict(
                id=idv, de=int(v[1]), vers=int(v[2]),
                longueur=float(v[4]) if len(v) > 4 and v[4] is not None else None,
                azimut=float(v[5]) if len(v) > 5 and v[5] is not None else None,
                pente=float(v[6]) if len(v) > 6 and v[6] is not None else None,
                drapeaux=set()))
        elif table == "SHOT_FLAG" and len(v) >= 2:
            rang = par_id.get(int(v[0]))
            if rang is not None:
                visees[rang]["drapeaux"].add(str(v[1]))
    return reseau(stations, visees)


def reseau(stations, visees):
    """Assemble la structure de travail et son index par nom."""
    return dict(stations=stations, visees=visees,
                noms={st["nom"]: i for i, st in stations.items() if st["nom"]})


def reseau_depuis_visees(lignes):
    """Construit un réseau depuis une liste de visées géométriques.

    C'est la porte d'entrée pour un export vectoriel (GPKG, shapefile) : une
    ligne par visée, sous la forme
    `(nom_de, (x, y, z), nom_vers, (x, y, z), drapeaux)`, le dernier terme
    étant facultatif. Les stations sont créées à la volée ; une station vue
    deux fois avec des coordonnées différentes garde la première, et l'écart
    est signalé dans `incoherences`.
    """
    stations = {}
    noms = {}
    visees = []
    incoherences = []

    def enregistrer(nom, xyz):
        if nom in noms:
            st = stations[noms[nom]]
            if max(abs(st["x"] - xyz[0]), abs(st["y"] - xyz[1]),
                   abs(st["z"] - xyz[2])) > 0.01:
                incoherences.append(nom)
            return noms[nom]
        idv = len(stations) + 1
        stations[idv] = dict(id=idv, nom=nom, releve=None, x=float(xyz[0]),
                             y=float(xyz[1]), z=float(xyz[2]), drapeaux=set())
        noms[nom] = idv
        return idv

    for ligne in lignes:
        nom_de, xyz_de, nom_vers, xyz_vers = ligne[:4]
        drapeaux = set(ligne[4]) if len(ligne) > 4 and ligne[4] else set()
        a = enregistrer(nom_de, xyz_de)
        b = enregistrer(nom_vers, xyz_vers)
        visees.append(dict(id=len(visees) + 1, de=a, vers=b, longueur=None,
                           azimut=None, pente=None, drapeaux=drapeaux))
    r = reseau(stations, visees)
    r["incoherences"] = incoherences
    return r


def marquer_stations(r, noms_drapeaux):
    """Ajoute des drapeaux aux stations par leur nom (`{"P1": {"ent"}}`).

    Utile quand la topologie vient d'un export vectoriel, qui ne transporte
    pas les drapeaux : sans entrée déclarée, le choix de la station de départ
    perd son meilleur critère.
    """
    for nom, drapeaux in noms_drapeaux.items():
        idv = r["noms"].get(nom)
        if idv is not None:
            r["stations"][idv]["drapeaux"].update(drapeaux)
    return r


# ═══════════════════════════════════════════════════════════════════════
#   3) GRAPHE
# ═══════════════════════════════════════════════════════════════════════

def adjacence(r, ecarter=VISEES_ECARTEES):
    """Listes d'adjacence : `{station: [(rang_visee, autre_station), ...]}`.

    Les visées de surface et les antennes sont écartées par défaut : elles ne
    décrivent pas la galerie et fausseraient aussi bien le déroulement que le
    comptage des culs-de-sac.
    """
    voisins = {i: [] for i in r["stations"]}
    for rang, v in enumerate(r["visees"]):
        if ecarter and (set(v["drapeaux"]) & set(ecarter)):
            continue
        if v["de"] not in voisins or v["vers"] not in voisins:
            continue
        voisins[v["de"]].append((rang, v["vers"]))
        voisins[v["vers"]].append((rang, v["de"]))
    return voisins


def longueur_horizontale(r, visee):
    """Longueur horizontale d'une visée, calculée sur les coordonnées.

    C'est bien `hypot(dx, dy)` et non la longueur de ruban : Therion déroule
    la projection horizontale de la visée, en gardant la composante verticale
    intacte.
    """
    a = r["stations"][visee["de"]]
    b = r["stations"][visee["vers"]]
    return math.hypot(b["x"] - a["x"], b["y"] - a["y"])


def station_depart(r, impose=None, voisins=None):
    """Choisit la station de départ, comme Therion et pour les mêmes raisons.

    Therion applique une cascade de priorités (`thdb1d.cxx`) et, à égalité,
    retient **la station la plus haute** :

    1. une visée ou une station marquée `extend start` — ici, `impose` ;
    2. une station d'**entrée** (drapeau `ent`) ;
    3. un cul-de-sac (une seule visée) ;
    4. n'importe quelle station.

    Rend `(id, raison)`, pour que l'interface puisse dire pourquoi elle a
    commencé là plutôt qu'ailleurs.
    """
    if impose is not None:
        idv = r["noms"].get(impose, impose)
        if idv in r["stations"]:
            return idv, "station imposée"
    if voisins is None:
        voisins = adjacence(r)
    candidats = [i for i in r["stations"] if voisins.get(i)]
    if not candidats:
        return None, "réseau vide"
    entrees = [i for i in candidats if "ent" in r["stations"][i]["drapeaux"]]
    if entrees:
        return max(entrees, key=lambda i: r["stations"][i]["z"]), "entrée"
    impasses = [i for i in candidats if len(voisins[i]) == 1]
    if impasses:
        return (max(impasses, key=lambda i: r["stations"][i]["z"]),
                "cul-de-sac le plus haut")
    return (max(candidats, key=lambda i: r["stations"][i]["z"]),
            "station la plus haute")


def _longueur_derriere(r, voisins, depart, par, vues):
    """Longueur de galerie atteignable en partant par une visée donnée.

    Sert à décider, à une jonction, quelle branche prolonge le dessin : la
    plus longue continue tout droit, les autres repartent en nouvelles
    branches. Therion, lui, prend la première rattachée au départ, ce qui
    donne souvent une galerie principale hachée en morceaux.
    """
    pile = [(par, depart)]
    deja = set(vues)
    deja.add(par)
    total = 0.0
    while pile:
        rang, station = pile.pop()
        v = r["visees"][rang]
        total += longueur_horizontale(r, v)
        suivant = v["vers"] if v["de"] == station else v["de"]
        for rang2, autre in voisins.get(suivant, ()):
            if rang2 not in deja:
                deja.add(rang2)
                pile.append((rang2, suivant))
    return total


# ═══════════════════════════════════════════════════════════════════════
#   4) COUPE DÉVELOPPÉE
# ═══════════════════════════════════════════════════════════════════════

def abscisse_developpee(r, depart=None, sens_initial=1, sens=None,
                        ratios=None, ignorer=(), ecarter=VISEES_ECARTEES):
    """Déroule le réseau et rend les positions de chaque station.

    `sens` et `ratios` sont des dictionnaires indexés par rang de visée, qui
    jouent le rôle des directives `extend` de Therion — lesquelles ne passent
    ni par l'export SQL ni par un export vectoriel, et doivent donc être
    saisies dans QGIS : `sens[rang]` vaut `"droite"`, `"gauche"`, `"inverse"`
    ou `"vertical"`, `ratios[rang]` un facteur appliqué à la seule composante
    horizontale (0 revient à `vertical`, 2 étire du double).

    Le sens se **propage** : comme chez Therion, une directive vaut pour la
    visée concernée puis pour toutes celles qui suivent sur la même branche.

    Rend un dictionnaire :

    * `instances` : une entrée par passage sur une station, avec son abscisse
      `x`, son altitude `z`, ses coordonnées réelles et son brin. Une station
      de jonction ou de boucle apparaît **plusieurs fois**, exactement comme
      dans un dessin Therion ;
    * `segments` : les visées tracées, par couple d'instances ;
    * `brins` : les listes ordonnées d'instances, un brin par parcours
      continu — c'est l'unité de tracé du profil de terrain ;
    * `ruptures` : les couples d'instances qui sont la même station, à relier
      par un trait de liaison ;
    * `depart` et `raison_depart`.
    """
    voisins = adjacence(r, ecarter=ecarter)
    sens = dict(sens or {})
    ratios = dict(ratios or {})
    ignorer = set(ignorer)
    idv, raison = station_depart(r, depart, voisins)
    resultat = dict(instances=[], segments=[], brins=[], ruptures=[],
                    depart=idv, raison_depart=raison)
    if idv is None:
        return resultat

    def ajouter_instance(station, x, brin):
        st = r["stations"][station]
        resultat["instances"].append(dict(
            rang=len(resultat["instances"]), station=station, nom=st["nom"],
            x=float(x), z=st["z"], X=st["x"], Y=st["y"], brin=brin,
            drapeaux=set(st["drapeaux"])))
        return len(resultat["instances"]) - 1

    premieres = {}                      # station -> première instance
    vues = set(ignorer)                 # visées déjà tracées
    brin_courant = 0
    depart_instance = ajouter_instance(idv, 0.0, brin_courant)
    premieres[idv] = depart_instance
    resultat["brins"].append([depart_instance])
    # pile de reprises : (instance, station, sens hérité, ratio hérité)
    pile = [(depart_instance, idv, sens_initial, 1.0, brin_courant)]

    while pile:
        instance, station, sens_herite, ratio_herite, brin = pile.pop()
        courant = instance
        x = resultat["instances"][courant]["x"]
        s = sens_herite
        ratio = ratio_herite
        while True:
            candidats = [(rang, autre) for rang, autre in voisins[station]
                         if rang not in vues]
            if not candidats:
                break
            if len(candidats) > 1:
                candidats.sort(
                    key=lambda c: -_longueur_derriere(r, voisins, station,
                                                      c[0], vues))
            rang, autre = candidats[0]
            # les autres branches repartiront de cette instance
            for rang2, autre2 in candidats[1:]:
                brin_courant += 1
                pile.append((courant, station, s, ratio, brin_courant))
                break                   # une seule reprise suffit : la boucle
                                        # rejouera les visées restantes
            v = r["visees"][rang]
            vues.add(rang)
            consigne = sens.get(rang)
            if consigne == "droite":
                s = 1
            elif consigne == "gauche":
                s = -1
            elif consigne == "inverse":
                s = -s
            elif consigne == "vertical":
                s = 0
            if rang in ratios:
                ratio = float(ratios[rang])
            avance = 0.0
            if not (set(v["drapeaux"]) & set(VISEES_SANS_AVANCE)):
                avance = s * longueur_horizontale(r, v) * ratio
            x = x + avance
            nouvelle = ajouter_instance(autre, x, brin)
            if autre in premieres:
                resultat["ruptures"].append(
                    dict(station=autre, nom=r["stations"][autre]["nom"],
                         instances=(premieres[autre], nouvelle)))
            else:
                premieres[autre] = nouvelle
            resultat["segments"].append(dict(
                visee=rang, de=courant, vers=nouvelle, brin=brin,
                drapeaux=set(v["drapeaux"])))
            while len(resultat["brins"]) <= brin:
                resultat["brins"].append([])
            if not resultat["brins"][brin]:
                resultat["brins"][brin].append(courant)
            resultat["brins"][brin].append(nouvelle)
            courant, station = nouvelle, autre
    return resultat


def etendue(resultat):
    """(x_min, x_max, z_min, z_max) du dessin développé."""
    if not resultat["instances"]:
        return (0.0, 0.0, 0.0, 0.0)
    xs = [i["x"] for i in resultat["instances"]]
    zs = [i["z"] for i in resultat["instances"]]
    return (min(xs), max(xs), min(zs), max(zs))


# ═══════════════════════════════════════════════════════════════════════
#   5) PROFIL DE TERRAIN EN BANDE
# ═══════════════════════════════════════════════════════════════════════

def couronne(x, y, rayon, n=8):
    """Points d'échantillonnage autour d'une station : le centre et un cercle."""
    points = [(x, y)]
    if rayon > 0 and n > 0:
        for k in range(n):
            a = 2.0 * math.pi * k / n
            points.append((x + rayon * math.cos(a), y + rayon * math.sin(a)))
    return points


def profil_bande(resultat, altitude, rayon=10.0, n=8):
    """Profil du terrain au-dessus de la coupe développée, en bande.

    `altitude(x, y)` est fourni par l'appelant : il rend l'altitude du MNT, ou
    None hors emprise. Pour chaque instance de station, on échantillonne le
    centre et une couronne de rayon `rayon`, puis on rend le minimum, la
    médiane et le maximum.

    Rend une liste de brins, chacun étant une liste de points
    `(x, z_min, z_median, z_max, z_galerie)`. Le découpage par brin est
    essentiel : aux jonctions et aux boucles, le sol saute d'une branche à
    l'autre, et tracer une polyligne continue par-dessus serait un mensonge
    graphique.
    """
    brins = []
    for instances in resultat["brins"]:
        points = []
        for rang in instances:
            inst = resultat["instances"][rang]
            valeurs = [altitude(px, py) for px, py
                       in couronne(inst["X"], inst["Y"], rayon, n)]
            valeurs = [v for v in valeurs if v is not None
                       and v == v]           # NaN exclus
            if not valeurs:
                continue
            valeurs.sort()
            milieu = len(valeurs) // 2
            mediane = (valeurs[milieu] if len(valeurs) % 2
                       else 0.5 * (valeurs[milieu - 1] + valeurs[milieu]))
            points.append((inst["x"], valeurs[0], mediane, valeurs[-1],
                           inst["z"]))
        if points:
            brins.append(points)
    return brins


def epaisseurs(brins_profil):
    """Épaisseur de roche au-dessus de la galerie, par brin.

    Rend, pour chaque brin, la liste `(x, epaisseur_mediane, epaisseur_min)`.
    L'épaisseur minimale est calculée avec le **plus bas** point du terrain
    alentour : c'est la valeur à retenir quand on cherche où la voûte est la
    plus mince, par exemple pour une désobstruction par le haut.
    """
    sortie = []
    for points in brins_profil:
        sortie.append([(x, zmed - zg, zmin - zg)
                       for x, zmin, zmed, zmax, zg in points])
    return sortie


def largeur_bande(brins_profil):
    """Amplitude du relief autour de chaque station, par brin.

    C'est l'indicateur de confiance du profil : une bande fine signifie que le
    terrain est régulier autour de la galerie et que l'épaisseur se lit ; une
    bande large signifie que la galerie passe sous un versant raide et que le
    profil ne dit rien de précis.
    """
    return [[(x, zmax - zmin) for x, zmin, zmed, zmax, zg in points]
            for points in brins_profil]


# ═══════════════════════════════════════════════════════════════════════
#   6) COUPE PROJETÉE
# ═══════════════════════════════════════════════════════════════════════

def elevation_therion(points, azimut, origine=None):
    """Reproduit exactement la projection `elevation` de Therion.

    `points` est une liste de `(X, Y, Z)`, `azimut` la **direction de visée**
    en degrés — le manuel dit « view direction » — et `origine` le couple
    `(X_min, Y_max)` à utiliser ; par défaut, celui de l'emprise des points,
    comme le fait Therion.

    Rend `[(x, y, profondeur)]`, avec `y = Z − Z_max` : dans un dessin
    Therion, la station la plus haute est à zéro et tout le reste est négatif.
    Utile seulement pour se caler sur un dessin existant — nos coupes prennent
    une origine sur la trace et gardent les altitudes réelles.
    """
    if not points:
        return []
    a = math.radians(azimut)
    sina, cosa = math.sin(a), math.cos(a)
    if origine is None:
        origine = (min(p[0] for p in points), max(p[1] for p in points))
    x0, y0 = origine
    z0 = max(p[2] for p in points)
    sortie = []
    for X, Y, Z in points:
        dx, dy = X - x0, Y - y0
        sortie.append((cosa * dx - sina * dy, Z - z0, sina * dx + cosa * dy))
    return sortie


def azimut_de_droite(azimut_visee):
    """Azimut de la droite du dessin pour une direction de visée donnée.

    À `[elevation 0]` on regarde vers le nord, l'observateur est au sud et
    l'est est à droite : la droite du dessin est toujours à azimut + 90°.
    """
    return (float(azimut_visee) + 90.0) % 360.0
