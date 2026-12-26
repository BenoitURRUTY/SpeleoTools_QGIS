# -*- coding: utf-8 -*-
"""SpeleoTools — garder l'interprétation d'une coupe géologique.

Ce que l'on a corrigé à la main vaut plus que ce que le plugin calcule : c'est
écrit en JSON, à part, et remis en place quand la coupe est reconstruite. Les
positions sont gardées sur le terrain : si le tracé bouge un peu, chaque
correction retrouve son contact.

La même chose sert à annuler et à rétablir. Sans dépendance QGIS.
"""
import copy
import math

try:
    from . import coupe_geol_core as cg
except ImportError:                       # essais, hors de l'extension
    import coupe_geol_core as cg

VERSION = 1
#: ce qui se règle, par genre d'objet ; le reste se recalcule
ANGLES = ("pendage", "azimut", "source")
CONTACT = ANGLES + ("methode", "actif")
FAILLE = ANGLES + ("mode", "rejet", "deplacement", "sens", "sens_auto",
                   "actif")
#: ce qui ne se garde pas pour annuler : c'est recalculé, et lourd
CALCULES = ("courbe", "courbe_brute", "trace")


# ── annuler, rétablir ───────────────────────────────────────────────────

def photo(modele):
    """L'état des réglages, pour y revenir."""
    r = {k: [{c: copy.deepcopy(v) for c, v in q.items()
              if c not in CALCULES} for q in modele.get(k) or []]
         for k in ("interfaces", "failles", "colonne", "charnieres",
                   "pendages")}
    r["ref_nom"] = modele.get("ref_nom")
    r["ordre_saisi"] = modele.get("ordre_saisi", False)
    return r


def revenir(modele, photo_):
    for k, v in copy.deepcopy(photo_).items():
        modele[k] = v


# ── enregistrer ─────────────────────────────────────────────────────────

def _corriges(q):
    """Les seuls réglages qui diffèrent de ce que le plugin avait proposé : le
    reste doit pouvoir suivre la carte et les mesures."""
    cles = list(ANGLES) if q.get("source") == "saisie" else []
    if not q.get("actif", True):
        cles.append("actif")
    if q.get("methode") == "planaire" and q.get("methode_init") == "busk":
        cles.append("methode")
    if q.get("rejet") or q.get("deplacement") \
            or str(q.get("mode", "vertical")).startswith("chev"):
        cles += ["mode", "rejet", "deplacement", "sens", "sens_auto"]
    return tuple(cles)


def _sur_le_terrain(modele, q):
    xy, _az = cg.point_at_distance(modele["trace"], q["x"])
    return [round(float(xy[0]), 2), round(float(xy[1]), 2)]


def _simple(v):
    """Un nombre numpy ne s'écrit pas en JSON."""
    if isinstance(v, bool) or v is None or isinstance(v, (str, int)):
        return v
    if isinstance(v, (list, tuple)):
        return [_simple(q) for q in v]
    try:
        return float(v)
    except (TypeError, ValueError):
        return str(v)


def extraire(modele):
    """Ce qui a été corrigé, prêt pour `json.dump`. Vide s'il n'y a rien."""
    def garder(q, cles):
        r = {c: _simple(q[c]) for c in cles if c in q}
        r["xy"] = _sur_le_terrain(modele, q)
        return r
    r = dict(
        contacts=[garder(q, ("nom", "z") + (
            CONTACT + ("formation_gauche", "formation_droite")
            if q.get("manuel") else _corriges(q)))
            for q in modele["interfaces"]
            if q.get("manuel") or _corriges(q)],
        failles=[garder(q, ("nom",) + _corriges(q))
                 for q in modele["failles"] if _corriges(q)],
        charnieres=[garder(q, ("nom", "formations", "z", "pendage_apparent",
                               "libre", "actif"))
                    for q in modele.get("charnieres") or []],
        pendages=[garder(q, ("z", "manuel", "renverse") + (
            CONTACT if q.get("manuel") else _corriges(q)))
            for q in modele.get("pendages") or []
            if q.get("manuel") or _corriges(q)],
        epaisseurs={u["formation"]: float(u["epaisseur"])
                    for u in modele.get("colonne") or []
                    if u.get("origine") == "saisie"},
        depots={u["formation"]: bool(u.get("superficiel"))
                for u in modele.get("colonne") or []
                if u.get("superficiel_saisi")})
    if modele.get("ordre_saisi"):
        r["ordre"] = [u["formation"] for u in modele["colonne"]]
    r = {k: v for k, v in r.items() if v}
    if r:
        r["version"], r["nom"] = VERSION, modele.get("nom", "")
        if modele.get("ref_nom"):
            r["reference"] = modele["ref_nom"]
    return r


def combien(etat):
    """Nombre de corrections contenues dans un état."""
    return sum(len(etat.get(k, ())) for k in (
        "contacts", "failles", "charnieres", "pendages", "epaisseurs",
        "depots")) + ("ordre" in etat)


# ── remettre en place ───────────────────────────────────────────────────

