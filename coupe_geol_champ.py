# -*- coding: utf-8 -*-
"""SpeleoTools — faire passer la série par tous les contacts observés.

Méthode du champ de potentiel (Lajaunie, Courrioux et Manuel, 1997) : on
cherche une fonction lisse T(x, z), la « profondeur dans la série », qui

- a la même valeur en tous les points d'un même contact ;
- a la direction que donnent les pendages, là où on en connaît ;
- reste entre les deux limites d'une formation partout où la carte la montre.

Une limite est alors une courbe de niveau de T. Rien n'impose une épaisseur
constante : elle varie d'un contact à l'autre, comme la carte le demande.

Sans dépendance QGIS : numpy seulement.
"""
import math

import numpy as np

#: tolérance sur la direction, selon l'origine du pendage. 0 : exact.
SOUPLESSE = {"saisie": 1e-7, "mesure": 2e-4, "mnt": 2e-3, "douteux": 2e-2}

#: et sur la position d'un contact : un trait de carte n'est pas au mètre
JEU = 1e-4


class Champ:
    """Interpolation par r³ avec tendance linéaire.

    `valeurs`  : [(x, z, groupe)] — tous les points d'un groupe ont la même
                 valeur ; elle est inconnue, sauf celles de `fixes`.
    `pentes`   : [(x, z, gx, gz, souplesse)] — gradient unitaire.
    `fixes`    : {groupe: valeur}.
    """

    def __init__(self, valeurs, pentes, fixes):
        V = np.array([(x, z) for x, z, _g in valeurs], float).reshape(-1, 2)
        G = np.array([p[:2] for p in pentes], float).reshape(-1, 2)
        tout = np.vstack([V, G])
        self.o = tout.mean(0)
        self.L = max(float(np.ptp(tout, axis=0).max()), 1.0)
        self.V, self.G = (V - self.o) / self.L, (G - self.o) / self.L
        n, m = len(V), len(G)
        libres = sorted({g for _x, _z, g in valeurs if g not in fixes},
                        key=str)
        K = np.zeros((n + 2 * m, n + 2 * m))
        K[:n, :n] = self._k(self.V, self.V)
        if m:
            a = self._dk(self.V, self.G)                 # (n, m, 2)
            K[:n, n:n + m], K[:n, n + m:] = a[..., 0], a[..., 1]
            K[n:, :n] = K[:n, n:].T
            h = self._ddk(self.G, self.G)                # (m, m, 2, 2)
            for i in range(2):
                for j in range(2):
                    K[n + i * m:n + (i + 1) * m,
                      n + j * m:n + (j + 1) * m] = h[..., i, j]
            s = np.array([p[4] for p in pentes], float)
            K[range(n, n + 2 * m), range(n, n + 2 * m)] += np.r_[s, s]
        K[range(n), range(n)] += JEU
        P = np.zeros((n + 2 * m, 3 + len(libres)))
        P[:n, 0], P[:n, 1:3] = 1, self.V
        P[n:n + m, 1], P[n + m:, 2] = 1, 1
        d = np.zeros(n + 2 * m)
        for i, (_x, _z, g) in enumerate(valeurs):
            if g in fixes:
                d[i] = fixes[g] / self.L
            else:
                P[i, 3 + libres.index(g)] = -1
        for i, p in enumerate(pentes):
            d[n + i], d[n + m + i] = p[2], p[3]
        q = P.shape[1]
        A = np.zeros((len(K) + q, len(K) + q))
        A[:len(K), :len(K)], A[:len(K), len(K):] = K, P
        A[len(K):, :len(K)] = P.T
        s = np.linalg.lstsq(A, np.r_[d, np.zeros(q)], rcond=1e-13)[0]
        self.w, self.wx, self.wz = s[:n], s[n:n + m], s[n + m:n + 2 * m]
        self.c = s[n + 2 * m:n + 2 * m + 3]
        self.niveaux = dict(fixes)
        for i, g in enumerate(libres):
            self.niveaux[g] = float(s[n + 2 * m + 3 + i] * self.L)

    # φ(r) = r³ et ses dérivées par rapport au second point
    @staticmethod
    def _k(A, B):
        return ((A[:, None] - B[None]) ** 2).sum(-1) ** 1.5

    @staticmethod
    def _dk(A, B):
        d = A[:, None] - B[None]
        return -3 * np.sqrt((d ** 2).sum(-1))[..., None] * d

    @staticmethod
    def _ddk(A, B):
        d = A[:, None] - B[None]
        r = np.sqrt((d ** 2).sum(-1))
        u = d / np.where(r > 1e-12, r, 1.0)[..., None]
        return -3 * r[..., None, None] * (
            np.eye(2) + u[..., :, None] * u[..., None, :])

    def __call__(self, x, z):
        """Valeur en chaque point (tableaux de même forme)."""
        x, z = np.broadcast_arrays(np.asarray(x, float), np.asarray(z, float))
        Q = (np.column_stack([x.ravel(), z.ravel()]) - self.o) / self.L
        T = np.empty(len(Q))
        for i in range(0, len(Q), 20000):
            q = Q[i:i + 20000]
            t = self.c[0] + q @ self.c[1:]
            if len(self.w):
                t = t + self._k(q, self.V) @ self.w
            if len(self.G):
                d = self._dk(q, self.G)
                t = t + d[..., 0] @ self.wx + d[..., 1] @ self.wz
            T[i:i + 20000] = t
        return (T * self.L).reshape(x.shape)

    def derivees(self, P):
        """(T, ∂T/∂x, ∂T/∂z) aux points P."""
        P = np.asarray(P, float)
        h = 1e-4 * self.L
        T = self(P[:, 0], P[:, 1])
        return (T, (self(P[:, 0] + h, P[:, 1]) - T) / h,
                (self(P[:, 0], P[:, 1] + h) - T) / h)

    def serrer(self, courbe, v, pas):
        """Ramène une courbe tirée d'une grille sur la vraie courbe T = v."""
        P = np.array(courbe, float)
        for _ in range(2):
            T, gx, gz = self.derivees(P)
            n = np.maximum(gx ** 2 + gz ** 2, 1e-6)
            d = np.clip((v - T) / n * np.sqrt(n), -.5 * pas, .5 * pas) \
                / np.sqrt(n)
            P += np.column_stack([d * gx, d * gz])
        return P.tolist()

    def ecart(self, x, z, v):
        """Combien de mètres au-dessus de (x, z) passe la courbe T = v."""
        T, _gx, gz = self.derivees([(x, z)])
        return float((v - T[0]) / gz[0]) if abs(gz[0]) > .05 else \
            float(v - T[0])

    def pente(self, x, z, h=1.0):
        """Pente dz/dx de la couche qui passe en (x, z)."""
        gx = float(self(x + h, z) - self(x - h, z))
        gz = float(self(x, z + h) - self(x, z - h))
        return -gx / gz if abs(gz) > 1e-9 * abs(gx) and gz else math.copysign(
            1e6, -gx)


