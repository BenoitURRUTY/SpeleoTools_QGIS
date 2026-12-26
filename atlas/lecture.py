# -*- coding: utf-8 -*-
"""Faire exporter le projet par Therion, puis lire ce qu'il a écrit.

Trois exports suffisent : le plan et le modèle 3D en shapefile, et la base de
données, d'où viennent les développements, les titres et les noms des équipes.
Rien n'est donc à recopier de `therion.log`.
"""
import collections
import json
import math
import os
import re
import shutil
import sqlite3

import numpy as np

from .. import therion_core as tc
from . import shp

#: Dossier de travail, dans le projet : les chemins relatifs y marchent même si
#: le nom du dossier a des accents, que Therion lit mal sous Windows.
TRAVAIL = os.path.join("Outputs", "atlas_donnees")


class ErreurAtlas(Exception):
    """Un problème à dire tel quel à l'utilisateur."""

    claire = True


# ── l'export ────────────────────────────────────────────────────────────

def systeme(config):
    """Système de coordonnées de l'export, tel que Therion l'écrit, ou ""."""
    cs = config.generale("cs")
    if not cs:
        trouves = tc.explorer(config.chemin)["cs"]
        cs = trouves[0] if trouves else ""
    # un plan en degrés ne se met pas à l'échelle
    return "EPSG:2154" if cs.lower() in ("long-lat", "lat-long") else cs


_PROJECTION = re.compile(
    r"^[ \t]*scrap[ \t][^\n]*?-proj(?:ection)?[ \t]+(\[[^\]\n]*\]|[^\s#]+)",
    re.M)


def projections(config):
    """Les coupes dessinées dans les fichiers du projet, la plus fréquente
    d'abord : [("[elevation 17]", 41), ("extended", 1)]."""
    n = collections.Counter()
    for f, existe in tc.explorer(config.chemin)["fichiers"]:
        if existe and f.lower().endswith((".th2", ".th")):
            texte = tc.lire_texte(f)[0].replace("\\\n", " ")
            n.update(" ".join(p.split()) for p in _PROJECTION.findall(texte))
    return [(p, k) for p, k in n.most_common()
            if p.strip("[] ").split(":")[0].split(" ")[0]
            not in ("plan", "none")]


def nom_projection(p):
    """« [elevation 17] » : « coupe projetée (17°) »."""
    if p.strip("[ ").startswith("extended"):
        return "coupe développée"
    m = re.search(r"\s(-?[\d.]+)\s*(\w*)", p.strip("[]"))
    return "coupe projetée" + (" (%s%s)" % (m[1].replace(".", ","), {
        "": "°", "deg": "°", "degree": "°", "degrees": "°"}.get(
            m[2], " " + m[2])) if m else "")


def _dossier_coupe(projection):
    """Un dossier par projection ; « coupe » pour la développée."""
    q = re.sub(r"[^A-Za-z0-9]+", "_", projection).strip("_")
    return "coupe" if q == "extended" else "coupe_" + q


def ecrire_thconfig(config, selection=True, coupe=""):
    """Écrit le thconfig de l'export et rend son chemin. `coupe` : cette
    projection seule, à part, pour qu'elle n'empêche jamais le plan."""
    travail = os.path.join(config.dossier, TRAVAIL)
    os.makedirs(travail, exist_ok=True)
    lignes = ["encoding utf-8",
              "# Écrit par SpeleoTools pour l'atlas. Peut être effacé."]
    if systeme(config):
        lignes.append("cs %s" % systeme(config))
    for c in config.commandes():
        if not c.actif or len(c.mots) < 2:
            continue
        if c.nom == "source":
            f = os.path.join(config.dossier,
                             tc.nu(c.mots[1]).replace("\\", "/"))
            lignes.append('source "%s"' % os.path.relpath(
                f, travail).replace("\\", "/"))
        elif c.nom in ("select", "unselect") and selection:
            lignes.append(" ".join([c.nom] + [
                m.texte for m in c.mots[1:]]))
    # sans les parois 3D, inutiles ici : sur 40 km de galeries, Therion y passe
    # une minute au lieu d'une seconde, et peut planter avant d'avoir fini
    lignes += ["export map -projection %s -fmt esri -o %s" % (
        coupe, _dossier_coupe(coupe))] \
        if coupe else ["export database -encoding utf-8 -o base.sql",
               "export map -projection plan -fmt esri -o plan",
               "export model -fmt esri -disable walls -o modele"]
    chemin = os.path.join(travail, _dossier_coupe(coupe) +
                          ".thconfig" if coupe else "atlas.thconfig")
    with open(chemin, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lignes) + "\n")
    return chemin