def appliquer(modele, etat):
    """Remet les corrections dans une coupe neuve. Rend `(reprises, perdues)`,
    perdues étant la liste de ce qui n'a pas retrouvé sa place."""
    largeur = modele["x_max"] - modele["x_min"]
    loin = max(60.0, .02 * largeur)
    n, perdues = 0, []

    def situer(q):
        x, ecart = cg.project_on_trace(modele["trace"], q["xy"])[:2]
        if x is None or abs(ecart) > loin or not (
                modele["x_min"] - 1 <= x <= modele["x_max"] + 1):
            return None
        return min(max(x, modele["x_min"]), modele["x_max"])

    def proche(liste, q, x, pris):
        """L'objet de même nom le plus près, une seule fois chacun."""
        C = [(abs(a["x"] - x), i) for i, a in enumerate(liste)
             if i not in pris and _racine(a["nom"]) == _racine(q["nom"])]
        C = [c for c in C if c[0] <= loin]
        return min(C)[1] if C else None

    for cle, liste, cles in (("contacts", modele["interfaces"], CONTACT),
                             ("failles", modele["failles"], FAILLE)):
        pris = set()
        for q in etat.get(cle, ()):
            x = situer(q)
            if x is not None and "formation_gauche" in q:     # vu ailleurs
                liste.append(contact(modele, x, q["z"], q["formation_gauche"],
                                     q["formation_droite"], q["pendage"],
                                     q["azimut"]))
                liste[-1]["actif"] = q.get("actif", True)
                n += 1
                continue
            i = proche(liste, q, x, pris) if x is not None else None
            if i is None:
                perdues.append(q["nom"])
                continue
            pris.add(i)
            liste[i].update({c: q[c] for c in cles if c in q})
            n += 1
    modele["interfaces"].sort(key=lambda q: q["x"])
    for q in etat.get("charnieres", ()):
        x = situer(q)
        if x is None:
            perdues.append("point de passage de « %s »" % q["nom"])
            continue
        modele.setdefault("charnieres", []).append(dict(
            {c: v for c, v in q.items() if c != "xy"}, x=x))
        n += 1
    for q in etat.get("pendages", ()):
        x = situer(q)
        if x is None:
            perdues.append("un pendage")
            continue
        P = modele.setdefault("pendages", [])
        if q.get("manuel"):
            P.append(pendage(modele, x, q["z"], q["pendage"], q["azimut"]))
            P[-1]["renverse"] = bool(q.get("renverse"))
            P[-1]["actif"] = q.get("actif", True)
        else:
            C = [(abs(a["x"] - x), i) for i, a in enumerate(P)
                 if not a.get("manuel")]
            if not C or min(C)[0] > 5:
                perdues.append("une mesure")
                continue
            P[min(C)[1]].update({c: q[c] for c in CONTACT if c in q})
        n += 1
    U = modele.get("colonne") or []
    for u in U:
        if u["formation"] in etat.get("epaisseurs", {}):
            u.update(epaisseur=etat["epaisseurs"][u["formation"]],
                     origine="saisie")
            n += 1
        if u["formation"] in etat.get("depots", {}):
            u.update(superficiel=etat["depots"][u["formation"]],
                     superficiel_saisi=True)
            n += 1
    if etat.get("ordre"):
        O = {f: i for i, f in enumerate(etat["ordre"])}
        if all(u["formation"] in O for u in U):
            U.sort(key=lambda u: O[u["formation"]])
            modele["ordre_saisi"] = True
            n += 1
        else:
            perdues.append("l'ordre de la colonne")
    if etat.get("reference") in [q["nom"] for q in modele["interfaces"]]:
        modele["ref_nom"] = etat["reference"]
    return n, perdues


def _racine(nom):
    """« Faille du Pas 3 » : le numéro dépend du tracé, pas de la faille."""
    a, _s, b = str(nom).rpartition(" ")
    return a if b.isdigit() and a else str(nom)


# ── objets ajoutés à la main ────────────────────────────────────────────

def contact(modele, x, z, gauche, droite, pendage_, azimut):
    """Un contact vu en galerie, en sondage ou sur le terrain."""
    _xy, az = cg.point_at_distance(modele["trace"], x)
    sol = cg.z_topo(modele["topo"], x)
    return dict(
        nom=" / ".join(sorted([gauche or "?", droite or "?"])), x=x, z=z,
        formation_gauche=gauche, formation_droite=droite,
        pendage=pendage_, azimut=azimut, pendage_init=pendage_,
        azimut_init=azimut, source="saisie", source_init="saisie",
        methode="planaire", methode_init="planaire", actif=True, manuel=True,
        au_sol=abs(z - sol) < 2.0,
        pente_sol=cg.ground_slope(modele["topo"], x, 50.0), anormal=False,
        commentaire="observation saisie à la main", azimut_coupe=az,
        pendage_apparent=cg.apparent_dip(pendage_, azimut, az))


def pendage(modele, x, z, pendage_, azimut):
    """Un pendage posé n'importe où dans la coupe, sans contact."""
    _xy, az = cg.point_at_distance(modele["trace"], x)
    return dict(x=x, z=z, pendage=pendage_, azimut=azimut, azimut_coupe=az,
                pendage_init=pendage_, azimut_init=azimut, source="saisie",
                actif=True, manuel=True, commentaire="posé à la main")


def pente(q):
    """Pente dz/dx d'un objet dans la coupe."""
    if "pendage" not in q:                               # une charnière
        return math.tan(math.radians(max(-89.9, min(
            89.9, float(q.get("pendage_apparent", 0.0))))))
    return cg.apparent_slope(q["pendage"], q["azimut"],
                             q.get("azimut_coupe", 0.0))


def incliner(q, pente_):
    """Donne à un objet une pente dans la coupe, en gardant sa direction."""
    if "pendage" not in q:
        q["pendage_apparent"] = math.degrees(math.atan(pente_))
        q["libre"] = False
        return
    az = q.get("azimut_coupe", 0.0)
    q["pendage"], q["azimut"] = cg.dip_from_apparent(pente_, q["azimut"], az)
    q["source"] = "saisie"
    q["pendage_apparent"] = cg.apparent_dip(q["pendage"], q["azimut"], az)
