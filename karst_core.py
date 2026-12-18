# -*- coding: utf-8 -*-
"""
SpeleoTools — prospection karstique : cœur de calcul.

Module sans dépendance QGIS (Python + numpy, scipy si disponible), donc
testable seul : voir tests/test_karst_core.py.

Il produit des **candidats** à partir d'un MNT : dépressions fermées typées,
bassins versants qui les alimentent, et une note de prospection calculée par
un **profil de recherche** — un fichier qui décrit ce qu'on cherche.

Deux principes tenus d'un bout à l'autre :

* rien n'est caché. Chaque candidat porte ses mesures et, pour la note, le
  détail de ce que chaque critère a rapporté ;
* on ne décide pas à la place de l'utilisateur. La sortie est un classement,
  pas un verdict : sur un terrain où il y a une entrée par kilomètre carré et
  des milliers de cuvettes, un détecteur qui répondrait « oui » ou « non »
  aurait toujours tort.

Conventions
-----------
* Le MNT est un tableau numpy 2D, lignes du nord vers le sud.
* `taille_pixel` est en mètres ; les surfaces sont en m², les volumes en m³.
* Les coordonnées rendues sont en **pixels** (ligne, colonne) : la conversion
  en coordonnées terrain appartient à l'appelant, qui seul connaît la
  géoréférence.
"""

import heapq
import json
import math

import numpy as np

try:                                    # scipy est présent dans QGIS
    from scipy import ndimage as _ndi
except ImportError:                     # pragma: no cover - secours
    _ndi = None


VOISINS_8 = ((-1, -1), (-1, 0), (-1, 1),
             (0, -1), (0, 1),
             (1, -1), (1, 0), (1, 1))


# ═══════════════════════════════════════════════════════════════════════
#   1) COMBLEMENT DES DÉPRESSIONS (priority-flood)
# ═══════════════════════════════════════════════════════════════════════

def remplir_depressions(mnt, nodata=None, epsilon=0.0, progression=None):
    """Comble les dépressions fermées d'un MNT (Barnes, Lehman & Mulla 2014).

    L'algorithme part des bords — et des cellules voisines des trous de
    données, qui sont des bords eux aussi — et avance toujours par la cellule
    non traitée la plus basse, à la manière d'une montée des eaux. Chaque
    cellule atteinte reçoit l'altitude la plus grande entre la sienne et celle
    par laquelle on l'a atteinte : une cuvette se remplit donc jusqu'au niveau
    de son déversoir, exactement.

    C'est la même chose que `fillsinks` de SAGA ou `r.fill.dir` de GRASS, mais
    sans dépendre d'eux : le plugin n'a plus besoin qu'un fournisseur tiers
    soit installé et correctement configuré pour fonctionner.

    epsilon : pente minimale imposée aux surfaces comblées. Zéro donne des
    lacs rigoureusement plats — c'est ce qu'il faut pour mesurer une
    profondeur. Une valeur minuscule (1e-4) donne une pente d'écoulement à
    travers le lac, nécessaire pour router un flux sans rester bloqué.

    Retourne le MNT comblé, en float64, avec NaN là où il n'y a pas de donnée.
    """
    z = np.array(mnt, dtype=float)
    if nodata is not None:
        z[z == nodata] = np.nan
    lignes, colonnes = z.shape
    rempli = np.full(z.shape, np.inf)
    traite = np.zeros(z.shape, dtype=bool)
    tas = []

    def pousser(i, j):
        if traite[i, j] or np.isnan(z[i, j]):
            return
        traite[i, j] = True
        rempli[i, j] = z[i, j]
        heapq.heappush(tas, (z[i, j], i, j))

    # bords du tableau
    for j in range(colonnes):
        pousser(0, j)
        pousser(lignes - 1, j)
    for i in range(lignes):
        pousser(i, 0)
        pousser(i, colonnes - 1)
    # bords intérieurs : tout ce qui touche un trou de données
    if np.isnan(z).any():
        trous = np.isnan(z)
        voisin_trou = np.zeros(z.shape, dtype=bool)
        for di, dj in VOISINS_8:
            voisin_trou |= np.roll(np.roll(trous, di, axis=0), dj, axis=1)
        for i, j in zip(*np.where(voisin_trou & ~trous)):
            pousser(int(i), int(j))

    fait = 0
    total = int(np.count_nonzero(~np.isnan(z))) or 1
    while tas:
        zc, i, j = heapq.heappop(tas)
        fait += 1
        if progression is not None and fait % 20000 == 0:
            progression(fait / float(total))
        for di, dj in VOISINS_8:
            ii, jj = i + di, j + dj
            if not (0 <= ii < lignes and 0 <= jj < colonnes):
                continue
            if traite[ii, jj] or np.isnan(z[ii, jj]):
                continue
            traite[ii, jj] = True
            zv = z[ii, jj]
            if zv <= zc + epsilon:
                zv = zc + epsilon
            rempli[ii, jj] = zv
            heapq.heappush(tas, (zv, ii, jj))

    rempli[np.isnan(z)] = np.nan
    return rempli


