# -*- coding: utf-8 -*-
"""Découper un réseau en pages : le moins de planches possible, sans rien
oublier. NumPy seul ; SciPy, s'il est là, trouve un peu mieux.

Les distances du papier sont en millimètres, celles du terrain en mètres.
"""
import numpy as np

#: Bord de planche où rien ne doit tomber, et marge de confort au choix.
BORD, CONFORT = 5.3, 12.0


def echantillonner(rendu, pas=3.0):
    """Points du dessin, et la cavité de chacun : `(Q, rangs, clés)`."""
    c = rendu.c
    cles, morceaux, rangs = [], [], []
    rang = {}

    def ajouter(P, survey):
        k = c.cle(survey)
        if k not in rang:
            rang[k] = len(cles)
            cles.append(k)
        P = np.asarray(P, float)[:, :2]
        d = np.hypot(*np.diff(P, axis=0).T)
        n = np.maximum(1, (d / pas).astype(int))
        i = np.repeat(np.arange(len(n)), n)
        t = (np.arange(n.sum()) - np.repeat(np.r_[0, n.cumsum()[:-1]], n)) \
            / n[i]
        q = np.vstack([P[i] + (P[i + 1] - P[i]) * t[:, None], P[-1:]])
        morceaux.append(q)
        rangs.append(np.full(len(q), rang[k]))
    for i, s in c.scraps.items():
        traces = s["anneaux"] or [
            l["p"] for l in c.lignes.get(i, ()) if l["type"] == "wall"]
        for a in traces:
            ajouter(a, s["survey"])
    for a, b, s in rendu.nues:
        ajouter([a, b], s)
    Q, r = np.vstack(morceaux), np.concatenate(rangs)
    g = np.column_stack([np.round(Q / pas).astype(np.int64), r])
    g = np.unique(g, axis=0)
    return g[:, :2] * pas, g[:, 2].astype(int), cles


def amas(Q, distance):
    """Sépare les points en groupes distants d'au moins `distance`."""
    g = np.floor(Q / distance).astype(np.int64)
    cases, inverse = np.unique(g, axis=0, return_inverse=True)
    inverse = np.asarray(inverse).ravel()
    ou = {tuple(q): i for i, q in enumerate(cases.tolist())}
    numero = np.full(len(cases), -1)
    n = 0
    for i in range(len(cases)):
        if numero[i] >= 0:
            continue
        pile = [i]
        numero[i] = n
        while pile:
            x, y = cases[pile.pop()].tolist()
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    j = ou.get((x + dx, y + dy))
                    if j is not None and numero[j] < 0:
                        numero[j] = n
                        pile.append(j)
        n += 1
    return numero[inverse]


def dans(t, Q, tw, th, bord):
    """Quels points tombent dans la planche `t`, bord exclu ?"""
    return ((Q[:, 0] >= t[0] + bord - .1) & (Q[:, 0] <= t[0] + tw - bord + .1)
            & (Q[:, 1] >= t[1] + bord - .1)
            & (Q[:, 1] <= t[1] + th - bord + .1))


