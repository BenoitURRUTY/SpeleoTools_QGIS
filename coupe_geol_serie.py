# -*- coding: utf-8 -*-
"""SpeleoTools — la série géologique, compartiment par compartiment.

Fait le lien entre le modèle de coupe et `coupe_geol_champ` : rassemble les
contacts et les pendages de chaque compartiment, résout le champ, puis en tire
les limites et les polygones de formations.
"""
import re

import numpy as np
from qgis.core import QgsGeometry, QgsPointXY, QgsWkbTypes

from . import coupe_geol_champ as champ_
from . import coupe_geol_core as cg

#: dépôts qui recouvrent la série sans en faire partie
_DEPOTS = re.compile(
    r"\b(éboulis|eboulis|éboulement|eboulement|moraine|morainique|alluvion"
    r"|colluvion|remblai|glaciaire|fluvio|cône de déjection|cone de dejection"
    r"|tourbe|limon|lœss|loess|quaternaire|holocène|holocene|dépôts? récent"
    r"|depots? recent|glissement)", re.I)
#: notations du BRGM : lettre du type de dépôt, puis âge quaternaire de v à z
_NOTATION = re.compile(r"^(F|G|E|J|C|R|S|L|K|U|T|OE)[v-z]([a-d1-4-]\S*)?$")


def superficiel(nom, description=""):
    """Éboulis, moraines, alluvions… : posés sur la série, pas dedans."""
    return bool(_NOTATION.match(str(nom or "").strip())
                or _DEPOTS.search("%s %s" % (nom or "", description or "")))


def serie(modele):
    """Les termes de la colonne qui font partie de la série."""
    return [u for u in modele.get("colonne") or [] if not u.get("superficiel")]


def champ_en(modele, x, z):
    """Le champ du compartiment qui contient ce point, ou None."""
    C = modele.get("champs") or {}
    g = QgsGeometry.fromPointXY(QgsPointXY(x, z))
    for b in modele.get("blocs") or []:
        if b["index"] in C and b.get("geom") is not None \
                and b["geom"].distance(g) < 1.0:
            return C[b["index"]][0]
    return None


def souplesse(source, fiable=True):
    if source == "mnt" and not fiable:
        source = "douteux"
    return champ_.SOUPLESSE.get(source, champ_.SOUPLESSE["mnt"])


def pente_de(q):
    return cg.apparent_slope(q["pendage"], q["azimut"],
                             q.get("azimut_coupe", 0.0))