def profondeur(mnt, rempli):
    """Profondeur de comblement : hauteur d'eau qu'il faudrait pour noyer
    chaque cellule jusqu'au niveau de son déversoir."""
    p = np.asarray(rempli, dtype=float) - np.asarray(mnt, dtype=float)
    p[~np.isfinite(p)] = 0.0
    p[p < 0] = 0.0
    return p


# ═══════════════════════════════════════════════════════════════════════
#   2) INDIVIDUALISATION DES DÉPRESSIONS
# ═══════════════════════════════════════════════════════════════════════

def _etiqueter(masque):
    """Composantes connexes en 8-connexité (scipy si présent)."""
    if _ndi is not None:
        structure = np.ones((3, 3), dtype=int)
        labels, n = _ndi.label(masque, structure=structure)
        return labels, int(n)
    # secours : parcours en largeur, suffisant pour les tests
    labels = np.zeros(masque.shape, dtype=int)
    n = 0
    for depart in zip(*np.where(masque)):
        if labels[depart]:
            continue
        n += 1
        pile = [depart]
        labels[depart] = n
        while pile:
            i, j = pile.pop()
            for di, dj in VOISINS_8:
                ii, jj = i + di, j + dj
                if (0 <= ii < masque.shape[0] and 0 <= jj < masque.shape[1]
                        and masque[ii, jj] and not labels[ii, jj]):
                    labels[ii, jj] = n
                    pile.append((ii, jj))
    return labels, n


