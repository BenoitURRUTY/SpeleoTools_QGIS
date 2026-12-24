# -*- coding: utf-8 -*-
"""Therion : fichiers .th et .thconfig, avec tout ce qu'ils appellent.

Seules les mesures sont relues : visées, points fixes, raccords, entrées. Les
scraps, maps et layouts sont sautés. Contrôlé en comparant les coordonnées à
celles que Therion calcule. Les réglages (unités, étalonnage, styles de
données) sont ceux du lecteur Survex, dont Therion a repris la syntaxe.
"""
import os
import re

from .modele import (Cavite, ErreurFormat, Releve, decoder, faire_date,
                     lire_octets, nombre)
from .survex import Etat, Lecteur as _Survex, UNITES

DEBUT = {"centreline", "centerline"}
FIN = {"endcentreline", "endcenterline"}
# blocs sans mesures, sautés jusqu'à leur fin
BLOCS = {"map", "scrap", "layout", "lookup", "surface", "comment", "line",
         "area"}
MUETTES = {"encoding", "explo-date", "explo-team", "grade", "infer", "mark",
           "walls", "vthreshold", "sd", "instrument", "break", "join",
           "group", "endgroup", "require", "export", "select", "unselect",
           "maps", "maps-offset", "system", "language", "cs-def", "log",
           "text", "sketch-warp", "sketch-colors", "setup3d", "statistics",
           "date-format", "station-names", "revise", "loop-closure"}
UNITES.update({"meter": 1.0, "metre": 1.0, "m": 1.0, "cm": 0.01,
               "centimeters": 0.01, "centimetres": 0.01, "foot": 0.3048,
               "ft": 0.3048, "inches": 0.0254, "yard": 0.9144,
               "degree": 1.0, "deg": 1.0, "grad": 0.9, "mil": 0.05625,
               "minute": 1 / 60.0, "min": 1 / 60.0, "percentage": "percent",
               "percent": "percent"})


class EtatTh(Etat):
    def __init__(self, autre=None):
        super().__init__(autre)
        self.casse = "preserve"
        self.ouvert = False             # dans un centreline
        self.sens = None
        self.prefixe = autre.prefixe if autre else ("", "")


