# -*- coding: utf-8 -*-
"""Mise en page : le plan d'ensemble sur une feuille, et l'atlas à feuilleter."""
import collections
import datetime
import json
import math
import os
import re
import unicodedata

import numpy as np

from . import etiquettes as et
from . import liens, planches
from .lecture import ErreurAtlas
from .papier import (BLANC, COURANTS, FORMATS, GRIS, PT, ROUGE, Feuille, Vue,
                     dimensions, equivalent, libelle, police_conseillee,
                     proche)
from .rendu import (Rendu, barre, longueur_barre, niveaux, nord,
                    quadrillage)

ECHELLES = (100, 200, 250, 500, 750, 1000, 1500, 2000, 2500, 4000, 5000, 7500,
            10000, 15000, 20000, 25000, 50000, 100000)
#: Au-delà, on ne dessine plus les symboles : ils se toucheraient.
DETAIL = 1500
MOIS = ("janvier février mars avril mai juin juillet août septembre octobre "
        "novembre décembre").split()

#: Façon de ranger les planches ; un atlas rangé autrement est refait.
ORDRE = 2

#: Tout ce qui se choisit. Gardé dans un fichier à côté des PDF.
DEFAUTS = dict(
    titre="", lieu="", auteurs="", credit="", note="", police="",
    couleurs="reseau", ecarts="", coupe=False, coupe_projection="",
    coupe_format="auto", coupe_echelle=0,
    double=False, double_format="A3", double_echelle=0,
    plan=True, plan_format="auto", plan_echelle=0,
    atlas=True, atlas_format="A4", atlas_echelle=0, garder=True, planches=None)


class Arret(Exception):
    """L'utilisateur a demandé d'arrêter."""


def metres(x):
    """12345.6 : '12 346 m', avec une espace insécable fine."""
    return re.sub(r"(?<=\d)(?=(\d{3})+$)", "\u202f", "%d" % round(x)) + " m"


def date_du_jour():
    j = datetime.date.today()
    return "%d%s %s %d" % (j.day, "er" if j.day == 1 else "",
                           MOIS[j.month - 1], j.year)


def nom_de_fichier(titre):
    """'Réseau du Haut' : 'Reseau_du_Haut'."""
    t = unicodedata.normalize("NFKD", titre.replace("’", " ")).encode(
        "ascii", "ignore")
    return re.sub(r"[^A-Za-z0-9]+", "_", t.decode()).strip("_") or "Cavite"


def echelle_ronde(den):
    return next((e for e in ECHELLES if e >= den * .999), ECHELLES[-1])


