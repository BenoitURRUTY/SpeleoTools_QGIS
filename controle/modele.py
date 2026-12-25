# -*- coding: utf-8 -*-
"""Le projet calculé par Therion : positions, visées, journal des boucles."""
import collections
import os
import shutil
import tempfile

from .. import therion_core as tc
from ..atlas import shp
from ..atlas.lecture import systeme
from .lecture import Lecture


class ErreurControle(Exception):
    """Un problème à dire tel quel à l'utilisateur."""

    claire = True


class Projet:
    """Un thconfig, ses fichiers, et de quoi le faire calculer."""

    def __init__(self, chemin, executable=None, dire=lambda _t: None):
        self.config = tc.Thconfig.lire(chemin)
        self.dossier = self.config.dossier
        self.executable, self.dire = executable, dire
        principaux = []
        for c in self.config.commandes():
            if c.actif and c.nom == "source" and len(c.mots) > 1:
                f = os.path.normpath(os.path.join(self.dossier, tc.nu(
                    c.mots[1]).replace("\\", "/")))
                if not os.path.isfile(f) and os.path.isfile(f + ".th"):
                    f += ".th"
                if os.path.isfile(f):
                    principaux.append(f)
        if not principaux:
            raise ErreurControle("Ce thconfig n'appelle aucun fichier .th : il "
                                 "manque une ligne « source ».")
        self.lu = Lecture(principaux, self.dossier)
        if not self.lu.visees:
            raise ErreurControle("Aucune visée dans ce projet.")
        self.cs = systeme(self.config)
        self.epsg = tc.code_epsg(self.cs)
        self._etages()

    # ── cavités ─────────────────────────────────────────────────────
    def _etages(self):
        """Quels surveys sont des cavités, lesquels des réseaux."""
        from ..atlas.lecture import etages
        chemins = {tuple(reversed(v.survey.split("."))) for v in
                   self.lu.vraies()}
        titres = {tuple(reversed(k.split("."))): t
                  for k, t in self.lu.titres.items()}
        self.racine, self.reseaux = etages(chemins, titres)
        self._titres = titres

    def _titre(self, p):
        from ..atlas.lecture import propre
        return propre(self._titres.get(p) or (p[-1] if p else ""))

    @property
    def nom(self):
        return self._titre(self.racine) or os.path.basename(self.dossier)

    def cavite(self, survey):
        """Nom affiché de la cavité d'un survey « a.b.racine »."""
        p = tuple(reversed(survey.split(".")))
        return self._titre(p[:len(self.racine) + (2 if self.reseaux else 1)])

    def cavite_de(self, station):
        return self.cavite(station.partition("@")[2])

    def reseau(self, survey):
        if not self.reseaux:
            return ""
        p = tuple(reversed(survey.split(".")))
        return self._titre(p[:len(self.racine) + 1])

    # ── calcul ──────────────────────────────────────────────────────
    def calculer(self, sauf=()):
        """Fait calculer le projet ; `sauf` : rangs de raccords à défaire."""
        if not self.executable:
            raise ErreurControle("Therion est introuvable sur cet "
                                 "ordinateur.")
        d = tempfile.mkdtemp(prefix="speleotools_")
        try:
            with open(os.path.join(d, "plat.th"), "w", encoding="utf-8",
                      newline="\n") as f:
                f.write(self.lu.texte_plat(sauf))
            conf = os.path.join(d, "calcul.thconfig")
            with open(conf, "w", encoding="utf-8", newline="\n") as f:
                f.write("encoding utf-8\n%ssource plat.th\nexport model -fmt "
                        "esri -disable walls -o m\n" % (
                            "cs %s\n" % self.cs if self.cs else ""))
            _ok, texte = tc.compiler(conf, self.executable, 1800)
            log = os.path.join(d, "therion.log")
            if os.path.isfile(log):
                texte += "\n" + tc.lire_texte(log)[0]
            f = os.path.join(d, "m", "shots3d.shp")
            if not os.path.isfile(f):
                e = tc.lire_journal(texte)["erreurs"]
                raise ErreurControle("Therion n'a pas pu calculer ce projet. "
                                     + ((tc.expliquer(e[0]["message"])
                                         or e[0]["message"]) if e else ""))
            tirs = shp.lire(f, textes=("_SURVEY", "_FROM", "_TO"))
            stations = shp.lire(os.path.join(d, "m", "stations3d.shp"),
                                textes=("_SURVEY", "_NAME"))
        finally:
            shutil.rmtree(d, ignore_errors=True)
        return Modele(self, tirs, stations, texte, sauf)


Tir = collections.namedtuple("Tir", "a b survey double approx surface")


class Modele:
    """`positions` : station → (x, y, z) ; `paires` : [(Visee, Tir)]."""

    def __init__(self, projet, tirs, stations, journal, sauf):
        L = projet.lu
        self.boucles = tc.lire_journal(journal)["boucles"]
        S = []
        for a, parts in tirs:
            if a.get("_SPLAY") or not parts:
                continue
            p = parts[0]
            S.append(Tir(tuple(p[0]), tuple(p[-1]), a["_SURVEY"],
                         bool(a.get("_DUPLICATE")), bool(a.get("_APPROXIM_")),
                         bool(a.get("_SURFACE"))))
        self.positions = P = {}
        for a, parts in stations:
            if a["_NAME"] not in ("", ".", "-") and parts:
                P["%s@%s" % (a["_NAME"], a["_SURVEY"])] = tuple(parts[0][0])
        # L'export abîme les noms du genre « 1.10 », rangés comme des nombres :
        # on suit l'ordre des visées, qui est celui des fichiers.
        V = L.vraies()
        self.par_nom = len(V) != len(S) or any(
            not _meme(v.survey, s.survey) for v, s in zip(V, S))
        if not self.par_nom:
            self.paires = list(zip(V, S))
            for v, s in self.paires:
                P[v.de], P[v.vers] = s.a, s.b
        else:
            self.paires = [(v, Tir(P[v.de], P[v.vers], v.survey,
                                   "duplicate" in v.drapeaux,
                                   "approximate" in v.drapeaux,
                                   "surface" in v.drapeaux))
                           for v in V if v.de in P and v.vers in P]
        # les stations d'un `equate` sont au même endroit
        self.classe = c = L.classes(sauf)
        rep = {}
        for k in list(P):
            rep.setdefault(c(k), P[k])
        for r in L.raccords:
            for e in r.stations:
                if e not in P and c(e) in rep:
                    P[e] = rep[c(e)]


def _meme(a, b):
    """Deux noms de survey, dont l'un a pu passer pour un nombre."""
    if a == b:
        return True
    try:
        return float(a) == float(b)
    except ValueError:
        return False