class Constructeur:
    """Une construction de la série ; `modele` est complété sur place."""

    def __init__(self, modele, domaine, bloc_de, dire=lambda _t: None):
        self.m, self.domaine = modele, domaine
        self.bloc_de, self.dire = bloc_de, dire
        self.U = serie(modele)
        self.noms = [u["formation"] for u in self.U]
        self.rang = {n: i for i, n in enumerate(self.noms)}
        self.W = max(modele["x_max"] - modele["x_min"], 1.0)

    # ── ce que l'on sait de chaque compartiment ─────────────────────
    def limite(self, a, b):
        """Rang de la limite entre deux formations, None hors de la série."""
        if a not in self.rang or b not in self.rang or a == b:
            return None
        return max(self.rang[a], self.rang[b])

    def formations_de(self, ch):
        """Les deux formations du contact d'une charnière."""
        if ch.get("formations"):
            return ch["formations"]
        for it in self.m["interfaces"]:
            if it["nom"] == ch.get("nom"):
                return it.get("formation_gauche"), it.get("formation_droite")
        return None, None

    def donnees(self, bloc):
        """(contacts, pentes, bandes) d'un compartiment."""
        m, i = self.m, bloc["index"]
        contacts, pentes, sens = [], [], []
        for it in m["interfaces"]:
            it.pop("renverse", None)
            if it.get("bloc", 0) != i or not it.get("actif", True) \
                    or it.get("anormal"):
                continue
            k = self.limite(it.get("formation_gauche"),
                            it.get("formation_droite"))
            if k is None:
                continue
            contacts.append((it["x"], it["z"], k))
            if it.get("source") == "defaut":
                continue                        # rien ne dit son inclinaison
            p, s = pente_de(it), 1.0
            if not it.get("manuel") or it.get("au_sol"):
                s = champ_.sens_de_la_serie(
                    p, it.get("pente_sol", 0.0),
                    self.rang[it["formation_gauche"]],
                    self.rang[it["formation_droite"]])
            if s < 0:
                it["renverse"] = True
            sens.append((it["x"], s))
            pentes.append((it["x"], it["z"], *champ_.gradient(p, s),
                           souplesse(it.get("source"), it.get("fiable", True))))

        def sens_ici(q):
            if q.get("renverse"):
                return -1.0
            return min(sens, key=lambda a: abs(a[0] - q["x"]))[1] \
                if sens else 1.0
        for ch in m.get("charnieres") or []:
            if not ch.get("actif", True) or ch.get("bloc", 0) != i:
                continue
            k = self.limite(*self.formations_de(ch))
            if k is None:
                continue
            contacts.append((ch["x"], ch["z"], k))
            if not ch.get("libre"):
                p = np.tan(np.radians(np.clip(
                    float(ch.get("pendage_apparent", 0.0)), -89.9, 89.9)))
                pentes.append((ch["x"], ch["z"],
                               *champ_.gradient(p, sens_ici(ch)),
                               souplesse("saisie")))
        for q in m.get("pendages") or []:
            if q.get("actif", True) and q.get("bloc", 0) == i:
                pentes.append((q["x"], q["z"],
                               *champ_.gradient(pente_de(q), sens_ici(q)),
                               souplesse(q.get("source"))))
        return contacts, pentes, self.bandes(i)

    def bandes(self, i):
        """[(rang, points)] : où la carte montre chaque formation, à l'écart
        des contacts."""
        m, B = self.m, []
        T = np.array(m["topo"], float)
        failles = [f["x"] for f in m["failles"] if f.get("actif", True)]
        ignores = [it["x"] for it in m["interfaces"]
                   if not it.get("actif", True)]
        bord = self.W / 600.0
        for b in m["bandes"]:
            k = self.rang.get(b["formation"])
            if k is None:
                continue
            a, c = b["x_debut"], b["x_fin"]
            # un contact décoché : on ne sait plus ce qu'il y a autour
            if any(a - 2 * bord <= x <= c + 2 * bord for x in ignores):
                continue
            n = int(max(2, min(80, (c - a) / (self.W / 250.0))))
            X = np.linspace(a, c, n + 2)[1:-1] if c - a > 0 else []
            P = [(x, z) for x, z in zip(X, np.interp(X, T[:, 0], T[:, 1]))
                 if all(abs(x - f) > 3 * bord for f in failles)
                 and self.bloc_de(x, z) == i]
            if P:
                B.append((k, P))
        return B

    # ── la construction ─────────────────────────────────────────────
    def construire(self, blocs):
        m, n = self.m, len(self.U)
        D = {b["index"]: self.donnees(b) for b in blocs}
        if not any(d[0] for d in D.values()):
            self.dire("Propagation : aucun contact de la carte n'est une "
                      "limite de la série.")
            return False
        ref = max(blocs, key=lambda b: len(D[b["index"]][0]))
        E = [float(u.get("epaisseur") or 0.0) for u in self.U]
        saisies = [i for i, u in enumerate(self.U)
                   if u.get("origine") == "saisie" and E[i] > 0]
        E = self.epaisseurs_vues(D, E, saisies)
        # une épaisseur que rien ne donne : on en suppose une, et on le dit
        connues = [e for e in E[1:-1] if e > 0]
        suppose = float(np.median(connues)) if connues else .05 * self.W
        for j in range(1, n - 1):
            if E[j] <= 0:
                E[j] = suppose
                self.U[j].update(epaisseur=0.0, origine="supposée")
                self.dire("⚠ Épaisseur de « %s » inconnue : %.0f m supposés. À "
                          "corriger dans la série." % (self.noms[j], suppose))
        limites = [dict(k=k, nom="toit %s" % self.noms[k] if k < n else
                        "base %s" % self.noms[-1], profondeur=0.0,
                        par_bloc={}, courbes=[]) for k in range(n + 1)]
        polygones, self.champs = [], {}
        for b in blocs:
            i = b["index"]
            contacts, pentes, bandes = D[i]
            herite = not contacts
            if herite:
                # la série du compartiment le mieux connu, déplacée
                dx, dz = (b["vecteur"][q] - ref["vecteur"][q] for q in (0, 1))
                c0, p0, _b = D[ref["index"]]
                contacts = [(x + dx, z + dz, k) for x, z, k in c0]
                pentes = [(x + dx, z + dz, *q) for x, z, *q in p0] + pentes
            champ, N = champ_.ajuster(contacts, pentes, E, bandes, saisies)
            for a, c in champ_.desordres(N):
                self.dire("⚠ L'ordre de la colonne est contredit par les "
                          "contacts : « %s » et « %s »." % (
                              self.nom_limite(a), self.nom_limite(c)))
            self.champs[i] = (champ, N)
            zone = (b.get("geom") or self.domaine).intersection(self.domaine)
            if zone.isEmpty():
                continue
            L = self.tracer(champ, N, zone)
            for lim in limites:
                lim["par_bloc"][i] = L.get(lim["k"], [])
                lim["courbes"] += L.get(lim["k"], [])
            polygones += self.fermer(champ, N, zone, L)
            if len(blocs) > 1:
                self.dire("   compartiment %d : %d contact(s)%s" % (
                    i + 1, len(D[i][0]), ", série reprise du compartiment %d"
                    % (ref["index"] + 1) if herite else ""))
        _c, N = self.champs[ref["index"]]
        for lim in limites:
            lim["profondeur"] = N.get(lim["k"], 0.0) - min(N.values())
        m["limites"], m["champs"] = limites, self.champs
        m["polygones"] = [(p, self.couleur(j), self.noms[j])
                          for j, p in sorted(polygones, key=lambda q: -_aire(
                              q[1]))] + depots(m)
        self.controler()
        return True

    def nom_limite(self, k):
        return "%s / %s" % (self.noms[k - 1], self.noms[k]) \
            if 0 < k < len(self.noms) else "toit %s" % self.noms[0]

    def couleur(self, j):
        return self.U[j].get("couleur") or "#CCCCCC"

    def epaisseurs_vues(self, D, E, saisies):
        """L'épaisseur que donnent les contacts, là où les deux limites d'une
        formation sont dans le même compartiment."""
        vues = {}
        for contacts, pentes, bandes in D.values():
            if len({k for _x, _z, k in contacts}) < 2:
                continue
            _c, N = champ_.ajuster(contacts, pentes, E, bandes, saisies)
            la = {k for _x, _z, k in contacts}
            for k in la:
                if k + 1 in la and N[k + 1] > N[k]:
                    vues.setdefault(k, []).append(N[k + 1] - N[k])
        E = list(E)
        for k, v in vues.items():
            if k not in saisies:
                E[k] = float(np.median(v))
                self.U[k].update(epaisseur=round(E[k], 1),
                                 origine="affleurement")
        return E

    def grille(self, zone):
        r = zone.boundingBox()
        pas = max(r.width() / 170.0, r.height() / 110.0, 1e-3)
        X = np.arange(r.xMinimum() - pas, r.xMaximum() + 1.6 * pas, pas)
        Z = np.arange(r.yMinimum() - pas, r.yMaximum() + 1.6 * pas, pas)
        return X, Z, pas

    def tracer(self, champ, N, zone):
        """{limite: [courbe]}, coupées au compartiment."""
        X, Z, pas = self.grille(zone)
        T = champ(X[None, :], Z[:, None])
        R = {}
        for k, v in N.items():
            if not 0 < k < len(self.U):
                continue
            courbes = []
            for c in cg.isolines(X, Z, T, v):
                c = champ.serrer(c, v, pas)
                g = QgsGeometry.fromPolylineXY([QgsPointXY(*p) for p in c])
                for q in g.intersection(zone).asGeometryCollection():
                    if q.type() == QgsWkbTypes.LineGeometry:
                        P = [(p.x(), p.y()) for p in q.vertices()]
                        if len(P) > 1:
                            courbes.append(P)
            R[k] = courbes
        return R

    def fermer(self, champ, N, zone, L):
        """[(formation, anneau)] : le compartiment découpé par ses limites."""
        lignes = [QgsGeometry.fromPolylineXY([QgsPointXY(*p) for p in _dehors(
            c, self.W * 1e-6)]) for C in L.values() for c in C]
        faces = [zone]
        if lignes:
            bord = QgsGeometry(zone).convertToType(
                QgsWkbTypes.LineGeometry, True)
            noeuds = QgsGeometry.unaryUnion(lignes + [bord])
            faces = QgsGeometry.polygonize(
                [g for g in noeuds.asGeometryCollection()]
            ).asGeometryCollection()
        K = sorted(N, key=lambda k: N[k])
        V = [N[k] for k in K]
        R, mini = [], 1e-7 * zone.area()
        for f in faces:
            if f.area() < mini:
                continue
            p = f.pointOnSurface().asPoint()
            if not zone.contains(QgsGeometry.fromPointXY(p)):
                continue
            j = int(np.searchsorted(V, float(champ(p.x(), p.y())), "right"))
            j = K[j - 1] if j else K[0] - 1
            j = min(max(j, 0), len(self.U) - 1)
            R += [(j, a) for a in _anneaux(f)]
        return R

    # ── contrôles ───────────────────────────────────────────────────
    def controler(self):
        m = self.m
        for it in m["interfaces"]:
            it["ecart_colonne"] = None
            i = it.get("bloc", 0)
            k = self.limite(it.get("formation_gauche"),
                            it.get("formation_droite"))
            champ, N = self.champs.get(i, (None, {}))
            if champ is None or k not in N or it.get("anormal"):
                continue
            it["ecart_colonne"] = champ.ecart(it["x"], it["z"], N[k])
            # sa courbe est la limite, dans son compartiment
            lim = next((q for q in m["limites"] if q["k"] == k), None)
            C = lim["par_bloc"].get(i, []) if lim else []
            if C and it.get("actif", True):
                it["courbe"] = [min(C, key=lambda c: min(
                    (x - it["x"]) ** 2 + (z - it["z"]) ** 2 for x, z in c))]
        juste = total = 0
        for i, (champ, N) in self.champs.items():
            K = sorted(N, key=lambda k: N[k])
            for k, P in self.bandes(i):
                P = np.array(P)
                j = np.searchsorted([N[q] for q in K],
                                    champ(P[:, 0], P[:, 1]), "right")
                f = np.array([K[0] - 1] + K)[j]
                juste += int((np.clip(f, 0, len(self.U) - 1) == k).sum())
                total += len(P)
        m["accord"] = 100.0 * juste / total if total else None
        for it in m["interfaces"]:
            if it.get("renverse"):
                self.dire("⚠ %s, à %.0f m : son pendage met la formation la "
                          "plus ancienne au-dessus. Série renversée, ou pendage "
                          "à corriger." % (it["nom"], it["x"]))
            a, b = (self.rang.get(it.get("formation_" + q))
                    for q in ("gauche", "droite"))
            if a is not None and b is not None and abs(a - b) > 1 \
                    and not it.get("anormal"):
                manque = self.noms[min(a, b) + 1:max(a, b)]
                self.dire("⚠ %s, à %.0f m : il manque %s. Lacune, faille non "
                          "cartographiée, ou ordre de la colonne à revoir."
                          % (it["nom"], it["x"], ", ".join(manque)))
        if m["accord"] is not None:
            self.dire("Contrôle : la coupe montre la même formation que la "
                      "carte sur %.0f %% du profil." % m["accord"])