def depressions(prof, profondeur_min=1.0, taille_pixel=1.0, surface_min_m2=0.0,
                surface_max_m2=None, exclure_bord=True, trous=None,
                marge_bord=2):
    """Individualise les cuvettes plus profondes que le seuil.

    Le seuil de profondeur se comprend ainsi : une cellule n'appartient à une
    dépression que si le comblement l'a noyée d'au moins `profondeur_min`.
    Autour de chaque cuvette, la frange où l'eau serait moins haute est donc
    écartée — ce qui est voulu : c'est elle qui, sur un MNT bruité, relie
    entre elles des cuvettes sans rapport.

    `trous` : masque des cellules sans donnée. Avec `marge_bord`, les cuvettes
    qui s'en approchent à moins de ce nombre de pixels sont écartées.

    Pourquoi cette marge. Une cuvette qui **touche** le bord du MNT ou un trou
    n'existe déjà pas : l'eau s'y échappe, le comblement ne la remplit pas, et
    elle ne sort jamais d'ici. Le vrai problème est celui d'à côté — une
    cuvette proche du bord peut n'être fermée que parce que le MNT s'arrête
    là, et sa profondeur dépend alors du découpage de la dalle. C'est ce
    voisinage-là que la marge écarte.

    Retourne (labels, liste des étiquettes conservées).
    """
    masque = np.asarray(prof) >= float(profondeur_min)
    labels, n = _etiqueter(masque)
    if n == 0:
        return labels, []

    aire_pixel = float(taille_pixel) ** 2
    tailles = np.bincount(labels.ravel())
    gardees = []
    # Une cuvette collée au bord du MNT ou à un trou de données est tronquée :
    # on ne sait pas si elle est fermée, et sa profondeur est sous-estimée.
    # Le comblement ne la remplit d'ailleurs pas, puisque l'eau s'échappe par
    # là ; mais ses voisines immédiates restent douteuses, et ce sont elles
    # que ce filtre écarte.
    bord = np.zeros(n + 1, dtype=bool)
    if exclure_bord:
        marge = max(1, int(marge_bord))
        douteux = np.zeros(labels.shape, dtype=bool)
        douteux[:marge, :] = douteux[-marge:, :] = True
        douteux[:, :marge] = douteux[:, -marge:] = True
        if trous is not None:
            trous = np.asarray(trous, dtype=bool)
            etendu = trous.copy()
            for _ in range(marge):
                voisinage = etendu.copy()
                for di, dj in VOISINS_8:
                    voisinage |= np.roll(np.roll(etendu, di, axis=0), dj, axis=1)
                etendu = voisinage
            douteux |= etendu
        for v in np.unique(labels[douteux]):
            if v:
                bord[v] = True
    for etiquette in range(1, n + 1):
        surface = tailles[etiquette] * aire_pixel
        if surface < surface_min_m2:
            continue
        if surface_max_m2 is not None and surface > surface_max_m2:
            continue
        if exclure_bord and bord[etiquette]:
            continue
        gardees.append(etiquette)
    return labels, gardees


# ═══════════════════════════════════════════════════════════════════════
#   3) MESURES SUR CHAQUE DÉPRESSION
# ═══════════════════════════════════════════════════════════════════════

def _perimetre(masque, taille_pixel):
    """Périmètre d'un masque, compté en côtés de pixels exposés.

    C'est une mesure volontairement simple, et elle surestime d'environ 10 %
    le périmètre d'une forme ronde, parce qu'un contour en escalier est plus
    long qu'une courbe. La circularité qui en découle est donc légèrement
    pessimiste, de la même façon pour toutes les cuvettes : elle reste
    comparable d'un objet à l'autre, ce qui est ce qu'on lui demande.
    """
    rembourre = np.pad(masque, 1, mode="constant", constant_values=False)
    cotes = 0
    for di, dj in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        decale = np.roll(np.roll(rembourre, di, axis=0), dj, axis=1)
        cotes += int(np.count_nonzero(rembourre & ~decale))
    return cotes * float(taille_pixel)


def _pente_locale(mnt, taille_pixel):
    """Pente en degrés, par différences centrées."""
    gy, gx = np.gradient(np.asarray(mnt, dtype=float), float(taille_pixel))
    return np.degrees(np.arctan(np.hypot(gx, gy)))


