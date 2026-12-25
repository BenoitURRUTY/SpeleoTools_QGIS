# -*- coding: utf-8 -*-
"""Ce qui manque dans les dessins : à lire avant la mise en page."""
import re

from .saisie import INFO, VOIR, Constat

ORIENTES = {"air-draught": "courant d'air", "water-flow": "écoulement",
            "gradient": "sens de la pente"}
TEXTES = ("label", "remark", "altitude", "height", "passage-height",
          "dimensions", "date")
_CONTENU = re.compile(r'-(?:text|value)\s+(?:"([^"]*)"|(\[[^\]]*\])|(\S+))')


def lire_th2(chemin):
    """[dict(nom, projection, ligne, options, objets)] ; un objet est
    `(genre, type, sous-type, options, ligne)`."""
    S, ici = [], None
    with open(chemin, encoding="utf-8", errors="replace") as f:
        for n, l in enumerate(f, 1):
            l = l.strip()
            m = re.match(r"scrap\s+(\S+)(.*)", l)
            if m:
                p = re.search(r"-proj(?:ection)?\s+(\[[^\]]*\]|\S+)", m[2])
                ici = dict(nom=m[1], ligne=n, options=m[2], objets=[],
                           projection=p[1].strip("[]").split()[0]
                           if p else "plan")
                S.append(ici)
                continue
            if l.startswith("endscrap"):
                ici = None
            if ici is None:
                continue
            m = re.match(r"point\s+\S+\s+\S+\s+(\S+)(.*)", l)
            genre = "point"
            if not m:
                m = re.match(r"(?:line|area)\s+(\S+)(.*)", l)
                genre = l.split()[0] if m else ""
            if not m:
                continue
            t, _, sous = m[1].partition(":")
            q = re.search(r'-subtype\s+"?([\w-]+)', m[2])
            ici["objets"].append((genre, t, q[1] if q else sous, m[2], n))
    return S


def controler(projet):
    """`(constats, textes)` ; un texte est `(fichier, ligne, scrap, type,
    texte)`."""
    L = projet.lu
    R, T = [], []

    def dit(niveau, quoi, f, n, detail):
        R.append(Constat(niveau, quoi, L.relatif(f), n, detail))
    noms = {k.split("@")[0] for k in list(L.scraps) + list(L.maps)}
    noms |= {k.split(".")[0] for k in L.titres}
    cites = set()
    for k, contenu in L.maps.items():
        for nom, _sv, f, n in contenu:
            b = nom.split("@")[0]
            cites.add(b)
            if b not in noms:
                dit(VOIR, "map qui cite un dessin inexistant", f, n,
                    "%s, dans %s" % (nom, k.split("@")[0]))
    if L.maps:
        for k, (_p, f, n) in L.scraps.items():
            if k.split("@")[0] not in cites:
                dit(VOIR, "dessin absent de toutes les maps : il ne sera pas "
                    "imprimé", f, n, k.split("@")[0])
    for f in sorted({q[1] for q in L.scraps.values()}):
        for s in lire_th2(f):
            _scrap(s, f, dit, T, L)
    R.sort(key=lambda r: (r.niveau, r.quoi, r.fichier, r.ligne))
    return R, T


def _scrap(s, f, dit, T, L):
    O = s["objets"]
    n = sum(o[0] == "point" and o[1] == "station" for o in O)
    if n < 2:
        dit(VOIR, "dessin calé sur moins de deux stations", f, s["ligne"],
            "%s : %d" % (s["nom"], n))
    if O and s["projection"] == "plan" and not any(
            o[:2] == ("line", "wall") for o in O):
        dit(INFO, "dessin sans paroi", f, s["ligne"], s["nom"])
    if "-scale" not in s["options"]:
        dit(INFO, "dessin sans échelle", f, s["ligne"], s["nom"])
    for genre, t, sous, options, n in O:
        if genre == "area" or genre == "line" and t != "label":
            continue
        if t in ORIENTES and "-orient" not in options:
            dit(VOIR, "%s sans orientation" % ORIENTES[t], f, n, s["nom"])
        if t == "air-draught":
            if sous not in ("summer", "winter"):
                dit(INFO, "courant d'air sans saison", f, n, s["nom"])
            if "-scale" not in options:
                dit(INFO, "courant d'air sans intensité (-scale xs à xl)", f,
                    n, s["nom"])
        if t == "station" and "-name" not in options:
            dit(VOIR, "station du dessin sans nom", f, n, s["nom"])
        if t in TEXTES:
            m = _CONTENU.search(options)
            if m:
                T.append((L.relatif(f), n, s["nom"], t, re.sub(
                    r"\s+", " ", re.sub(r"<[^>]*>", " ",
                                        m[1] or m[2] or m[3])).strip()))
            elif t != "altitude":
                dit(VOIR, "%s sans texte ni valeur" % t, f, n, s["nom"])