def choisir(Q, tw, th, den, temps=60, dire=lambda _t: None):
    """Coins bas-gauche des planches qui couvrent tous les points."""
    mm = den / 1000.0
    bord = BORD * mm
    q = np.unique(np.round(Q / (12 * mm)), axis=0) * 12 * mm
    marge = min(CONFORT * mm + 6 * mm, tw / 6, th / 6)
    pas = 17 * mm
    while True:
        X = np.arange(q[:, 0].min() - tw + marge, q[:, 0].max() + pas, pas)
        Y = np.arange(q[:, 1].min() - th + marge, q[:, 1].max() + pas, pas)
        if len(X) * len(Y) * len(q) < 4e8:
            break
        pas *= 1.4
    dx = (q[:, 0] >= X[:, None] + marge) & (q[:, 0] <= X[:, None] + tw - marge)
    dy = (q[:, 1] >= Y[:, None] + marge) & (q[:, 1] <= Y[:, None] + th - marge)
    A = (dx[:, None, :] & dy[None, :, :]).reshape(-1, len(q))
    C = np.stack(np.meshgrid(X, Y, indexing="ij"), -1).reshape(-1, 2)
    garde = A.any(axis=1)
    A, C = A[garde], C[garde]
    # deux positions qui couvrent les mêmes points n'en font qu'une
    serre = np.packbits(A, axis=1)
    _, i = np.unique(serre.view("V%d" % serre.shape[1]).ravel(),
                     return_index=True)
    A, C = A[i], C[i]
    choix = _glouton(A)
    dire("%d planches ; recherche d'un meilleur découpage…" % len(choix))
    mieux = _optimiser(A, temps, len(choix)) if len(choix) > 2 else None
    if mieux is not None and len(mieux) < len(choix):
        choix = mieux
    T = [list(map(float, C[k])) for k in choix]
    return _completer(_recentrer(T, Q, tw, th, bord), Q, tw, th, bord)


def _glouton(A):
    """La planche qui couvre le plus de points restants, et ainsi de suite."""
    B = A.astype(np.float32)
    reste = np.ones(A.shape[1], np.float32)
    choix = []
    while reste.any():
        n = B @ reste
        k = int(n.argmax())
        if n[k] <= 0:
            break
        choix.append(k)
        reste[A[k]] = 0
    # une planche dont tous les points sont ailleurs aussi ne sert à rien
    for k in list(choix):
        autres = [j for j in choix if j != k]
        if autres and A[autres].any(axis=0)[A[k]].all():
            choix = autres
    return choix


def _optimiser(A, temps, connu):
    try:
        from scipy.optimize import Bounds, LinearConstraint, milp
        from scipy.sparse import csr_matrix
    except ImportError:
        return None
    n = len(A)
    # à nombre égal, on préfère les planches bien remplies
    prix = 1 - 1e-3 * A.sum(axis=1) / max(1, A.sum(axis=1).max())
    try:
        r = milp(prix, constraints=LinearConstraint(
            csr_matrix(A.T.astype(float)), 1, np.inf),
            integrality=np.ones(n), bounds=Bounds(0, 1),
            options=dict(time_limit=temps, mip_rel_gap=.01))
    except Exception:                                 # pragma: no cover
        return None
    if r.x is None:
        return None
    choix = [int(k) for k in np.nonzero(r.x > .5)[0]]
    return choix if A[choix].any(axis=0).all() else None


def _recentrer(T, Q, tw, th, bord):
    """Centre chaque planche sur son dessin, sans perdre de point."""
    M = [dans(t, Q, tw, th, bord) for t in T]
    n = np.sum(M, axis=0) if M else 0
    for k, t in enumerate(T):
        if not M[k].any():
            continue
        q = Q[M[k]]
        u = [(q[:, 0].min() + q[:, 0].max() - tw) / 2,
             (q[:, 1].min() + q[:, 1].max() - th) / 2]
        m = dans(u, Q, tw, th, bord)
        if (m | ~(M[k] & (n == 1))).all():
            n = n + m.astype(int) - M[k].astype(int)
            T[k], M[k] = u, m
    return T


def _completer(T, Q, tw, th, bord):
    """Ajoute à la fin des planches pour les points laissés dehors."""
    T = [list(t) for t in T]
    while True:
        vu = np.zeros(len(Q), bool)
        for t in T:
            vu |= dans(t, Q, tw, th, bord)
        R = Q[~vu]
        if not len(R):
            return T
        # la planche qui part du point le plus au nord et prend le plus
        a = R[R[:, 1].argmax()]
        y = a[1] - th + 2 * bord
        essais = [(x, y) for x in np.linspace(a[0] - tw + 2 * bord,
                                              a[0] - 2 * bord, 15)]
        n = [dans(e, R, tw, th, bord).sum() for e in essais]
        e = essais[int(np.argmax(n))]
        m = R[dans(e, R, tw, th, bord)]
        T.append([float(m[:, 0].min() + m[:, 0].max() - tw) / 2,
                  float(m[:, 1].min() + m[:, 1].max() - th) / 2])