def gradient(pente, sens=1.0):
    """Gradient unitaire de la profondeur dans la série pour une couche de
    pente dz/dx donnée. `sens` = -1 : série renversée."""
    n = math.hypot(pente, 1.0) * sens
    return pente / n, -1.0 / n


def sens_de_la_serie(pente, pente_sol, gauche, droite):
    """La carte dit quelle formation est de quel côté : 1 si la plus récente
    est au-dessus, -1 si le contact est renversé (ou son pendage faux).

    `gauche`, `droite` : rangs dans la colonne, 0 pour la plus récente."""
    gx, gz = gradient(pente)
    # la profondeur croît-elle en marchant vers la droite sur le terrain ?
    v = gx + gz * pente_sol
    if abs(v) < .02 * math.hypot(1, pente_sol) or gauche == droite:
        return 1.0
    return 1.0 if (v > 0) == (droite > gauche) else -1.0


def ajuster(contacts, pentes, epaisseurs, bandes, saisies=(), tours=14):
    """Résout le champ d'un compartiment.

    `contacts`  : [(x, z, k)], k = rang de la limite (toit de la formation k) ;
    `pentes`    : [(x, z, gx, gz, souplesse)] ;
    `epaisseurs`: épaisseur de chaque formation, 0 si inconnue ;
    `saisies`   : rangs des formations dont l'épaisseur est imposée ;
    `bandes`    : [(k, [(x, z)])] points du terrain où affleure la formation k.

    Rend `(champ, {limite: valeur})`, ou `(None, {})` sans contact.
    """
    rangs = sorted({k for _x, _z, k in contacts})
    if not rangs:
        return None, {}
    if not pentes:                           # rien ne dit l'inclinaison
        x, z, _k = contacts[len(contacts) // 2]
        pentes = [(x, z, *gradient(0.0), SOUPLESSE["douteux"])]
    ref = rangs[len(rangs) // 2]
    fixes = {ref: 0.0}
    # une épaisseur imposée relie deux limites voisines
    for pas in (1, -1):
        k, v = ref, 0.0
        while 0 <= (k if pas > 0 else k - 1) < len(epaisseurs):
            f = k if pas > 0 else k - 1
            if f not in saisies or epaisseurs[f] <= 0:
                break
            v, k = v + pas * epaisseurs[f], k + pas
            fixes[k] = v
    fixes = {k: v for k, v in fixes.items() if k in rangs}
    champ = Champ(contacts, pentes, fixes)
    N = _completer({k: champ.niveaux[k] for k in rangs}, epaisseurs)
    # la carte montre une formation : le champ doit y rester entre ses limites
    ajouts = []
    B = [(k, np.array(P, float)) for k, P in bandes if len(P)]
    for _ in range(tours):
        neufs = []
        for k, P in B:
            haut, bas = N.get(k), N.get(k + 1)
            if haut is None and bas is None:
                continue
            e = bas - haut if haut is not None and bas is not None else \
                4 * max(5.0, .02 * champ.L)
            if e <= 0:
                continue
            T = champ(P[:, 0], P[:, 1])
            marge = min(.005 * e, .01 * champ.L)
            for borne, s in ((haut, 1), (bas, -1)):
                if borne is None:
                    continue
                defaut = s * (borne - T) + .02 * marge
                for i in _pires(defaut):
                    neufs.append((*P[i], borne + s * marge))
        if not neufs:
            break
        ajouts += neufs[:40]
        valeurs = [(x, z, ("c", k)) for x, z, k in contacts] + [
            (x, z, ("b", i)) for i, (x, z, _v) in enumerate(ajouts)]
        fixe = {("c", k): N[k] for k in rangs}
        fixe.update({("b", i): v for i, (_x, _z, v) in enumerate(ajouts)})
        champ = Champ(valeurs, pentes, fixe)
    return champ, N


def _pires(defaut):
    """Le pire point de chaque suite de points fautifs."""
    faux = np.nonzero(defaut > 0)[0]
    if not len(faux):
        return []
    suites = np.split(faux, np.nonzero(np.diff(faux) > 1)[0] + 1)
    return [int(s[np.argmax(defaut[s])]) for s in suites]


def _completer(niveaux, epaisseurs):
    """Les limites que rien ne montre ici, d'après les épaisseurs. Le premier
    et le dernier terme de la colonne restent ouverts : rien ne dit où ils
    s'arrêtent."""
    N = dict(niveaux)
    for k in range(2, len(epaisseurs)):                   # vers le bas
        if k not in N and k - 1 in N and epaisseurs[k - 1] > 0:
            suite = [N[j] for j in N if j > k]
            v = N[k - 1] + epaisseurs[k - 1]
            if not suite or v < min(suite):
                N[k] = v
    for k in range(len(epaisseurs) - 2, 0, -1):           # vers le haut
        if k not in N and k + 1 in N and epaisseurs[k] > 0:
            suite = [N[j] for j in N if j < k]
            v = N[k + 1] - epaisseurs[k]
            if not suite or v > max(suite):
                N[k] = v
    return N


def desordres(niveaux):
    """Limites dont la valeur contredit l'ordre de la colonne : [(k, k')]."""
    K = sorted(niveaux)
    return [(a, b) for a, b in zip(K, K[1:]) if niveaux[b] <= niveaux[a]]