def depots(m):
    """Éboulis, moraines… : une bande mince, là où la carte les montre."""
    R, T = [], np.array(m["topo"], float)
    U = {u["formation"]: u for u in m.get("colonne") or []
         if u.get("superficiel")}
    for b in m["bandes"]:
        u = U.get(b["formation"])
        if u is None:
            continue
        e = float(u.get("epaisseur") or 0.0) or max(
            3.0, .006 * (m["z_max"] - m["z_min"]))
        a, c = b["x_debut"], b["x_fin"]
        X = np.unique(np.r_[a, T[(T[:, 0] > a) & (T[:, 0] < c), 0], c,
                            np.linspace(a, c, 9)])
        S = np.interp(X, T[:, 0], T[:, 1])
        # il s'amincit aux deux bouts
        B = S - e * np.clip(np.minimum(X - a, c - X) / (2 * e), 0, 1)
        R.append((list(zip(X.tolist(), S.tolist()))
                  + list(zip(X[::-1].tolist(), B[::-1].tolist())),
                  b.get("couleur") or u.get("couleur") or "#EEEEEE",
                  b["formation"]))
    return R


def _dehors(c, d):
    """Allonge à peine une courbe : ses bouts doivent toucher le bord."""
    c = np.array(c, float)
    for a, b in ((0, 1), (-1, -2)):
        v = c[a] - c[b]
        n = np.hypot(*v)
        if n > 0:
            c[a] = c[a] + v / n * d
    return c.tolist()