def reprendre(T, Q, tw, th, den):
    """Garde les planches d'un atlas précédent, donc leurs numéros.

    Celles qui n'ont plus rien restent si elles sont au milieu : retirer un
    numéro décalerait les suivants. Rend `(planches, ajoutées)`.
    """
    bord = BORD * den / 1000.0
    n = len(T)
    T = _completer(T, Q, tw, th, bord)
    return T, len(T) - n


def etaler(T, Q, tw, th, den):
    """Écarte les planches qui se recouvrent sans besoin.

    Le nombre minimal laisse souvent du jeu, que le découpage tasse entre deux
    planches presque pareilles. On le répartit : chaque planche glisse vers
    l'endroit où elle recouvre le moins les autres, en restant à peu près
    centrée sur son dessin, et sans perdre un point.
    """
    n = len(T)
    if n < 2:
        return T
    T = np.array(T, float)
    # une galerie garde un peu de place autour d'elle
    bord = min((BORD + 6) * den / 1000.0, tw / 8, th / 8)
    maille = 4 * den / 1000.0
    q = np.unique(np.round(Q / maille), axis=0) * maille
    juste = BORD * den / 1000.0
    larges = np.array([dans(t, q, tw, th, bord) for t in T])
    # les points qui n'étaient déjà qu'au bord gardent la règle stricte
    serres = ~larges.any(axis=0)

    def voit(t):
        m = dans(t, q, tw, th, bord)
        if serres.any():
            m[serres] = dans(t, q[serres], tw, th, juste)
        return m
    M = np.array([voit(t) for t in T])
    compte = M.sum(axis=0)

    def cout(k, t, m):
        d = np.abs(T - t)
        r = np.clip(1 - d[:, 0] / tw, 0, 1) * np.clip(1 - d[:, 1] / th, 0, 1)
        r[k] = 0
        p = q[m]
        if not len(p):
            return 1e9
        e = ((p.min(0) + p.max(0)) / 2 - t - (tw / 2, th / 2)) / (tw, th)
        # couper une galerie en travers, oui ; tout un réseau en long, non
        coupe = (dans(t, q, tw, th, 0) & ~dans(t, q, tw, th, bord)).sum()
        return (r ** 2).sum() + 2 * (e ** 2).sum() + .25 * coupe * maille / tw
    C = [cout(k, T[k], M[k]) for k in range(n)]
    for pas in (.24, .12, .05, .12, .05, .02):
        for _ in range(6):
            bouge = False
            for k in range(n):
                C[k] = cout(k, T[k], M[k])
                seuls = M[k] & (compte == 1)
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    t = T[k] + (dx * pas * tw, dy * pas * th)
                    m = voit(t)
                    if (seuls & ~m).any():
                        continue
                    c = cout(k, t, m)
                    if c < C[k] - 1e-4:
                        compte += m.astype(int) - M[k].astype(int)
                        T[k], M[k], C[k], bouge = t, m, c, True
                        seuls = M[k] & (compte == 1)
            if not bouge:
                break
    return _completer(T.tolist(), Q, tw, th, juste)


