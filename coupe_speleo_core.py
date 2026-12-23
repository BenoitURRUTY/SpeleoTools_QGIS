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

import heapq
import math
import re


# ═══════════════════════════════════════════════════════════════════════
#   1) VOCABULAIRE DE THERION
# ═══════════════════════════════════════════════════════════════════════
#
# Codes de l'export SQL (`export database -fmt sql`), relevés dans
# `thexpdb.cxx`. Ce sont les seuls drapeaux que l'export transporte : les
# directives `extend` n'y figurent pas, pas plus que dans un export
# 3D. Le déroulement calculé ici est donc le nôtre ; pour retrouver celui de
# Therion, on part de sa coupe développée (`coupe_depuis_therion`).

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
    branches. Therion, lui, suit l'ordre des visées dans les données.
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

def composantes(r, voisins=None):
    """Ensembles de stations reliées entre elles, du plus long au plus court.

    Un export peut contenir plusieurs morceaux de réseau sans visée commune :
    cavités voisines, ou sous-topographies qu'aucun `equate` ne relie. Les
    stations sans visée utile ne comptent pas.
    """
    if voisins is None:
        voisins = adjacence(r)
    vues = set()
    sortie = []
    for depart in r["stations"]:
        if depart in vues or not voisins.get(depart):
            continue
        ensemble, pile, longueur = {depart}, [depart], 0.0
        while pile:
            i = pile.pop()
            for rang, j in voisins[i]:
                longueur += 0.5 * longueur_horizontale(r, r["visees"][rang])
                if j not in ensemble:
                    ensemble.add(j)
                    pile.append(j)
        vues |= ensemble
        sortie.append((longueur, len(ensemble), ensemble))
    sortie.sort(key=lambda c: (-c[0], -c[1]))
    return [c[2] for c in sortie]


def _resultat_vide(depart=None, raison=""):
    return dict(instances=[], segments=[], brins=[], ruptures=[],
                depart=depart, raison_depart=raison, morceaux=[])


def _ajouter_instance(r, resultat, station, x, brin):
    st = r["stations"][station]
    resultat["instances"].append(dict(
        rang=len(resultat["instances"]), station=station, nom=st["nom"],
        x=float(x), z=st["z"], X=st["x"], Y=st["y"], brin=brin,
        drapeaux=set(st["drapeaux"])))
    return len(resultat["instances"]) - 1


def abscisse_developpee(r, depart=None, sens_initial=1, sens=None,
                        ratios=None, sens_stations=None, ratios_stations=None,
                        ignorer=(), ecarter=VISEES_ECARTEES):
    """Déroule le réseau et rend les positions de chaque station.

    Les directives `extend` de Therion ne passent ni par l'export SQL ni par
    l'export 3D : pour une coupe qui les respecte, il faut partir de sa propre
    coupe développée (voir `coupe_depuis_therion`). Les réglages ci-dessous
    ont la même portée que chez lui, vérifiée avec Therion 6.2.0 :

    * `sens[rang]` et `ratios[rang]`, indexés par **visée**, ne valent que
      pour cette visée (`extend left 2 3`) ;
    * `sens_stations[nom]` et `ratios_stations[nom]`, indexés par **station**,
      valent pour la visée qui y arrive et pour toutes celles qui suivent sur
      la même branche (`extend left 3`).

    Un sens vaut `"droite"`, `"gauche"`, `"inverse"` ou `"vertical"` ; un
    ratio multiplie la seule composante horizontale.

    Quand le réseau est en plusieurs morceaux, chacun est déroulé depuis son
    propre départ et rangé à droite du précédent : aucun ne disparaît.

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
    * `morceaux` : un `(départ, raison, nombre de stations)` par morceau ;
    * `depart` et `raison_depart`, ceux du premier morceau.
    """
    voisins = adjacence(r, ecarter=ecarter)
    idv, raison = station_depart(r, depart, voisins)
    resultat = _resultat_vide(idv, raison)
    if idv is None:
        return resultat
    groupes = composantes(r, voisins)
    groupes.sort(key=lambda g: idv not in g)        # celui du départ d'abord
    reglages = dict(sens=dict(sens or {}), ratios=dict(ratios or {}),
                    sens_stations=dict(sens_stations or {}),
                    ratios_stations=dict(ratios_stations or {}))
    vues = set(ignorer)
    for groupe in groupes:
        if idv in groupe:
            debut, mot = idv, raison
        else:
            sous = dict(r, stations={i: r["stations"][i] for i in groupe})
            debut, mot = station_depart(sous, None, voisins)
        premier = len(resultat["instances"])
        _derouler(r, voisins, debut, sens_initial, reglages, vues, resultat)
        if premier:
            avant = [i["x"] for i in resultat["instances"][:premier]]
            nouveaux = resultat["instances"][premier:]
            ecart = max(10.0, 0.05 * (max(avant) - min(avant)))
            decalage = (max(avant) + ecart
                        - min(i["x"] for i in nouveaux))
            for i in nouveaux:
                i["x"] += decalage
        resultat["morceaux"].append(
            (r["stations"][debut]["nom"], mot, len(groupe)))
    return resultat


