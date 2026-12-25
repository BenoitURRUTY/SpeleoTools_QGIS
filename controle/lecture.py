# -*- coding: utf-8 -*-
"""Lire tout un projet Therion en gardant, pour chaque visée, son fichier, sa
ligne et ses valeurs telles qu'elles sont écrites.

Le lecteur de `conversion/therion.py` rend des mesures à convertir ; celui-ci
sert à dire où est une erreur. Les deux doivent donner les mêmes vecteurs : un
essai le vérifie.
"""
import collections
import copy
import math
import os
import re

ANGLE = dict.fromkeys(("deg", "degree", "degrees"), 1.0)
# pour Therion comme pour Survex, un « mil » est un grade
ANGLE.update(dict.fromkeys(("grad", "grads", "gon", "mil", "mils"), .9))
ANGLE.update(dict.fromkeys(("min", "minute", "minutes"), 1 / 60.))
LONGUEUR = dict.fromkeys(("m", "meter", "meters", "metre", "metres"), 1.0)
LONGUEUR.update(dict.fromkeys(("cm", "centimeter", "centimeters", "centimetre",
                               "centimetres"), .01))
LONGUEUR.update(dict.fromkeys(("in", "inch", "inches"), .0254))
LONGUEUR.update(dict.fromkeys(("ft", "feet", "foot", "feets"), .3048))
LONGUEUR.update(dict.fromkeys(("yd", "yard", "yards"), .9144))
POURCENT = -1.0
ALIAS = {"tape": "length", "backtape": "backlength", "bearing": "compass",
         "backbearing": "backcompass", "gradient": "clino",
         "backgradient": "backclino", "counter": "count",
         "fromcounter": "fromcount", "tocounter": "tocount",
         "dz": "depthchange", "ceiling": "up", "floor": "down",
         "easting": "x", "northing": "y", "altitude": "z", "dx": "x",
         "dy": "y"}
STYLES = ("normal", "topofil", "diving", "cylpolar", "cartesian", "nosurvey")
#: commandes d'un centreline qui ne sont pas des mesures
MUETTES = {"extend", "sd", "grade", "infer", "instrument", "mark", "walls",
           "vthreshold", "copyright", "explo-team", "grid-angle", "comment",
           "author", "title", "require", "statistics"}
#: dossiers où l'on range ce qui ne sert plus
IGNORES = re.compile(r"(?i)(^|[\\/])(archives?[^\\/]*|old|ancien[^\\/]*|minutes"
                     r"|sauvegardes?|resultats_boite|outputs?|\.git)([\\/]|$)")

#: de, vers : « station@survey » ; L, az, pente : mètres et degrés ;
#: v : vecteur est, nord, haut, avant déclinaison ; brut : valeurs écrites
Visee = collections.namedtuple(
    "Visee", "de vers L az pente v bloc fichier ligne survey drapeaux brut")
Bloc = collections.namedtuple(
    "Bloc", "survey fichier ligne date equipe declinaison")
Fixe = collections.namedtuple("Fixe", "station xyz cs fichier ligne")
Raccord = collections.namedtuple("Raccord", "stations fichier ligne rang")