def ranger(T, tw, th):
    """L'ordre des pages : on tourne la page, on suit le réseau.

    Un chemin court passe par toutes les planches, chacune à côté de la
    précédente. Il part de l'ouest si le réseau est plus large que haut,
    du nord sinon.
    """
    n = len(T)
    if n < 3:
        large = n < 2 or abs(T[0][0] - T[1][0]) / tw >= \
            abs(T[0][1] - T[1][1]) / th
        return sorted(T, key=lambda t: t[0] if large else -t[1])
    P = np.array(T, float)
    large = np.ptp(P[:, 0]) + tw >= np.ptp(P[:, 1]) + th
    D = np.hypot((P[:, None, 0] - P[None, :, 0]) / tw,
                 (P[:, None, 1] - P[None, :, 1]) / th)
    depart = int(np.argmin(P[:, 0] if large else -P[:, 1]))
    # au plus proche, puis on dénoue
    ordre, reste = [depart], set(range(n)) - {depart}
    while reste:
        k = min(sorted(reste), key=lambda j: D[ordre[-1], j])
        ordre.append(k)
        reste.remove(k)
    for _ in range(60):
        gain = False
        for i in range(1, n - 1):                    # retourner un morceau
            o = np.array(ordre)
            j = np.arange(i + 1, n)
            apres = np.append(o[i + 2:], -1)
            suite = np.where(apres >= 0, D[o[j], apres], 0.0)
            neuf = D[o[i - 1], o[j]] + np.where(
                apres >= 0, D[o[i], apres], 0.0)
            g = D[o[i - 1], o[i]] + suite - neuf
            k = int(g.argmax())
            if g[k] > 1e-9:
                ordre[i:j[k] + 1] = ordre[i:j[k] + 1][::-1]
                gain = True
        for i in range(1, n):                        # déplacer une planche
            x = ordre[i]
            a = ordre[i - 1]
            b = ordre[i + 1] if i + 1 < n else None
            ote = D[a, x] + (D[x, b] - D[a, b] if b is not None else 0)
            r = ordre[:i] + ordre[i + 1:]
            u = np.array(r)
            met = D[u, x].copy()
            met[:-1] += D[x, u[1:]] - D[u[:-1], u[1:]]
            k = int(met.argmin())
            if met[k] < ote - 1e-9:
                ordre = r[:k + 1] + [x] + r[k + 1:]
                gain = True
        if not gain:
            break
    return [T[k] for k in ordre]


def bandes(w, h, W, H, ecart=17.0, recouvrement=.04, maxi=4):
    """Couper un réseau long pour bien remplir une feuille.

    `w`, `h` : mètres ; `W`, `H` : millimètres. Rend `(échelle, n, sens)` ;
    sens « ns » : bandes du nord au sud, côte à côte ; « oe » : d'ouest en
    est, l'une sous l'autre. Une bande de plus doit gagner 15 %.
    """
    mieux = None
    for n in range(1, maxi + 1):
        long = (1 + (n - 1) * recouvrement) / n
        for sens in ("ns", "oe") if n > 1 else ("ns",):
            if sens == "ns":
                den = 1000 * max(w * n / (W - (n - 1) * ecart), h * long / H)
            else:
                den = 1000 * max(w * long / W, h * n / (H - (n - 1) * ecart))
            if (W if sens == "ns" else H) <= (n - 1) * ecart * 2:
                continue
            if mieux is None or den * 1.15 ** (n - mieux[1]) < mieux[0]:
                mieux = (den, n, sens)
    return mieux


def cadres(emprise, den, n, sens, ox, oy, W, H, ecart=17.0):
    """Les vues d'un découpage : `[(x0, y0, ox, oy, w, h)]`."""
    x0, y0, x1, y1 = emprise
    k = den / 1000.0
    w = (W - (n - 1) * ecart) / n if sens == "ns" else W
    h = H if sens == "ns" else (H - (n - 1) * ecart) / n
    xm, ym = (x0 + x1 - w * k) / 2, (y0 + y1 - h * k) / 2
    if n == 1:
        return [(xm, ym, ox, oy, w, h)]
    sortie = []
    for i in range(n):
        if sens == "ns":
            course = (y1 - y0) - h * k
            sortie.append((xm, y1 - h * k - course * i / (n - 1),
                           ox + i * (w + ecart), oy, w, h))
        else:
            course = (x1 - x0) - w * k
            sortie.append((x0 + course * i / (n - 1), ym,
                           ox, oy + i * (h + ecart), w, h))
    return sortie
