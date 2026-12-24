# -*- coding: utf-8 -*-
"""Écrire un relevé pour Survex, Compass ou Visual Topo.

    from conversion import ouvrir
    from conversion.exporter import exporter
    exporter(ouvrir("reseau.th"), "D:/echanges", ("survex", "compass"))

Seules les mesures partent : visées, antennes, dimensions, dates, équipes,
déclinaisons, points connus, raccords. Aucun de ces logiciels ne sait relire
un dessin Therion.

Survex garde les surveys et les raccords. Compass et Visual Topo n'ont ni l'un
ni l'autre : les stations reliées par un raccord y portent un seul nom, et deux
stations différentes de même nom sont distinguées. La correspondance est dans
`noms_de_stations.csv`.

Sources : manuel de Survex ; « Survey Data File Format » et « Project File
Format » de Compass ; fichiers réels de Visual Topo 4.4 à 5.12.
"""
import csv
import datetime
import os
import re

from .graphe import Graphe, transformer
from .modele import _ascii, _propre, convergence, ecrire, nom_survey
from .visualtopo import PROJECTIONS

PIED = 0.3048
FORMATS = (("survex", "Survex", ".svx"), ("compass", "Compass", ".mak"),
           ("visualtopo", "Visual Topo", ".tro"))
LONG_MAX = 12                           # noms de stations de Compass


class _Noms:
    """Noms uniques, écrits avec les seuls caractères permis."""

    def __init__(self, permis, longueur=0, casse=True):
        self.motif = re.compile("[^%s]" % permis)
        self.longueur, self.casse = longueur, casse
        self.pris, self.table = set(), {}

    def __call__(self, cle, nom):
        n = self.table.get(cle)
        if n is None:
            n = b = self.motif.sub("_", _ascii(str(nom)).strip()) or "_"
            if self.longueur and len(b) > self.longueur:
                # la fin d'un nom de station distingue mieux que le début
                n = b = b[:3] + "~" + b[4 - self.longueur:]
            k = 1
            while self._cle(n) in self.pris:
                k += 1
                s = "_%d" % k
                n = (b[:self.longueur - len(s)] if self.longueur else b) + s
            self.pris.add(self._cle(n))
            self.table[cle] = n
        return n

    def _cle(self, n):
        return n if self.casse else n.lower()


def exporter(releve, dossier, formats, nom=None, antennes=True):
    """Écrit `dossier/nom.*` pour chaque format ; rend un dict.

    Rien n'est écrasé : un nom déjà pris reçoit un numéro.
    """
    G = Graphe()
    G.ajouter(releve)
    G.situer()
    base = nom_survey(nom or os.path.splitext(os.path.basename(
        releve.source))[0], "releve")
    os.makedirs(dossier, exist_ok=True)
    n, k = base, 1
    while any(re.match(re.escape(n) + r"(_\d+)?\.(svx|mak|dat|tro)$", f, re.I)
              for f in os.listdir(dossier)) or os.path.exists(
                  os.path.join(dossier, n + "_noms_de_stations.csv")):
        k += 1
        n = "%s-%d" % (base, k)
    E = _Export(releve, G, dossier, n, antennes)
    for f in formats:
        getattr(E, f)()
    return dict(fichiers=E.fichiers, messages=E.messages, graphe=G)