class Lecteur(_Survex):
    def __init__(self, chemin):
        super().__init__(chemin)
        self.r = Releve("Therion", chemin)
        self.pile = [(self.racine, None, EtatTh())]
        self.lus = []
        self.bloc = None

    def station(self, t):
        a, b = self.etat.prefixe
        st, ar, reste = t.partition("@")
        return a + st + b + ar + reste

    def casse(self, t):
        return t

    # ── lecture ─────────────────────────────────────────────────────
    def fichier(self, chemin, profondeur=0):
        if profondeur > 40:
            raise ErreurFormat("« input » trop imbriqués.")
        self.fichiers += 1
        self.lus.append(chemin)
        attente = ""
        config = chemin.lower().endswith("config")
        for n, l in enumerate(decoder(lire_octets(chemin)).split("\n"), 1):
            l = attente + l.rstrip("\r")
            if l.endswith("\\"):
                attente = l[:-1] + " "
                continue
            attente = ""
            l = self.sans_commentaire(l).strip()
            if not l:
                continue
            mot = l.split(None, 1)[0].lower()
            if self.bloc:
                if mot == "end" + self.bloc:
                    self.bloc = None
                continue
            self.ligne(l, mot, chemin, profondeur, n, config)

    @staticmethod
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

    def ligne(self, l, mot, chemin, profondeur, n, config):
        if mot in ("source", "input", "load") and (mot != "source"
                                                   or config):
            f = l.split(None, 1)[1].strip().strip('"') if " " in l else ""
            if f:
                self.appeler(f, chemin, profondeur)
            return
        if config:
            if mot in ("layout", "lookup") and " " in l:
                self.bloc = mot
                return
            if mot == "endsource":
                return
        e = self.etat
        if e.ouvert:
            if mot in FIN:
                self.pile.pop()
            elif mot in COMMANDES:
                self.reglages(mot, l, chemin, n)
            elif mot in MUETTES:
                pass
            elif mot in DEBUT:          # centreline imbriqué
                self.ouvrir_bloc()
            else:
                if len(l.split()) < 2:
                    self.r.avertir("%s ligne %d non comprise : « %s »." % (
                        os.path.basename(chemin), n, l[:40]))
                    return
                self.donnees(l, chemin, n)
            return
        if mot in DEBUT:
            self.ouvrir_bloc()
        elif mot == "survey":
            self.survey(l)
        elif mot == "endsurvey":
            if len(self.pile) > 1:
                self.pile.pop()
        elif mot in BLOCS:
            self.bloc = mot
        elif mot == "equate":
            self.reglages(mot, l, chemin, n)
        elif mot == "import":
            self.r.avertir("« %s » : un modèle calculé ne contient pas de "
                           "mesures, il n'est pas relu." % l[:60])
        elif mot not in MUETTES and not config:
            self.ignorees[mot] = self.ignorees.get(mot, 0) + 1

    def ouvrir_bloc(self):
        e = EtatTh()
        e.ouvert = True
        self.pile.append((self.cavite, None, e))

    def survey(self, l):
        mots = [a or b for a, b in re.findall(r'"([^"]*)"|(\S+)', l)]
        nom = mots[1] if len(mots) > 1 else "sans_nom"
        c = self.cavite
        s = next((x for x in c.sous if x.nom == nom), None)
        if s is None:
            s = Cavite(nom)
            s.fichier = self.lus[-1]
            c.sous.append(s)
        opt = {a: b for a, b in zip(mots[2:], mots[3:])
               if a.startswith("-")}
        s.titre = opt.get("-title", s.titre)
        if opt.get("-namespace") == "off":
            s.transparent = True
        self.pile.append((s, nom, EtatTh()))

    def appeler(self, f, chemin, profondeur):
        if f.lower().endswith((".th2", ".xvi")):
            return                      # dessins
        base = os.path.dirname(chemin)
        p = None
        for n in (f, f + ".th"):
            p = p or self.trouver(base, n)
        if p is None:
            self.r.avertir("« %s » introuvable, appelé par %s." % (
                f, os.path.basename(chemin)))
        elif p.lower().endswith((".th", ".thconfig", ".thc")) or \
                "." not in os.path.basename(p):
            self.fichier(p, profondeur + 1)

    def reglage(self, c, a):
        """Dans Therion, un réglage vaut aussi pour les visées inverses, et
        le zéro d'un étalonnage se lit dans l'unité des mesures."""
        e, unites = self.etat, None
        if c == "calibrate":            # garde le zéro tel qu'il est écrit
            unites, e.unites = e.unites, {}
        super().reglage(c, a)
        if unites is not None:
            e.unites = unites
        for q in ("tape", "compass", "clino"):
            for table in (e.unites, e.calib):
                if q in table:
                    table["back" + q] = table[q]

    def valeur(self, quoi, texte):
        v = nombre(texte.strip("()"))
        if v is None:
            return None
        e = self.etat
        zero, echelle = e.calib.get(quoi, (0.0, 1.0))
        u = e.unites.get(quoi, 1.0)
        return (v - zero) * echelle * (1.0 if u == "percent" else u)

    def reglages(self, c, l, chemin, n):
        """Commandes d'un centreline qui changent la lecture."""
        mots = [a or b for a, b in re.findall(r'"([^"]*)"|(\S+)', l)]
        a, e = mots[1:], self.etat
        if c in ("units", "calibrate"):
            if a and a[-1].lower() in ("percentage",):
                a[-1] = "percent"
            self.reglage(c, a)
        elif c == "data":
            self.data(a)
        elif c == "cs":
            e.cs = " ".join(a) or None
        elif c == "extend":
            s = {"right": "right", "left": "left", "normal": "normal",
                 "reverse": "reverse", "vertical": "vertical"}.get(
                     a[0].lower() if a else "")
            if s and len(a) == 1:
                e.sens = s
        elif c == "declination":
            self.declinaison(a)
        elif c == "date":
            d = re.findall(r"\d+", a[0].split("@")[0]) if a else []
            e.date = faire_date(*(d + ["1", "1"])[:3]) if d and len(
                d[0]) == 4 else None
            e.equipe = [] if e.seance is not None else e.equipe
            e.seance = None
        elif c == "team":
            if a:
                e.equipe.append(a[0].replace("/", " "))
            e.seance = None
        elif c == "station-names":
            e.prefixe = tuple((a + ["", ""])[:2])
        elif c == "station":
            if "entrance" in [q.lower() for q in a[2:]] or (
                    len(a) == 2 and a[1].lower() == "entrance"):
                i = [q.lower() for q in a].index("entrance")
                if i < 1 or a[i - 1].lower() != "not":
                    self.cavite.entrees[self.station(a[0])] = \
                        a[1] if len(a) > 2 else ""
        elif c == "fix":
            v = [nombre(q) for q in a[1:4]]
            if len(v) == 3 and None not in v:
                k = self.cavite
                if k.fixes and k.cs != e.cs:
                    # un seul système par cavité : le point garde le sien
                    k.fixes.append((self.station(a[0]),) + tuple(v)
                                   + ("cs " + (e.cs or "local"),))
                    self.autres_cs = True
                else:
                    k.cs = e.cs
                    k.fixes.append((self.station(a[0]),) + tuple(v) + ("",))
        elif c == "equate":
            s = [self.station(q) for q in a]
            if len(s) > 1:
                self.cavite.egalites += [(s[0], q) for q in s[1:]]
        elif c == "flags":
            self.commande(l, chemin, 0)

    def declinaison(self, a):
        e = self.etat
        e.seance = None
        v = [q.strip("[]") for q in a if q.strip("[]")]
        if not v or v[0] == "-":
            e.decl = None
            return
        u = UNITES.get(v[-1].lower(), 1.0) if nombre(v[-1]) is None else 1.0
        v = [q for q in v if nombre(q) is not None or re.match(
            r"\d{4}\.", q)]
        if len(v) == 1:
            e.decl = (nombre(v[0]) or 0.0) * u
        else:
            e.decl = None
            self.r.avertir("Déclinaison variable avec la date : recalculée "
                           "d'après la date de chaque séance.")

    def visee(self, d, chemin, n):
        super().visee(d, chemin, n)
        s = self.etat.seance
        if s is None or not s.visees or s.visees[-1].ligne != n:
            return
        v = s.visees[-1]
        v.sens = self.etat.sens
        if any(k in d for k in ("left", "right", "up", "down")):
            v.dims = tuple(self.valeur(k, d[k]) if k in d else None
                           for k in ("left", "right", "up", "down"))
        v.commentaire = v.commentaire or ""

    def data(self, a):
        a = [{"length": "tape", "backlength": "backtape",
              "dimensions": "passage"}.get(q.lower(), q) for q in a]
        if a and a[0].lower() == "topofil":
            a[0] = "normal"
        super().data(a)
        self.etat.seance = None if self.etat.style == "cartesian" else \
            self.etat.seance


COMMANDES = {"units", "calibrate", "data", "cs", "extend", "declination",
             "date", "team", "station-names", "station", "fix", "equate",
             "flags"}


def lire(chemin, **_):
    L = Lecteur(chemin)
    L.fichier(chemin)
    r, c = L.r, L.racine
    # un seul survey : c'est lui, la cavité
    if len(c.sous) == 1 and not (c.seances or c.egalites or c.fixes):
        c = c.sous[0]
    r.cavites.append(c)
    r.fichiers = L.lus
    if not any(True for k in r.toutes() for _ in k.visees()):
        raise ErreurFormat("aucune visée dans ce fichier Therion. " + " ".join(
            q for q in r.avertissements if "introuvable" in q))
    for k, n in sorted(L.ignorees.items()):
        r.avertir("Commande « %s » non prise en compte (%d fois)." % (k, n))
    if L.fichiers > 1:
        r.informer("%d fichiers lus." % L.fichiers)
    return r