def _anneaux(g):
    """Contours d'un polygone ; un trou est ouvert en coupant la pièce."""
    P = g.asMultiPolygon() if g.isMultipart() else [g.asPolygon()]
    R = []
    for p in P:
        if len(p) > 1:
            r = g.boundingBox()
            x = sum(q.x() for q in p[1]) / len(p[1])
            for a, b in ((r.xMinimum() - 1, x), (x, r.xMaximum() + 1)):
                m = QgsGeometry.fromPolygonXY([[
                    QgsPointXY(a, r.yMinimum() - 1),
                    QgsPointXY(b, r.yMinimum() - 1),
                    QgsPointXY(b, r.yMaximum() + 1),
                    QgsPointXY(a, r.yMaximum() + 1)]])
                for q in QgsGeometry.fromPolygonXY(p).intersection(
                        m).asGeometryCollection():
                    if q.type() == QgsWkbTypes.PolygonGeometry:
                        R += _anneaux(q)
        elif p and len(p[0]) > 3:
            R.append([(q.x(), q.y()) for q in p[0]])
    return R


def _aire(a):
    a = np.array(a)
    x, z = a[:, 0], a[:, 1]
    return abs(float(np.dot(x, np.roll(z, -1)) - np.dot(z, np.roll(x, -1)))) / 2