def mesurer_depressions(labels, gardees, prof, mnt, taille_pixel=1.0,
                        pente=None):
    """Mesures morphométriques de chaque dépression conservée.

    Chaque dict contient :
      etiquette, surface_m2, perimetre_m, diametre_equiv_m, profondeur_max_m,
      profondeur_moy_m, volume_m3, circularite, allongement, azimut_grand_axe,
      pente_interne_deg, altitude_fond_m, altitude_deversoir_m,
      ligne_centre / colonne_centre (barycentre), ligne_fond / colonne_fond
      (point le plus bas), n_pixels.

    La circularité vaut 4πA/P² : 1 pour un disque, et d'autant moins que la
    forme est découpée ou allongée. L'allongement est le rapport des deux
    axes principaux du nuage de pixels — une doline est compacte, un fond de
    vallon mal comblé est long et mince, et c'est ce qui les sépare le mieux.
    """
    prof = np.asarray(prof, dtype=float)
    mnt = np.asarray(mnt, dtype=float)
    if pente is None:
        pente = _pente_locale(mnt, taille_pixel)
    aire_pixel = float(taille_pixel) ** 2
    sorties = []

    for etiquette in gardees:
        masque = labels == etiquette
        n_pix = int(np.count_nonzero(masque))
        if n_pix == 0:
            continue
        lignes, colonnes = np.where(masque)
        valeurs_prof = prof[masque]
        valeurs_mnt = mnt[masque]
        surface = n_pix * aire_pixel
        perim = _perimetre(masque, taille_pixel)
        circularite = (4.0 * math.pi * surface / (perim ** 2)) if perim else 0.0

        # axes principaux du nuage de pixels
        pts = np.column_stack((colonnes.astype(float), -lignes.astype(float)))
        pts -= pts.mean(axis=0)
        if n_pix >= 3:
            cov = np.cov(pts.T)
            vals, vecs = np.linalg.eigh(cov)
            grand, petit = float(vals[1]), float(max(vals[0], 1e-12))
            allongement = math.sqrt(max(grand, 1e-12) / petit)
            axe = vecs[:, 1]
            azimut = math.degrees(math.atan2(axe[0], axe[1])) % 180.0
        else:
            allongement, azimut = 1.0, 0.0

        i_fond = int(np.argmin(valeurs_mnt))
        sorties.append(dict(
            etiquette=int(etiquette),
            n_pixels=n_pix,
            surface_m2=surface,
            perimetre_m=perim,
            diametre_equiv_m=2.0 * math.sqrt(surface / math.pi),
            profondeur_max_m=float(valeurs_prof.max()),
            profondeur_moy_m=float(valeurs_prof.mean()),
            volume_m3=float(valeurs_prof.sum() * aire_pixel),
            circularite=float(min(circularite, 1.0)),
            allongement=float(allongement),
            azimut_grand_axe=float(azimut),
            pente_interne_deg=float(np.percentile(pente[masque], 90)),
            altitude_fond_m=float(valeurs_mnt.min()),
            altitude_deversoir_m=float(valeurs_mnt.min() + valeurs_prof.max()),
            ligne_centre=float(lignes.mean()),
            colonne_centre=float(colonnes.mean()),
            ligne_fond=int(lignes[i_fond]),
            colonne_fond=int(colonnes[i_fond]),
        ))
    return sorties


def rapport_profondeur_diametre(mesure):
    """Rapport profondeur / diamètre équivalent : c'est lui qui sépare un
    gouffre — étroit et creux — d'une doline en assiette."""
    d = mesure.get("diametre_equiv_m", 0.0)
    return (mesure["profondeur_max_m"] / d) if d > 1e-9 else 0.0


# ═══════════════════════════════════════════════════════════════════════
#   4) ÉCOULEMENT : D8, ACCUMULATION, BASSINS VERSANTS
# ═══════════════════════════════════════════════════════════════════════

def _tranches(decalage, taille):
    """Tranches source et destination pour un décalage de tableau."""
    if decalage >= 0:
        return slice(decalage, taille), slice(0, taille - decalage)
    return slice(0, taille + decalage), slice(-decalage, taille)


def directions_d8(rempli, taille_pixel=1.0):
    """Receveur de chaque cellule, par la plus forte pente (D8).

    Le calcul se fait sur le MNT **comblé avec une pente minimale** : sans
    cela, l'eau s'arrête dans la première cuvette venue et aucun réseau ne se
    forme. Les cellules sans receveur plus bas — bords, trous de données —
    sont terminales et portent −1.

    Le parcours des huit voisins est vectorisé : sur une dalle d'un million de
    cellules, une double boucle Python coûterait plusieurs secondes, huit
    opérations sur tableaux quelques dizaines de millisecondes.

    Retourne un tableau d'indices aplatis (lignes × colonnes).
    """
    z = np.asarray(rempli, dtype=float)
    lignes, colonnes = z.shape
    indices = np.arange(z.size, dtype=np.int64).reshape(z.shape)
    meilleure = np.zeros(z.shape, dtype=float)
    cible = np.full(z.shape, -1, dtype=np.int64)

    for di, dj in VOISINS_8:
        si_src, si_dst = _tranches(di, lignes)
        sj_src, sj_dst = _tranches(dj, colonnes)
        zv = np.full(z.shape, np.nan)
        iv = np.full(z.shape, -1, dtype=np.int64)
        zv[si_dst, sj_dst] = z[si_src, sj_src]
        iv[si_dst, sj_dst] = indices[si_src, sj_src]
        distance = math.hypot(di, dj) * float(taille_pixel)
        with np.errstate(invalid="ignore"):
            pente = (z - zv) / distance
            mieux = np.isfinite(pente) & (pente > meilleure)
        meilleure[mieux] = pente[mieux]
        cible[mieux] = iv[mieux]

    cible[~np.isfinite(z)] = -1
    return cible.ravel()