def _a_jour(config, travail, nom="fait.json"):
    """L'export précédent est-il plus récent que toutes les sources ?"""
    temoin = os.path.join(travail, nom)
    try:
        with open(temoin, encoding="utf-8") as f:
            if json.load(f)["thconfig"] != config.texte:
                return False
        limite = os.path.getmtime(temoin)
        return all(os.path.getmtime(f) <= limite for f, existe in
                   tc.explorer(config.chemin)["fichiers"]
                   if existe and f != config.chemin)
    except (OSError, ValueError, KeyError):
        return False


def exporter(config, executable, dire=lambda _t: None, forcer=False,
             delai=1800):
    """Fait l'export si les sources ont changé. Rend le dossier de travail."""
    travail = os.path.join(config.dossier, TRAVAIL)
    if not forcer and _a_jour(config, travail):
        dire("Export de Therion déjà à jour.")
        return travail
    if not executable:
        raise ErreurAtlas("Therion est introuvable sur cet ordinateur.")
    journal = ""
    for selection in (True, False):
        for d in ("plan", "modele"):
            shutil.rmtree(os.path.join(travail, d), ignore_errors=True)
        thconfig = ecrire_thconfig(config, selection)
        dire("Therion calcule le réseau…")
        _ok, journal = tc.compiler(thconfig, executable, delai)
        # Therion peut planter en écrivant son journal, une fois les exports
        # finis : on juge sur les fichiers.
        modele = os.path.isfile(os.path.join(travail, "modele", "shots3d.shp"))
        if modele and _a_un_plan(travail):
            break
        if not modele:
            break                          # une vraie erreur, pas la sélection
    if not modele:
        erreurs = tc.lire_journal(journal)["erreurs"]
        texte = (tc.expliquer(erreurs[0]["message"], config.dossier)
                 or erreurs[0]["message"]) if erreurs else journal[-300:]
        raise ErreurAtlas("Therion n'a pas pu calculer ce projet. " + texte)
    with open(os.path.join(travail, "fait.json"), "w", encoding="utf-8") as f:
        json.dump(dict(thconfig=config.texte), f)
    return travail


def exporter_coupe(config, executable, dire=lambda _t: None, delai=1800,
                   voulue=""):
    """Exporte les coupes dessinées, après `exporter`, et rend la projection à
    imprimer : `voulue` si elle existe, sinon celle qui a le plus de dessins.
    « » s'il n'y en a aucune."""
    travail = os.path.join(config.dossier, TRAVAIL)
    toutes = [p for p, _n in projections(config)][:4]
    if voulue in toutes:
        toutes = [voulue]
    nombres = {}
    for p in toutes:
        d = _dossier_coupe(p)
        if not _a_jour(config, travail, d + ".json"):
            dire("Therion calcule la %s…" % nom_projection(p))
            for selection in (True, False):
                shutil.rmtree(os.path.join(travail, d), ignore_errors=True)
                tc.compiler(ecrire_thconfig(config, selection, p), executable,
                            delai)
                if _a_un_plan(travail, d):
                    break
            with open(os.path.join(travail, d + ".json"), "w",
                      encoding="utf-8") as f:
                json.dump(dict(thconfig=config.texte), f)
        if _a_un_plan(travail, d):
            nombres[p] = sum(1 for _ in shp.lire(os.path.join(
                travail, d, "outline2d.shp")))
    if not nombres:
        return ""
    choix = max(nombres, key=nombres.get)
    autres = ["%s (%d)" % (nom_projection(p), n) for p, n in nombres.items()
              if p != choix]
    if autres:
        dire("%s : %d dessins. Laissé de côté : %s." % (
            nom_projection(choix).capitalize(), nombres[choix],
            ", ".join(autres)))
    return choix