def _derouler(r, voisins, idv, sens_initial, reglages, vues, resultat):
    """Déroule un morceau connexe à la suite de `resultat`."""
    premieres = {}                      # station -> première instance
    brin_courant = len(resultat["brins"])
    depart_instance = _ajouter_instance(r, resultat, idv, 0.0, brin_courant)
    premieres[idv] = depart_instance
    resultat["brins"].append([depart_instance])
    # pile de reprises : (instance, station, sens hérité, ratio hérité)
    pile = [(depart_instance, idv, sens_initial, 1.0, brin_courant)]

    def tourner(consigne, courant):
        return {"droite": 1, "gauche": -1, "inverse": -courant,
                "vertical": 0}.get(consigne, courant)

    while pile:
        instance, station, s, ratio, brin = pile.pop()
        courant = instance
        x = resultat["instances"][courant]["x"]
        while True:
            candidats = [(rang, autre) for rang, autre in voisins[station]
                         if rang not in vues]
            if not candidats:
                break
            if len(candidats) > 1:
                candidats.sort(
                    key=lambda c: -_longueur_derriere(r, voisins, station,
                                                      c[0], vues))
                # une seule reprise suffit : la boucle rejouera les visées
                # restantes depuis cette même instance
                brin_courant += 1
                pile.append((courant, station, s, ratio, brin_courant))
            rang, autre = candidats[0]
            v = r["visees"][rang]
            vues.add(rang)
            # consigne de station : elle reste acquise pour la suite
            nom = r["stations"][autre]["nom"]
            if nom in reglages["sens_stations"]:
                s = tourner(reglages["sens_stations"][nom], s)
            if nom in reglages["ratios_stations"]:
                ratio = float(reglages["ratios_stations"][nom])
            # consigne de visée : elle ne vaut que pour elle
            s_ici = tourner(reglages["sens"].get(rang), s)
            ratio_ici = float(reglages["ratios"].get(rang, ratio))
            if not (set(v["drapeaux"]) & set(VISEES_SANS_AVANCE)):
                x += s_ici * longueur_horizontale(r, v) * ratio_ici
            nouvelle = _ajouter_instance(r, resultat, autre, x, brin)
            if autre in premieres:
                resultat["ruptures"].append(
                    dict(station=autre, nom=nom,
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


def nom_exporte(nom):
    """Le nom d'une station tel que Therion l'écrit dans un shapefile.

    Un nom qui ressemble à un nombre y est converti : `1.10` et `1.1` y
    deviennent tous deux `1.100000`, `01` devient `1`. Le fond XVI, lui, garde
    le nom d'origine. Pour les rapprocher, on compare les formes converties.
    """
    nom = str(nom).strip()
    if not re.match(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$", nom):
        return nom
    valeur = float(nom)
    if math.isinf(valeur):
        return nom
    return "%d" % valeur if valeur == int(valeur) else "%f" % valeur


def nom_abime(nom):
    """Vrai si ce nom porte la trace de la conversion : `1.100000`."""
    return bool(re.match(r"-?\d+\.\d{6}(@|$)", str(nom)))


def coupe_depuis_therion(r, segments, noms=None, tolerance=0.06):
    """Reprend les abscisses d'une coupe développée exportée par Therion.

    `segments` est la liste des traits `centerline` de `export map
    -projection extended -fmt esri`, sous la forme `((x, z), (x, z))` : x est
    l'abscisse de Therion, z l'**altitude réelle**. Tout ce qui a été réglé
    dans les `.th` — départ, `extend`, stations cachées — est donc déjà
    dedans. Il reste à savoir quelle station du réseau est à chaque bout, pour
    aller chercher le terrain à son aplomb.

    Ces traits ne portent pas de nom. On rapproche chacun d'une visée par les
    altitudes de ses deux bouts, puis par sa longueur horizontale. `noms`,
    facultatif, donne les stations du dessin `(nom, x, z)` et départage les
    visées jumelles.

    Rend la même structure qu'`abscisse_developpee`, plus `rapprochees`,
    `attendues` (nombre de visées du réseau) et `orphelins` (traits sans
    visée : liaisons et habillage mis à part, il ne devrait pas y en avoir).
    """
    resultat = _resultat_vide(None, "départ choisi par Therion")
    cle = lambda z: int(round(z / tolerance))                  # noqa: E731
    stations = r["stations"]
    par_altitudes = {}
    for rang, v in enumerate(r["visees"]):
        if v["de"] == v["vers"]:
            continue
        za, zb = cle(stations[v["de"]]["z"]), cle(stations[v["vers"]]["z"])
        par_altitudes.setdefault((za, zb), []).append((rang, False))
        if za != zb:
            par_altitudes.setdefault((zb, za), []).append((rang, True))
        else:
            par_altitudes[(za, zb)].append((rang, True))
    noms_en = {}
    for nom, x, z in noms or ():
        noms_en.setdefault((round(x, 2), round(z, 2)), set()).add(
            nom_exporte(nom))

    # Une station reliée par `equate` a plusieurs noms, et le dessin peut en
    # montrer un autre que celui retenu ici.
    courts = {i: {nom_exporte(str(n).split("@")[0])
                  for n in (st.get("alias") or [st["nom"]])}
              for i, st in stations.items()}

    vus = set()
    instances = {}
    aretes = []
    dessinees = set()
    orphelins = 0

    def instance(station, x):
        k = (station, round(x, 2))
        if k not in instances:
            instances[k] = _ajouter_instance(r, resultat, station, x, 0)
        return instances[k]

    for (xa, za), (xb, zb) in segments:
        bouts = ((round(xa, 3), round(za, 3)), (round(xb, 3), round(zb, 3)))
        if bouts in vus or bouts[::-1] in vus:
            continue                    # Therion écrit chaque visée deux fois
        vus.add(bouts)
        candidats = []
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                candidats += par_altitudes.get((cle(za) + i, cle(zb) + j), [])
        notes = []
        noms_a = noms_en.get((round(xa, 2), round(za, 2)), set())
        noms_b = noms_en.get((round(xb, 2), round(zb, 2)), set())
        for rang, retournee in set(candidats):
            v = r["visees"][rang]
            a, b = ((v["vers"], v["de"]) if retournee else (v["de"], v["vers"]))
            ecart_z = (abs(stations[a]["z"] - za) + abs(stations[b]["z"] - zb))
            if ecart_z > 2 * tolerance:
                continue
            if noms_a and not courts[a] & noms_a:
                continue
            if noms_b and not courts[b] & noms_b:
                continue
            ecart_l = abs(abs(xb - xa) - longueur_horizontale(r, v))
            notes.append((ecart_l > tolerance, rang in dessinees,
                          ecart_l, ecart_z, rang, a, b))
        if not notes:
            if abs(za - zb) > tolerance:
                orphelins += 1
            continue
        _l, _d, ecart_l, _z, rang, a, b = min(notes)
        if ecart_l > tolerance and abs(za - zb) <= tolerance and not (
                noms_a and noms_b and noms_a != noms_b):
            continue                    # trait de liaison d'une station à elle-même
        if set(r["visees"][rang]["drapeaux"]) & set(VISEES_ECARTEES):
            continue
        dessinees.add(rang)
        aretes.append((rang, instance(a, xa), instance(b, xb)))

    # ── brins : parcours continus, pour le profil du terrain ────────
    par_instance = {}
    for k, (_rang, i, j) in enumerate(aretes):
        par_instance.setdefault(i, []).append((k, j))
        par_instance.setdefault(j, []).append((k, i))
    faites = set()
    ordre = sorted(par_instance, key=lambda i: (len(par_instance[i]) != 1, i))
    for debut in ordre:
        while True:
            libres = [a for a in par_instance[debut] if a[0] not in faites]
            if not libres:
                break
            brin = len(resultat["brins"])
            chaine, ici = [debut], debut
            while libres:
                k, suivant = libres[0]
                faites.add(k)
                resultat["segments"].append(dict(
                    visee=aretes[k][0], de=ici, vers=suivant, brin=brin,
                    drapeaux=set(r["visees"][aretes[k][0]]["drapeaux"])))
                chaine.append(suivant)
                ici = suivant
                libres = [a for a in par_instance[ici] if a[0] not in faites]
            resultat["brins"].append(chaine)
            for i in chaine:
                resultat["instances"][i]["brin"] = brin
    premieres = {}
    for i in resultat["instances"]:
        if i["station"] in premieres:
            resultat["ruptures"].append(dict(
                station=i["station"], nom=i["nom"],
                instances=(premieres[i["station"]], i["rang"])))
        else:
            premieres[i["station"]] = i["rang"]
    # Therion pose son départ à x = 0 : c'est la station à montrer comme telle
    if resultat["instances"]:
        zeros = [i for i in resultat["instances"] if abs(i["x"]) < 0.01]
        entrees = [i for i in zeros if "ent" in i["drapeaux"]]
        resultat["depart"] = (entrees or zeros
                              or resultat["instances"])[0]["station"]
    resultat["rapprochees"] = len(dessinees)
    resultat["attendues"] = sum(
        1 for v in r["visees"]
        if v["de"] != v["vers"]         # visée nulle : rien à dessiner
        and not set(v["drapeaux"]) & set(VISEES_ECARTEES))
    resultat["orphelins"] = orphelins
    return resultat


def lire_xvi(texte):
    """Polygonale complète d'un fond XVI : `(segments, stations)` en mètres.

    Dès qu'une cavité a des scraps, la coupe que Therion exporte pour un SIG
    ne contient plus que les stations dessinées. Le fond de dessin XVI, lui,
    porte **toute** la polygonale, avec les mêmes `extend`.

    Le XVI compte en pixels (100 par pouce, à l'échelle du layout). Sa grille
    donne la conversion : `XVIgrids {1.0 m}` est le pas en mètres, et le
    troisième nombre de `XVIgrid` ce même pas en pixels. L'origine reste
    arbitraire : à l'appelant de la caler.
    """
    pas = re.search(r"set\s+XVIgrids\s+\{\s*([\d.]+)\s*m\s*\}", texte)
    grille = re.search(r"set\s+XVIgrid\s+\{([^}]*)\}", texte)
    if not pas or not grille or float(pas.group(1)) <= 0:
        raise ValueError("Ce fichier n'est pas un XVI de Therion, ou sa "
                         "grille est inférieure à 10 cm.")
    k = float(pas.group(1)) / float(grille.group(1).split()[2])

    def bloc(nom):
        m = re.search(r"set\s+%s\s+\{(.*?)\n\s*\}\s*(?:\nset|\Z)" % nom, texte,
                      re.S)
        return re.findall(r"\{([^{}]*)\}", m.group(1)) if m else []

    stations = []
    for ligne in bloc("XVIstations"):
        mots = ligne.split()
        if len(mots) >= 3:
            stations.append((mots[2], float(mots[0]) * k, float(mots[1]) * k))
    segments = []
    for ligne in bloc("XVIshots"):
        v = [float(n) for n in ligne.split()[:4]]
        if len(v) == 4:
            segments.append(((v[0] * k, v[1] * k), (v[2] * k, v[3] * k)))
    return segments, sorted(set(stations))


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


def trajets(resultat):
    """`(principal, autres)` : le tracé à lire d'abord, puis le reste.

    Une coupe développée pose les galeries les unes sur les autres. Le trajet
    principal suit une seule galerie, du départ jusqu'à la station la plus
    loin en abscisse ; c'est au-dessus de lui que le terrain se lit sans
    croisement. Un morceau sans lien avec le départ ne rejoint le principal
    que s'il est dessiné à côté, pas par-dessus.

    Les deux sont des listes de chaînes d'instances (leurs rangs). Chaque
    chaîne des autres commence à la station où elle quitte le principal.
    """
    instances = resultat["instances"]
    voisins = {}
    for seg in resultat["segments"]:
        a, b = seg["de"], seg["vers"]
        poids = (abs(instances[a]["x"] - instances[b]["x"])
                 + abs(instances[a]["z"] - instances[b]["z"]))
        voisins.setdefault(a, []).append((b, poids))
        voisins.setdefault(b, []).append((a, poids))

    def distances(debut):
        loin, avant, tas = {debut: 0.0}, {debut: None}, [(0.0, debut)]
        while tas:
            d, i = heapq.heappop(tas)
            if d > loin[i]:
                continue
            for j, poids in voisins.get(i, ()):
                if d + poids < loin.get(j, float("inf")):
                    loin[j], avant[j] = d + poids, i
                    heapq.heappush(tas, (d + poids, j))
        return loin, avant

    departs = [i["rang"] for i in instances
               if i["station"] == resultat["depart"]
               and i["rang"] in voisins]
    departs.sort(key=lambda k: abs(instances[k]["x"]))
    restants, principal, plages = set(voisins), [], []
    ordre = departs[:1] + sorted(voisins, key=lambda k: instances[k]["x"])
    for debut in ordre:
        if debut not in restants:
            continue
        loin, avant = distances(debut)
        restants -= set(loin)
        x0 = instances[debut]["x"]
        bout = max(loin, key=lambda k: (abs(instances[k]["x"] - x0), loin[k]))
        g, d = sorted((x0, instances[bout]["x"]))
        if any(g < q and p < d for p, q in plages):
            continue
        plages.append((g, d))
        chaine = []
        while bout is not None:
            chaine.append(bout)
            bout = avant[bout]
        principal.append(chaine[::-1])

    pris = {frozenset(c) for chaine in principal
            for c in zip(chaine, chaine[1:])}
    autres = []
    for brin in resultat["brins"]:
        chaine = []
        for a, b in zip(brin, brin[1:]):
            if frozenset((a, b)) in pris:
                if chaine:
                    autres.append(chaine)
                chaine = []
                continue
            chaine = (chaine or [a]) + [b]
        if chaine:
            autres.append(chaine)
    return principal, autres


def profil_bande(resultat, altitude, rayon=10.0, n=8, chaines=None):
    """Profil du terrain au-dessus de la coupe développée, en bande.

    `altitude(x, y)` est fourni par l'appelant : il rend l'altitude du MNT, ou
    None hors emprise. Pour chaque instance de station, on échantillonne le
    centre et une couronne de rayon `rayon`, puis on rend le minimum, la
    médiane et le maximum.

    Rend une liste de brins, chacun étant une liste de points
    `(x, z_min, z_median, z_max, z_galerie)`. Le découpage par brin est
    essentiel : aux jonctions et aux boucles, le sol saute d'une branche à
    l'autre, et tracer une polyligne continue par-dessus serait un mensonge
    graphique. `chaines` remplace ce découpage, par exemple par celui de
    `trajets`.
    """
    brins = []
    for instances in resultat["brins"] if chaines is None else chaines:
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


def projection_absolue(X, Y, azimut):
    """Abscisse et profondeur d'un point dans un export `elevation` pour SIG.

    Dans `export map -projection [elevation a] -fmt esri`, Therion ne recale
    rien : `x = cos(a)·X − sin(a)·Y` sur les coordonnées réelles, et la
    profondeur `sin(a)·X + cos(a)·Y`. L'origine au coin de l'emprise
    (`elevation_therion`) ne concerne que les dessins PDF ou SVG.
    """
    a = math.radians(azimut)
    return (math.cos(a) * X - math.sin(a) * Y,
            math.sin(a) * X + math.cos(a) * Y)


def position_absolue(x, profondeur, azimut):
    """Inverse de `projection_absolue` : rend (X, Y)."""
    a = math.radians(azimut)
    return (math.cos(a) * x + math.sin(a) * profondeur,
            -math.sin(a) * x + math.cos(a) * profondeur)


def azimut_de_droite(azimut_visee):
    """Azimut de la droite du dessin pour une direction de visée donnée.

    À `[elevation 0]` on regarde vers le nord, l'observateur est au sud et
    l'est est à droite : la droite du dessin est toujours à azimut + 90°.
    """
    return (float(azimut_visee) + 90.0) % 360.0


# ═══════════════════════════════════════════════════════════════════════
#   7) RÉORIENTER UN DESSIN
# ═══════════════════════════════════════════════════════════════════════
#
# Un plan de cavité se dessine rarement nord en haut : on le tourne pour que
# le réseau tienne sur la planche, et on met une flèche de nord dans un coin.
# Une coupe se retourne de la même façon quand l'entrée tombe du mauvais côté.
# Les fonctions qui suivent ne font que de la géométrie plane ; elles valent
# donc pour un plan comme pour une coupe, et se testent sans QGIS.
#
# Convention d'angle : **positif = sens horaire**, comme `QgsGeometry.rotate`.
# Le miroir s'applique avant la rotation.

def azimut_de_ligne(points):
    """Azimut du premier au dernier point d'une ligne, en degrés (0 = nord).

    C'est l'azimut de la corde, pas celui du tracé : sur une polyligne sinueuse
    il décrit la direction générale, ce qu'on veut justement pour redresser un
    dessin.
    """
    if len(points) < 2:
        return None
    dx = float(points[-1][0]) - float(points[0][0])
    dy = float(points[-1][1]) - float(points[0][1])
    if abs(dx) < 1e-12 and abs(dy) < 1e-12:
        return None
    return math.degrees(math.atan2(dx, dy)) % 360.0


def angle_pour_horizontale(points, vers="droite"):
    """Rotation à appliquer pour coucher une ligne à l'horizontale.

    Tourner un dessin de `r` degrés dans le sens horaire augmente de `r`
    l'azimut de tout ce qu'il contient. Pour qu'une ligne d'azimut `A` parte
    vers la droite de la feuille — c'est-à-dire vers l'est, azimut 90° — il
    faut donc `r = 90 − A` ; vers la gauche, `r = 270 − A`.

    C'est le réglage qui sert le plus : on désigne la galerie principale, ou
    la trace de coupe, et le dessin se range dessus.
    """
    azimut = azimut_de_ligne(points)
    if azimut is None:
        return None
    cible = 90.0 if vers == "droite" else 270.0
    return (cible - azimut) % 360.0


def centre_des_points(points):
    """Centre de l'emprise d'un semis de points."""
    xs = [float(p[0]) for p in points]
    ys = [float(p[1]) for p in points]
    if not xs:
        return None
    return (0.5 * (min(xs) + max(xs)), 0.5 * (min(ys) + max(ys)))


def transformer(points, angle=0.0, centre=(0.0, 0.0), miroir=None):
    """Applique miroir puis rotation à une liste de points (x, y).

    `miroir` vaut `"horizontal"` (gauche-droite), `"vertical"` (haut-bas) ou
    None. Le miroir se fait autour du centre, comme la rotation, pour que le
    dessin ne parte pas à l'autre bout de la carte.
    """
    cx, cy = float(centre[0]), float(centre[1])
    a = math.radians(float(angle))
    cosa, sina = math.cos(a), math.sin(a)
    sortie = []
    for p in points:
        x, y = float(p[0]) - cx, float(p[1]) - cy
        if miroir == "horizontal":
            x = -x
        elif miroir == "vertical":
            y = -y
        sortie.append((cx + x * cosa + y * sina, cy - x * sina + y * cosa))
    return sortie


def nord_apres_rotation(angle):
    """Azimut que prend le nord géographique après rotation du dessin.

    Le dessin tourne, pas le monde : une rotation horaire de `r` amène le nord
    à l'azimut `r` sur la feuille. C'est cette valeur qu'il faut donner à la
    flèche de nord, sans quoi la planche ment.
    """
    return float(angle) % 360.0