def accumulation(receveurs, forme, poids=None, bloquantes=None):
    """Surface drainée par chaque cellule, en nombre de cellules.

    Les cellules `bloquantes` absorbent ce qui leur arrive et ne le
    retransmettent pas : c'est ainsi qu'on calcule un bassin **effectif**, où
    une doline amont prélève sa part avant que l'eau n'atteigne la perte
    principale. Sans elles, on obtient le bassin **topographique**, qui
    compte tout l'amont comme si les cuvettes intermédiaires n'absorbaient
    rien. L'écart entre les deux dit comment le secteur fonctionne.
    """
    n = int(np.prod(forme))
    acc = np.ones(n, dtype=float) if poids is None else np.asarray(poids, dtype=float).ravel().copy()
    bloque = (np.zeros(n, dtype=bool) if bloquantes is None
              else np.asarray(bloquantes, dtype=bool).ravel())
    # traiter les cellules de l'amont vers l'aval : ordre topologique obtenu
    # en comptant les donneurs (Kahn), sans récursion ni tri d'altitudes
    receveurs = np.asarray(receveurs, dtype=np.int64)
    degre = np.zeros(n, dtype=np.int64)
    for cible in receveurs:
        if cible >= 0:
            degre[cible] += 1
    pile = [i for i in range(n) if degre[i] == 0]
    while pile:
        i = pile.pop()
        cible = receveurs[i]
        if cible >= 0 and not bloque[i]:
            acc[cible] += acc[i]
        if cible >= 0:
            degre[cible] -= 1
            if degre[cible] == 0:
                pile.append(int(cible))
    return acc.reshape(forme)


def ordre_amont_aval(receveurs, n):
    """Ordre topologique du réseau : chaque cellule avant son receveur."""
    receveurs = np.asarray(receveurs, dtype=np.int64)
    degre = np.zeros(n, dtype=np.int64)
    for cible in receveurs:
        if cible >= 0:
            degre[cible] += 1
    pile = [i for i in range(n) if degre[i] == 0]
    ordre = []
    while pile:
        i = pile.pop()
        ordre.append(i)
        cible = receveurs[i]
        if cible >= 0:
            degre[cible] -= 1
            if degre[cible] == 0:
                pile.append(int(cible))
    return ordre


def etiqueter_bassins(receveurs, absorbantes, forme):
    """Bassin d'alimentation **effectif** de chaque cuvette, en une passe.

    Chaque cellule reçoit l'étiquette de la première cuvette absorbante
    rencontrée en descendant son chemin d'écoulement — zéro si l'eau quitte la
    zone sans être absorbée. Une doline amont prélève donc sa part avant que
    l'eau n'atteigne la perte située plus bas, ce qui est le comportement du
    karst et non celui d'un bassin topographique.

    `absorbantes` : tableau d'étiquettes (0 = cellule ordinaire).
    """
    receveurs = np.asarray(receveurs, dtype=np.int64)
    absorbantes = np.asarray(absorbantes).ravel()
    n = receveurs.size
    bassins = np.zeros(n, dtype=np.int64)
    ordre = ordre_amont_aval(receveurs, n)
    # en remontant l'ordre, le receveur est toujours résolu avant son donneur
    for i in reversed(ordre):
        if absorbantes[i]:
            bassins[i] = absorbantes[i]
            continue
        cible = receveurs[i]
        bassins[i] = bassins[cible] if cible >= 0 else 0
    return bassins.reshape(forme)