def _a_un_plan(travail, dossier="plan"):
    f = os.path.join(travail, dossier, "outline2d.shp")
    return os.path.isfile(f) and os.path.getsize(f) > 100


# ── la base de données ──────────────────────────────────────────────────

def lire_base(chemin):
    """Surveys, équipes et longueurs, depuis l'export `database`."""
    vide = dict(titres={}, longueurs={}, topo=[], explo=[], annees_topo=(),
                annees_explo=())
    if not os.path.isfile(chemin):
        return vide
    texte = tc.lire_texte(chemin)[0]
    # les visées et les stations, 95 % du fichier, sont déjà dans le modèle 3D
    texte = "\n".join(l for l in texte.split("\n") if not re.match(
        r"\s*insert into (SHOT|STATION|SCRAPS|MAP)", l))
    b = sqlite3.connect(":memory:")
    try:
        b.executescript(texte)
        titres = {n: (t or "") for n, t in b.execute(
            "select FULL_NAME, TITLE from SURVEY")}
        longueurs = dict(b.execute(
            "select s.FULL_NAME, sum(c.LENGTH) from CENTRELINE c join SURVEY s"
            " on s.ID = c.SURVEY_ID group by s.ID"))

        def equipe(table):
            # deux visages d'une même personne, « Alice » et « Alice Martin »,
            # restent distincts : c'est au projet de les réunir
            L = [" ".join(" ".join(x for x in q[:2] if x).split())
                 for q in b.execute(
                "select p.NAME, p.SURNAME, count(*) n from %s t join PERSON p "
                "on p.ID = t.PERSON_ID group by p.ID order by n desc, p.ID"
                % table)]
            # le même, écrit une fois avec une espace de trop
            return [x for x in dict.fromkeys(L) if x]

        def annees(champ):
            a = b.execute("select min(substr(%s, 1, 4)), max(substr(%s, 1, 4))"
                          " from CENTRELINE where %s is not null"
                          % (champ, champ, champ)).fetchone()
            return a if a[0] else ()
        return dict(titres=titres, longueurs=longueurs, topo=equipe("TOPO"),
                    explo=equipe("EXPLO"), annees_topo=annees("TOPO_DATE"),
                    annees_explo=annees("EXPLO_DATE"))
    except sqlite3.Error:
        return vide
    finally:
        b.close()


# ── les valeurs que l'export ne donne pas ───────────────────────────────

_SCRAP = re.compile(r"^[ \t]*scrap[ \t]+(\S+)(.*?)^[ \t]*endscrap", re.M | re.S)
_POINT = re.compile(r"^[ \t]*point[ \t]+(\S+)[ \t]+(\S+)[ \t]+([\w:-]+)(.*)$",
                    re.M)
_TAILLE = re.compile(r"-scale[ \t]+(xs|s|m|l|xl)\b")
_VALEUR = re.compile(r"-(?:value|val)[ \t]+(\[[^\]]*\]|\"[^\"]*\"|\S+)")


#: Les points dont le nombre se lit dans le dessin.
A_VALEUR = ("height", "altitude", "passage-height")
#: Ceux dont la taille veut dire quelque chose : l'intensité.
A_TAILLE = ("air-draught", "water-flow")


def valeurs_th2(fichiers):
    """`{scrap: [[(type, x, y, valeur, taille)]]}` : ce que l'export oublie."""
    sortie = collections.defaultdict(list)
    for f in fichiers:
        texte = tc.lire_texte(f)[0].replace("\\\n", " ")
        for m in _SCRAP.finditer(texte):
            L = []
            for x, y, t, reste in _POINT.findall(m[2]):
                v, k = _VALEUR.search(reste), _TAILLE.search(reste)
                try:
                    L.append((t.split(":")[0], float(x), float(y),
                              v[1].strip('[]"').strip() if v else "",
                              k[1] if k else "m"))
                except ValueError:
                    pass
            sortie[m[1]].append(L)
    return sortie