class _Export:
    def __init__(self, releve, G, dossier, nom, antennes):
        self.r, self.G, self.dossier, self.nom = releve, G, dossier, nom
        self.antennes = antennes
        self.fichiers, self.messages = [], []
        # une antenne posée sur une station sans visée ne mène nulle part
        reliees = {G.racine(q) for e in G.aretes for q in (e.i, e.j)}
        perdues = sum(G.racine(e.i) not in reliees for e in G.antennes)
        if perdues and antennes:
            self.dire("%d antenne(s) sur des stations sans visée, laissées "
                      "de côté." % perdues)
        # cavern 1.4.4 met des minutes à résoudre un réseau où beaucoup de
        # visées aboutissent à une station anonyme (« - »)
        self.nommees = len(G.antennes) > 1500
        self.par_seance = {}
        for e in G.aretes + (G.antennes if antennes else []):
            if G.racine(e.i) not in reliees:
                continue
            self.par_seance.setdefault(id(e.s), []).append(e)
        rang = {}
        for c in G.cavites:
            for s in c.cavite.seances:
                for v in s.visees:
                    rang[id(v)] = len(rang)
        for L in self.par_seance.values():
            L.sort(key=lambda e: rang[id(e.v)])
        self.dims = {}
        for c in G.cavites:
            for s in c.cavite.seances:
                for v in s.visees:
                    if v.dims and any(d is not None for d in v.dims):
                        st = v.de if v.dims_a == "de" or v.vers is None \
                            else v.vers
                        q = G.index.get((c.index, st))
                        if q is not None:
                            a = self.dims.get(q, (None,) * 4)
                            self.dims[q] = tuple(
                                x if x is not None else y
                                for x, y in zip(v.dims, a))
        if G.sans_decl:
            self.dire("%d séance(s) sans déclinaison ni date ou lieu connus : "
                      "déclinaison mise à 0." % G.sans_decl)

    def dire(self, m):
        if m not in self.messages:
            self.messages.append(m)

    def ecrire(self, nom, lignes, encodage="cp1252"):
        p = os.path.join(self.dossier, nom)
        with open(p, "w", encoding=encodage, errors="replace",
                  newline="\r\n") as f:
            f.write("\n".join(lignes) + "\n")
        self.fichiers.append(p)
        return p

    def seances(self):
        """(cavité, séance, arêtes) dans l'ordre du relevé."""
        for c in self.G.cavites:
            for s in c.cavite.seances:
                L = self.par_seance.get(id(s))
                if L:
                    yield c, s, L

    def decl(self, s):
        """Déclinaison vraie, en degrés, telle que le logiciel l'attend."""
        d = self.G.declinaison(s) or 0.0
        if s.nord == "quadrillage":
            d += self.G.conv
        return d

    # ── Survex ──────────────────────────────────────────────────────
    def survex(self):
        G, noms = self.G, {}
        surveys = {}

        def nom(q):
            c = G.cav[q]
            if c not in noms:
                noms[c] = _Noms("A-Za-z0-9_-", casse=True)
            return noms[c](q, G.noms[q])

        def chemin(q):
            return ".".join(surveys[G.cav[q]] + (nom(q),))
        o = ["; Converti de %s par SpeleoTools le %s" % (
            self.r.format, datetime.date.today().strftime("%d/%m/%Y")),
            "; Fichier d'origine : " + os.path.basename(self.r.source), "",
            "*case preserve", ""]
        # noms des surveys : un par niveau, uniques dans leur parent
        pris = {}
        ids = {id(c.cavite): c.index for c in G.cavites}

        def nommer(c, parent):
            n = pris.setdefault(parent, _Noms("A-Za-z0-9_-"))
            # « -namespace off » : les stations sont celles du parent
            surveys[ids[id(c)]] = parent if parent and getattr(
                c, "transparent", False) else parent + (
                    n(id(c), nom_survey(c.nom)),)
            for s in c.sous:
                nommer(s, surveys[ids[id(c)]])
        for c in self.r.cavites:
            nommer(c, ())
        cs = G.cs
        connus = [f for f in G.fixes if not cs or transformer(
            f[1], cs, f[2], f[3])]
        if cs:
            o += ["*cs " + cs, "*cs out " + cs, ""]

        def cavite(c, p):
            k = ids[id(c)]
            titre = " " + surveys[k][-1]
            if len(courant) > 1 and courant[-2] == surveys[k]:
                titre = ""
            o.append(p + "*begin" + titre)
            q = p + "  "
            if c.titre != c.nom:
                o.append(q + '*title "%s"' % _propre(c.titre).replace(
                    '"', "'"))
            for s in c.seances:
                L = self.par_seance.get(id(s))
                if L:
                    seance(s, L, q)
            for s in c.sous:
                cavite(s, q)
            o.extend([p + "*end" + titre, ""])

        def seance(s, L, p):
            o.append(p + "*begin")
            q = p + "  "
            if s.titre:
                o.append(q + "; " + _propre(s.titre))
            if s.date:
                o.append(q + "*date " + s.date.strftime("%Y.%m.%d")
                         if s.date.year >= 1900 else
                         q + "; date : %s" % s.date)
            for e in s.equipe:
                o.append(q + '*team "%s"' % _propre(e).replace('"', "'"))
            d = G.declinaison(s)
            if s.declinaison is None and s.nord == "magnetique" and \
                    s.date and s.date.year >= 1900 and connus and cs:
                x, y, z = connus[0][2:5]
                x, y = transformer(connus[0][1], cs, x, y)
                o.append(q + "*declination auto %s %s %s" % (
                    ecrire(x, 1), ecrire(y, 1), ecrire(z, 1)))
            else:
                conv = G.conv if s.nord != "quadrillage" else 0.0
                o.append(q + "*declination %s degrees%s" % (
                    ecrire((d or 0.0) - conv, 4),
                    "  ; %s, moins la convergence du quadrillage (%s)" % (
                        ecrire(d or 0.0, 4), ecrire(conv, 4))
                    if conv else ""))
            o.append(q + "*data normal from to tape compass clino")
            etat = ""
            corps = []
            for e in L:
                v = e.v
                f = "splay" if v.vers is None else (
                    "surface " if v.surface else "") + (
                        "duplicate" if v.double else "")
                f = f.strip()
                if f != etat:
                    o.append(q + "*flags not surface not duplicate not splay"
                             + (" " + f if f else ""))
                    etat = f
                com = _propre(v.commentaire)
                o.append(q + "%s %s %s %s %s%s" % (
                    vu(e.i), antenne(e) if v.vers is None else
                    vu(e.j), ecrire(v.longueur),
                    ecrire((v.azimut or 0.0) % 360.0),
                    ecrire(v.pente or 0.0), "  ; " + com if com else ""))
                corps.append(e)
            # dimensions, en suivant les galeries
            suite, dernier = [], None
            for e in corps:
                if e.v.vers is None:
                    continue
                a, b = e.i, e.j
                if b not in self.dims:
                    dernier = None
                    continue
                if dernier != a or not suite:
                    suite.append([a] if a in self.dims else [])
                suite[-1].append(b)
                dernier = b
            for S in suite:
                if S:
                    o.append(q + "*data passage station left right up down")
                    for st in S:
                        o.append(q + "%s %s" % (vu(st), " ".join(
                            "-" if x is None else ecrire(x)
                            for x in self.dims[st])))
            o.extend([p + "*end", ""])
        courant = []

        def vu(q):
            """Nom d'une station depuis la cavité en cours d'écriture."""
            ch, ici = surveys[G.cav[q]], courant[-1]
            if ch[:len(ici)] == ici:
                return ".".join(ch[len(ici):] + (nom(q),))
            return nom(q)
        _cavite = cavite

        def cavite(c, p):                               # noqa: F811
            courant.append(surveys[ids[id(c)]])
            _cavite(c, p)
            courant.pop()

        def antenne(e):
            if not self.nommees:
                return "-"
            c = G.cav[e.i]
            compte[0] += 1
            return noms[c](("a", compte[0]), "s%d" % compte[0])
        compte = [0]
        for c in self.r.cavites:
            cavite(c, "")
        reliees = {G.racine(q) for e in G.aretes for q in (e.i, e.j)}
        servies = {q for L in self.par_seance.values() for e in L
                   for q in (e.i, e.j) if q is not None}
        classes = {}
        for q in sorted(servies | {f[0] for f in G.fixes}):
            if G.racine(q) in reliees:
                classes.setdefault(G.racine(q), []).append(q)
        for L in classes.values():
            for q in L[1:]:
                o.append("*equate %s %s" % (chemin(L[0]), chemin(q)))
        o.append("")
        faits = set()
        for q, c0, x, y, z, _c in G.fixes:
            if cs:
                p = transformer(c0, cs, x, y)
                if p is None:
                    self.dire("Point %s : système « %s » non converti, non "
                              "écrit." % (G.noms[q], c0))
                    continue
                x, y = p
            if G.racine(q) in faits or G.racine(q) not in reliees:
                continue
            faits.add(G.racine(q))
            o.append("*fix %s %s %s %s" % (chemin(q), ecrire(x), ecrire(y),
                                           ecrire(z)))
        # Survex refuse un morceau sans point connu
        for m in G.morceaux():
            if not faits & set(m) and (faits or len(G.morceaux()) > 1):
                o.append("*fix %s 0 0 0  ; morceau sans coordonnées" %
                         chemin(m[0]))
                self.dire("Survex : un morceau sans coordonnées (%s) est posé "
                          "à l'origine." % G.noms[m[0]])
        for q, _n in G.entrees:
            if q in servies:
                o.append("*entrance " + chemin(q))
        self.ecrire(self.nom + ".svx", o, "utf-8")
        ch = sum(t != str(G.noms[q]) for n in noms.values()
                 for q, t in n.table.items() if not isinstance(q, tuple))
        if ch:
            self.dire("Survex : %d noms de station modifiés ; il n'accepte ni "
                      "point ni accent dans un nom." % ch)

    # ── noms à plat, pour Compass et Visual Topo ────────────────────
    def aplat(self):
        """Fonction racine → nom, commun aux deux formats."""
        if hasattr(self, "_plat"):
            return self._plat
        G = self.G
        n = _Noms(r"!-:<-~", LONG_MAX, casse=False)
        poids = {}
        for e in G.aretes:
            for q in (e.i, e.j):
                poids[q] = poids.get(q, 0) + 1
        choix = {}
        for q in sorted(poids, key=lambda q: (-poids[q], q)):
            choix.setdefault(G.racine(q), q)
        for r in sorted(choix, key=lambda r: choix[r]):
            n(r, G.noms[choix[r]])

        def nom(q):
            r = G.racine(q)
            return n(r, G.noms[choix.get(r, r)])
        self._plat = nom
        chg = [q for q in range(len(G.noms)) if nom(q) != G.noms[q]]
        if chg:
            p = os.path.join(self.dossier, self.nom + "_noms_de_stations.csv")
            with open(p, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f, delimiter=";")
                w.writerow(["cavité", "nom d'origine", "nom écrit"])
                for q in chg:
                    w.writerow([" / ".join(G.cavites[G.cav[q]].chemin),
                                G.noms[q], nom(q)])
            self.fichiers.append(p)
            self.dire("Compass et Visual Topo : %d stations renommées (nom "
                      "déjà pris, trop long, ou raccord) ; liste dans %s."
                      % (len(chg), os.path.basename(p)))
        return nom

    def cote(self, L):
        """Dimensions à l'arrivée ou au départ : le choix qui en perd le
        moins."""
        L = [e for e in L if e.v.vers is not None]
        a = sum(e.j in self.dims for e in L)
        b = sum(e.i in self.dims for e in L)
        return "vers" if a >= b else "de"

    # ── Compass ─────────────────────────────────────────────────────
    def compass(self):
        G, nom = self.G, self.aplat()
        titre = _propre(self.r.cavites[0].titre if len(
            self.r.cavites) == 1 else self.nom)[:80]
        o, noms = [], _Noms("A-Za-z0-9_-", 12)
        num = {}
        pris = {nom(q).lower() for q in range(len(G.noms))}
        for c, s, L in self.seances():
            d = s.date or datetime.date(1900, 1, 1)
            t = noms((id(s),), "%s%s" % (c.cavite.nom[:4], s.date.strftime(
                "%y%m%d") if s.date else ""))
            com = _propre(" / ".join(c.chemin) + (
                " : " + s.titre if s.titre else ""))[:200]
            cote = self.cote(L)
            o += [titre, "SURVEY NAME: " + t,
                  "SURVEY DATE: %d %d %d  COMMENT:%s" % (
                      d.month, d.day, d.year, com),
                  "SURVEY TEAM: ", _propre(", ".join(s.equipe))[:100],
                  "DECLINATION: %7.2f  FORMAT: DMMDLRUDLADN%s  CORRECTIONS: "
                  " 0.00 0.00 0.00" % (self.decl(s),
                                       "T" if cote == "vers" else "F"),
                  "", "        FROM           TO   LENGTH  BEARING      INC"
                  "     LEFT       UP     DOWN    RIGHT   FLAGS  COMMENTS", ""]
            for e in L:
                v = e.v
                if v.vers is None:
                    r = G.racine(e.i)
                    while True:
                        n = "%sss%d" % (nom(e.i), num.get(r, 0))
                        num[r] = num.get(r, 0) + 1
                        if len(n) > 12:
                            n = "ss%d" % num.setdefault("ss", 0)
                            num["ss"] += 1
                        if n.lower() not in pris:
                            pris.add(n.lower())
                            break
                    vers, g, f = n, (None,) * 4, "L"
                else:
                    vers = nom(e.j)
                    g = self.dims.get(e.j if cote == "vers" else e.i,
                                      (None,) * 4)
                    f = ("PL" if v.surface else "") or (
                        "L" if v.double else "")
                g = [-9.90 if x is None else x / PIED
                     for x in (g[0], g[2], g[3], g[1])]
                o.append(("%12s %12s %8.2f %8.2f %8.2f %8.2f %8.2f %8.2f %8.2f"
                          % ((nom(e.i), vers, v.longueur / PIED,
                              (v.azimut or 0.0) % 360.0, v.pente or 0.0)
                             + tuple(g))) + (" #|%s#" % f if f else "")
                         + (" " + _propre(v.commentaire)[:80]
                            if v.commentaire else ""))
            o.append("\x0c")
        self.ecrire(self.nom + ".dat", o)
        p = ["/ Converti par SpeleoTools"]
        if G.cs and G.lieu[0] is not None:
            lon, lat = G.lieu
            zone = int((lon + 180) // 6) + 1
            utm = "EPSG:%d" % ((32600 if lat >= 0 else 32700) + zone)
            F, faits = [], set()
            reliees = {G.racine(q) for e in G.aretes for q in (e.i, e.j)}
            for q, c0, x, y, z, _c in G.fixes:
                xy = transformer(c0, utm, x, y)
                if xy and G.racine(q) not in faits and G.racine(
                        q) in reliees:
                    faits.add(G.racine(q))
                    F.append((nom(q), xy[0], xy[1], z))
            F = F or [(None,) + (0.0,) * 3]
            conv = convergence(utm, F[0][1], F[0][2]) or 0.0
            zone = zone if lat >= 0 else -zone
            p += ["@%.3f,%.3f,%.3f,%d,%.3f;" % (F[0][1:] + (zone, conv)),
                  "&WGS 1984;", "!GEVotSCXPL;", "$%d;" % zone,
                  "%%%.3f;" % conv, "#%s.dat," % self.nom]
            p += [" %s[M,%.3f,%.3f,%.3f]%s" % (
                f + (";" if i == len(F) - 1 else ",",))
                for i, f in enumerate(F)]
        else:
            p.append("#%s.dat;" % self.nom)
            self.dire("Compass : pas de coordonnées dans le projet .mak.")
        self.ecrire(self.nom + ".mak", p)

    # ── Visual Topo ─────────────────────────────────────────────────
    def visualtopo(self):
        """Un fichier par morceau de réseau : un .tro n'a qu'une entrée."""
        G, nom = self.G, self.aplat()
        M = G.morceaux()
        fixe = {}
        for q, c0, x, y, z, _c in G.fixes:
            fixe.setdefault(G.racine(q), (q, c0, x, y, z))
        entrees = {G.racine(q): n for q, n in G.entrees}
        autres = 0
        for k, m in enumerate(M):
            m = set(m)
            F = sorted((r for r in fixe if r in m),
                       key=lambda r: (r not in entrees, fixe[r][0]))
            autres += max(0, len(F) - 1)
            entree = F[0] if F else next(
                (r for r in entrees if r in m), min(m))
            self._tro(k, entree, fixe.get(entree), m, nom,
                      entrees.get(entree))
        if len(M) > 1:
            self.dire("Visual Topo : %d morceaux de réseau sans lien, un "
                      "fichier chacun." % len(M))
        if autres:
            self.dire("Visual Topo ne garde qu'un point connu par fichier : "
                      "%d autre(s) laissé(s) de côté." % autres)

    def _tro(self, k, entree, fixe, m, nom, titre):
        G = self.G
        codes = {v: c for c, v in PROJECTIONS.items() if c != "LT2"}
        position = ",,,"
        if fixe and fixe[1]:
            _q, c0, x, y, z = fixe
            code = codes.get("EPSG:2154" if c0.upper() == "L93" else c0)
            if code is None and G.lieu[0] is not None:
                lon, lat = G.lieu
                zone = int((lon + 180) // 6) + 1
                p = transformer(c0, "EPSG:%d" % (32600 + zone), x, y)
                if p and lat >= 0:
                    (x, y), code = p, "UTM%d" % zone
            if code:
                position = "%.5f,%.5f,%.2f,%s" % (x / 1000, y / 1000, z, code)
        t = titre or (self.r.cavites[0].titre if len(G.morceaux()) == 1
                      else self.nom)
        o = ["Version 5.12", "Verification 1", "",
             "Trou %s,%s" % (_propre(t).replace(",", " "), position),
             "Entree " + nom(entree), "Toporobot 0", "Couleur 0,0,0", ""]
        d = lambda q: " ".join("%6s" % (
            "*" if x is None else "%.2f" % x) for x in self.dims.get(
                q, (None,) * 4))
        ligne = lambda de, vers, l, a, c, g, f: \
            "%-10s %-10s %19s %7s %7s %s %s" % (
                de, vers, "%.2f" % l, "%.2f" % a, "%.2f" % c, g, f)
        connues, reste = {entree}, [
            (c, s, [e for e in L if G.racine(e.i) in m])
            for c, s, L in self.seances()]
        reste = [(c, s, L) for c, s, L in reste if L]
        premier = True
        while reste:
            suite, avance = [], False
            for c, s, L in reste:
                attente, P = [], []
                bouge = True
                while bouge:            # dans l'ordre, dès que c'est relié
                    bouge, attente = False, []
                    for e in L:
                        a = G.racine(e.i)
                        b = None if e.v.vers is None else G.racine(e.j)
                        if a in connues or b in connues:
                            P.append((e, a not in connues))
                            connues.add(a)
                            if b is not None:
                                connues.add(b)
                            bouge = True
                        else:
                            attente.append(e)
                    L = attente
                if P:
                    avance = True
                    cote = self.cote([e for e, _ in P])
                    dec = self.decl(s)
                    o += ["Param Deca Degd Clino Degd %s Dir,Dir,Dir %s Std "
                          "%s;%s;" % (
                              _dms(dec), "Arr" if cote == "vers" else "Dep",
                              s.date.strftime("%d/%m/%Y ") if s.date else "",
                              _propre(s.titre or c.cavite.titre).replace(
                                  ";", ",")), ""]
                    if premier:
                        n = nom(entree)
                        o.append(ligne(n, n, 0, 0, 0, d(self._avec(entree)),
                                       "N I * N"))
                        premier = False
                    for e, envers in P:
                        v = e.v
                        a, p = (v.azimut or 0.0) % 360.0, v.pente or 0.0
                        i, j = e.i, e.j
                        com = _propre(v.commentaire).replace(";", ",")
                        if envers:      # seule l'arrivée était connue
                            if j is None:
                                continue
                            i, j = j, i
                            a, p = (a + 180.0) % 360.0, -p
                            com = ("visée retournée. " + com).strip()
                        f = "N %s * %s" % (
                            "E" if v.double or v.surface or v.vers is None
                            else "I", "M" if v.vers is None else "N")
                        o.append(ligne(
                            nom(i), "*" if v.vers is None else nom(j),
                            v.longueur, a, p, d(j if cote == "vers" else i)
                            if v.vers is not None else d(-1), f)
                            + (" ;%s;" % com if com else ""))
                    o.append("")
                if L:
                    suite.append((c, s, L))
            if not avance:
                break
            reste = suite
        o += ["[Configuration 5.12]", ""]
        self.ecrire(self.nom + ("_%d" % (k + 1) if k else "") + ".tro", o)

    def _avec(self, racine):
        """Une station de cette classe dont on connaît les dimensions."""
        for q in self.dims:
            if self.G.racine(q) == racine:
                return q
        return -1


def _dms(d):
    """Degrés décimaux → dd.mmss, comme Visual Topo écrit la déclinaison."""
    s = int(round(abs(d) * 3600))
    return "%s%d.%02d%02d" % ("-" if d < 0 else "", s // 3600,
                              s % 3600 // 60, s % 60)