def donneurs(receveurs, n):
    """Liste des donneurs de chaque cellule, au format CSR (debuts, indices)."""
    receveurs = np.asarray(receveurs, dtype=np.int64)
    compte = np.zeros(n + 1, dtype=np.int64)
    for cible in receveurs:
        if cible >= 0:
            compte[cible + 1] += 1
    debuts = np.cumsum(compte)
    indices = np.zeros(int(debuts[-1]), dtype=np.int64)
    curseur = debuts[:-1].copy()
    for source, cible in enumerate(receveurs):
        if cible >= 0:
            indices[curseur[cible]] = source
            curseur[cible] += 1
    return debuts, indices


def bassin_versant(debuts, indices, graines, bloquees=None):
    """Cellules dont l'écoulement aboutit aux graines.

    `bloquees` : cellules que le parcours amont ne traverse pas. En y mettant
    les autres dépressions absorbantes, on obtient le bassin effectif de la
    cuvette visée ; en laissant vide, son bassin topographique.
    """
    vu = set()
    pile = [int(g) for g in graines]
    bloquees = set() if bloquees is None else set(int(b) for b in bloquees)
    vu.update(pile)
    while pile:
        cellule = pile.pop()
        for k in range(debuts[cellule], debuts[cellule + 1]):
            source = int(indices[k])
            if source in vu or source in bloquees:
                continue
            vu.add(source)
            pile.append(source)
    return vu


# ═══════════════════════════════════════════════════════════════════════
#   5) PROFIL DE RECHERCHE
# ═══════════════════════════════════════════════════════════════════════

FORMES_CRITERE = ("rampe", "rampe_inverse", "fenetre")


def profil_defaut(cible="cavite_montagne"):
    """Profil « poids posés à la main », utilisable sans apprentissage.

    Les valeurs ne sortent pas d'un entraînement : ce sont des ordres de
    grandeur de prospection karstique, explicitement modifiables. Un profil
    appris les remplacera au même format, sans rien changer à la mécanique.
    """
    return {
        "nom": "Cavité de montagne — karst alpin (poids à la main)",
        "version": "0.1",
        "cible": cible,
        "origine": "expert",
        "domaine": {
            "resolution_max_m": 2.0,
            "profondeur_min_fiable_m": 0.5,
            "commentaire": "Calé pour du LiDAR 0,5 à 2 m sur karst de montagne.",
        },
        "detection": {
            "profondeur_min_m": 1.0,
            "surface_min_m2": 20.0,
            "surface_max_m2": 200000.0,
            "exclure_bord": True,
            "epsilon_ecoulement": 1e-4,
        },
        "types": {
            "gouffre": {"rapport_pd_min": 0.35, "surface_max_m2": 400.0},
            "effondrement": {"pente_interne_min_deg": 35.0,
                             "circularite_min": 0.45},
            "doline": {"circularite_min": 0.30},
            "uvala": {"surface_min_m2": 20000.0},
        },
        "criteres": [
            {"variable": "profondeur_max_m", "forme": "rampe",
             "x0": 1.0, "x1": 10.0, "poids": 2.0,
             "libelle": "cuvette profonde"},
            {"variable": "rapport_pd", "forme": "rampe",
             "x0": 0.1, "x1": 0.6, "poids": 2.5,
             "libelle": "creuse pour sa largeur"},
            {"variable": "pente_interne_deg", "forme": "rampe",
             "x0": 20.0, "x1": 50.0, "poids": 1.5,
             "libelle": "parois raides"},
            {"variable": "circularite", "forme": "rampe",
             "x0": 0.25, "x1": 0.7, "poids": 1.0,
             "libelle": "forme compacte"},
            {"variable": "surface_m2", "forme": "fenetre",
             "x0": 30.0, "x1": 100.0, "x2": 5000.0, "x3": 30000.0,
             "poids": 1.0, "libelle": "taille plausible"},
            {"variable": "bassin_effectif_m2", "forme": "rampe",
             "x0": 2000.0, "x1": 100000.0, "poids": 3.0,
             "libelle": "draine un bassin (perte)"},
        ],
    }