def _ecart(A, B):
    """Écart moyen entre deux nuages, à une rotation et une échelle près."""
    a = np.array([p[0] + 1j * p[1] for p in A])
    b = np.array([p[0] + 1j * p[1] for p in B])
    a, b = a - a.mean(), b - b.mean()
    n = float((abs(a) ** 2).sum())
    k = (b * a.conj()).sum() / n if n else 0
    return float(np.sqrt((abs(b - k * a) ** 2).mean()))


def attacher_valeurs(points, dessins):
    """Rend leur valeur aux points d'un scrap.

    Therion exporte les points dans l'ordre inverse du .th2. On essaie les deux
    sens, et l'on garde celui où les positions se superposent.
    """
    perdu = any(p["type"] in A_VALEUR for p in points)
    if not perdu and not any(p["type"] in A_TAILLE for p in points):
        return True
    types = [p["type"] for p in points]
    P = [p["xy"] for p in points]
    choix = []
    for L in dessins:
        for sens in (1, -1):
            Q = L[::sens]
            if [q[0] for q in Q] == types:
                e = _ecart([q[1:3] for q in Q], P) if len(P) > 2 else (
                    0 if sens < 0 else 1)
                choix.append((e, Q))
    if not choix:
        return not perdu
    for p, q in zip(points, min(choix, key=lambda c: c[0])[1]):
        if p["type"] in A_VALEUR:
            p["valeur"] = q[3]
        elif p["type"] in A_TAILLE and len(q) > 4:
            p["taille"] = q[4]
    return True


# ── la carte ────────────────────────────────────────────────────────────

class Carte:
    """Tout ce qu'il y a à dessiner, et ce qu'on en dit.

    `scraps`  : {id: dict(nom, survey, z, anneaux)}
    `lignes`, `aires`, `points` : {id du scrap: [dict]}
    `visees`  : [(a, b, survey)], sans antennes, doublons ni surface
    `groupes` : [(clé, titre, [cavité])] ou [] ; `cavites` : {clé: dict}
    """

    def __init__(self):
        self.scraps, self.visees = {}, []
        self.lignes = collections.defaultdict(list)
        self.aires = collections.defaultdict(list)
        self.points = collections.defaultdict(list)
        self.groupes, self.cavites = [], {}
        self.racine = ()
        self.titre, self.auteurs = "", ""
        self.longueur = self.zmin = self.zmax = 0.0
        self.epsg = None
        self.seule = False                # une cavité, levée en morceaux
        self.coupe = ""                   # « coupe développée » ; y = altitude
        self.avertissements = []

    # -- à quoi appartient un survey --
    def cle(self, survey):
        """Clé de la cavité d'un survey (chemin du plus haut au plus bas)."""
        if self.seule:
            return self.racine
        n = len(self.racine) + (2 if self.groupes else 1)
        return tuple(survey[:n])

    def groupe(self, survey):
        return tuple(survey[:len(self.racine) + 1])

    def emprise(self, sans=()):
        """`sans` : clés de cavités à ne pas compter."""
        P = [s["boite"] for s in self.scraps.values() if s["anneaux"]
             and self.cle(s["survey"]) not in sans]
        V = [p[:2] for v in self.visees if self.cle(v[2]) not in sans
             for p in v[:2]]
        if V:
            V = np.array(V)
            P.append((*V.min(0), *V.max(0)))
        P = np.array(P)
        return (P[:, 0].min(), P[:, 1].min(), P[:, 2].max(), P[:, 3].max())


def _chemin(survey):
    """'Merle.Haut.reseau' : ('reseau', 'Haut', 'Merle')."""
    return tuple(reversed([x for x in (survey or "").split(".") if x]))


def lire(travail, config=None):
    """Lit un dossier d'export et rend une `Carte`."""
    c = Carte()
    _dessins(c, os.path.join(travail, "plan"), config)
    if config is not None:
        c.epsg = tc.code_epsg(systeme(config))
    for a, parts in shp.lire(os.path.join(travail, "modele", "shots3d.shp")):
        if a.get("_SPLAY") or a.get("_SURFACE") or not parts:
            continue
        p = parts[0]
        c.visees.append((tuple(p[0]), tuple(p[-1]), _chemin(a["_SURVEY"]),
                         bool(a.get("_DUPLICATE"))))
    if not c.visees:
        raise ErreurAtlas("Ce projet n'a aucune visée.")
    _organiser(c, lire_base(os.path.join(travail, "base.sql")))
    return c