class Ouvrage:
    """Ce que le plan et l'atlas ont en commun."""

    def __init__(self, carte, reglages, relief=None, dire=lambda _t: None,
                 avancer=lambda _i, _n: None, arreter=lambda: False,
                 ecarts=()):
        self.c = carte
        self.r = dict(DEFAUTS, **reglages)
        self.r["titre"] = (self.r["titre"].strip() or carte.titre
                           or "Cavité").replace("'", "’")
        self.r["police"] = self.r["police"] or police_conseillee()
        self.relief = relief
        self.dire, self.avancer, self._arreter = dire, avancer, arreter
        self.rendu = Rendu(carte, self.r["couleurs"])
        self.noms = et.lister(self.rendu)
        self.genres = {e["genre"] for e in self.noms} & {"cote", "puits"}
        cotes = [e["t"] for e in self.noms if e["genre"] == "cote"]
        if cotes:
            self.rendu.exemple_cote = cotes[0]
        self.hors_cadre = []
        #: jonctions franchies mais non raccordées : [(xy, xy, texte)]
        self.ecarts = list(ecarts)
        if self.ecarts:
            self.rendu.presents["ecart"] = len(self.ecarts)
            # les longues flèches qu'on dessinait à leur place
            for i, L in carte.lignes.items():
                carte.lignes[i] = [l for l in L if l["type"] != "arrow" or
                                   np.hypot(*(l["p"][0] - l["p"][-1])) < 60]
        self.perdues = []
        self.avec_coupe = ""              # plan et coupe sur la même feuille

    def pause(self):
        if self._arreter():
            raise Arret()

    # ── blocs communs ───────────────────────────────────────────────
    def chiffres(self):
        c = self.c
        t = ["dénivelé %s" % metres(c.zmax - c.zmin)]
        if c.epsg:
            t.append("de %s à %s d’altitude" % (metres(c.zmax),
                                                metres(c.zmin)))
        return metres(c.longueur) + " topographiés", ", ".join(t)

    def lignes_tableau(self):
        """[(genre, titre, longueur, dénivelé, couleur)]"""
        c, R = self.c, []
        teinte = self.rendu.teinte
        if len(c.cavites) < 2:
            return R
        uni = self.r["couleurs"] != "reseau"
        if c.groupes:
            for g, nom, L in c.groupes:
                R.append(("reseau", nom, sum(
                    c.cavites[k]["longueur"] for k in L), None,
                    None if uni else teinte.get(g)))
                R += [("cavite", c.cavites[k]["titre"],
                       c.cavites[k]["longueur"], c.cavites[k]["denivele"],
                       None) for k in L if c.cavites[k]["longueur"]]
        else:
            R = [("cavite", q["titre"], q["longueur"], q["denivele"],
                  None if uni else teinte.get(k)) for k, q in sorted(
                      c.cavites.items(), key=lambda q: -q[1]["longueur"])
                 if q["longueur"]]
        return R

    def tableau(self, F, lignes, x, y, w, corps):
        """Développements et dénivelés ; rend l'ordonnée finale."""
        k = corps * PT
        for i, (genre, nom, L, D, teinte) in enumerate(lignes):
            gros = genre == "reseau"
            if gros and i:
                y += .7 * k
            if teinte:
                F.trait(.15)
                F.fond(teinte, garder=True)
                F.cadre(x, y - .95 * k, 1.5 * k, 1.1 * k)
            corps_ = corps * (1.08 if gros else .95)
            place = w - (5.2 if D is None else 9.6) * k - 2 * k
            t = nom
            while F.largeur(t, corps_, False, gros) > place and len(t) > 4:
                t = t[:-2].rstrip("… ") + "…"
            F.ecrire(t, x + 2 * k, y, corps_, gras=gros)
            F.ecrire(metres(L), x + w * (1 if D is None else 1)
                     - (0 if D is None else 4.6 * k), y, corps_, gras=gros,
                     cale="d")
            if D is not None:
                F.ecrire(metres(D), x + w, y, corps_, GRIS, cale="d")
            y += (1.5 if gros else 1.32) * k
        return y

    @staticmethod
    def hauteur_tableau(lignes, corps):
        return corps * PT * sum(2.2 if g == "reseau" else 1.32
                                for g, *_ in lignes)

    def altitudes(self, F, x, y, w, corps):
        """L'échelle des couleurs quand elles disent l'altitude."""
        c = self.c
        n = 40
        for i in range(n):
            F.fond(self.rendu.par_altitude(
                c.zmin + (i + .5) / n * (c.zmax - c.zmin)))
            F.cadre(x + i * w / n, y, w / n + .05, 2.6)
        F.ecrire(metres(c.zmin), x, y + 2.8 + corps * PT, corps, GRIS)
        F.ecrire("altitude", x + w / 2, y + 2.8 + corps * PT, corps, GRIS,
                 cale="c")
        F.ecrire(metres(c.zmax), x + w, y + 2.8 + corps * PT, corps, GRIS,
                 cale="d")

    def projection(self):
        if not self.c.epsg:
            return "coordonnées locales"
        from qgis.core import QgsCoordinateReferenceSystem
        d = QgsCoordinateReferenceSystem.fromEpsgId(self.c.epsg).description()
        return d.split("/")[-1].strip() or "EPSG:%d" % self.c.epsg

    @staticmethod
    def ecrire_pdf(chemin, faire):
        """Écrit à côté, puis remplace : un PDF ouvert ne gâche rien."""
        essai = chemin + ".tmp"
        try:
            faire(essai)
            os.replace(essai, chemin)
        except PermissionError:
            raise ErreurAtlas("« %s » est ouvert dans un autre programme. "
                              "Fermez-le, puis recommencez."
                              % os.path.basename(chemin))
        finally:
            if os.path.exists(essai):
                os.remove(essai)

    def entrees_visibles(self, v):
        for i in self.c.points:
            for q in self.c.points[i]:
                if q["type"] == "entrance" and v.dedans(q["xy"]):
                    yield q

    # ══════════════════════════════════════════════════════════════
    #   LE PLAN
    # ══════════════════════════════════════════════════════════════
    _CORPS = {"A0": (12.6, 66, 22), "A1": (10.5, 48, 18), "A2": (9, 36, 15),
              "A3": (7.5, 26, 12), "A4": (6.4, 19, 9),
              "A5": (5.4, 14, 7)}

    @classmethod
    def corps_du_format(cls, nom):
        """Corps du texte, du titre, et marge ; entre deux formats courants,
        on prend entre les deux."""
        if nom in cls._CORPS:
            return cls._CORPS[nom]
        k = list(FORMATS)
        return tuple(float(np.interp(
            equivalent(nom), [equivalent(f) for f in k],
            [cls._CORPS[f][i] for f in k])) for i in range(3))

    def _essai_plan(self, F, nom, paysage, detail):
        """Dimensions d'un plan sur ce format : tout sauf l'échelle."""
        corps, titre, M = self.corps_du_format(nom)
        pw, ph = dimensions(nom)
        if paysage and nom in FORMATS:   # une feuille à ses mesures ne tourne pas
            pw, ph = ph, pw
        tete = M + titre * PT * .75 + titre * .36 * PT * 1.9 + 3
        W = pw - 2 * M
        for _ in range(24):
            bas = self._bas_de_plan(F, None, M, 0, W, corps, detail)
            if bas < ph * .36 or corps < 4.8:
                break
            corps *= .95
        haut = tete + 3
        return dict(nom=nom, pw=pw, ph=ph, M=M, corps=corps, titre=titre,
                    haut=haut, W=W, H=ph - haut - bas - M - 5, bas=bas)

    def _bas_de_plan(self, F, den, x, y, W, corps, detail=True):
        """Tableau, légende, auteurs. `den` None : mesure seulement."""
        k = corps * PT
        tete = 1.35 * corps
        lignes = self.lignes_tableau()
        L = self.rendu.legende(self.genres, detail)
        ecart = .03 * W
        # un long tableau se coupe en deux colonnes
        blocs = [lignes]
        if len(lignes) > 14 and W > 250:
            moitie = self.hauteur_tableau(lignes, 1) / 2
            i = min(range(1, len(lignes)), key=lambda i: (abs(
                self.hauteur_tableau(lignes[:i], 1) - moitie)
                - (.6 if lignes[i][0] == "reseau" else 0)))
            blocs = [lignes[:i], lignes[i:]]
        parts = [.37, .33, .24] if len(blocs) > 1 else \
            [.27, .41, .26] if lignes else [0, .56, .38]
        w1, w2, w3 = (p * W for p in parts)
        if not lignes:
            ecart = .06 * W
        colonnes = max(1, min(4, int(w2 / (12.5 + 21 * k * .62))))
        n = math.ceil(len(L) / colonnes)
        pas = max(3.6, 1.75 * k)
        altitude = self.r["couleurs"] == "altitude"
        h_legende = 2.6 * k + n * pas + (12 if altitude else 0)
        x2 = x + (w1 + ecart if lignes else 0)
        x3 = x2 + w2 + ecart
        notes = "Habillage et cheminement : Therion. Export du %s." \
            % date_du_jour()
        if self.hors_cadre:
            notes = "Hors du cadre, loin du réseau : %s%s.\n%s" % (
                ", ".join(self.hors_cadre),
                " (voir l’atlas)" if self.r["atlas"] else "", notes)
        auteurs = self.r["auteurs"].strip()
        texte = "\n".join(q for q in (auteurs, self.r["note"].strip(),
                                      notes) if q)
        corps_a = corps * .88
        h_barre = 15 * corps / 9
        h = max(h_legende + h_barre,
                2.6 * k + max(self.hauteur_tableau(b, corps) for b in blocs),
                2.6 * k + F.hauteur_paragraphe(texte, w3, corps_a))
        if den is None:
            return h
        y0 = y + 1.0 * tete * PT
        y1 = y0 + 2.0 * k
        if lignes:
            F.ecrire("Développement et dénivelé", x, y0, tete, gras=True)
            w = (w1 - (len(blocs) - 1) * 3 * k) / len(blocs)
            for i, b in enumerate(blocs):
                self.tableau(F, b, x + i * (w + 3 * k), y1, w, corps)
        if L:
            F.ecrire("Légende", x2, y0, tete, gras=True)
            self.rendu.dessiner_legende(F, L, x2, y1, w2 / colonnes, colonnes,
                                        pas, corps)
        yb = y1 + n * pas
        if altitude:
            self.altitudes(F, x2, yb, min(w2, 70 * corps / 9), corps * .85)
            yb += 12
        s = corps / 9
        if not self.c.coupe:
            nord(F, x2 + 4 * s, yb + 8 * s, .9 * s)
        m = longueur_barre(den, min(w2 * .5, 90 * s))
        barre(F, x2 + 13 * s, yb + 1 * s, den, m, corps * .85)
        t = "1/%d · %s" % (den, self.c.coupe or self.projection())
        if self._maille_plan:
            t += (" · altitudes tous les %d m" if self.c.coupe
                  else " · quadrillage de %d m") % self._maille_plan
        t += self.avec_coupe
        if self.relief is not None:
            t += " · courbes tous les %d m" % self.relief.pas_courbes(den)[0]
        F.paragraphe(t, x2 + 13 * s, yb + 9.5 * s, w2 - 13 * s, corps * .85)
        F.ecrire("Auteurs" if auteurs else "Sources", x3, y0, tete, gras=True)
        F.paragraphe(texte, x3, y1, w3, corps_a)
        return h

    def choisir_plan(self, F):
        """Format, sens de la feuille, découpage et échelle.

        Quelques petites grottes à l'écart ne doivent pas réduire tout le
        plan : si les laisser hors du cadre fait gagner une échelle, on le
        fait, et on le dit sur la feuille.
        """
        tout = self.c.emprise()
        if self.c.coupe:
            return self._choisir_plan(F, tout)
        erreur = None
        try:
            m = self._choisir_plan(F, tout)
        except ErreurAtlas as e:
            m, erreur = None, e
        emprise, noms = self._sans_les_ecarts()
        if noms and emprise != tout:
            self.hors_cadre = noms
            try:
                q = self._choisir_plan(F, emprise)
                if m is None or q["den"] < m["den"] or \
                        dimensions(q["nom"]) < dimensions(m["nom"]):
                    return q
            except ErreurAtlas:
                pass
            self.hors_cadre = []
        if m is None:
            raise erreur
        return m

    def _sans_les_ecarts(self):
        """Emprise du réseau sans ses groupes minuscules et lointains."""
        Q, rangs, cles = planches.echantillonner(self.rendu, 5.0)
        g = planches.amas(Q, 100.0)
        n = np.bincount(g)
        self.cles_hors = set()
        ecarts = np.nonzero(n < .02 * len(Q))[0]
        if not len(ecarts) or n[ecarts].sum() > .08 * len(Q):
            return None, []
        m = np.isin(g, ecarts)
        noms = {cles[k] for k in np.unique(rangs[m])}
        P, self.cles_hors = Q[~m], noms
        return (*P.min(0), *P.max(0)), sorted(
            self.c.cavites[k]["titre"] for k in noms if k in self.c.cavites)

    @staticmethod
    def echelle_visee(grand):
        """Ce qu'on attend d'une cavité longue de `grand` mètres."""
        return next(e for limite, e in (
            (100, 200), (300, 500), (800, 1000), (2000, 2000), (6000, 2500),
            (15000, 5000), (1e12, 10000)) if grand <= limite)

    def _choisir_plan(self, F, emprise):
        quoi = "coupe" if self.c.coupe else "plan"
        format_ = self.r[quoi + "_format"]
        echelle = self.r[quoi + "_echelle"]
        x0, y0, x1, y1 = emprise
        w, h = max(x1 - x0, 5.0), max(y1 - y0, 5.0)
        grand = max(w, h)
        vise = echelle or self.echelle_visee(grand)
        noms = [format_] if dimensions(format_) else COURANTS
        self._maille_plan = 0
        for nom in noms:
            essais = []
            for paysage in (False, True):
                m = self._essai_plan(F, nom, paysage, vise <= DETAIL)
                if m["H"] < 30:
                    continue
                ecart = m["W"] * .02 + 3
                # on ne coupe le plan que si l'échelle imprimée y gagne
                B = [planches.bandes(w * 1.04, h * 1.04, m["W"], m["H"], ecart,
                                     maxi=n)
                     for n in range(1, 2 if self.c.coupe else 5)]
                vaut = max(echelle_ronde(B[-1][0]), echelle)
                b = next(q for q in B if echelle_ronde(q[0]) <= vaut)
                essais.append((echelle_ronde(b[0]), b[1], b[0], m, b,
                               ecart))
            if not essais:
                continue
            den, _n, _d, m, b, ecart = min(essais, key=lambda q: q[:3])
            if den <= vise or nom == noms[-1]:
                break
        if not essais:
            raise ErreurAtlas("Cette feuille est trop petite.")
        if echelle:
            if den > echelle:
                raise ErreurAtlas(
                    "Au 1/%d, %s ne tient pas sur une feuille %s. Cela tient "
                    "au 1/%d." % (echelle, "la coupe" if self.c.coupe
                                  else "le plan", libelle(nom), den))
            den = echelle
        m.update(den=den, n=b[1], sens=b[2], ecart=ecart,
                 emprise=(x0 - .02 * w, y0 - .02 * h,
                          x1 + .02 * w, y1 + .02 * h))
        return m

    def plan(self, chemin):
        """Écrit le plan d'ensemble, ou la coupe si la carte en est une. Rend
        un résumé."""
        self.dire((self.c.coupe.capitalize() or "Plan d'ensemble") + "…")
        resume = {}

        def faire(essai):
            # une feuille d'essai mesure les textes et choisit le format
            brouillon = Feuille.image(20, 20, self.r["police"], 600)
            try:
                m = self.choisir_plan(brouillon)
            finally:
                brouillon.fin()
            F = Feuille.pdf(essai, m["pw"], m["ph"], self.r["police"],
                            "%s – %s" % (self.r["titre"], "coupe"
                                          if self.c.coupe else "plan"))
            try:
                resume.update(self._dessiner_plan(F, m))
            finally:
                F.fin()
        self.ecrire_pdf(chemin, faire)
        return resume

    def _dessiner_tete(self, F, m, quoi):
        """Titre à gauche, chiffres à droite, un trait dessous."""
        r, M, pw = self.r, m["M"], m["pw"]
        corps = m["titre"]
        n1, n2 = self.chiffres()
        droite = max(F.largeur(n1, corps * .5, gras=True),
                     F.largeur(n2, corps * .27)) + 6
        while F.largeur(r["titre"], corps, gras=True) > pw - 2 * M - droite \
                and corps > 8:
            corps *= .95
        yt = M + m["titre"] * PT * .75
        ys = yt + m["titre"] * .36 * PT * 1.75
        F.ecrire(r["titre"], M, yt, corps, gras=True)
        F.ecrire("  ·  ".join(x for x in (
            r["lieu"].strip(), "%s au 1/%d" % (quoi, m["den"])) if x),
            M, ys, m["titre"] * .36, GRIS)
        F.ecrire(n1, pw - M, yt, m["titre"] * .5, gras=True, cale="d")
        F.ecrire(n2, pw - M, ys, m["titre"] * .27, GRIS, cale="d")
        F.trait(.5 if pw > 500 else .3)
        F.ligne([(M, m["haut"] - 3), (pw - M, m["haut"] - 3)])

    def _maille(self, den, H):
        """Pas du quadrillage, ou des altitudes d'une coupe."""
        return int(max(5, longueur_barre(
            den, max(30, H / 14) if self.c.coupe else 80)))

    def _dessiner_vue(self, F, v, m, detail, obstacles):
        """Le contenu d'un cadre. Rend le nombre de noms posés."""
        if self.relief is not None:
            self.relief.dessiner(F, v)
        if self.c.coupe:
            niveaux(F, v, self._maille_plan, max(7, m["corps"] * .85))
        else:
            quadrillage(F, v, self._maille_plan)
        self.rendu.dessiner(F, v, detail)
        for q in self.entrees_visibles(v):
            x, y = v.P(q["xy"])
            obstacles.append((x - 1.2, y - 1.2, x + 1.2, y + 1.2))
            if not detail:
                self.rendu.symbole(F, x, y, "entrance", q["cap"])
        noms = self.noms if detail else [
            e for e in self.noms if et.important(e)]
        f = ({"A0": 1.9, "A1": 1.5, "A2": 1.2} if self.c.coupe else
             {"A0": 1.32, "A1": 1.15}).get(proche(m["nom"]), 1.0)
        posees, perdues = et.placer(
            F, v, noms, et.Couverture(self.rendu, v), f, 21, obstacles,
            .062, 2.2)
        et.ecrire(F, posees, .7)
        self.perdues += [("coupe" if self.c.coupe else "plan", e["t"])
                         for e in perdues]
        self._ecarts(F, v, 1.1, (.5,))
        F.trait(.35)
        F.cadre(v.ox, v.oy, v.w, v.h)
        return len(posees)

    def _dessiner_plan(self, F, m):
        M, den = m["M"], m["den"]
        self._dessiner_tete(F, m, self.c.coupe or "plan")
        self._maille_plan = self._maille(den, m["H"])
        detail = den <= DETAIL
        V = [Vue(x, y, den, a, b, w, h) for x, y, a, b, w, h in
             planches.cadres(m["emprise"], den, m["n"], m["sens"], M,
                             m["haut"], m["W"], m["H"], m["ecart"])]
        poses = 0
        for i, v in enumerate(V):
            self.pause()
            self.avancer(i, len(V))
            # le cartouche « Partie … »
            poses += self._dessiner_vue(F, v, m, detail, [
                (v.ox, v.oy, v.ox + 34, v.oy + 8)] if len(V) > 1 else [])
        if len(V) > 1:
            self._raccords(F, V, m["sens"])
        self._bas_de_plan(F, den, M, m["haut"] + m["H"] + 5, m["W"],
                          m["corps"], detail)
        self.avancer(1, 1)
        return dict(format=m["nom"], echelle=den, bandes=m["n"],
                    etiquettes=poses)

    def _ecarts(self, F, v, s=1.0, ou=(.3, .7)):
        F.p.save()
        F.restreindre(v.ox, v.oy, v.w, v.h)
        for a, b, texte in self.ecarts:
            self.rendu.jonction_ouverte(F, v, a, b, texte, s, ou)
        F.p.restore()

    @staticmethod
    def _raccords(F, V, sens):
        n = len(V)
        if sens == "ns":
            noms = ["nord"] + ["centre"] * (n - 2) + ["sud"]
        else:
            noms = ["ouest"] + ["centre"] * (n - 2) + ["est"]
        for i, v in enumerate(V):
            t = "Partie " + noms[i] + (" %d" % i if n > 3 and
                                       noms[i] == "centre" else "")
            w = F.largeur(t, 10, gras=True)
            F.trait(.35)
            F.fond(BLANC, garder=True)
            F.cadre(v.ox, v.oy, w + 6, 7)
            F.ecrire(t, v.ox + 3, v.oy + 4.8, 10, gras=True)
        # chaque bande montre où commence la suivante
        for a, b in list(zip(V, V[1:])) + list(zip(V[1:], V)):
            apres = V.index(b) > V.index(a)
            if sens == "ns":
                y = a.P((a.b[0], b.b[3] if apres else b.b[1]))[1]
                Q = [(a.ox, y), (a.ox + a.w, y)]
                ou = (a.ox + a.w - 2, y - .8)
            else:
                x = a.P((b.b[0] if apres else b.b[2], a.b[1]))[0]
                Q = [(x, a.oy), (x, a.oy + a.h)]
                ou = (x - .8, a.oy + a.h - 2)
            if not (a.ox < Q[0][0] + 1 and Q[0][0] < a.ox + a.w and
                    a.oy < Q[0][1] + 1 and Q[0][1] < a.oy + a.h):
                continue
            F.trait(.3, ROUGE, (4, 2))
            F.ligne(Q)
            F.ecrire("suite" if apres else "début de cette partie", *ou, 8,
                     ROUGE, italique=True, cale="d" if sens == "ns" else "g",
                     halo=.6,
                     angle=0 if sens == "ns" else math.pi / 2)

    # ══════════════════════════════════════════════════════════════
    #   L'ATLAS
    # ══════════════════════════════════════════════════════════════
    def preparer_atlas(self):
        """Échelle, planches, petites cavités, index : avant de dessiner."""
        r = self.r
        self.PW, self.PH = dimensions(r["atlas_format"]) or FORMATS["A4"]
        if min(self.PW, self.PH) < 140 or self.PH < 170:
            raise ErreurAtlas("Une page d'atlas fait au moins 140 mm de large "
                              "et 170 mm de haut.")
        self.OX, self.OY = 12, 24
        self.W, self.H = self.PW - 24, self.PH - 71
        x0, y0, x1, y1 = self.c.emprise()
        self.den = den = r["atlas_echelle"] or (
            200 if self.c.longueur < 400 else
            500 if self.c.longueur < 8000 else 750)
        mm = den / 1000.0
        self.tw, self.th = self.W * mm, self.H * mm
        Q, rangs, cles = planches.echantillonner(self.rendu, 4 * mm)
        # petites cavités à l'écart : quatre par page
        self.lw, self.lh = (self.PW - 28) / 2, (self.PH - 89) / 2 - 8
        groupe = planches.amas(Q, 60 * mm)
        petits = []
        for g in range(groupe.max() + 1):
            q = Q[groupe == g]
            if (np.ptp(q[:, 0]) <= (self.lw - 14) * mm
                    and np.ptp(q[:, 1]) <= (self.lh - 14) * mm):
                petits.append(g)
        if len(petits) < 2 or len(petits) == groupe.max() + 1 and \
                len(petits) < 3:
            petits = []
        self.petites = []
        for g in petits:
            m = groupe == g
            q = Q[m]
            n = collections.Counter(rangs[m].tolist())
            self.petites.append(dict(
                centre=((q[:, 0].min() + q[:, 0].max()) / 2,
                        (q[:, 1].min() + q[:, 1].max()) / 2),
                cles=[cles[k] for k, _ in n.most_common(3)]))
        self.petites.sort(key=lambda p: -p["centre"][1])
        m = ~np.isin(groupe, petits)
        Q, rangs = Q[m], rangs[m]
        self.ajoutees = 0
        ancien = r["planches"] or {}
        if ancien.get("ordre") != ORDRE:      # rangées comme avant la 1.14.1
            if ancien and r["garder"]:
                self.dire("Planches rangées et numérotées à neuf, le long du "
                          "réseau.")
            ancien = {}
        if not len(Q):
            self.T = []
        elif (r["garder"] and ancien.get("echelle") == den
                and ancien.get("format") == r["atlas_format"]
                and ancien.get("coins")):
            self.T, self.ajoutees = planches.reprendre(
                ancien["coins"], Q, self.tw, self.th, den)
            self.dire("Planches de l'atlas précédent gardées%s." % (
                ", %d ajoutée(s) à la fin" % self.ajoutees
                if self.ajoutees else ""))
        else:
            self.dire("Découpage en planches…")
            self.T = planches.ranger(planches.etaler(planches.choisir(
                Q, self.tw, self.th, den, 60, self.dire), Q, self.tw, self.th,
                den), self.tw, self.th)
        self.pause()
        bord = planches.BORD * mm
        D = [planches.dans(t, Q, self.tw, self.th, bord) for t in self.T]
        self.contenu = []
        for d in D:
            n = collections.Counter(rangs[d].tolist())
            total = sum(n.values())
            self.contenu.append([cles[k] for k, q in n.most_common(4)
                                 if q > .02 * total])
        # une planche renvoie à celle qui montre la suite, au bord par où la
        # galerie sort
        E = [planches.dans(t, Q, self.tw, self.th, 0) for t in self.T]
        self.voisins = collections.defaultdict(list)
        for i, t in enumerate(self.T):
            dehors = np.column_stack([
                t[0] - Q[:, 0], Q[:, 0] - t[0] - self.tw,
                t[1] - Q[:, 1], Q[:, 1] - t[1] - self.th])
            loin = dehors.max(axis=1)
            sortie = (loin > 0) & (loin < 9 * mm)
            cote = dehors.argmax(axis=1)
            for j in range(len(self.T)):
                m = sortie & E[j]
                if i == j or not (m.any() and (E[i] & E[j]).any()):
                    continue
                n = np.bincount(cote[m], minlength=4)
                k = int(n.argmax())
                self.voisins[i].append(
                    (j, np.median(Q[m & (cote == k)], axis=0), "oesn"[k]))
        self.reglages_planches = dict(
            echelle=den, format=r["atlas_format"], ordre=ORDRE,
            coins=[[round(float(x), 2) for x in t] for t in self.T])

    def _composer(self, F):
        """La liste des pages, dans l'ordre : [(signet ou None, fonction)]."""
        pages = [("Couverture", self._couverture)]
        n = len(self.T)
        plusieurs = n + len(self.petites) > 1
        if plusieurs:
            pages.append(("Tableau d'assemblage", self._assemblage))
        infos = self._infos(F)
        pages += [("Légende et auteurs" if not i else None, f)
                  for i, f in enumerate(infos)]
        lieux = {self._lieu(e) for e in self.noms if self._a_l_index(e)}
        # peu de noms : plus gros
        large = np.digitize(self.PW, (170, 250, 400))
        self.pas_index, self.colonnes = 4.8, (2, 3, 5, 7)[large]
        if len(lieux) > self.colonnes * int((self.PH - 45) / self.pas_index):
            self.pas_index, self.colonnes = 3.35, (3, 4, 6, 9)[large]
        self.par_colonne = int((self.PH - 27 - 18) / self.pas_index)
        k = math.ceil(len(lieux) / (self.par_colonne * self.colonnes)) \
            if plusieurs and len(lieux) > 5 else 0
        pages += [("Index des lieux" if not i else None,
                   lambda F, i=i: self._index(F, i)) for i in range(k)]
        self.p0 = len(pages) + 1
        for i in range(n):
            noms = self._noms_planche(i)
            pages.append(("%d. %s" % (i + 1, " · ".join(noms[:3])),
                          lambda F, i=i: self._planche(F, i)))
        self.p_petites = len(pages) + 1
        k = math.ceil(len(self.petites) / 4)
        pages += [("Petites cavités isolées" if not i else None,
                   lambda F, i=i: self._page_petites(F, i)) for i in range(k)]
        self._remplir_index()
        return pages

    def _a_l_index(self, e):
        return e["genre"] in ("cavite", "nom", "galerie", "puits_nomme") \
            and et.important(e)

    def numero(self, page):
        """Ce qu'on imprime : i, ii… au début, 1, 2… pour les planches, A, B…
        pour les pages de petites cavités."""
        if page >= self.p_petites:
            n = page - self.p_petites
            return chr(65 + n % 26) * (n // 26 + 1)
        if page >= self.p0:
            return str(page - self.p0 + 1)
        return ("i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix",
                "x")[min(page, 10) - 1]

    def _numeros(self, pages_):
        """[5, 6, 7, 12] : « 1–3, 8 » ; les lettres restent à part."""
        chiffres = [p - self.p0 + 1 for p in pages_ if p < self.p_petites]
        return ", ".join([q for q in (_pages(chiffres),) if q] + [
            self.numero(p) for p in pages_ if p >= self.p_petites])

    @staticmethod
    def _lieu(e):
        return re.sub(r"\s+", " ", e["t"].replace("\n", " "))

    def _vue_petite(self, i, ox=0, oy=0):
        k = self.den / 1000.0
        x, y = self.petites[i]["centre"]
        return Vue(x - self.lw * k / 2, y - self.lh * k / 2, self.den,
                   ox, oy, self.lw, self.lh)

    def _vue(self, i):
        return Vue(*self.T[i], self.den, self.OX, self.OY, self.W, self.H)

    def _remplir_index(self):
        self.index = collections.defaultdict(set)
        self.pages_cavite = collections.defaultdict(set)
        vues = [(self.p0 + i, self._vue(i)) for i in range(len(self.T))]
        vues += [(self.p_petites + i // 4, self._vue_petite(i))
                 for i in range(len(self.petites))]
        for e in self.noms:
            if self._a_l_index(e):
                for p, v in vues:
                    if v.dedans((e["x"], e["y"])):
                        self.index[self._lieu(e)].add(p)
        for i, L in enumerate(self.contenu):
            for k in L:
                self.pages_cavite[k].add(self.p0 + i)
        for i, q in enumerate(self.petites):
            for k in q["cles"]:
                self.pages_cavite[k].add(self.p_petites + i // 4)

    def _noms_planche(self, i):
        return [self.c.cavites[k]["titre"] for k in self.contenu[i]
                if k in self.c.cavites]

    def atlas(self, chemin):
        """Écrit l'atlas. Rend un résumé."""
        self.preparer_atlas()
        self.liens = []
        self.perdues_atlas = 0

        def faire(essai):
            F = Feuille.pdf(essai, self.PW, self.PH, self.r["police"],
                            "%s – atlas" % self.r["titre"])
            pages = []
            try:
                pages = self._composer(F)
                self.dire("Atlas : %d pages, dont %d planches…" % (
                    len(pages), len(self.T)))
                for i, (_t, f) in enumerate(pages):
                    self.pause()
                    if i:
                        F.page()
                    self.page = i + 1
                    f(F)
                    self.avancer(i + 1, len(pages))
            finally:
                F.fin()
            self.n_pages = len(pages)
            if not liens.ajouter(essai, self.PH, self.liens, [
                    (t, i + 1) for i, (t, _f) in enumerate(pages) if t],
                    [(1, "r", 1)] + ([(self.p0, "D", 1)] if self.T else [])
                    + [(self.p_petites, "A", 1)]):
                self.dire("Les liens cliquables n'ont pas pu être ajoutés.")
        self.ecrire_pdf(chemin, faire)
        return dict(pages=self.n_pages, planches=len(self.T),
                    petites=len(self.petites), echelle=self.den,
                    ajoutees=self.ajoutees, perdues=self.perdues_atlas)

    def apercu(self, page, dpi=110):
        """Une page de l'atlas en image, sans écrire de PDF."""
        F = Feuille.image(self.PW, self.PH, self.r["police"], dpi)
        self.liens, self.perdues_atlas = [], 0
        try:
            pages = self._composer(F)
            self.page = page
            pages[page - 1][1](F)
        finally:
            F.fin()
        return F.support

    # ── pages d'ouverture ───────────────────────────────────────────
    def _tete(self, F, titre, numero=False):
        F.ecrire(titre, 12, 20, 20, gras=True)
        if numero:
            F.ecrire(self.numero(self.page), self.PW - 12, 18, 22, ROUGE, gras=True,
                     cale="d")

    def _couverture(self, F):
        r, W, H = self.r, self.PW, self.PH
        x0, y0, x1, y1 = self.c.emprise()
        haut, bas = 62, 20
        k = max((x1 - x0) / (W - 24), (y1 - y0) / (H - haut - bas - 20))
        k = max(k, .02)
        cy = (y0 + y1) / 2
        v = Vue((x0 + x1) / 2 - W * k / 2,
                cy - (bas + (H - haut - bas) / 2) * k, k * 1000, 0, 0, W, H)
        if self.relief is not None:
            self.relief.dessiner(F, v, False)
        self.rendu.dessiner(F, v, False)
        F.fond(BLANC, .93)
        F.cadre(0, 0, W, haut)
        F.cadre(0, H - bas, W, bas)
        corps = 36
        while F.largeur(r["titre"], corps, gras=True) > W - 28 and corps > 12:
            corps *= .96
        F.ecrire(r["titre"], 14, 30, corps, gras=True)
        F.ecrire("Atlas topographique au 1/%d" % self.den, 14, 42, 17, GRIS)
        d = date_du_jour().split(" ", 1)[1]
        F.ecrire("  ·  ".join(x for x in (r["lieu"].strip(), d) if x), 14, 51,
                 11, GRIS)
        n = len(self.T)
        t = [self.chiffres()[0], "dénivelé " + metres(
            self.c.zmax - self.c.zmin)]
        if n:
            t.append("%d planche%s" % (n, "s" if n > 1 else ""))
        F.ecrire("  ·  ".join(t), 14, H - 8, 11, gras=True)

    def _assemblage(self, F):
        """Où est chaque planche ; à gauche, les pages de chaque cavité."""
        self._tete(F, "Tableau d’assemblage")
        F.ecrire("Les numéros sont ceux des planches%s." % (
            ", les lettres ceux des petites cavités" if self.petites else ""), 12, 27, 9, GRIS)
        c, haut = self.c, 34
        L = [k for k in sorted(c.cavites, key=lambda k: c.cavites[k]["titre"])
             if self.pages_cavite.get(k)]
        gauche = 52 if len(c.cavites) > 1 else 0
        if gauche and not c.groupes and len(L) <= 24:
            # une courte liste tient au-dessus : la carte prend la largeur
            gauche, w = 0, (self.PW - 24) / 3.0
            n = math.ceil(len(L) / 3)
            for i, k in enumerate(L):
                x, y, p = 12 + i // n * w, 36 + i % n * 4.2, \
                    self.pages_cavite[k]
                t = c.cavites[k]["titre"]
                q = self._numeros(sorted(p))
                while F.largeur(t + q, 8.5) > w - 9 and len(t) > 4:
                    t = t[:-2].rstrip("… ") + "…"
                F.ecrire(t, x, y, 8.5)
                F.ecrire(q, x + w - 6, y, 8.5, ROUGE, gras=True, cale="d")
                self.liens.append((self.page, x, y - 3, x + w - 5, y + 1,
                                   min(p)))
            haut = 36 + n * 4.2 + 1
        H = self.PH - 16 - haut
        if gauche:
            self._pages_des_cavites(F, 12, 38, gauche, H - 6)
        ox = 12 + (gauche + 6 if gauche else 0)
        W = self.PW - 12 - ox
        if self._par_secteurs(F, ox, haut, W, H):
            return
        x0, y0, x1, y1 = c.emprise()
        if self.T:
            T = np.array(self.T)
            x0, y0 = min(x0, T[:, 0].min()), min(y0, T[:, 1].min())
            x1 = max(x1, T[:, 0].max() + self.tw)
            y1 = max(y1, T[:, 1].max() + self.th)
        m = .008 * max(x1 - x0, y1 - y0)
        E = (x0 - m, y0 - m, x1 + m, y1 + m)
        den, n, sens = planches.bandes(E[2] - E[0], E[3] - E[1], W, H, 4)
        for q in planches.cadres(E, den, n, sens, ox, haut, W, H, 4):
            self._carte_index(F, Vue(q[0], q[1], den, *q[2:]))

    def _secteurs(self):
        """Les planches qui se touchent, ensemble : [[rang]]."""
        reste, R = list(range(len(self.T))), []
        while reste:
            pile, L = [reste.pop(0)], []
            while pile:
                k = pile.pop()
                L.append(k)
                pres = [j for j in reste if
                        abs(self.T[j][0] - self.T[k][0]) < 1.5 * self.tw and
                        abs(self.T[j][1] - self.T[k][1]) < 1.5 * self.th]
                pile += pres
                reste = [j for j in reste if j not in pres]
            R.append(sorted(L))
        return sorted(R)

    def _par_secteurs(self, F, ox, oy, W, H):
        """Des cavités éloignées : une carte par secteur, et l'ensemble. Rend
        False quand une seule carte suffit."""
        S = self._secteurs()
        x0, y0, x1, y1 = self.c.emprise()
        k = max((x1 - x0) / W, (y1 - y0) / H)
        if not 1 < len(S) <= 11 or self.tw / k > 13:
            return False

        def emprise(L):
            T = np.array([self.T[i] for i in L])
            return (*T.min(0), *(T.max(0) + (self.tw, self.th)))
        E = [emprise(L) for L in S]
        n, m = len(S) + 1, .3 * self.tw
        # le quadrillage de cases qui montre le mieux le plus grand secteur
        X, Y = (max(e[q + 2] - e[q] for e in E) for q in (0, 1))
        cols = min(range(1, n + 1), key=lambda a: max(
            X / (W / a), Y / (H / math.ceil(n / a))))
        lignes = math.ceil(n / cols)
        w, h = W / cols - 3, H / lignes - 7

        def case(i, e, titre, planches_):
            x, y = ox + i % cols * (w + 3), oy + i // cols * (h + 7) + 4
            den = 1000 * max((e[2] - e[0]) / w, (e[3] - e[1]) / h, .02)
            F.ecrire(titre, x, y - 1, 8.5, gras=True)
            v = Vue((e[0] + e[2]) / 2 - w * den / 2000,
                    (e[1] + e[3]) / 2 - h * den / 2000, den, x, y, w, h)
            self._carte_index(F, v, planches_)
            return v
        e = (x0 - m, y0 - m, x1 + m, y1 + m)
        v = case(0, e, "Ensemble", False)
        for i, (L, e) in enumerate(zip(S, E)):
            t = "Planche %d" % (L[0] + 1) if len(L) == 1 else \
                "Planches " + _pages([q + 1 for q in L])
            case(i + 1, (e[0] - m / 6, e[1] - m / 6, e[2] + m / 6,
                         e[3] + m / 6), t, True)
            x, y = v.P(((e[0] + e[2]) / 2, (e[1] + e[3]) / 2))
            t = _pages([q + 1 for q in L])
            demi = F.largeur(t, 7.6, gras=True) / 2 + .5
            x = min(max(x, v.ox + demi), v.ox + v.w - demi)
            F.ecrire(t, x, min(y + 5, v.oy + v.h - 1), 7.6, ROUGE, gras=True,
                     cale="c", halo=.55)
        return True

    def _carte_index(self, F, v, planches_=True):
        F.p.save()
        F.restreindre(v.ox, v.oy, v.w, v.h)
        F.fond((.975, .975, .97))
        F.cadre(v.ox, v.oy, v.w, v.h)
        self._silhouette(F, v, .55, .1)
        corps = 7.6 if len(self.T) < 120 else 6
        for i, t in enumerate(self.T if planches_ else ()):
            a = v.P((t[0], t[1] + self.th))
            b = v.P((t[0] + self.tw, t[1]))
            F.trait(.15, ROUGE, alpha=.55)
            F.cadre(*a, *(b - a))
        for i, t in enumerate(self.T if planches_ else ()):
            # dans le coin, pour ne rien cacher du dessin
            x, y = v.P((t[0], t[1] + self.th)) + np.array((2.6, 2.6))
            if v.ox < x < v.ox + v.w and v.oy < y < v.oy + v.h:
                F.ecrire(str(i + 1), x, y + .9, corps, ROUGE, gras=True,
                         cale="c", halo=.55)
                self.liens.append((self.page, x - 2.2, y - 1.8, x + 2.2,
                                   y + 1.8, self.p0 + i))
        for i, q in enumerate(self.petites):
            if v.dedans(q["centre"]):
                x, y = v.P(q["centre"])
                p = self.p_petites + i // 4
                F.fond(ROUGE)
                F.cercle(x, y, .7)
                F.ecrire(self.numero(p), x + 1.4, y + .9, corps, ROUGE, gras=True,
                         halo=.55)
                self.liens.append((self.page, x - 1, y - 1.8, x + 5, y + 1.8,
                                   p))
        F.p.restore()

    def _silhouette(self, F, v, nuance, trait=0.0):
        """Le réseau en petit, pour se situer."""
        c = self.c
        if self.rendu.nues:
            F.trait(.12, (.6, .6, .6))
            A = v.P(np.array([(a, b) for a, b, _ in self.rendu.nues])[:, :, :2])
            F.segments(A[:, 0], A[:, 1])
        for i in self.rendu.ordre:
            s = c.scraps[i]
            if s["anneaux"] and v.touche(s["boite"]):
                q = [x * nuance for x in self.rendu.fond[i][:3]]
                F.fond(q)
                if trait:
                    F.trait(.08, q)
                    F.fond(q, garder=True)
                F.p.drawPath(self.rendu._chemin(F, v, s["anneaux"], .14))

    def _pages_des_cavites(self, F, x, y, w, h):
        c = self.c
        blocs = [(nom, self.rendu.teinte.get(g), L)
                 for g, nom, L in c.groupes] or [
            (None, None, sorted(c.cavites,
                                key=lambda k: -c.cavites[k]["longueur"]))]

        def lignes(corps):
            R = []
            for nom, teinte, L in blocs:
                if nom:
                    for i, l in enumerate(F.couper(nom, w - 5, corps * 1.07,
                                                   True)):
                        R.append((l, corps * 1.07, True,
                                  None if i else teinte, None))
                for k in sorted(L, key=lambda k: c.cavites[k]["titre"]):
                    p = sorted(self.pages_cavite.get(k, ()))
                    if p:
                        t = "%s, %s" % (c.cavites[k]["titre"],
                                        self._numeros(p))
                        for i, l in enumerate(F.couper(
                                t, w - (5 if nom else 0), corps)):
                            R.append((l, corps, False, None, p[0]))
                R.append(("", corps * .7, False, None, None))
            return R
        corps = 8.0
        while True:
            R = lignes(corps)
            if sum(q[1] for q in R) * PT * 1.35 <= h or corps < 4.6:
                break
            corps *= .95
        fin = y + h
        for t, s, gras, teinte, page in R:
            if y > fin:
                break
            if gras and teinte and self.r["couleurs"] == "reseau":
                F.trait(.15)
                F.fond(teinte, garder=True)
                F.cadre(x, y - 2.5, 3.5, 3)
            F.ecrire(t, x + (5 if c.groupes else 0), y, s, gras=gras)
            if page and t:
                self.liens.append((self.page, x, y - s * PT, x + w, y + .8,
                                   page))
            y += s * PT * 1.35

    def _infos(self, F):
        """Légende, chiffres, auteurs : autant de pages qu'il en faut."""
        W, bas = self.PW - 24, self.PH - 14
        blocs = []
        L = self.rendu.legende(self.genres)
        if L:
            n = math.ceil(len(L) / 2) * 6.7
            blocs.append(("Légende", n, lambda F, y: self.rendu.
                          dessiner_legende(F, L, 14, y, W / 2, 2, 6.7, 9.5)))
        if self.r["couleurs"] == "altitude":
            blocs.append(("", 9, lambda F, y: self.altitudes(
                F, 14, y - 4, 80, 8)))
        lignes = self.lignes_tableau()
        # un long tableau continue sur la page suivante
        par_bloc = int((bas - 40) / (9 * PT * 1.45))
        for i in range(0, len(lignes), par_bloc):
            q = lignes[i:i + par_bloc]
            blocs.append((
                "Développement et dénivelé" if not i else "", max(
                    34, self.hauteur_tableau(q, 9)),
                lambda F, y, q=q: self.tableau(F, q, 12, y, min(130, W), 9)))
        pas = self._maille_atlas()
        note = ("Échelle des planches : 1/%d. Quadrillage de %d m, %s, nord "
                "en haut. En marge, le numéro de la planche voisine. "
                "Les coordonnées ne sont pas imprimées. Habillage et "
                "cheminement : Therion. Export du %s." % (
                    self.den, pas, self.projection(), date_du_jour()))
        blocs.append(("Lecture", F.hauteur_paragraphe(note, W, 8.5),
                      lambda F, y: F.paragraphe(note, 12, y, W, 8.5)))
        a = self.r["auteurs"].strip()
        if a:
            corps = 8.5
            while F.hauteur_paragraphe(a, W, corps) > bas - 40 and corps > 5:
                corps *= .95
            blocs.append(("Auteurs", F.hauteur_paragraphe(a, W, corps),
                          lambda F, y, k=corps: F.paragraphe(a, 12, y, W, k)))
        pages, y = [[]], 20.0
        for titre, h, f in blocs:
            besoin = h + (10 if titre else 2)
            if pages[-1] and y + besoin > bas:
                pages.append([])
                y = 20.0
            pages[-1].append((titre, y, f))
            y += besoin + 10

        def dessiner(F, page):
            for titre, y, f in page:
                if titre:
                    F.ecrire(titre, 12, y, 15 if y > 21 else 20, gras=True)
                    y += 9
                f(F, y)
        return [lambda F, p=p: dessiner(F, p) for p in pages]

    def _index(self, F, i):
        self._tete(F, "Index des lieux" + (" (suite)" if i else ""))

        def cle(t):
            return "".join(x for x in unicodedata.normalize("NFD", t.lower())
                           if x.isalnum())
        L = sorted(self.index, key=cle)
        n, pas = self.par_colonne, self.pas_index
        corps = 6.2 if pas < 4 else 8.5
        w = (self.PW - 24) / self.colonnes
        for j, t in enumerate(L[i * n * self.colonnes:
                                (i + 1) * n * self.colonnes]):
            x, y = 12 + (j // n) * w, 27 + (j % n) * pas
            p = sorted(self.index[t])
            tp = self._numeros(p)
            place = w - 4 - F.largeur(tp, corps, gras=True)
            q = t
            while F.largeur(q, corps) > place and len(q) > 4:
                q = q[:-2].rstrip("… ") + "…"
            F.ecrire(q, x, y, corps)
            F.ecrire(tp, x + w - 2.5, y, corps, ROUGE, gras=True, cale="d")
            self.liens.append((self.page, x, y - 2.4, x + w - 2, y + .8, p[0]))

    def _maille_atlas(self):
        return int(max(5, longueur_barre(self.den, 70)))

    def _bas(self, F, y):
        """Barre d'échelle, nord et crédit, au pied d'une planche."""
        den = self.den
        m = longueur_barre(den, 66 if self.PW >= 200 else .27 * self.PW)
        barre(F, self.OX + 2, y, den, m)
        x = self.OX + 2 + m * 1000.0 / den
        F.ecrire("1/%d" % den, x + 6, y + 1.4, 9, gras=True)
        nord(F, x + 30, y + 7)
        t = "  ·  ".join(q for q in (self.r["titre"],
                                     self.r["credit"].strip()) if q)
        corps = 7.0                       # la vignette est à droite
        while F.largeur(t, corps) > self.PW - self.OX - 62 and corps > 4:
            corps *= .96
        F.ecrire(t, self.OX + 2, y + 18, corps, GRIS)

    def _galeries(self, F, v):
        """Une vue détaillée, avec ses noms."""
        quadrillage(F, v, self._maille_atlas())
        self.rendu.dessiner(F, v, self.den <= DETAIL)
        ob = []
        for L in self.c.points.values():
            for q in L:
                if v.dedans(q["xy"]) and q["type"] in (
                        "continuation", "entrance", "air-draught",
                        "water-flow", "narrow-end", "dig", "breakdown-choke"):
                    x, y = v.P(q["xy"])
                    d = 2.2 if q["type"] == "air-draught" else 1.4
                    ob.append((x - d, y - d, x + d, y + d))
        posees, perdues = et.placer(
            F, v, self.noms, et.Couverture(self.rendu, v), 1.0, 18, ob)
        et.ecrire(F, posees, .6)
        self._ecarts(F, v)
        self.perdues_atlas += len(perdues)
        self.perdues += [("planche " + self.numero(self.page),
                          e["t"].replace("\n", " "))
                         for e in perdues]
        F.trait(.3)
        F.cadre(v.ox, v.oy, v.w, v.h)

    def _page_petites(self, F, i):
        self._tete(F, "Petites cavités isolées", True)
        for j, q in enumerate(self.petites[4 * i:4 * i + 4]):
            x = 12 + (j % 2) * (self.lw + 4)
            y = 34 + (j // 2) * (self.lh + 8)
            t = " · ".join(self.c.cavites[k]["titre"] for k in q["cles"]
                           if k in self.c.cavites)
            corps = 10
            while F.largeur(t, corps, gras=True) > self.lw and corps > 5:
                corps *= .95
            F.ecrire(t, x, y - 2, corps, gras=True)
            self._galeries(F, self._vue_petite(4 * i + j, x, y))
        self._bas(F, self.PH - 32)

    def _planche(self, F, i):
        v, t = self._vue(i), self.T[i]
        noms = self._noms_planche(i)
        titre = "  ·  ".join(noms)
        corps = 13
        while F.largeur(titre, corps, gras=True) > self.PW - 44 and corps > 6:
            corps *= .96
        F.ecrire(titre, self.OX, 15, corps, gras=True)
        self.large_sous_titre = 0
        if self.contenu[i] and self.c.groupes:
            g = self.c.groupe(self.contenu[i][0])
            nom = next((n for k, n, _ in self.c.groupes if k == g), "")
            F.ecrire(nom, self.OX, 20.5, 8.5, GRIS)
            self.large_sous_titre = F.largeur(nom, 8.5) + 6
        F.ecrire(self.numero(self.page), self.PW - 12, 18, 22, ROUGE, gras=True,
                 cale="d")
        self._galeries(F, v)
        self._renvois(F, i, v)
        self._bas(F, self.PH - 32)
        self._situation(F, t)

    def _renvois(self, F, i, v):
        """« pl. 12 » en marge, du côté où la galerie continue."""
        bords = collections.defaultdict(list)
        for j, q, bord in self.voisins[i]:
            bords[bord].append((float(v.P(q)[int(bord in "eo")]), j))
        for bord, L in bords.items():
            vert = bord in "eo"
            a = (v.oy if vert else v.ox) + 6
            b = a + (v.h if vert else v.w) - 12
            derniere = -99.0
            if bord == "n":                       # après le sous-titre
                a += self.large_sous_titre
            for s, j in sorted(L):
                s = max(min(max(s, a), b), derniere + 13)
                derniere = s
                p = "pl. %d" % (j + 1)
                if vert:
                    x, y = v.ox + v.w + 4.2 if bord == "e" else v.ox - 2, s
                else:
                    x, y = s, v.oy - 1.6 if bord == "n" else v.oy + v.h + 4
                if not vert:
                    # un triangle dessiné : toutes les polices ne l'ont pas
                    w = F.largeur(p, 7.5, gras=True)
                    h = 1 if bord == "n" else -1
                    F.fond(ROUGE)
                    X, Y = x - w / 2 - 2.2, y - 1
                    F.forme([(X, Y - h), (X + 1, Y + .8 * h),
                             (X - 1, Y + .8 * h)])
                F.ecrire(p, x, y, 7.5, ROUGE, gras=True, cale="c",
                         angle=math.pi / 2 if vert else 0)
                self.liens.append((self.page, x - (3 if vert else 7),
                                   y - (6 if vert else 3),
                                   x + (1.5 if vert else 7),
                                   y + (6 if vert else 1.5), self.p0 + j))

    def _situation(self, F, t):
        """Vignette : la planche dans le réseau."""
        if len(self.T) < 2:
            return
        x0, y0, x1, y1 = self.c.emprise()
        w, h = x1 - x0 + 40, y1 - y0 + 40
        haut = self.PH - self.OY - self.H - 10
        den = min(max(w / 45, h / haut) * 1000, self.den * self.W / 5.5)
        k = den / 1000.0
        W, H = min(45.0, w / k), min(haut, h / k)

        def cale(c, taille, a, b):
            return min(max(c - taille / 2, a), max(a, b - taille))
        v = Vue(cale(t[0] + self.tw / 2, W * k, x0 - 20, x1 + 20),
                cale(t[1] + self.th / 2, H * k, y0 - 20, y1 + 20), den,
                self.PW - 12 - W, self.PH - 4.5 - H, W, H)
        F.p.save()
        F.restreindre(v.ox, v.oy, W, H)
        F.fond((.965, .965, .96))
        F.cadre(v.ox, v.oy, W, H)
        self._silhouette(F, v, .6)
        a = v.P((t[0], t[1] + self.th))
        b = v.P((t[0] + self.tw, t[1]))
        F.trait(.3, ROUGE)
        F.fond(ROUGE, .18, garder=True)
        F.cadre(*a, *(b - a))
        F.p.restore()


def _pages(p):
    """[3, 4, 5, 9] : '3–5, 9'."""
    R = []
    for n in p:
        if R and n == R[-1][1] + 1:
            R[-1][1] = n
        else:
            R.append([n, n])
    return ", ".join("%d" % a if a == b else "%d, %d" % (a, b) if b == a + 1
                     else "%d–%d" % (a, b) for a, b in R)


# ── réglages gardés à côté des PDF ──────────────────────────────────────

def fichier_reglages(dossier):
    return os.path.join(dossier, "atlas_speleotools.json")


def lire_reglages(dossier):
    try:
        with open(fichier_reglages(dossier), encoding="utf-8") as f:
            r = json.load(f)
        return {k: v for k, v in r.items() if k in DEFAUTS}
    except (OSError, ValueError, AttributeError):
        return {}


def ecrire_reglages(dossier, reglages):
    with open(fichier_reglages(dossier), "w", encoding="utf-8") as f:
        json.dump({k: reglages[k] for k in DEFAUTS if k in reglages}, f,
                  ensure_ascii=False, indent=1)