def nombre(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def decouper(l):
    """Mots d'une ligne, en respectant "guillemets" et [crochets]."""
    return [a or b or c for a, b, c in re.findall(
        r'"([^"]*)"|(\[[^\]]*\])|([^\s"]+)', l)]


def sans_commentaire(l):
    if "#" not in l:
        return l
    dedans = False
    for i, c in enumerate(l):
        if c == '"':
            dedans = not dedans
        elif c == "#" and not dedans:
            return l[:i]
    return l


def court(station):
    return station.split("@")[0]


class Lecture:
    """Le projet, depuis ses fichiers principaux, en suivant les `input`."""

    def __init__(self, principaux, racine=None):
        self.visees, self.blocs = [], []
        self.raccords, self.fixes = [], []
        self.scraps, self.maps, self.fichiers = {}, {}, []
        self.entrees, self.alertes, self.compteurs = {}, [], []
        self.titres = {}
        self.plat = []              # le projet sans dessins, ligne à ligne
        if isinstance(principaux, str):
            principaux = [principaux]
        self.racine = os.path.abspath(racine or os.path.dirname(
            principaux[0]))
        for f in principaux:
            self._fichier(os.path.abspath(f), [])

    # ── noms ────────────────────────────────────────────────────────
    @staticmethod
    def _absolu(nom, pile):
        """'1@a' dans b.c : '1@a.b.c'."""
        st, _, sv = nom.partition("@")
        ici = ".".join(reversed(pile))
        return st + "@" + ".".join(x for x in (sv, ici) if x)

    def relatif(self, f):
        try:
            return os.path.relpath(f, self.racine)
        except ValueError:                           # autre disque
            return f

    def _alerte(self, quoi, chemin, n, detail):
        self.alertes.append((quoi, self.relatif(chemin), n, detail))

    # ── fichiers ────────────────────────────────────────────────────
    @staticmethod
    def _lignes(chemin):
        with open(chemin, "rb") as f:
            brut = f.read()
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                t = brut.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        t = t.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        i = 0
        while i < len(t):
            l, n = t[i], i + 1
            while l.rstrip().endswith("\\") and i + 1 < len(t):
                i += 1
                l = l.rstrip()[:-1] + " " + t[i]
            yield n, sans_commentaire(l).strip()
            i += 1

    def _fichier(self, chemin, pile):
        if len(self.fichiers) > 5000:
            raise ValueError("« input » en boucle dans %s." % chemin)
        self.fichiers.append(chemin)
        carte = c = saute = None
        copie = False                    # le bloc sauté va-t-il dans `plat` ?
        for n, l in self._lignes(chemin):
            if not l:
                continue
            w = decouper(l) or [l]
            k = w[0].lower()
            if saute:
                if copie:
                    self.plat.append(l)
                if k == saute:
                    saute, copie = None, False
            elif carte is not None:
                if k == "endmap":
                    carte = None
                elif k not in ("break", "preview"):
                    carte.append((w[0], ".".join(reversed(pile)), chemin, n))
            elif c is not None:
                self.plat.append(l)
                if k in ("endcenterline", "endcentreline"):
                    c = None
                else:
                    c = self._centerline(c, w, l, pile, chemin, n)
            elif k in ("input", "load"):
                self._appeler(w[1] if len(w) > 1 else "", chemin, n, pile)
            elif k == "survey" and len(w) > 1:
                pile = pile + [w[1]]
                self.plat.append(re.sub(r"\s-entrance\s+\S+", "", l))
                opt = dict(zip(w[2:], w[3:]))
                cle = ".".join(reversed(pile))
                self.titres[cle] = opt.get("-title",
                                           self.titres.get(cle, ""))
                if "-entrance" in opt:
                    self.entrees.setdefault(
                        self._absolu(opt["-entrance"], pile), "")
            elif k == "endsurvey":
                pile = pile[:-1]
                self.plat.append("endsurvey")
            elif k in ("centerline", "centreline"):
                c = dict(u=dict(length=1., compass=1., clino=1., count=1.,
                                depth=1., x=1., y=1., z=1.),
                         cal={}, style=None, ordre=[], drapeaux=set(),
                         date=None, equipe=[], decl=None, bloc=None, ligne=n,
                         cs=None, prefixe=("", ""), avant=None, tampon=[],
                         groupes=[])
                self.plat.append("centerline")
            elif k == "scrap" and len(w) > 1:
                m = re.search(r"-proj(?:ection)?\s+(\[[^\]]*\]|\S+)", l)
                self.scraps[self._absolu(w[1], pile)] = (
                    m[1] if m else "plan", chemin, n)
                saute = "endscrap"
            elif k == "map" and len(w) > 1:
                carte = self.maps.setdefault(self._absolu(w[1], pile), [])
            elif k in ("surface", "layout", "comment", "lookup"):
                saute = "end" + k
            elif k == "grade":           # une précision maison sert ensuite
                saute, copie = "endgrade", True
                self.plat.append(l)
            elif k == "equate":
                self._raccord(w, chemin, n, pile, len(self.plat))
                self.plat.append(l)
            elif k == "import":
                self._alerte("« import » non relu ici (Therion, lui, le prend "
                             "en compte)", chemin, n, l)

    def _appeler(self, nom, chemin, n, pile):
        f = os.path.normpath(os.path.join(os.path.dirname(chemin),
                                          nom.replace("\\", "/")))
        if not os.path.isfile(f) and os.path.isfile(f + ".th"):
            f += ".th"
        if not os.path.isfile(f):
            self._alerte("fichier appelé introuvable", chemin, n, nom)
            return
        try:
            la = os.listdir(os.path.dirname(f) or ".")
        except OSError:
            la = []
        if la and os.path.basename(f) not in la:
            self._alerte("majuscules différentes du nom du fichier (bloque "
                         "sous Linux et Mac)", chemin, n, nom)
        self._fichier(f, pile)

    def _raccord(self, w, chemin, n, pile, rang, prefixe=("", "")):
        E = [self._nom(x, prefixe, pile) for x in w[1:]]
        if len(E) > 1:
            self.raccords.append(Raccord(E, self.relatif(chemin), n, rang))

    def _nom(self, s, prefixe, pile):
        if s in (".", "-"):
            return s
        st, ar, sv = s.partition("@")
        return self._absolu(prefixe[0] + st + prefixe[1] + ar + sv, pile)

    # ── centreline ──────────────────────────────────────────────────
    def _centerline(self, c, w, l, pile, chemin, n):
        k = w[0].lower()
        if k == "group":                         # réglages à rétablir ensuite
            garde = {x: copy.copy(y) for x, y in c.items() if x != "groupes"}
            c["groupes"].append(garde)
            return c
        if k == "endgroup":
            if c["groupes"]:
                garde = c["groupes"].pop()
                garde["groupes"] = c["groupes"]
                return garde
            return c
        if k == "date":
            c["date"], c["bloc"] = (w[1] if len(w) > 1 else None), None
        elif k == "team" and len(w) > 1:
            if c["bloc"] is not None:            # équipe d'une autre séance
                c["equipe"], c["bloc"] = [], None
            c["equipe"].append(w[1].replace("/", " "))
        elif k == "declination" and len(w) > 1:
            c["decl"] = None if w[1] == "-" else w[1]
            c["bloc"] = None
        elif k == "cs":
            c["cs"] = w[1] if len(w) > 1 else None
        elif k == "fix" and len(w) > 1:
            self.fixes.append(Fixe(
                self._nom(w[1], c["prefixe"], pile),
                [nombre(x) for x in w[2:5]], c["cs"], self.relatif(chemin),
                n))
        elif k == "station" and len(w) > 2:
            q = [x.lower() for x in w[2:]]
            if "entrance" in q and q[q.index("entrance") - 1] != "not":
                m = re.search(r'"([^"]*)"', l)
                self.entrees[self._nom(w[1], c["prefixe"], pile)] = \
                    m[1] if m else ""
        elif k == "equate":
            self._raccord(w, chemin, n, pile, len(self.plat) - 1,
                          c["prefixe"])
        elif k == "station-names":
            q = [a if a or not b else b for a, b in re.findall(
                r'"([^"]*)"|(\S+)', l)][1:] + ["", ""]
            c["prefixe"] = tuple("" if x == "[]" else x for x in q[:2])
        elif k == "units":
            self._unites(c, w, l, chemin, n)
        elif k == "calibrate":
            v = [nombre(x) for x in w[1:] if nombre(x) is not None]
            for x in w[1:]:
                if nombre(x) is None and v:
                    x = ALIAS.get(x.lower(), x.lower())
                    c["cal"][x] = (v[0], v[1] if len(v) > 1 else 1.)
                    c["cal"].pop("back" + x, None)
        elif k == "flags":
            non = False
            for x in w[1:]:
                x = {"approx": "approximate"}.get(x.lower(), x.lower())
                if x == "not":
                    non = True
                    continue
                (c["drapeaux"].discard if non else c["drapeaux"].add)(x)
                non = False
        elif k == "data" and len(w) > 1:
            c["style"] = w[1].lower()
            c["ordre"] = [ALIAS.get(x.lower(), x.lower()) for x in w[2:]]
            c["avant"], c["tampon"] = None, []
        elif k == "break":
            c["avant"], c["tampon"] = None, []
        elif k not in MUETTES and not k.startswith("explo-") and \
                c["style"] in STYLES:
            avant = len(self.visees)
            self._mesure(c, w, pile, chemin, n)
            # une antenne ne change rien au calcul, et des dizaines de
            # milliers ralentissent Survex cent fois
            if len(self.visees) > avant and "newline" not in c["ordre"] and \
                    {self.visees[-1].de, self.visees[-1].vers} & {".", "-"}:
                self.plat[-1] = "# antenne"
        return c

    def _unites(self, c, w, l, chemin, n):
        q = w[1:]
        if not q:
            return
        u = q[-1].lower()
        f = nombre(q[-2]) if len(q) > 2 else None
        val = ANGLE.get(u, LONGUEUR.get(u))
        if u in ("percent", "percentage"):
            val = POURCENT
        if val is None:
            self._alerte("unité inconnue", chemin, n, l)
            return
        for x in q[:-2] if f is not None else q[:-1]:
            x = ALIAS.get(x.lower(), x.lower())
            c["u"][x] = val * (f or 1.)
            c["u"].pop("back" + x, None)
            if x == "position":
                c["u"].update(x=val, y=val, z=val)

    def _mesure(self, c, w, pile, chemin, n):
        o = c["ordre"]
        if "newline" in o:               # une ligne station, une ligne visée
            i = o.index("newline")
            c["tampon"].append(w)
            if len(c["tampon"]) == 1:
                c["avant"] = dict(zip(o[:i], w)).get("station")
                return
            if len(c["tampon"]) == 2:
                return
            d = dict(zip(o[i + 1:], c["tampon"][1]))
            a, b = c["avant"], dict(zip(o[:i], w)).get("station")
            c["tampon"], c["avant"] = [w], b
        else:
            d = dict(zip(o, w))
            if "station" in d and "from" not in d:
                a, b = c["avant"], d["station"]
                c["avant"] = b
            else:
                a, b = d.get("from"), d.get("to")
        if a is None or b is None or (len(w) < 3 and c["style"] != "nosurvey"
                                      and "newline" not in o):
            return
        style = c["style"]
        ici = ".".join(reversed(pile))

        def val(x):
            s = d.get(x)
            if s is None:
                return None
            if x in ("clino", "backclino") and s.lower() in (
                    "up", "+", "u", "down", "d", "-v", "+v", "level", "h"):
                return 90. if s.lower() in ("up", "+", "u", "+v") else \
                    -90. if s.lower() in ("down", "d", "-v") else 0.
            v = nombre(s)
            if v is None:
                return None
            base = x[4:] if x.startswith("back") else "count" if \
                x.endswith("count") else "depth" if x == "depthchange" else x
            zero, k = c["cal"].get(x, c["cal"].get(base, (0., 1.)))
            u = c["u"].get(x, c["u"].get(base, 1.))
            v = (v - zero) * k
            return math.degrees(math.atan(v / 100)) if u == POURCENT else v * u
        L, retour = val("length"), val("backlength")
        if L is not None and retour is not None:
            L = (L + retour) / 2
        if L is None and "tocount" in d and "fromcount" in d:
            p, q = nombre(d["fromcount"]), nombre(d["tocount"])
            if p is not None and q is not None:
                # le compteur est repassé par zéro
                tour = 10 ** max(4, len(d["fromcount"].split(".")[0])) \
                    if q < p else 0
                L = (q - p + tour) * c["cal"].get("count", (0., 1.))[1] \
                    * c["u"]["count"]
                self.compteurs.append((ici, a, b, p, q,
                                       self.relatif(chemin), n))
        az, retour = val("compass"), val("backcompass")
        if retour is not None:
            retour = (retour + 180) % 360
            az = retour if az is None else (
                az + ((retour - az + 180) % 360 - 180) / 2) % 360
        pente, retour = val("clino"), val("backclino")
        if retour is not None:
            pente = -retour if pente is None else (pente - retour) / 2
        dz = val("depthchange")
        if dz is None and "todepth" in d and "fromdepth" in d:
            p, q = nombre(d["fromdepth"]), nombre(d["todepth"])
            dz = None if None in (p, q) else (q - p) * c["u"]["depth"]
        if style == "cartesian":
            v = [val(x) or 0. for x in "xyz"]
            L = math.sqrt(sum(x * x for x in v))
            az = math.degrees(math.atan2(v[0], v[1])) % 360
            pente = math.degrees(math.asin(v[2] / L)) if L else 0.
        elif style == "nosurvey" or L is None:
            v = None
        elif style in ("diving", "cylpolar") and dz is not None:
            h = L if style == "cylpolar" else math.sqrt(max(
                0., L * L - dz * dz))
            r = math.radians(az or 0.)
            v = [h * math.sin(r), h * math.cos(r), dz]
            L = math.hypot(h, dz)
            pente = math.degrees(math.atan2(dz, h))
        else:
            pente = pente or 0.
            v = list(vecteur(L, az, pente))
        if c["bloc"] is None:
            c["bloc"] = len(self.blocs)
            self.blocs.append(Bloc(ici, self.relatif(chemin), c["ligne"],
                                   c["date"], list(c["equipe"]), c["decl"]))
        drapeaux = set(c["drapeaux"])
        if {a, b} & {".", "-"}:
            drapeaux.add("splay")
        self.visees.append(Visee(
            self._nom(a, c["prefixe"], pile), self._nom(b, c["prefixe"], pile),
            L, az, pente, v, c["bloc"], self.relatif(chemin), n, ici,
            frozenset(drapeaux), d))

    # ── graphe ──────────────────────────────────────────────────────
    def vraies(self):
        """Les visées de cheminement, sans les antennes."""
        return [v for v in self.visees if "splay" not in v.drapeaux]

    def classes(self, sauf=()):
        """Fonction : station → une même station pour celles qu'un `equate`
        confond. `sauf` : rangs de raccords à ignorer."""
        u = Union()
        for i, r in enumerate(self.raccords):
            if i not in sauf:
                for e in r.stations[1:]:
                    u.unir(r.stations[0], e)
        return u

    def texte_plat(self, sauf=()):
        """Le projet en un fichier, sans dessins ni surface."""
        ote = {self.raccords[i].rang for i in sauf}
        return "encoding utf-8\n" + "\n".join(
            "# raccord défait" if i in ote else l
            for i, l in enumerate(self.plat)) + "\n"

    def trouver(self, nom):
        """Nom complet d'une station écrite plus court. Lève ValueError."""
        connus = {s for v in self.vraies() for s in (v.de, v.vers)}
        connus |= {f.station for f in self.fixes}
        nom = nom.strip()
        if nom in connus:
            return nom
        a, _, b = nom.partition("@")
        q = sorted(k for k in connus if court(k) == a and (
            not b or dans(k.partition("@")[2], b)))
        if len(q) == 1:
            return q[0]
        raise ValueError("Station « %s » : %s" % (nom, "introuvable." if not q
                         else "plusieurs possibles, précisez : %s%s" % (
                             ", ".join(q[:6]), "…" if len(q) > 6 else "")))


class Union:
    """Ensembles disjoints ; s'appelle comme une fonction."""

    def __init__(self):
        self.p = {}

    def __call__(self, x):
        p = self.p
        p.setdefault(x, x)
        while p[x] != x:
            p[x] = p[p[x]]
            x = p[x]
        return x

    def unir(self, a, b):
        self.p[self(b)] = self(a)


def dans(survey, cle):
    """Le survey « a.b.c » est-il « cle », ou dedans ?"""
    return "." + cle + "." in "." + survey + "."


def vecteur(L, az, pente):
    r, p = math.radians(az or 0.), math.radians(pente or 0.)
    return (L * math.cos(p) * math.sin(r), L * math.cos(p) * math.cos(r),
            L * math.sin(p))
