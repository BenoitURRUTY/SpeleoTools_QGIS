# -*- coding: utf-8 -*-
"""Réunir plusieurs relevés d'un même réseau, ou compléter un projet Therion.

`reunir` rend un `Releve` que `convertir` écrit comme les autres. Une visée
présente dans plusieurs sources n'est gardée qu'une fois ; si deux sources se
contredisent, la première de la liste l'emporte et l'autre mesure reste en
commentaire. `mettre_a_jour` compare un fichier plus récent à un projet Therion
et n'ajoute que ce qui manque, dans des fichiers à part.

`PROVENANCE.csv` dit, pour chaque visée, d'où elle vient et ce qu'elle est
devenue.
"""
import collections
import csv
import datetime
import math
import os
import re
import shutil

from .graphe import Graphe, comparer, transformer
from .modele import (Cavite, ErreurFormat, Releve, Seance, Visee, ecrire,
                     nom_survey, noms_distincts)

ECART_FIXE = 5.0            # m, entre un point connu et le réseau déjà placé
JONCTION = 1.0              # m, entre deux stations de même nom
PROCHE = 0.5                # m, entre deux stations de noms différents
REDITE = 2.5                # m, entre deux levés d'une même galerie


class Synthese:
    """Travail commun à la réunion et à la mise à jour."""

    def __init__(self, releves, etiquettes=None, jonctions=True):
        self.G = G = Graphe()
        self.releves = releves
        self.messages = []
        self.sans_lien, self.isolees = [], []
        noms = etiquettes or [os.path.splitext(os.path.basename(
            r.source))[0] for r in releves]
        self.src = []               # arête → numéro de source
        self.src_a = []
        self.statut = {}            # id(arête) → (statut, arête, écart)
        self.jonctions, self.proches = [], []
        self.comparaisons = []
        numero = {}
        for k, (r, n) in enumerate(zip(releves, noms)):
            a, b = len(G.aretes), len(G.antennes)
            G.ajouter(r, n)
            for e in G.aretes[a:] + G.antennes[b:]:
                numero[id(e)] = k
            if k:
                self._apparier(k, numero)
        self.numero = numero
        self._fixes()
        G.situer()
        self._ecarter_fixes()
        if len(releves) > 1:
            self._raccords()
            self._voisinages(jonctions)
        self._antennes()

    def _raccords(self):
        """Écarte une visée qui relie autrement deux stations déjà placées.

        Une source peut accrocher une galerie à une autre station que la
        source prioritaire. Garder les deux ferait une boucle absurde.
        """
        G = self.G
        premiere = {}
        for e in G.aretes:
            if e.active:
                for q in (G.racine(e.i), G.racine(e.j)):
                    premiere[q] = min(premiere.get(q, 99), self.source(e))
        douteux = {id(e): e for e in G.aretes if e.active and self.source(e)
                   and max(premiere[G.racine(e.i)],
                           premiere[G.racine(e.j)]) < self.source(e)}
        if not douteux:
            return
        for e in douteux.values():
            e.active = False
        G.situer(G.cs)
        ou = {}
        for n, m in enumerate(G.morceaux()):
            for q in m:
                ou[q] = n
        P = G.position
        for e in douteux.values():
            a, b = G.racine(e.i), G.racine(e.j)
            if ou.get(a) != ou.get(b) or a not in P or b not in P:
                e.active = True
                continue
            d = float(math.dist(P[b] - P[a], e.vec))
            if d > max(3.0, 0.5 * e.v.longueur):
                self.statut[id(e)] = ("raccord", None, d)
            else:
                e.active = True
        G.situer(G.cs)

    def source(self, e):
        return self.numero[id(e)]

    # ── visées communes ─────────────────────────────────────────────
    def _apparier(self, k, numero):
        G = self.G
        C = comparer(G, G, lambda e: numero[id(e)] == k,
                     lambda e: numero[id(e)] < k)
        self.comparaisons.append(C)
        for eb, ea, _s in C.paires:
            eb.active = False
            self.statut[id(eb)] = ("identique", ea, 0.0)
        for eb, ea, d in C.conflits:
            eb.active = False
            self.statut[id(eb)] = ("contredite", ea, d)
        for eb, ea in C.douteuses:
            self.statut[id(eb)] = ("ressemblante", ea, 0.0)
        for b, a in C.stations.items():
            G.unir(a, b)

    # ── points connus ───────────────────────────────────────────────
    def _fixes(self):
        """Un seul point connu par station : celui de la première source."""
        G, vus, self.fixes_otes = self.G, {}, []
        gardes = []
        for f in G.fixes:
            k = G.cavites[G.cav[f[0]]].source
            r = G.racine(f[0])
            if r in vus and vus[r] != k:
                self.fixes_otes.append((f, None))
                continue
            vus.setdefault(r, k)
            gardes.append(f)
        G.fixes = gardes

    def _ecarter_fixes(self):
        """Écarte un point connu qui contredit une source prioritaire."""
        G = self.G
        src = lambda f: G.cavites[G.cav[f[0]]].source
        if len({src(f) for f in G.fixes}) < 2:
            return
        gardes = [f for f in G.fixes if src(f) == 0]
        for k in range(1, len(self.releves)):
            nouveaux = [f for f in G.fixes if src(f) == k]
            if not nouveaux:
                continue
            G.fixes = gardes
            G.situer(G.cs)
            for f in nouveaux:
                r = G.racine(f[0])
                p = G.position.get(r) if G.ancres.get(r) else None
                xy = transformer(f[1], G.cs, f[2], f[3]) if G.cs else f[2:4]
                if p is None or xy is None:
                    gardes = gardes + [f]
                    continue
                d = math.dist(p, (xy[0], xy[1], f[4]))
                if d > ECART_FIXE:
                    self.fixes_otes.append((f, d))
                    self.messages.append(
                        "%s : le point connu %s est à %.1f m de sa place dans "
                        "les sources précédentes ; il n'est pas utilisé." % (
                            self.nom(k), G.noms[f[0]], d))
                else:
                    gardes = gardes + [f]
        G.fixes = gardes
        G.situer(G.cs)

    def nom(self, k):
        return self.G.sources[k][1]

    # ── jonctions ───────────────────────────────────────────────────
    def _voisinages(self, relier):
        """Stations de sources différentes au même endroit."""
        G = self.G
        servies = {}
        for e in G.aretes:
            if e.active:
                for q in (e.i, e.j):
                    servies.setdefault(G.racine(q), set()).add(self.source(e))
        N = G.cles()
        cases = collections.defaultdict(list)
        for r in servies:
            if G.ancres.get(r) and r in G.position:
                p = G.position[r]
                cases[tuple(int(q // JONCTION) for q in p)].append((r, p))
        paires = []
        for (x, y, z), L in cases.items():
            for i in (-1, 0, 1):
                for j in (-1, 0, 1):
                    for k in (-1, 0, 1):
                        for b, q in cases.get((x + i, y + j, z + k), ()):
                            for a, p in L:
                                if a < b and not servies[a] & servies[b]:
                                    d = math.dist(p, q)
                                    if d <= JONCTION:
                                        paires.append((d, a, b))
        pris = set()
        for d, a, b in sorted(paires):
            if a in pris or b in pris:
                continue
            na, nb = self.etiquette(a), self.etiquette(b)
            if N[a] & N[b] and relier:
                pris |= {a, b}
                G.unir(a, b)
                self.jonctions.append((na, nb, d))
            elif d <= PROCHE or N[a] & N[b]:
                pris |= {a, b}
                self.proches.append((na, nb, d))
        if self.jonctions:
            G.situer(G.cs)

    def etiquette(self, q):
        c = self.G.cavites[self.G.cav[q]]
        t = "%s@%s" % (self.G.noms[q], ".".join(reversed(c.chemin)))
        return t if len(self.releves) < 2 else "%s (%s)" % (
            t, self.nom(c.source))

    def _antennes(self):
        """Les antennes d'une station viennent de sa première source."""
        G, premiere = self.G, {}
        for e in G.antennes:
            r = G.racine(e.i)
            premiere.setdefault(r, self.source(e))
        for e in G.antennes:
            e.active = premiere[G.racine(e.i)] == self.source(e)

    # ── galeries levées deux fois ───────────────────────────────────
    def redites(self):
        """(cavité B, cavité A, longueur, visées) : même galerie, deux levés."""
        G = self.G
        cases = collections.defaultdict(list)
        P = G.position
        ok = [e for e in G.aretes if e.active and G.ancres.get(
            G.racine(e.i)) and not e.v.surface]
        for e in ok:
            a, b = P[G.racine(e.i)], P[G.racine(e.j)]
            n = max(1, int(math.ceil(e.v.longueur / 1.5)))
            for t in range(n + 1):
                p = a + (b - a) * t / n
                cases[tuple(int(q // REDITE) for q in p)].append((e, p))
        R = collections.defaultdict(list)

        def pres(p, k):
            x, y, z = (int(q // REDITE) for q in p)
            best = None
            for i in (-1, 0, 1):
                for j in (-1, 0, 1):
                    for m in (-1, 0, 1):
                        for f, q in cases.get((x + i, y + j, z + m), ()):
                            if self.source(f) < k:
                                d = math.dist(p, q)
                                if d <= REDITE and (best is None
                                                    or d < best[0]):
                                    best = (d, f)
            return best
        for e in ok:
            k = self.source(e)
            if not k:
                continue
            a, b = P[G.racine(e.i)], P[G.racine(e.j)]
            V = [pres(q, k) for q in (a, (a + b) / 2, b)]
            if all(V):
                R[e.c, V[1][1].c].append(e)
        S = [(b, a, sum(e.v.longueur for e in L), L)
             for (b, a), L in R.items()]
        return sorted((q for q in S if len(q[3]) >= 4 and q[2] > 20),
                      key=lambda q: -q[2])

    # ── ce qui sera écrit ───────────────────────────────────────────
    def composer(self, sources):
        """Cavités de ces sources, réduites à ce qu'elles apportent.

        Rend (cavités, raccords, visées sans lien). Une cavité dont rien n'est
        relié au reste est écrite, mais pas appelée.
        """
        G = self.G
        self.plate = plate = {}         # indice de cavité → Cavite écrite
        utiles = collections.defaultdict(set)
        sans = set()                    # racines qu'on ne peut pas placer
        morceaux = G.morceaux()
        poses = {G.racine(f[0]) for f in G.fixes}
        ancres = [m for m in morceaux if poses & set(m)]
        for m in morceaux:
            if not ancres and m is not morceaux[0] or ancres and not poses \
                    & set(m):
                sans |= set(m)
        self.sans_lien = []
        par_seance = collections.defaultdict(dict)
        for e in G.aretes + G.antennes:
            par_seance[id(e.s)][id(e.v)] = e
        reliees = {G.racine(q) for e in G.aretes if e.active
                   for q in (e.i, e.j)}
        for c in G.cavites:
            if c.source not in sources:
                continue
            titre = c.cavite.titre
            seul = len([1 for q in G.cavites if q.source == c.source
                        and q.cavite.seances]) == 1
            k = Cavite(self.nom(c.source) if seul else c.chemin[-1], titre)
            k.source = self.releves[c.source].source
            k.cs = c.cavite.cs
            k.notes = list(c.cavite.notes)
            k.stations = utiles[c.index]
            total, perdus = 0, []
            for s in c.cavite.seances:
                n = Seance(s.date, s.equipe, s.declinaison, s.titre, s.nord,
                           s.notes)
                memes = collections.Counter()
                for v in s.visees:
                    e = par_seance[id(s)].get(id(v))
                    if e is None:
                        if v.dims:              # dimensions seules
                            st = v.de if v.dims_a == "de" else v.vers
                            n.visees.append(Visee(st, st, 0.0, 0.0, 0.0,
                                                  v.dims, ligne=v.ligne))
                        continue
                    if not e.active:
                        st = self.statut.get(id(e))
                        if st and st[0] == "contredite":
                            n.ecartees.append((v, "contredite par %s, écart "
                                               "%.2f m" % (self.lieu(st[1]),
                                                           st[2])))
                        elif st and st[0] == "raccord":
                            n.ecartees.append((v, "accroche la suite ailleurs "
                                               "que les sources précédentes, "
                                               "à %.1f m" % st[2]))
                        elif st:
                            memes[self.nom(self.source(st[1]))] += 1
                        continue
                    r = G.racine(e.i)
                    if v.vers is None and r not in reliees:
                        perdus.append((n, v))
                        continue
                    total += v.vers is not None
                    n.visees.append(v)
                    if r in sans:
                        perdus.append((n, v))
                    utiles[G.cav[e.i]].add(G.noms[e.i])
                    if e.j is not None:
                        utiles[G.cav[e.j]].add(G.noms[e.j])
                for q, m in memes.items():
                    n.notes.append("%d visée(s) de cette séance viennent de "
                                   "%s" % (m, q))
                n.visees = [v for v in n.visees if v.vers != v.de
                            or v.de in utiles[c.index]]
                if any(v.vers != v.de for v in n.visees) or n.ecartees:
                    k.seances.append(n)
            k.dessin = c.cavite.dessin
            dedans = [q for q in perdus if q[1].vers is not None]
            if total and len(dedans) == total:
                k.appelee = False       # rien n'est relié : fichier en attente
                self.sans_lien.append(k)
            else:
                for n, v in perdus:
                    if v in n.visees:
                        n.visees.remove(v)
                self.isolees += [(k, n, v) for n, v in perdus]
            if k.seances and total or k.dessin is not None:
                plate[c.index] = k
        # points connus et entrées
        for q, cs, x, y, z, com in G.fixes:
            k = plate.get(G.cav[q])
            if k is None or G.noms[q] not in k.stations:
                # la station est écrite par une autre source
                t = self.equivalente(q, sources)
                if t is None:
                    continue
                k, nom = t
            else:
                nom = G.noms[q]
            if k.fixes and k.cs != cs:
                p = transformer(cs, k.cs, x, y)
                if p is None:
                    self.messages.append("Point %s : système %s non converti, "
                                         "non écrit." % (nom, cs))
                    continue
                x, y = p
            elif not k.fixes:
                k.cs = cs
            k.fixes.append((nom, x, y, z, "" if com.startswith("cs ")
                            else com))
        vus = set()
        for q, nom in G.entrees:
            if G.racine(q) in vus:
                continue
            k = plate.get(G.cav[q])
            t = (k, G.noms[q]) if k is not None and G.noms[q] in k.stations \
                else self.equivalente(q, sources)
            if t:
                vus.add(G.racine(q))
                t[0].entrees[t[1]] = nom
        # raccords : une station écrite dans plusieurs cavités
        classes = collections.defaultdict(list)
        for q in range(len(G.noms)):
            k = plate.get(G.cav[q])
            if k is not None and G.noms[q] in k.stations:
                classes[G.racine(q)].append((k, G.noms[q]))
        self.classes = classes
        egalites = []
        for L in classes.values():
            for t in L[1:]:
                if t[0] is L[0][0]:
                    t[0].egalites.append((L[0][1], t[1]))
                else:
                    egalites.append((L[0], t))
        for i, k in plate.items():
            k.raccord = self._raccord(i, sources)
            if k.dessin is not None:
                k.dessin.garder = self._garder(i)
        return list(plate.values()), egalites

    def equivalente(self, q, sources):
        """Même station, dans une cavité écrite : (Cavite, nom) ou None."""
        G, r = self.G, self.G.racine(q)
        if not hasattr(self, "_membres"):
            self._membres = collections.defaultdict(list)
            for p in range(len(G.noms)):
                self._membres[G.racine(p)].append(p)
        for p in self._membres[r]:
            k = self.plate.get(G.cav[p])
            if k is not None and G.noms[p] in k.stations:
                return k, G.noms[p]
        return None

    def _raccord(self, i, sources):
        def raccord(nom):
            q = self.G.index.get((i, nom))
            t = None if q is None else self.equivalente(q, sources)
            return t
        return raccord

    def _garder(self, i):
        """Un scrap n'est écrit que si une autre source ne l'a pas déjà."""
        G = self.G
        self.dessinees = getattr(self, "dessinees", set())

        def garder(noms):
            R = {G.racine(G.index[i, n]) for n in noms if (i, n) in G.index}
            if not R or len(R & self.dessinees) * 2 > len(R):
                return False
            self.dessinees |= R
            return True
        return garder

    def lieu(self, e):
        G = self.G
        return "%s–%s@%s" % (G.noms[e.i], G.noms[e.j] if e.j is not None
                             else ".", ".".join(reversed(
                                 G.cavites[e.c].chemin)))

    # ── compte rendu ────────────────────────────────────────────────
    def provenance(self, chemin):
        """Tableau de toutes les visées et de ce qu'elles sont devenues."""
        G = self.G
        f = lambda x, n=2: ("%.*f" % (n, x)).replace(".", ",")
        with open(chemin, "w", encoding="utf-8-sig", newline="") as h:
            w = csv.writer(h, delimiter=";")
            w.writerow(["devenir", "source", "cavité", "date", "équipe", "de",
                        "vers", "longueur", "azimut", "pente",
                        "autre source", "autre visée", "autre longueur",
                        "autre azimut", "autre pente", "écart (m)"])
            for e in G.aretes:
                st = self.statut.get(id(e))
                quoi = "gardée" if e.active else {
                    "identique": "déjà présente",
                    "contredite": "contredite, écartée",
                    "raccord": "raccord incompatible, écarté"}[st[0]]
                if e.active and st:
                    quoi = "gardée, ressemble à une autre"
                if e.active and e.v.double:
                    quoi += " (hors développement)"
                v, s = e.v, e.s
                L = [quoi, self.nom(self.source(e)),
                     " / ".join(G.cavites[e.c].chemin),
                     s.date.strftime("%d/%m/%Y") if s.date else "",
                     ", ".join(s.equipe), v.de, v.vers, f(v.longueur),
                     f(v.azimut or 0, 1), f(v.pente or 0, 1)]
                if st and st[1] is None:
                    L += [""] * 5 + [f(st[2])]
                elif st:
                    a = st[1]
                    L += [self.nom(self.source(a)), self.lieu(a),
                          f(a.v.longueur), f(a.v.azimut or 0, 1),
                          f(a.v.pente or 0, 1), f(st[2])]
                w.writerow(L)

    def chiffres(self):
        """Par source : visées, gardées, déjà présentes, contredites."""
        R = [dict(nom=self.nom(k), visees=0, gardees=0, communes=0,
                  contredites=0, longueur=0.0) for k in range(
                      len(self.releves))]
        for e in self.G.aretes:
            r = R[self.source(e)]
            r["visees"] += 1
            if e.active:
                r["gardees"] += 1
                if not e.v.double and not e.v.surface:
                    r["longueur"] += e.v.longueur
            else:
                r["communes" if self.statut[id(e)][0] == "identique"
                  else "contredites"] += 1
        return R

    def contredites(self):
        return sorted(((q[2], e, q[1]) for e in self.G.aretes
                       for q in [self.statut.get(id(e))]
                       if q and q[0] == "contredite"), key=lambda q: -q[0])

    def _regrouper(self, C):
        """Sort les séances contredites en bloc par une erreur d'unité.

        Rend (contradictions isolées, phrases).
        """
        S = collections.defaultdict(list)
        for q in C:
            S[id(q[1].s), id(q[2].s)].append(q)
        reste, phrases = [], []
        for L in S.values():
            cas = collections.Counter()
            for _d, e, a in L:
                x, y = e.v, a.v
                g = lambda k: abs((x.azimut or 0) * k - (y.azimut or 0)) < .6 \
                    and abs((x.pente or 0) * k - (y.pente or 0)) < .6
                if abs(x.longueur - y.longueur) < .02:
                    cas[1 if g(1 / .9) else -1 if g(.9) else 0] += 1
            k, n = (cas or {0: 0}).copy().popitem() if len(
                cas) < 2 else cas.most_common(1)[0]
            if not k or n < 4 or n < .6 * len(L):
                reste += L
                continue
            _d, e, a = L[0]
            A, B = self.nom(self.source(a)), self.nom(self.source(e))
            phrases.append(
                "Unité : une séance de %d visées (%s…) est lue en %s par %s "
                "et en %s par %s. L'une des deux se trompe ; %s est gardé, "
                "vérifiez sur le carnet." % (
                    len(L), self.lieu(a), "degrés" if k > 0 else "grades", A,
                    "grades" if k > 0 else "degrés", B, A))
        return sorted(reste, key=lambda q: -q[0]), phrases

    def raconter(self, r):
        """Verse le bilan dans les avertissements et informations de `r`."""
        for c in self.chiffres():
            r.informer("%s : %d visées, dont %d gardées (%.1f m), %d déjà "
                       "présentes et %d contredites." % (
                           c["nom"], c["visees"], c["gardees"],
                           c["longueur"], c["communes"], c["contredites"]))
        m = lambda v: "%s m, %s°, %s°" % (ecrire(v.longueur, 2), ecrire(
            v.azimut or 0, 1), ecrire(v.pente or 0, 1))
        C, groupes = self._regrouper(self.contredites())
        for t in groupes:
            r.avertir(t)
        for e in self.G.aretes:
            st = self.statut.get(id(e))
            if st and st[0] == "raccord":
                r.avertir("%s relie %s à un autre endroit que les sources "
                          "précédentes, à %.0f m : visée écartée." % (
                              self.nom(self.source(e)), self.lieu(e), st[2]))
        for d, e, a in C[:20]:
            r.avertir("Contradiction, %s : %s gardé (%s), %s écarté (%s), "
                      "écart %.2f m." % (self.lieu(a), m(a.v), self.nom(
                          self.source(a)), m(e.v), self.nom(self.source(e)),
                          d))
        if len(C) > 20:
            r.avertir("… et %d autres contradictions, dans PROVENANCE.csv."
                      % (len(C) - 20))
        for d, lg, e in sorted(self.G.fermetures, key=lambda q: -q[0])[:8]:
            if d > 2 and d > 0.05 * lg:
                r.avertir("La boucle fermée par %s (%s) a %.1f m d'écart sur "
                          "%.0f m." % (self.lieu(e), self.nom(self.source(e)),
                                       d, lg))
        for a, b, d in self.jonctions[:30]:
            r.informer("Jonction faite, même nom et même endroit : %s et %s "
                       "(%.2f m)." % (a, b, d))
        for a, b, d in self.proches[:20]:
            r.avertir("Jonction possible, non faite : %s et %s, à %.2f m." % (
                a, b, d))
        if len(self.proches) > 20:
            r.avertir("… et %d autres jonctions possibles." % (
                len(self.proches) - 20))
        n = sum(q[0] == "ressemblante" for q in self.statut.values())
        if n:
            r.avertir("%d visée(s) ressemblent à une autre sans qu'on puisse "
                      "conclure : gardées, voir PROVENANCE.csv." % n)
        for q in self.messages:
            r.avertir(q)
        for k in self.sans_lien:
            r.avertir("%s : aucun lien avec le reste et pas de coordonnées. "
                      "Le fichier est écrit, son « input » est en "
                      "commentaire." % k.titre)
        if self.G.sans_decl:
            r.avertir("%d séance(s) sans déclinaison ni date : azimuts pris "
                      "sans correction pour comparer les positions."
                      % self.G.sans_decl)


def reunir(releves, etiquettes=None, jonctions=True, une_fois=False):
    """Un seul relevé tiré de plusieurs, par ordre de priorité décroissante.

    `une_fois` sort du développement les galeries levées une seconde fois.
    """
    if len(releves) < 2:
        raise ErreurFormat("il faut au moins deux relevés à réunir.")
    S = Synthese(releves, etiquettes, jonctions)
    r = Releve("Synthèse de %d sources" % len(releves), releves[0].source)
    r.cle, r.controle = "synthese", ""
    r.sources = list(dict.fromkeys(q.source for q in releves))
    G = S.G
    for b, a, lg, L in S.redites():
        r.avertir("%s semble lever la même galerie que %s sur %.0f m : %s." % (
            G.cavites[b].titre + " (%s)" % S.nom(G.cavites[b].source),
            G.cavites[a].titre + " (%s)" % S.nom(G.cavites[a].source), lg,
            "ces visées ne comptent plus dans le développement" if une_fois
            else "la longueur compte deux fois"))
        if une_fois:
            for e in L:
                e.v.double = True
    r.cavites, r.egalites = S.composer(set(range(len(releves))))
    if not r.cavites:
        raise ErreurFormat("rien à réunir.")
    r.isolees = S.isolees
    S.raconter(r)
    for k, q in enumerate(releves):
        for a in q.avertissements:
            r.avertir("%s : %s" % (S.nom(k), a))
    r.synthese = S
    return r


# ── mise à jour d'un projet Therion ─────────────────────────────────────
def comparer_projet(projet, nouveau, jonctions=True):
    """Ce qu'un fichier plus récent apporte à un projet Therion."""
    return Synthese([projet, nouveau], ["le projet", os.path.splitext(
        os.path.basename(nouveau.source))[0]], jonctions)


def absentes(S):
    """Visées du projet qui manquent au nouveau fichier, par cavité.

    Seules comptent les cavités que ce fichier couvre pour plus de moitié.
    """
    G = S.G
    vues = {id(q[1]) for q in S.statut.values() if q[0] != "ressemblante"}
    t = collections.defaultdict(lambda: [0, 0])
    for e in G.aretes:
        if S.source(e) == 0:
            t[e.c][0] += 1
            t[e.c][1] += id(e) not in vues
    return [(G.cavites[c].titre, a, n) for c, (n, a) in t.items()
            if a and 2 * a < n]


def _principal(projet):
    """Le .th où ajouter la ligne « input »."""
    for f in projet.fichiers:
        if f.lower().endswith(".th"):
            return f
    raise ErreurFormat("ce projet n'appelle aucun fichier .th.")


def _inserer(chemin, ligne):
    """Ajoute une ligne avant le dernier `endsurvey`, sans rien d'autre.

    On travaille sur les octets : encodage et fins de ligne restent ceux du
    fichier. L'original est gardé en .bak.
    """
    with open(chemin, "rb") as f:
        b = f.read()
    fin = b"\r\n" if b"\r\n" in b else b"\n"
    i = [m.start() for m in re.finditer(rb"(?m)^[ \t]*endsurvey\b", b)]
    encodage = "utf-8"
    try:
        b.decode("utf-8")
    except UnicodeDecodeError:
        encodage = "cp1252"
    ajout = ligne.encode(encodage, "replace")
    if i:
        n = b[:i[-1]] + ajout + fin + fin + b[i[-1]:]
    else:
        n = b.rstrip(b"\r\n") + fin + ajout + fin
    sauve = chemin + ".bak"
    k = 1
    while os.path.exists(sauve):
        k += 1
        sauve = "%s.bak%d" % (chemin, k)
    shutil.copy2(chemin, sauve)
    with open(chemin, "wb") as f:
        f.write(n)
    return sauve


def mettre_a_jour(S, nom=None, version="", dessins=True, appeler=True):
    """Écrit les nouveautés à côté du projet ; rend un dict.

    Tout va dans `Ajouts/<nom>/`. Le seul fichier du projet modifié est le .th
    principal, qui reçoit une ligne `input` (sauf si `appeler` est faux).
    """
    from . import _Dessins, _ecrire, _ecrire_cavite
    projet, nouveau = S.releves
    G = S.G
    principal = _principal(projet)
    base = os.path.dirname(principal)
    ident = nom_survey(nom or S.nom(1), "ajout")
    racine, k = os.path.join(base, "Ajouts"), 1
    n = ident
    while os.path.isdir(os.path.join(racine, n)):
        k += 1
        n = "%s_%d" % (ident, k)
    ident, cible = n, os.path.join(racine, n)
    cavites, egalites = S.composer({1})
    r = Releve(nouveau.format, nouveau.source)
    r.cavites = [c for c in cavites if any(
        v.vers for s in c.seances for v in s.visees)]
    r.egalites = egalites
    S.raconter(r)
    if not r.cavites:
        return dict(dossier=None, releve=r, visees=0)
    jour = datetime.date.today().strftime("%d/%m/%Y")
    entete = ["encoding utf-8", "# Ajouté le %s par SpeleoTools %s" % (
        jour, version), "# Fichier d'origine : Source/%s" % os.path.basename(
            nouveau.source), "# Seules les visées absentes du projet sont ici",
        ""]
    noms_distincts(r.cavites)
    for c in r.cavites:             # deux fichiers du même nom sinon
        if c.ident.lower() == ident.lower():
            c.ident += "_visees"
    connus = {}                     # racine → référence dans le projet
    for e in G.aretes:
        if S.source(e) == 0:
            for q in (e.i, e.j):
                connus.setdefault(G.racine(q), q)

    def reference(q):
        """Station du projet vue depuis son survey principal."""
        c = G.cavites[G.cav[q]]
        return G.noms[q] + "".join(
            ("@" if i == 0 else ".") + m
            for i, m in enumerate(reversed(c.chemin[1:])))
    index = {id(k): i for i, k in S.plate.items()}
    for c in r.cavites:
        i = index[id(c)]
        c.raccord = (lambda i: lambda nom: ("projet", nom) if G.racine(
            G.index.get((i, nom), 0)) in connus and (i, nom) in G.index
            else None)(i)
        if c.dessin is not None:
            # un scrap est nouveau si la moitié de ses stations le sont
            c.dessin.garder = (lambda c, i: lambda L: 2 * sum(
                n in c.stations and G.racine(G.index[i, n]) not in connus
                for n in L if (i, n) in G.index) >= len(L))(c, i)
    os.makedirs(os.path.join(cible, "Source"))
    D, fichiers = _Dessins(r), []
    r.egalites, entre = [], egalites
    for c in r.cavites:
        fichiers += _ecrire_cavite(c, os.path.join(cible, c.ident), entete,
                                   r, D, dessins)
    o = entete + ["survey %s -title \"%s\"" % (ident, S.nom(1).replace(
        '"', "'")), ""]
    for c in r.cavites:
        o.append("  %sinput %s.th%s" % (
            "" if c.appelee else "# ", c.ident, "" if c.appelee else
            "  # sans lien avec le projet : ajoutez un equate, puis enlevez "
            "le #"))
    o.append("")
    ref = lambda c, nom: "%s@%s" % (c.noms(nom), c.ident)
    for (a, x), (b, y) in entre:
        if a in r.cavites and b in r.cavites:
            o.append("  %sequate %s %s" % (
                "" if a.appelee and b.appelee else "# ", ref(a, x),
                ref(b, y)))
    from .topocalcr_dessin import carte
    if D.scraps:
        o += ["", "  map M-" + ident] + [
            "    " + n for n in carte(D.scraps)] + ["  endmap"]
    o += ["", "endsurvey", "", "# Raccords au projet"]
    for c in r.cavites:
        i = index[id(c)]
        dessinees = c.dessin.employees if c.dessin is not None else set()
        for nom in sorted(c.stations | dessinees):
            q = G.index.get((i, nom))
            if q is None or not c.appelee:
                continue
            t = G.racine(q)
            if t in connus:
                o.append("equate %s.%s %s" % (
                    ref(c, nom), ident, reference(connus[t])))
    p = os.path.join(cible, ident + ".th")
    _ecrire(p, o)
    shutil.copy2(nouveau.source, os.path.join(cible, "Source"))
    S.provenance(os.path.join(cible, "PROVENANCE.csv"))
    D.conclure()
    for t, a, n in absentes(S):
        r.informer("%s : %d visée(s) du projet sur %d ne sont pas dans le "
                   "nouveau fichier. Rien n'est retiré." % (t, a, n))
    if S.isolees:
        r.avertir("%d visée(s) ou antenne(s) sans lien, laissées de côté."
                  % len(S.isolees))
    ligne = "input Ajouts/%s/%s.th  # ajouté par SpeleoTools le %s" % (
        ident, ident, jour)
    sauve = _inserer(principal, ligne) if appeler else None
    nv = sum(1 for c in r.cavites for s in c.seances for v in s.visees
             if v.vers not in (None, v.de) and v.longueur >= 0.0005)
    lg = sum(v.longueur for c in r.cavites for s in c.seances
             for v in s.visees if v.vers is not None)
    o = ["MISE À JOUR D'UN PROJET THERION", "", "Projet : " + principal,
         "Nouveau fichier : " + os.path.basename(nouveau.source),
         "Le %s par SpeleoTools %s" % (jour, version), "",
         "Visées ajoutées : %d (%.1f m)" % (nv, lg),
         "Ligne %s dans %s :" % ("ajoutée" if appeler else "à ajouter",
                                 os.path.basename(principal)), "  " + ligne]
    if sauve:
        o.append("Copie du fichier avant modification : "
                 + os.path.basename(sauve))
    o.append("")
    for titre, L in (("À VÉRIFIER", r.avertissements),
                     ("POUR INFORMATION", r.infos)):
        if L:
            o += [titre, ""] + ["- " + q for q in L] + [""]
    rapport = os.path.join(cible, "MISE_A_JOUR.txt")
    _ecrire(rapport, o)
    return dict(dossier=cible, th=p, principal=principal, ligne=ligne,
                sauvegarde=sauve, rapport=rapport, releve=r, visees=nv,
                longueur=lg, fichiers=fichiers + [p, rapport])