def lire_coupe(travail, config, plan, projection="extended"):
    """Une coupe exportée, avec les chiffres et les noms du plan."""
    c = Carte()
    stations = _dessins(c, os.path.join(travail, _dossier_coupe(projection)),
                        config)
    # Therion décale parfois toutes les altitudes d'une constante : les
    # stations du dessin disent laquelle
    Z = {(a["_NAME"], a["_SURVEY"]): parts[0][0][2] for a, parts in shp.lire(
        os.path.join(travail, "modele", "stations3d.shp"),
        textes=("_NAME", "_SURVEY")) if parts}
    e = sorted(y - Z[k] for k, y in stations if k in Z)
    dz = e[len(e) // 2] if e else 0.0
    if abs(dz) > .5:
        for s in c.scraps.values():
            s["anneaux"] = [a - (0, dz) for a in s["anneaux"]]
            if s["anneaux"]:
                b = s["boite"]
                s["boite"] = (b[0], b[1] - dz, b[2], b[3] - dz)
        for L in c.lignes.values():
            for l in L:
                l["p"] = l["p"] - (0, dz)
        for L in c.aires.values():
            for a in L:
                a["anneaux"] = [q - (0, dz) for q in a["anneaux"]]
        for L in c.points.values():
            for p in L:
                p["xy"] = (p["xy"][0], p["xy"][1] - dz)
    for k in ("groupes", "cavites", "racine", "titre", "auteurs", "longueur",
              "zmin", "zmax", "epsg", "seule"):
        setattr(c, k, getattr(plan, k))
    c.coupe = nom_projection(projection)
    return c


def _dessins(c, plan, config):
    """Remplit `c` depuis un export en plan ou en coupe. Rend les stations du
    dessin : [((nom, survey), y)]."""
    for a, parts in shp.lire(os.path.join(plan, "outline2d.shp")):
        anneaux = [p[:, :2] for p in parts if len(p) > 3]
        q = dict(nom=a.get("_NAME") or "", survey=_chemin(a.get("_SURVEY")),
                 z=a.get("_Z") or 0.0, anneaux=anneaux)
        if anneaux:
            t = np.vstack(anneaux)
            q["boite"] = (*t.min(0), *t.max(0))
        c.scraps[int(a["_ID"])] = q
    for a, parts in shp.lire(os.path.join(plan, "lines2d.shp")):
        if a["_TYPE"] == "centerline":
            continue
        for p in parts:
            if len(p) > 1:
                c.lignes[int(a["_SCRAP_ID"])].append(dict(
                    type=a["_TYPE"], genre=a.get("_SUBTYPE") or "",
                    texte=a.get("_TEXT") or "", p=p[:, :2]))
    for a, parts in shp.lire(os.path.join(plan, "areas2d.shp")):
        c.aires[int(a["_SCRAP_ID"])].append(dict(
            type=a["_TYPE"], anneaux=[p[:, :2] for p in parts if len(p) > 2]))
    tous = collections.defaultdict(list)
    stations = []
    for a, parts in shp.lire(os.path.join(plan, "points2d.shp"),
                             textes=("_STNAME", "_STSURVEY")):
        if a["_TYPE"] == "station":
            stations.append(((a.get("_STNAME"), a.get("_STSURVEY")),
                             parts[0][0][1]))
        r = a.get("_TYPEFCR")
        tous[int(a["_SCRAP_ID"])].append(dict(
            type=a["_TYPE"], genre=a.get("_SUBTYPE") or "",
            texte=a.get("_TEXT") or "", xy=tuple(parts[0][0][:2]), valeur="",
            taille="m",
            cap=(-r) % 360.0 if r is not None else 0.0))
    fichiers = []
    if config is not None:
        fichiers = [f for f, existe in tc.explorer(config.chemin)["fichiers"]
                    if existe and f.lower().endswith(".th2")]
    dessins = valeurs_th2(fichiers) if tous else {}
    perdus = 0
    for i, L in tous.items():
        nom = c.scraps.get(i, {}).get("nom", "")
        if not attacher_valeurs(L, dessins.get(nom, [])):
            perdus += 1
        c.points[i] = [p for p in L if p["type"] != "station"]
    if perdus:
        c.avertissements.append(
            "%d dessin(s) dont les hauteurs de puits et les cotes n'ont pas "
            "pu être relues : elles ne sont pas imprimées." % perdus)
    return stations


def propre(titre):
    """Un titre de survey, tel qu'on l'imprime."""
    return re.sub(r"\s+", " ", titre.replace("_", " ").replace(
        "'", "\u2019")).strip()


def etages(chemins, titres):
    """`(racine, réseaux)` : le survey commun, et l'étage des réseaux s'il y
    en a un. Les chemins vont du plus haut au plus bas.

    Un étage de réseaux : deux à huit branches, dont au moins deux titrées qui
    ont chacune plusieurs cavités titrées. Sinon les branches sont les
    cavités.
    """
    racine = list(min(chemins, key=len))
    while racine and any(p[:len(racine)] != tuple(racine) for p in chemins):
        racine.pop()

    def enfants(p):
        return sorted({q[:len(p) + 1] for q in chemins
                       if len(q) > len(p) and q[:len(p)] == p})
    racine = tuple(racine)
    niveau = enfants(racine)
    branches = [e for e in niveau if titres.get(e) and sum(
        bool(titres.get(f)) for f in enfants(e)) > 1]
    return racine, niveau if len(branches) > 1 and len(niveau) <= 8 else []


def _organiser(c, base):
    """Trouve les cavités et les réseaux, leurs titres et leurs chiffres."""
    chemins = {v[2] for v in c.visees} | {
        s["survey"] for s in c.scraps.values() if s["survey"]}
    titres = {_chemin(n): t for n, t in base["titres"].items()}
    c.racine, reseaux = etages(chemins, titres)
    c.groupes = reseaux
    # des dessins qui sont tous à la racine : ses branches ne sont que des
    # levés d'une même cavité
    D = [s["survey"] == c.racine for s in c.scraps.values() if s["anneaux"]]
    if D and sum(D) > .7 * len(D):
        c.seule, c.groupes = True, []

    def nom(p):
        return propre(titres.get(p) or (p[-1] if p else ""))
    L = collections.defaultdict(float)
    for n, l in base["longueurs"].items():
        L[c.cle(_chemin(n))] += l or 0.0
    Z = collections.defaultdict(list)
    calcul = collections.defaultdict(float)
    for a, b, s, double in c.visees:
        k = c.cle(s)
        Z[k] += [a[2], b[2]]
        if not double:
            calcul[k] += math.dist(a, b)
    if not sum(L.values()):
        L = calcul
    for k in sorted(set(Z) | {c.cle(s["survey"]) for s in c.scraps.values()}):
        z = Z.get(k) or [0.0]
        c.cavites[k] = dict(titre=nom(k), longueur=L.get(k, 0.0),
                            denivele=max(z) - min(z))
    c.groupes = [(g, nom(g), sorted(
        (k for k in c.cavites if c.groupe(k) == g),
        key=lambda k: -c.cavites[k]["longueur"])) for g in c.groupes]
    # du plus haut au plus bas, comme on les traverse
    c.groupes = sorted((g for g in c.groupes if g[2]), key=lambda g: -max(
        max(Z.get(k) or [0.0]) for k in g[2]))
    c.titre = nom(c.racine) if c.racine else ""
    c.longueur = sum(q["longueur"] for q in c.cavites.values())
    z = [x for v in Z.values() for x in v]
    c.zmin, c.zmax = min(z), max(z)

    def signature(titre, noms, annees):
        if not noms:
            return ""
        t = "%s : %s" % (titre, ", ".join(noms))
        if annees:
            t += " (%s)" % (annees[0] if annees[0] == annees[1]
                            else "%s – %s" % annees)
        return t + "."
    c.auteurs = "\n".join(x for x in (
        signature("Topographie", base["topo"], base["annees_topo"]),
        signature("Exploration", base["explo"], base["annees_explo"])) if x)