def lire_profil(chemin_ou_texte):
    """Charge un profil depuis un fichier JSON ou une chaîne JSON."""
    texte = chemin_ou_texte
    if not str(chemin_ou_texte).lstrip().startswith("{"):
        with open(chemin_ou_texte, encoding="utf-8") as fh:
            texte = fh.read()
    profil = json.loads(texte)
    valider_profil(profil)
    return profil


def ecrire_profil(profil, chemin):
    valider_profil(profil)
    with open(chemin, "w", encoding="utf-8") as fh:
        json.dump(profil, fh, ensure_ascii=False, indent=2)
    return chemin


def valider_profil(profil):
    """Vérifie qu'un profil est utilisable, et dit précisément ce qui manque."""
    for cle in ("nom", "cible", "detection", "criteres"):
        if cle not in profil:
            raise ValueError("Profil incomplet : « %s » manque." % cle)
    for i, critere in enumerate(profil["criteres"]):
        for cle in ("variable", "forme", "poids"):
            if cle not in critere:
                raise ValueError("Critère %d : « %s » manque." % (i + 1, cle))
        if critere["forme"] not in FORMES_CRITERE:
            raise ValueError("Critère %d : forme « %s » inconnue (attendu %s)."
                             % (i + 1, critere["forme"], ", ".join(FORMES_CRITERE)))
    return True


def domaine_respecte(profil, taille_pixel):
    """Avertissements quand on sort du domaine de validité du profil."""
    avertissements = []
    domaine = profil.get("domaine", {})
    maxi = domaine.get("resolution_max_m")
    if maxi and taille_pixel > maxi:
        avertissements.append(
            "le profil « %s » est calé pour des pixels de %.1f m au plus ; le "
            "MNT fourni est à %.1f m, les critères de forme perdent leur sens."
            % (profil.get("nom", "?"), maxi, taille_pixel))
    return avertissements


def limite_detection(taille_pixel, erreur_verticale=None):
    """Ce que le MNT ne peut pas montrer, à écrire dans le journal.

    Deux règles simples et assumées : il faut au moins trois pixels en travers
    du fond pour qu'une cuvette existe, cinq pour que sa forme veuille dire
    quelque chose ; et une profondeur d'au moins trois fois l'erreur verticale
    du MNT pour la distinguer du bruit.
    """
    diametre = 3.0 * float(taille_pixel)
    diametre_forme = 5.0 * float(taille_pixel)
    texte = ("À %.1f m de pixel : rien de fiable sous ~%.0f m de diamètre, "
             "et la forme n'est interprétable qu'au-delà de ~%.0f m."
             % (taille_pixel, diametre, diametre_forme))
    profondeur_mini = None
    if erreur_verticale:
        profondeur_mini = 3.0 * float(erreur_verticale)
        texte += (" Avec une erreur verticale de %.2f m, ne rien croire sous "
                  "%.1f m de profondeur." % (erreur_verticale, profondeur_mini))
    return dict(diametre_min_m=diametre, diametre_forme_m=diametre_forme,
                profondeur_min_m=profondeur_mini, texte=texte)


# ═══════════════════════════════════════════════════════════════════════
#   6) TYPAGE ET NOTE
# ═══════════════════════════════════════════════════════════════════════

def typer(mesure, profil):
    """Famille morphologique d'une dépression.

    L'ordre d'examen compte : un gouffre est d'abord reconnu à son rapport
    profondeur/largeur, avant qu'on ne regarde s'il est rond. Une grande
    cuvette molle finit en uvala, et ce qui ne ressemble à rien reste
    « indéterminé » plutôt que d'être rangé de force.
    """
    types = profil.get("types", {})
    rpd = rapport_profondeur_diametre(mesure)

    gouffre = types.get("gouffre", {})
    if (rpd >= gouffre.get("rapport_pd_min", 0.35)
            and mesure["surface_m2"] <= gouffre.get("surface_max_m2", 400.0)):
        return "gouffre"

    effondrement = types.get("effondrement", {})
    if (mesure["pente_interne_deg"] >= effondrement.get("pente_interne_min_deg", 35.0)
            and mesure["circularite"] >= effondrement.get("circularite_min", 0.45)):
        return "effondrement"

    uvala = types.get("uvala", {})
    if mesure["surface_m2"] >= uvala.get("surface_min_m2", 20000.0):
        return "uvala"

    doline = types.get("doline", {})
    if mesure["circularite"] >= doline.get("circularite_min", 0.30):
        return "doline"
    return "indetermine"


def _note_critere(valeur, critere):
    """Valeur d'un critère ramenée entre 0 et 1.

    « rampe » monte de x0 à x1, « rampe_inverse » descend, « fenetre » vaut 1
    entre x1 et x2 et retombe à 0 en x0 et x3. Trois formes suffisent à
    exprimer tout ce qu'on sait dire honnêtement : « plus c'est grand mieux
    c'est », l'inverse, et « il y a une plage plausible ».
    """
    if valeur is None:
        return 0.0
    forme = critere["forme"]
    if forme in ("rampe", "rampe_inverse"):
        x0, x1 = float(critere["x0"]), float(critere["x1"])
        if abs(x1 - x0) < 1e-12:
            note = 1.0 if valeur >= x1 else 0.0
        else:
            note = (valeur - x0) / (x1 - x0)
        note = max(0.0, min(1.0, note))
        return 1.0 - note if forme == "rampe_inverse" else note
    x0, x1 = float(critere["x0"]), float(critere["x1"])
    x2, x3 = float(critere["x2"]), float(critere["x3"])
    if valeur <= x0 or valeur >= x3:
        return 0.0
    if x1 <= valeur <= x2:
        return 1.0
    if valeur < x1:
        return (valeur - x0) / max(x1 - x0, 1e-12)
    return (x3 - valeur) / max(x3 - x2, 1e-12)


def noter(mesure, profil, variables=None):
    """Note de prospection d'un candidat, et le détail de son calcul.

    La note est une moyenne pondérée de critères bornés entre 0 et 1 : elle
    reste dans [0, 1] et se compare d'un candidat à l'autre. Elle ne dit pas
    une probabilité — rien ici n'a été calibré sur des entrées connues — mais
    un rang. Le détail rendu permet de voir ce qui a fait monter ou descendre
    un candidat, et donc de corriger le profil plutôt que de le subir.
    """
    valeurs = dict(mesure)
    valeurs.setdefault("rapport_pd", rapport_profondeur_diametre(mesure))
    if variables:
        valeurs.update(variables)

    total, somme_poids, detail = 0.0, 0.0, []
    for critere in profil["criteres"]:
        nom = critere["variable"]
        if nom not in valeurs or valeurs[nom] is None:
            continue
        poids = float(critere["poids"])
        note = _note_critere(float(valeurs[nom]), critere)
        total += poids * note
        somme_poids += poids
        detail.append(dict(variable=nom,
                           libelle=critere.get("libelle", nom),
                           valeur=float(valeurs[nom]),
                           note=round(note, 3),
                           poids=poids,
                           apport=round(poids * note, 3)))
    note = (total / somme_poids) if somme_poids else 0.0
    return dict(note=round(note, 4), detail=detail,
                manquantes=[c["variable"] for c in profil["criteres"]
                            if c["variable"] not in valeurs])


def raisons_courtes(resultat, combien=3):
    """Les critères qui ont le plus porté le candidat, en une phrase."""
    detail = sorted(resultat.get("detail", []), key=lambda d: -d["apport"])
    morceaux = ["%s (%.0f %%)" % (d["libelle"], 100.0 * d["note"])
                for d in detail[:combien] if d["apport"] > 0]
    return " ; ".join(morceaux)
