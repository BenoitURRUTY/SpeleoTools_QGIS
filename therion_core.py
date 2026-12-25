# -*- coding: utf-8 -*-
"""
SpeleoTools — Therion : lire, modifier et compiler un projet.

Module sans dépendance QGIS, donc testable seul (`tests/test_therion_core.py`).

Trois principes :

* **le fichier de l'utilisateur est la référence.** Un thconfig porte des
  années de commentaires et de code MetaPost ; on ne le régénère jamais. On
  repère la valeur à changer et on ne remplace qu'elle, au caractère près ;
* **rien n'est écrasé en silence** : l'enregistrement garde une copie `.bak`,
  la création de projet refuse un dossier déjà rempli ;
* **ce que fait Therion a été vérifié avec Therion** (6.2.0) plutôt que
  supposé — portée de `select`, dernière ligne gagnante dans un layout, noms
  de survey sans accent, `calibrate`, format du journal.

L'arborescence des projets et les outils `scraps`, `nettoyage` et
`compilation en masse` reprennent les scripts de Benoît Urruty,
https://github.com/BenoitURRUTY/Scripts-for-Therion.
"""

import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata

from . import therion_options as opt


# ═══════════════════════════════════════════════════════════════════════
#   1) FICHIERS TEXTE
# ═══════════════════════════════════════════════════════════════════════

def lire_texte(chemin):
    """Rend `(texte, encodage, fin_de_ligne)` ; le texte est en `\\n`."""
    with open(chemin, "rb") as f:
        brut = f.read()
    fin = "\r\n" if b"\r\n" in brut else "\n"
    bom = brut.startswith(b"\xef\xbb\xbf")
    essais = ["utf-8-sig" if bom else "utf-8"]
    declare = re.search(rb"^\s*encoding\s+(\S+)", brut[:2000], re.M)
    if declare:
        nom = declare.group(1).decode("ascii", "ignore").lower()
        nom = {"iso8859-1": "latin-1", "iso8859-2": "iso8859-2",
               "cp1252": "cp1252", "utf-8": essais[0]}.get(nom, nom)
        essais.insert(0, nom)
    essais += ["cp1252", "latin-1"]
    for encodage in essais:
        try:
            texte = brut.decode(encodage)
            break
        except (UnicodeDecodeError, LookupError):
            continue
    return texte.replace("\r\n", "\n").replace("\r", "\n"), encodage, fin


def ecrire_texte(chemin, texte, encodage="utf-8", fin="\n", sauvegarde=True):
    """Écrit un texte ; garde l'ancienne version en `.bak`.

    Rend le chemin de la sauvegarde, ou None. L'écriture passe par un fichier
    voisin puis un renommage : une coupure ne laisse pas un fichier à moitié.
    """
    donnees = texte.replace("\r\n", "\n").replace("\n", fin).encode(encodage)
    copie = None
    if sauvegarde and os.path.isfile(chemin):
        copie = chemin + ".bak"
        shutil.copy2(chemin, copie)
    provisoire = chemin + ".tmp"
    with open(provisoire, "wb") as f:
        f.write(donnees)
    os.replace(provisoire, chemin)
    return copie


# ═══════════════════════════════════════════════════════════════════════
#   2) DÉCOUPAGE D'UNE COMMANDE
# ═══════════════════════════════════════════════════════════════════════

class Mot:
    """Un mot d'une commande, avec sa place dans le texte du fichier."""

    __slots__ = ("texte", "debut", "fin")

    def __init__(self, texte, debut, fin):
        self.texte, self.debut, self.fin = texte, debut, fin

    def __repr__(self):
        return self.texte


def decouper(texte, debut=0, fin=None):
    """Mots de `texte[debut:fin]`, et position du commentaire final.

    `"…"` (où `""` vaut un guillemet) et `[…]` restent d'un bloc. La barre
    oblique inverse en fin de ligne continue la commande.
    """
    fin = len(texte) if fin is None else fin
    mots, i = [], debut
    while i < fin:
        c = texte[i]
        if c.isspace():
            i += 1
        elif c == "\\" and texte[i + 1:fin].lstrip(" \t")[:1] in ("\n", ""):
            i += 1
        elif c == "#":
            return mots, i
        elif c == '"':
            j = i + 1
            while j < fin:
                if texte[j] == '"':
                    if texte[j + 1:j + 2] == '"':
                        j += 2
                        continue
                    break
                j += 1
            j = min(j + 1, fin)
            mots.append(Mot(texte[i:j], i, j))
            i = j
        elif c == "[":
            j = texte.find("]", i, fin)
            j = fin if j < 0 else j + 1
            mots.append(Mot(texte[i:j], i, j))
            i = j
        else:
            j = i
            while j < fin and not texte[j].isspace() and texte[j] not in '"[#':
                j += 1
            j = max(j, i + 1)
            mots.append(Mot(texte[i:j], i, j))
            i = j
    return mots, fin


def nu(mot):
    """Valeur d'un mot sans ses guillemets."""
    t = getattr(mot, "texte", mot)
    if len(t) >= 2 and t[0] == '"' and t[-1] == '"':
        return t[1:-1].replace('""', '"')
    return t


def entre_guillemets(valeur):
    """Guillemets si la valeur contient des espaces ou un dièse."""
    valeur = str(valeur).strip()
    if not valeur:
        return '""'
    if valeur[0] in '"[':
        return valeur
    if re.search(r"[\s#\"\[\]]", valeur):
        return '"%s"' % valeur.replace('"', '""')
    return valeur


# ═══════════════════════════════════════════════════════════════════════
#   3) LE THCONFIG
# ═══════════════════════════════════════════════════════════════════════

_BLOCS = {"layout": "endlayout", "lookup": "endlookup",
          "survey": "endsurvey", "centreline": "endcentreline",
          "centerline": "endcenterline", "code": "endcode"}


class Commande:
    """Une commande de premier niveau, active ou mise en commentaire."""

    def __init__(self, nom, debut, fin, mots, actif=True, corps=None):
        self.nom = nom
        self.debut, self.fin = debut, fin        # dans le texte, \n exclu
        self.mots = mots
        self.actif = actif
        self.corps = corps                       # (début, fin) d'un bloc

    def __repr__(self):
        return "<%s%s>" % ("" if self.actif else "#",
                           " ".join(m.texte for m in self.mots))


class Export:
    """Une ligne `export`, sous forme lisible."""

    def __init__(self, rang, commande):
        self.rang = rang
        self.commande = commande
        self.actif = commande.actif
        mots = commande.mots
        self.type = mots[1].texte if len(mots) > 1 else ""
        self.options = []                        # [(nom écrit, [mots valeur])]
        i = 2
        while i < len(mots):
            nom = mots[i].texte
            i += 1
            valeurs = []
            while i < len(mots) and not _est_option(mots[i].texte):
                valeurs.append(mots[i])
                i += 1
            self.options.append((nom, valeurs))

    def valeur(self, nom, defaut=""):
        """Dernière valeur d'une option, alias compris."""
        option = opt.par_nom(opt.EXPORT, nom)
        noms = (option.nom,) + option.alias if option else (nom,)
        trouve = defaut
        for ecrit, valeurs in self.options:
            if ecrit in noms:
                trouve = " ".join(v.texte for v in valeurs)
        return trouve

    @property
    def projection(self):
        if self.type not in opt.CARTES:
            return ""
        return nu(self.valeur("-projection", "plan"))

    @property
    def sortie(self):
        return nu(self.valeur("-o", ""))

    @property
    def format(self):
        """Format écrit, sinon déduit de l'extension comme le fait Therion."""
        ecrit = nu(self.valeur("-fmt", "")).lower()
        if ecrit in ("shp", "shapefile", "shapefiles"):
            return "esri"
        if ecrit == "3d":
            return "survex"
        if ecrit == "text":
            return "txt"
        if ecrit:
            return ecrit
        formats = opt.EXPORTS.get(self.type, ("", ("",)))[1]
        extension = os.path.splitext(self.sortie)[1].lower()
        if extension:
            for f in formats:
                if opt.EXTENSIONS.get(f) == extension:
                    return f
        return formats[0]

    @property
    def layout(self):
        return nu(self.valeur("-layout", ""))


def _est_option(texte):
    """`-fmt` est une option, `-7` et `-0.5` sont des nombres."""
    return len(texte) > 1 and texte[0] == "-" and texte[1].isalpha()


class Reglage:
    """Une ligne d'un bloc layout."""

    def __init__(self, nom, debut, fin, mots, layout):
        self.nom, self.debut, self.fin = nom, debut, fin
        self.mots, self.layout = mots, layout
        self.option = opt.par_nom(opt.LAYOUT, nom)

    @property
    def valeur(self):
        return " ".join(m.texte for m in self.mots[1:])

    @property
    def cle(self):
        """Ce qui doit être unique : la dernière ligne de même clé gagne."""
        n = self.option.identite if self.option else -1
        if n < 0:
            return (self.nom, self.debut)
        nom = self.option.nom
        return (nom,) + tuple(m.texte for m in self.mots[1:1 + n])


class Thconfig:
    """Un thconfig que l'on modifie sans abîmer ce qu'il contient.

    Tout se lit et s'écrit dans `texte` ; les objets rendus par `exports()`
    ou `reglages()` ne valent que jusqu'à la modification suivante.
    """

    def __init__(self, texte="", chemin=None, encodage="utf-8", fin="\n"):
        self.texte = texte
        self.chemin = chemin
        self.encodage = encodage
        self.fin = fin

    @classmethod
    def lire(cls, chemin):
        texte, encodage, fin = lire_texte(chemin)
        return cls(texte, chemin, encodage, fin)

    def enregistrer(self, chemin=None, sauvegarde=True):
        chemin = chemin or self.chemin
        copie = ecrire_texte(chemin, self.texte, self.encodage, self.fin,
                             sauvegarde)
        self.chemin = chemin
        return copie

    @property
    def dossier(self):
        return os.path.dirname(os.path.abspath(self.chemin or "."))

    # ── lecture ─────────────────────────────────────────────────────
    def _lignes(self, debut=0, fin=None):
        """`(début, fin)` de chaque ligne logique, continuations comprises."""
        fin = len(self.texte) if fin is None else fin
        i = debut
        while i < fin:
            j = i
            while True:
                k = self.texte.find("\n", j, fin)
                k = fin if k < 0 else k
                ligne = self.texte[j:k].rstrip()
                if ligne.endswith("\\") and k < fin and not \
                        self.texte[i:k].lstrip().startswith("#"):
                    j = k + 1
                    continue
                break
            yield i, k
            i = k + 1

    def commandes(self):
        """Commandes de premier niveau, avec les `#export` désactivés."""
        sortie = []
        attente = None                      # bloc ouvert : (commande, fin)
        for debut, fin in self._lignes():
            brut = self.texte[debut:fin]
            if attente is not None:
                mots, _ = decouper(self.texte, debut, fin)
                premier = mots[0].texte if mots else ""
                commande, pile = attente
                if premier == pile[-1]:
                    pile.pop()
                    if not pile:
                        commande.corps = (commande.corps[0], debut)
                        commande.fin = fin
                        attente = None
                elif pile[-1] == "endcode":
                    pass                    # du TeX : rien à y comprendre
                elif premier in _BLOCS and (premier != "layout"):
                    pile.append(_BLOCS[premier])
                continue
            nu_ = brut.lstrip()
            if nu_.startswith("#"):
                corps = nu_.lstrip("# \t")
                if re.match(r"export\s+(%s)\b" % "|".join(opt.EXPORTS), corps):
                    d = fin - len(corps)
                    mots, _ = decouper(self.texte, d, fin)
                    sortie.append(Commande("export", debut, fin, mots, False))
                elif re.match(r"(select|unselect)\s+\S+@?\S*\s*(-|$)", corps):
                    d = fin - len(corps)
                    mots, _ = decouper(self.texte, d, fin)
                    sortie.append(Commande(mots[0].texte, debut, fin, mots,
                                           False))
                continue
            mots, _ = decouper(self.texte, debut, fin)
            if not mots:
                continue
            nom = mots[0].texte
            commande = Commande(nom, debut, fin, mots)
            sortie.append(commande)
            if nom == "source" and len(mots) == 1:
                commande.corps = (min(fin + 1, len(self.texte)), None)
                attente = (commande, ["endsource"])
            elif nom in ("layout", "lookup"):
                commande.corps = (min(fin + 1, len(self.texte)), None)
                attente = (commande, [_BLOCS[nom]])
        if attente is not None:             # bloc jamais refermé
            attente[0].corps = (attente[0].corps[0], len(self.texte))
            attente[0].fin = len(self.texte)
        return sortie

    def exports(self):
        return [Export(i, c) for i, c in enumerate(
            c for c in self.commandes() if c.nom == "export")]

    def layouts(self):
        """`{nom: Commande}` des mises en page du fichier."""
        return {c.mots[1].texte: c for c in self.commandes()
                if c.nom == "layout" and len(c.mots) > 1}

    def reglages(self, layout):
        """Lignes actives d'un layout, blocs de code compris (d'un seul mot)."""
        commande = self.layouts().get(layout)
        if commande is None:
            return []
        sortie, dans_code = [], False
        for debut, fin in self._lignes(*commande.corps):
            mots, _ = decouper(self.texte, debut, fin)
            if not mots:
                continue
            nom = mots[0].texte
            if dans_code:
                dans_code = nom != "endcode"
                continue
            dans_code = nom == "code"
            sortie.append(Reglage(nom, debut, fin, mots, layout))
        return sortie

    def valeurs(self, layout):
        """Réglages effectifs : `{clé: Reglage}`, la dernière ligne gagne."""
        return {r.cle: r for r in self.reglages(layout)}

    def sources(self):
        return [nu(c.mots[1]) for c in self.commandes()
                if c.nom in ("source", "input") and len(c.mots) > 1]

    def selections(self):
        return [c for c in self.commandes() if c.nom in ("select", "unselect")]

    def generale(self, nom):
        """Valeur de la dernière commande `nom` (cs, maps, language…)."""
        valeur = None
        for c in self.commandes():
            if c.nom == nom and c.actif:
                valeur = " ".join(m.texte for m in c.mots[1:])
        return valeur

    # ── écriture ────────────────────────────────────────────────────
    def _remplacer(self, debut, fin, nouveau):
        self.texte = self.texte[:debut] + nouveau + self.texte[fin:]

    def _supprimer_ligne(self, debut, fin):
        self._remplacer(debut, min(fin + 1, len(self.texte)), "")

    def _inserer_ligne(self, position, ligne):
        if position > 0 and self.texte[position - 1] != "\n":
            ligne = "\n" + ligne
        self._remplacer(position, position, ligne + "\n")

    def regler_export(self, rang, nom, valeur):
        """Change, ajoute ou retire (valeur vide) une option d'un export."""
        export = self.exports()[rang]
        option = opt.par_nom(opt.EXPORT, nom)
        noms = (option.nom,) + option.alias if option else (nom,)
        mots = export.commande.mots
        trouve = None
        for i, mot in enumerate(mots[2:], 2):
            if mot.texte in noms:
                j = i + 1
                while j < len(mots) and not _est_option(mots[j].texte):
                    j += 1
                trouve = (i, j)
        vide = valeur is None or str(valeur).strip() == ""
        if not vide:
            valeur = str(valeur).strip()
            if option is None or option.nom not in ("-enable", "-disable",
                                                    "-layout-"):
                if not (nom.startswith("-layout-")):
                    valeur = entre_guillemets(valeur)
        if trouve:
            i, j = trouve
            if vide:
                debut = mots[i - 1].fin
                self._remplacer(debut, mots[j - 1].fin, "")
            elif j > i + 1:
                self._remplacer(mots[i + 1].debut, mots[j - 1].fin, valeur)
            else:
                self._remplacer(mots[i].fin, mots[i].fin, " " + valeur)
        elif not vide:
            self._remplacer(mots[-1].fin, mots[-1].fin,
                            " %s %s" % (nom, valeur))

    def changer_type(self, rang, type_):
        mot = self.exports()[rang].commande.mots[1]
        self._remplacer(mot.debut, mot.fin, type_)

    def activer_export(self, rang, actif):
        self._activer(self.exports()[rang].commande, actif)

    def activer_selection(self, rang, actif):
        self._activer(self.selections()[rang], actif)

    def _activer(self, commande, actif):
        if commande.actif == actif:
            return
        bloc = self.texte[commande.debut:commande.fin]
        if actif:
            bloc = re.sub(r"^(\s*)#+[ \t]*", r"\1", bloc)
        else:
            bloc = "\n".join(re.sub(r"^(\s*)", r"\1# ", ligne, count=1)
                             for ligne in bloc.split("\n"))
            # Une ligne continuée désactivée doit tenir d'un bloc : on la
            # replie sur une seule ligne, que l'on saura réactiver.
            if "\n" in bloc:
                mots = " ".join(m.texte for m in commande.mots)
                bloc = "# " + mots
        self._remplacer(commande.debut, commande.fin, bloc)

    def ajouter_export(self, type_, options=()):
        """Ajoute un export après le dernier ; rend son rang."""
        ligne = "export " + type_
        for nom, valeur in options:
            if valeur not in (None, ""):
                ligne += " %s %s" % (nom, entre_guillemets(valeur))
        exports = self.exports()
        position = (exports[-1].commande.fin + 1 if exports
                    else len(self.texte))
        self._inserer_ligne(min(position, len(self.texte)), ligne)
        return len(exports)

    def supprimer_export(self, rang):
        c = self.exports()[rang].commande
        self._supprimer_ligne(c.debut, c.fin)

    def dupliquer_export(self, rang):
        c = self.exports()[rang].commande
        self._inserer_ligne(min(c.fin + 1, len(self.texte)),
                            self.texte[c.debut:c.fin])
        return rang + 1

    def regler_layout(self, layout, nom, valeur, cle=None):
        """Fixe une option de mise en page.

        S'il y a déjà une ligne de même clé, c'est la **dernière** qui est
        modifiée, puisque c'est elle que Therion retient ; sinon une ligne
        est ajoutée avant `endlayout`.
        """
        valeur = str(valeur).strip()
        option = opt.par_nom(opt.LAYOUT, nom)
        n = option.identite if option else -1
        if cle is None and n >= 0:
            mots, _ = decouper(valeur)
            cle = ((option.nom if option else nom),) + tuple(
                m.texte for m in mots[:n])
        existant = self.valeurs(layout).get(cle) if cle else None
        if existant is not None:
            if len(existant.mots) > 1:
                self._remplacer(existant.mots[1].debut,
                                existant.mots[-1].fin, valeur)
            else:
                self._remplacer(existant.mots[0].fin, existant.mots[0].fin,
                                " " + valeur)
            return
        commande = self.layouts()[layout]
        reglages = self.reglages(layout)
        retrait = "  "
        if reglages:
            d = reglages[0].debut
            retrait = re.match(r"[ \t]*", self.texte[d:]).group(0) or retrait
        self._inserer_ligne(commande.corps[1], "%s%s %s"
                            % (retrait, nom, valeur))

    def retirer_reglage(self, layout, cle):
        """Met en commentaire toutes les lignes de même clé."""
        lignes = [r for r in self.reglages(layout) if r.cle == cle]
        for r in reversed(lignes):
            d = r.debut + len(re.match(r"[ \t]*",
                                       self.texte[r.debut:]).group(0))
            self._remplacer(d, d, "# ")

    def ajouter_layout(self, nom, reglages=(), copie=None):
        lignes = ["", "layout " + nom]
        if copie:
            lignes.append("  copy " + copie)
        lignes += ["  %s %s" % kv for kv in reglages] + ["endlayout", ""]
        exports = [c for c in self.commandes() if c.nom == "export"]
        position = exports[0].debut if exports else len(self.texte)
        self._inserer_ligne(position, "\n".join(lignes))

    def regler_general(self, nom, valeur):
        """Fixe ou retire une commande unique de premier niveau."""
        lignes = [c for c in self.commandes() if c.nom == nom and c.actif]
        valeur = "" if valeur is None else str(valeur).strip()
        if lignes:
            c = lignes[-1]
            if not valeur:
                self._remplacer(c.debut, c.debut, "# ")
            elif len(c.mots) > 1:
                self._remplacer(c.mots[1].debut, c.mots[-1].fin, valeur)
            return
        if not valeur:
            return
        position = 0
        for c in self.commandes():
            if c.nom == "encoding":
                position = min(c.fin + 1, len(self.texte))
            break
        self._inserer_ligne(position, "%s %s" % (nom, valeur))

    def ajouter_selection(self, objet, deselection=False):
        exports = [c for c in self.commandes() if c.nom == "export"]
        self._inserer_ligne(exports[0].debut if exports else len(self.texte),
                            "%s %s" % ("unselect" if deselection else "select",
                                       objet))

    # ── exports destinés à QGIS ─────────────────────────────────────
    def exports_qgis(self):
        """Dossiers de shapefiles que produit ce fichier.

        Rend une liste de dicts `type`, `projection`, `dossier` (absolu).
        """
        sortie = []
        for e in self.exports():
            if e.actif and e.format == "esri" and e.type in ("map", "model"):
                dossier = os.path.normpath(os.path.join(
                    self.dossier, (e.sortie or "cave").replace("\\", "/")))
                sortie.append(dict(type=e.type, projection=e.projection,
                                   dossier=dossier))
        return sortie

    def fond_coupe(self):
        """Chemin du fond XVI de la coupe développée, ou None.

        Il porte toute la polygonale, alors que la coupe pour SIG s'arrête
        aux stations dessinées dès qu'il y a des scraps.
        """
        for e in self.exports():
            if (e.actif and e.type == "map" and e.format == "xvi"
                    and e.projection == "extended"):
                return os.path.normpath(os.path.join(
                    self.dossier, (e.sortie or "cave.xvi").replace("\\", "/")))
        return None

    def preparer_pour_qgis(self, base="Outputs/gis", azimut=None):
        """Ajoute les exports shapefile qui manquent ; rend ce qu'il a ajouté.

        Le plan et le modèle 3D vont dans un même dossier, comme l'attend
        l'onglet Import Therion ; chaque coupe a le sien.
        """
        presents = self.exports_qgis()
        ajoutes = []
        # Sans `cs` dans ce fichier, Therion sort dans le premier système
        # rencontré dans les données. On l'écrit noir sur blanc : c'est lui
        # qui dit à QGIS où poser les couches.
        if self.generale("cs") is None and self.chemin and os.path.isfile(
                self.chemin):
            trouves = explorer(self.chemin)["cs"]
            if trouves:
                cs = trouves[0]
                if cs.lower() in ("long-lat", "lat-long"):
                    cs = "EPSG:2154"
                self.regler_general("cs", cs)
                ajoutes.append("cs " + cs)

        def manque(type_, projection=None):
            return not any(p["type"] == type_ and
                           (projection is None or p["projection"] == projection)
                           for p in presents)

        dossier_plan = next((p["dossier"] for p in presents
                             if p["type"] == "map"
                             and p["projection"] == "plan"), None)
        sortie_plan = base
        if dossier_plan:
            relatif = os.path.relpath(dossier_plan, self.dossier)
            sortie_plan = relatif.replace(os.sep, "/")
        else:
            self.ajouter_export("map", [("-projection", "plan"),
                                        ("-fmt", "esri"), ("-o", base)])
            ajoutes.append("plan")
        if manque("model"):
            self.ajouter_export("model", [("-fmt", "esri"),
                                          ("-o", sortie_plan)])
            ajoutes.append("modèle 3D")
        if manque("map", "extended"):
            self.ajouter_export("map", [("-projection", "extended"),
                                        ("-fmt", "esri"),
                                        ("-o", base + "_coupe")])
            ajoutes.append("coupe développée")
        if self.fond_coupe() is None:
            self.ajouter_export("map", [("-projection", "extended"),
                                        ("-fmt", "xvi"),
                                        ("-o", base + "_coupe.xvi")])
            ajoutes.append("polygonale de la coupe")
        if azimut is not None:
            projection = "[elevation %g]" % azimut
            if manque("map", projection):
                self.ajouter_export("map", [
                    ("-projection", projection), ("-fmt", "esri"),
                    ("-o", "%s_elevation_%g" % (base, azimut))])
                ajoutes.append("coupe projetée à %g°" % azimut)
        return ajoutes


def code_epsg(cs):
    """Code EPSG d'un `cs` de Therion, ou None s'il n'en a pas d'évident.

    Sert à poser les couches quand Therion n'a pas écrit de .prj : la 6.2.0
    ne le fait pas pour un `cs EPSG:…`, les versions récentes si.
    """
    cs = (cs or "").strip()
    m = re.match(r"(?i)EPSG:(\d+)$", cs)
    if m:
        return int(m.group(1))
    m = re.match(r"(?i)UTM(\d{1,2})([NS]?)$", cs)
    if m and 1 <= int(m.group(1)) <= 60:
        return (32700 if m.group(2).upper() == "S" else 32600) + int(m.group(1))
    m = re.match(r"(?i)ETRS(\d{2})$", cs)
    if m and 28 <= int(m.group(1)) <= 37:
        return 25800 + int(m.group(1))
    return 4326 if cs.lower() == "long-lat" else None


def angle_projection(projection):
    """Direction de visée d'une projection `elevation`, en degrés, ou None.

    Accepte `[elevation 45]`, `[elevation 45 degrees]`, `[elevation 50 grads]`
    et `elevation` seul, qui vaut 0.
    """
    mots = projection.strip().strip("[]").split()
    if not mots or not re.match(r"elevation(:\S+)?$", mots[0]):
        return None
    if len(mots) == 1:
        return 0.0
    try:
        angle = float(mots[1])
    except ValueError:
        return None
    unite = mots[2].lower() if len(mots) > 2 else "deg"
    if unite.startswith("grad"):
        angle *= 0.9
    elif unite.startswith("min"):
        angle /= 60.0
    elif unite.startswith("mil"):
        angle *= 0.9                      # pour Therion, un mil est un grade
    return angle % 360.0


# ═══════════════════════════════════════════════════════════════════════
#   4) CONTENU DU PROJET (.th, .th2)
# ═══════════════════════════════════════════════════════════════════════

def _commandes_th(texte):
    """`(numéro de ligne, mots, commentaire)` de chaque ligne utile."""
    numero = 0
    position = 0
    for ligne in texte.split("\n"):
        numero += 1
        mots, _c = decouper(ligne)
        if mots:
            yield numero, [m.texte for m in mots]
        position += len(ligne) + 1


#: Les seules commandes qu'`explorer` a besoin de lire.
_STRUCTURE = re.compile(
    r"^[ \t]*(?:input|source|survey|endsurvey|cs|map|scrap|code|endcode)\b"
    r"[^\n]*", re.M)


def _commandes_structure(texte):
    """Comme `_commandes_th`, pour ces commandes seulement. Un MNT écrit en
    `surface` pèse des dizaines de Mo : le découper mot à mot figeait QGIS."""
    for m in _STRUCTURE.finditer(texte):
        mots, _c = decouper(m.group(0))
        if mots:
            yield [mot.texte for mot in mots]


def explorer(chemin):
    """Suit `source` et `input` depuis un thconfig ou un .th.

    Rend un dict : `fichiers` `[(chemin, existe)]`, `maps`, `surveys`,
    `scraps` (noms complets `objet@survey.parent`), `projections` des maps
    et des scraps quand on les connaît, `cs` rencontrés dans les données.
    """
    resultat = dict(fichiers=[], maps=[], surveys=[], scraps=[],
                    projections={}, cs=[])
    vus = set()

    def complet(nom, pile):
        return nom + ("@" + ".".join(reversed(pile)) if pile else "")

    def visiter(fichier, pile, profondeur):
        cle = os.path.normcase(os.path.abspath(fichier))
        if cle in vus or profondeur > 40:
            return
        vus.add(cle)
        if not os.path.isfile(fichier):
            for ext in (".th", ".th2"):
                if os.path.isfile(fichier + ext):
                    fichier += ext
                    break
            else:
                resultat["fichiers"].append((fichier, False))
                return
        resultat["fichiers"].append((fichier, True))
        texte, _e, _f = lire_texte(fichier)
        base = os.path.dirname(fichier)
        pile = list(pile)
        dans_code = False
        for mots in _commandes_structure(texte):
            c = mots[0]
            if dans_code:
                dans_code = c != "endcode"
                continue
            if c == "code":
                dans_code = True
            elif c in ("input", "source") and len(mots) > 1:
                visiter(os.path.join(base, nu(mots[1]).replace("\\", "/")),
                        pile, profondeur + 1)
            elif c == "survey" and len(mots) > 1:
                resultat["surveys"].append(complet(mots[1], pile))
                pile.append(mots[1])
            elif c == "endsurvey" and pile:
                pile.pop()
            elif c == "cs" and len(mots) > 1:
                if fichier.lower().endswith((".th", ".th2")):
                    resultat["cs"].append(mots[1])
            elif c == "map" and len(mots) > 1:
                resultat["maps"].append(complet(mots[1], pile))
                _projection(mots, complet(mots[1], pile))
            elif c == "scrap" and len(mots) > 1:
                resultat["scraps"].append(complet(mots[1], pile))
                _projection(mots, complet(mots[1], pile))

    def _projection(mots, nom):
        for i, m in enumerate(mots[:-1]):
            if m in ("-projection", "-proj"):
                resultat["projections"][nom] = mots[i + 1]

    visiter(chemin, [], 0)
    return resultat


def nom_therion(nom, repli="cavite"):
    """Identifiant accepté par Therion : lettres sans accent, chiffres, _ - /.

    TopoDroid écrit volontiers `survey Mine_de_Brûlée`, que Therion refuse :
    « invalid keyword ».
    """
    plat = unicodedata.normalize("NFKD", str(nom))
    plat = plat.encode("ascii", "ignore").decode("ascii")
    plat = re.sub(r"[^A-Za-z0-9_-]+", "_", plat).strip("_-")
    return plat or repli


def resumer_th(texte):
    """Ce qu'un .th de terrain contient, et ce qui lui manque.

    Rend un dict : `survey`, `titre`, `nom_valide`, `date`, `equipe`, `cs`,
    `fix` (liste), `fix_commente`, `entrees`, `stations`, `visees`,
    `antennes`, `premiere` station.
    """
    r = dict(survey=None, titre=None, nom_valide=True, date=None, equipe=[],
             cs=None, fix=[], fix_commente=None, entrees=[], stations=[],
             visees=0, antennes=0, premiere=None)
    colonnes = None
    stations = {}
    dans_centreline = False
    for ligne in texte.split("\n"):
        nue = ligne.strip()
        if nue.startswith("#"):
            m = re.match(r"#\s*fix\s+(\S+)\s+([-\d.]+)\s+([-\d.]+)"
                         r"(?:\s+([-\d.]+))?", nue)
            if m and r["fix_commente"] is None:
                r["fix_commente"] = m.groups()
            continue
        mots = [m.texte for m in decouper(ligne)[0]]
        if not mots:
            continue
        c = mots[0]
        if c == "survey" and len(mots) > 1 and r["survey"] is None:
            r["survey"] = mots[1]
            r["nom_valide"] = nom_therion(mots[1]) == mots[1]
            if "-title" in mots[:-1]:
                r["titre"] = nu(mots[mots.index("-title") + 1])
        elif c in ("centreline", "centerline"):
            dans_centreline, colonnes = True, None
        elif c in ("endcentreline", "endcenterline"):
            dans_centreline = False
        elif not dans_centreline:
            continue
        elif c == "date" and len(mots) > 1 and r["date"] is None:
            r["date"] = mots[1]
        elif c == "team" and len(mots) > 1:
            r["equipe"].append(nu(mots[1]))
        elif c == "cs" and len(mots) > 1:
            r["cs"] = mots[1]
        elif c == "fix" and len(mots) > 3:
            r["fix"].append(tuple(mots[1:5]))
        elif c == "station" and "entrance" in mots[2:]:
            r["entrees"].append(mots[1])
        elif c == "data" and len(mots) > 2:
            colonnes = mots[2:]
        elif colonnes and "from" in colonnes and "to" in colonnes \
                and len(mots) >= len(colonnes) and c not in _MOTS_CENTRELINE:
            a = mots[colonnes.index("from")]
            b = mots[colonnes.index("to")]
            if a in ANONYMES or b in ANONYMES:
                r["antennes"] += 1
            else:
                r["visees"] += 1
            for s in (a, b):
                if s not in ANONYMES:
                    stations.setdefault(s, None)
    r["stations"] = list(stations)
    r["premiere"] = r["stations"][0] if r["stations"] else None
    return r


#: Stations sans nom : l'extrémité d'une antenne.
ANONYMES = (".", "-", "")

_MOTS_CENTRELINE = {
    "date", "explo-date", "team", "explo-team", "instrument", "declination",
    "grid-angle", "grade", "infer", "units", "calibrate", "sd", "flags",
    "mark", "station", "cs", "fix", "equate", "data", "break", "group",
    "endgroup", "walls", "vthreshold", "extend", "station-names", "copyright",
    "title", "input", "author",
}


# ═══════════════════════════════════════════════════════════════════════
#   5) DÉCALER TOUTES LES LONGUEURS D'UN .th
# ═══════════════════════════════════════════════════════════════════════

_UNITES = {"m": 1.0, "meter": 1.0, "meters": 1.0, "metre": 1.0,
           "metres": 1.0, "cm": 0.01, "centimeter": 0.01,
           "centimeters": 0.01, "centimetre": 0.01, "centimetres": 0.01,
           "in": 0.0254, "inch": 0.0254, "inches": 0.0254,
           "ft": 0.3048, "foot": 0.3048, "feet": 0.3048, "feets": 0.3048,
           "yd": 0.9144, "yard": 0.9144, "yards": 0.9144}


def _nombre(valeur):
    return ("%.4f" % valeur).rstrip("0").rstrip(".") or "0"


def decaler_longueurs(texte, decalage, methode="calibrate", antennes=True):
    """Ajoute `decalage` mètres à toutes les longueurs mesurées.

    Le cas type : un distancemètre dont le zéro était réglé sur l'avant du
    boîtier, ou une rallonge oubliée. Deux façons de faire :

    * `calibrate` (conseillée) ajoute une ligne `calibrate length` avant les
      mesures. Les valeurs relevées sur le terrain restent intactes, et la
      correction se lit et s'annule d'un coup. Therion calcule
      `mesure = (lu − zéro) × échelle` : pour allonger de 5 cm on écrit donc
      un zéro de −0,05, dans l'unité de longueur en vigueur. Une correction
      déjà présente est complétée, pas remplacée ;
    * `valeurs` réécrit chaque nombre. C'est le seul moyen d'épargner les
      antennes (`antennes=False`), mais le relevé d'origine est perdu.

    Rend `(texte, informations)` : `visees` et `antennes` concernées,
    `blocs`, et `avertissements`.
    """
    decalage = float(decalage)
    info = dict(visees=0, antennes=0, blocs=0, avertissements=[])
    if methode == "calibrate" and not antennes:
        raise ValueError("« calibrate » vaut pour toutes les visées du bloc : "
                         "pour épargner les antennes, il faut réécrire les "
                         "valeurs.")
    lignes = texte.split("\n")
    sortie = []
    dans = False
    unite, nom_unite = 1.0, "metres"
    colonnes = None
    zero, echelle, rang_calibrage, pose = 0.0, None, None, False
    for ligne in lignes:
        mots_, _c = decouper(ligne)
        mots = [m.texte for m in mots_]
        c = mots[0] if mots else ""
        if c in ("centreline", "centerline"):
            dans, colonnes, pose = True, None, False
            unite, nom_unite = 1.0, "metres"
            zero, echelle, rang_calibrage = 0.0, None, None
        elif c in ("endcentreline", "endcenterline"):
            dans = False
        elif dans and c == "units" and len(mots) >= 3:
            quantites = [m for m in mots[1:-1]]
            facteur = 1.0
            if re.fullmatch(r"-?[\d.]+", quantites[-1]):
                facteur = float(quantites.pop())
            if {"length", "tape"} & set(quantites) and mots[-1] in _UNITES:
                unite, nom_unite = _UNITES[mots[-1]] * facteur, mots[-1]
        elif dans and c == "calibrate" and len(mots) >= 3:
            nombres = [m for m in mots[1:]
                       if re.fullmatch(r"[-+]?[\d.]+", m)]
            quantites = [m for m in mots[1:] if m not in nombres]
            if {"length", "tape"} & set(quantites):
                if set(quantites) - {"length", "tape"}:
                    info["avertissements"].append(
                        "« %s » règle plusieurs instruments à la fois : une "
                        "ligne pour les seules longueurs est ajoutée après."
                        % ligne.strip())
                    zero = float(nombres[0])
                else:
                    zero = float(nombres[0])
                    rang_calibrage = len(sortie)
                echelle = nombres[1] if len(nombres) > 1 else None
        elif dans and c == "data" and len(mots) > 2:
            colonnes = mots[2:]
            longueur = {"length", "tape"} & set(colonnes)
            if not longueur:
                info["avertissements"].append(
                    "« %s » ne contient pas de longueur mesurée : ces données "
                    "ne sont pas décalées." % ligne.strip())
            elif methode == "calibrate" and not pose:
                retrait = re.match(r"\s*", ligne).group(0)
                nouveau = "%scalibrate length %s%s" % (
                    retrait, _nombre(zero - decalage / unite),
                    " " + echelle if echelle else "")
                note = "   # longueurs %+g m (SpeleoTools)" % decalage
                if rang_calibrage is not None:
                    sortie[rang_calibrage] = nouveau + note
                else:
                    sortie.append(nouveau + note)
                pose = True
                info["blocs"] += 1
        elif (dans and colonnes and c and c not in _MOTS_CENTRELINE
              and {"length", "tape"} & set(colonnes)
              and len(mots) >= len(colonnes)):
            i = next(k for k, n in enumerate(colonnes)
                     if n in ("length", "tape"))
            bouts = [mots[colonnes.index(n)] for n in ("from", "to")
                     if n in colonnes]
            anonyme = any(b in ANONYMES for b in bouts)
            info["antennes" if anonyme else "visees"] += 1
            if methode == "valeurs" and (antennes or not anonyme):
                try:
                    valeur = float(mots[i])
                except ValueError:
                    info["avertissements"].append(
                        "Longueur illisible, laissée telle quelle : « %s »."
                        % ligne.strip())
                else:
                    decimales = len(mots[i].partition(".")[2])
                    nouvelle = valeur + decalage / unite
                    if nouvelle < 0:
                        info["avertissements"].append(
                            "Longueur devenue négative, mise à 0 : « %s »."
                            % ligne.strip())
                        nouvelle = 0.0
                    voulu = len(_nombre(decalage / unite).partition(".")[2])
                    ligne = (ligne[:mots_[i].debut]
                             + "%.*f" % (max(decimales, voulu), nouvelle)
                             + ligne[mots_[i].fin:])
        sortie.append(ligne)
    if not info["visees"] and not info["antennes"]:
        info["avertissements"].append("Aucune visée avec longueur trouvée.")
    if not antennes:
        info["antennes"] = 0
    return "\n".join(sortie), info


# ═══════════════════════════════════════════════════════════════════════
#   6) CRÉER UN PROJET DEPUIS UN .th
# ═══════════════════════════════════════════════════════════════════════

GABARITS = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "gabarits_therion")

_DESSINS = ("CAVENAME-plan.th2", "CAVENAME-coupe.th2")


def gabarits_valides(dossier):
    """Vrai si le dossier contient au moins un thconfig de gabarit."""
    return bool(dossier) and os.path.isfile(
        os.path.join(dossier, "CAVENAME.thconfig"))


def creer_projet(parent, nom, th=None, th2=None, gabarits=None, titre=None,
                 auteur=None, commentaire=None, cs=None, fix=None,
                 entree=None, decalage=0.0, dossier_nom=None):
    """Crée l'arborescence d'une cavité à partir de gabarits.

    Même organisation que `Create_survey_structure.py` : `Data/` pour les
    mesures et les dessins, `Outputs/` pour les fichiers produits, et à la
    racine `<nom>.thconfig`, `<nom>-tot.th`, `<nom>-maps.th`, `config.thc`.
    Dans les gabarits, `<CAVENAME>`, `<CAVENAME-BIS>` et `<CAVENAME-LABEL>`
    sont remplacés.

    Le `.th` fourni est **copié**, jamais déplacé ni modifié. Sa copie ne
    change que si Therion la refuserait (survey avec accent) ou si un
    `decalage` de longueurs est demandé.

    `cs`, `fix` (`(x, y, z)`) et `entree` (nom de station) géoréférencent la
    cavité depuis `<nom>-tot.th` : le relevé de terrain reste intact.

    Rend un dict : `dossier`, `thconfig`, `fichiers`, `messages`.
    """
    ident = nom_therion(nom)
    messages = []
    if ident != nom:
        messages.append("« %s » devient « %s » : Therion n'accepte ni accent "
                        "ni espace dans un nom." % (nom, ident))
    gabarits = gabarits or GABARITS
    if not gabarits_valides(gabarits):
        raise ValueError("Pas de CAVENAME.thconfig dans « %s »." % gabarits)
    dossier = os.path.join(parent, dossier_nom or ident)
    if os.path.isdir(dossier) and os.listdir(dossier):
        raise FileExistsError(
            "Le dossier « %s » existe déjà et n'est pas vide. Choisissez un "
            "autre nom : rien n'a été écrit." % dossier)
    donnees = os.path.join(dossier, "Data")
    fichiers = []
    os.makedirs(donnees, exist_ok=True)
    os.makedirs(os.path.join(dossier, "Outputs"), exist_ok=True)

    # ── le relevé ───────────────────────────────────────────────────
    resume = None
    survey_interne = None
    if th:
        texte, encodage, fin = lire_texte(th)
        resume = resumer_th(texte)
        if resume["survey"] is None:
            texte = 'encoding utf-8\nsurvey %s -title "%s"\n%s\nendsurvey\n' % (
                ident + "_releve", titre or nom,
                re.sub(r"^\s*encoding\s+\S+\s*$", "", texte, flags=re.M))
            encodage = "utf-8"
            survey_interne = ident + "_releve"
            messages.append("Le .th n'avait pas de survey : les mesures sont "
                            "rangées dans « %s »." % survey_interne)
        else:
            survey_interne = resume["survey"]
            if not resume["nom_valide"]:
                survey_interne = nom_therion(resume["survey"])
                texte = re.sub(
                    r"^(\s*survey\s+)%s(?=\s|$)" % re.escape(resume["survey"]),
                    lambda m: m.group(1) + survey_interne, texte, count=1,
                    flags=re.M)
                messages.append(
                    "survey « %s » renommé « %s » dans la copie : Therion "
                    "refuse les accents dans un nom." % (resume["survey"],
                                                         survey_interne))
        if decalage:
            texte, info = decaler_longueurs(texte, decalage)
            messages.append("Longueurs décalées de %+g m (%d visées, %d "
                            "antennes)." % (decalage, info["visees"],
                                            info["antennes"]))
            messages += info["avertissements"]
        cible = os.path.join(donnees, ident + ".th")
        ecrire_texte(cible, texte, encodage, fin, sauvegarde=False)
        fichiers.append(cible)
    else:
        cible = os.path.join(donnees, ident + ".th")
        ecrire_texte(cible, 'encoding utf-8\n\nsurvey releve -title "%s"\n'
                     '  centreline\n    units length metres\n'
                     '    units compass clino degrees\n'
                     '    data normal from to length compass clino\n\n'
                     '  endcentreline\nendsurvey\n' % (titre or nom),
                     sauvegarde=False)
        fichiers.append(cible)
        messages.append("Pas de .th fourni : Data/%s.th est vide, à remplir."
                        % ident)
    if th2:
        cible = os.path.join(donnees, ident + ".th2")
        shutil.copyfile(th2, cible)
        fichiers.append(cible)
        messages.append("Data/%s.th2 est copié mais pas appelé : ajoutez "
                        "« input Data/%s.th2 » dans %s-tot.th quand il sera "
                        "prêt." % (ident, ident, ident))

    # ── les gabarits ────────────────────────────────────────────────
    remplacements = (("<CAVENAME-LABEL>", titre or nom.replace("_", " ")),
                     ("<CAVENAME-BIS>", ident.replace("_", " ")),
                     ("<CAVENAME>", ident))
    for fichier in sorted(os.listdir(gabarits)):
        source = os.path.join(gabarits, fichier)
        if not os.path.isfile(source) or fichier.endswith(
                (".log", ".bak", ".md", ".txt")):
            continue
        texte, encodage, fin = lire_texte(source)
        for avant, apres in remplacements:
            texte = texte.replace(avant, apres)
        cible = os.path.join(donnees if fichier in _DESSINS else dossier,
                             fichier.replace("CAVENAME", ident))
        ecrire_texte(cible, texte, encodage, fin, sauvegarde=False)
        fichiers.append(cible)
    thconfig = os.path.join(dossier, ident + ".thconfig")

    # ── personnalisation du thconfig ────────────────────────────────
    config = Thconfig.lire(thconfig)
    for layout in config.layouts():
        presents = {cle[0] for cle in config.valeurs(layout)}
        if titre and "doc-title" in presents:
            config.regler_layout(layout, "doc-title", '"%s"' % titre)
        if auteur and "doc-author" in presents:
            config.regler_layout(layout, "doc-author", '"%s"' % auteur)
        if commentaire and "map-comment" in presents:
            ancien = config.valeurs(layout)[("map-comment",)].valeur
            tete = re.match(r'"(<it>[^<]*<ss>)', ancien)
            config.regler_layout(layout, "map-comment", '"%s%s"' % (
                tete.group(1) + " - " if tete else "", commentaire))
    sortie_cs = cs
    if cs and cs.lower() in ("long-lat", "lat-long"):
        sortie_cs = "EPSG:2154"
        messages.append("Coordonnées en degrés : les sorties sont mises en "
                        "Lambert-93 (EPSG:2154).")
    if sortie_cs:
        config.regler_general("cs", sortie_cs)
    config.preparer_pour_qgis()
    config.enregistrer(sauvegarde=False)

    # ── géoréférencement, hors du relevé ────────────────────────────
    tot = os.path.join(dossier, ident + "-tot.th")
    if os.path.isfile(tot) and survey_interne and (fix or entree):
        station = entree or (resume["premiere"] if resume else None) or "0"
        lignes = ["", "  centreline"]
        if fix:
            lignes += ["    cs %s" % (cs or "EPSG:2154"),
                       "    fix %s@%s %s" % (
                           station, survey_interne,
                           " ".join(_nombre6(v) for v in fix))]
        lignes += ['    station %s@%s "%s" entrance'
                   % (station, survey_interne, titre or nom),
                   "  endcentreline", ""]
        texte, encodage, fin = lire_texte(tot)
        i = texte.rfind("endsurvey")
        i = len(texte) if i < 0 else i
        texte = texte[:i].rstrip() + "\n" + "\n".join(lignes) + texte[i:]
        ecrire_texte(tot, texte, encodage, fin, sauvegarde=False)
    if resume is not None and not fix and not resume["fix"]:
        messages.append(
            "Aucune station n'a de coordonnées : la cavité sortira autour de "
            "(0, 0). Donnez celles de l'entrée pour la voir sur la carte.")
    if not explorer(thconfig)["maps"] and not th:
        messages.append("Aucune map définie.")
    return dict(dossier=dossier, thconfig=thconfig, fichiers=fichiers,
                messages=messages, resume=resume)


def _nombre6(valeur):
    return ("%.6f" % float(valeur)).rstrip("0").rstrip(".")


# ═══════════════════════════════════════════════════════════════════════
#   7) SCRAPS DEPUIS UN XVI, ET NETTOYAGE DES .th2
# ═══════════════════════════════════════════════════════════════════════

def stations_xvi(texte):
    """Stations nommées d'un XVI : `[(x, y, nom)]`, sans doublon.

    Tous les noms sont pris, y compris `8-1` ou `A12` ; seules les extrémités
    d'antennes sont écartées.
    """
    m = re.search(r"set\s+XVIstations\s+\{(.*?)\n\}", texte, re.S) or \
        re.search(r"set\s+XVIstations\s+\{(.*)\}", texte, re.S)
    if not m:
        raise ValueError("Pas de bloc XVIstations : ce fichier n'est pas un "
                         "XVI de Therion.")
    vues, sortie = set(), []
    for x, y, nom in re.findall(
            r"\{\s*([-+\d.eE]+)\s+([-+\d.eE]+)\s+(\S+?)\s*\}", m.group(1)):
        if nom in ANONYMES:
            continue
        cle = (x, y, nom)
        if cle not in vues:
            vues.add(cle)
            sortie.append((float(x), float(y), nom))
    return sortie


def texte_scraps(stations, prefixe, projection, survey=None, par_scrap=10,
                 premier=1, racine=None):
    """Scraps vides, avec leurs stations en place, prêts à dessiner.

    Rend `(texte, [noms])`. Un même nom n'apparaît qu'une fois par scrap :
    dans une coupe développée une station peut être à deux endroits, et
    Therion n'accepte pas qu'elle les occupe dans un même scrap.

    Quand le projet a plusieurs topographies, le XVI donne le nom complet,
    `0@amont.reseau` : on en retire `racine`, le survey qui contient les
    dessins. Avec une seule, le nom est nu et `survey` le complète.
    """
    if any("@" in nom for _x, _y, nom in stations):
        survey = None
        if racine:
            fin = "." + racine
            stations = [(x, y, n[:-len(fin)] if n.endswith(fin) else n)
                        for x, y, n in stations]
    groupes = [stations[i:i + par_scrap]
               for i in range(0, len(stations), par_scrap)]
    blocs, noms = [], []
    for k, groupe in enumerate(groupes, premier):
        nom = "%s-%d" % (prefixe, k)
        noms.append(nom)
        tete = "scrap %s -projection %s" % (nom, projection)
        if survey:
            tete += ' -station-names "" "@%s"' % survey
        lignes, vus = [tete], set()
        for x, y, station in groupe:
            if station in vus:
                continue
            vus.add(station)
            lignes.append("  point %.2f %.2f station -name %s"
                          % (x, y, station))
        blocs.append("\n".join(lignes + ["endscrap", ""]))
    return "\n".join(blocs), noms


def ajouter_scraps(dossier, ident, par_scrap=10):
    """Lit les XVI d'un projet, ajoute les scraps et les inscrit aux maps.

    Cherche `Data/<ident>-map.xvi` et `Data/<ident>-coupe.xvi`, complète
    `Data/<ident>-plan.th2` et `-coupe.th2`, puis `<ident>-maps.th`. Un .th2
    qui contient déjà un scrap n'est pas touché : on ne mélange pas des scraps
    vides à un dessin commencé.
    """
    messages, ajoutes = [], {}
    donnees = os.path.join(dossier, "Data")
    th = os.path.join(donnees, ident + ".th")
    survey = None
    if os.path.isfile(th):
        survey = resumer_th(lire_texte(th)[0])["survey"]
    for suffixe, dessin, projection, prefixe, carte in (
            ("-map.xvi", "-plan.th2", "plan", "SP", "MP"),
            ("-coupe.xvi", "-coupe.th2", "extended", "SC", "MC")):
        xvi = os.path.join(donnees, ident + suffixe)
        cible = os.path.join(donnees, ident + dessin)
        if not os.path.isfile(xvi):
            messages.append("%s absent : compilez une fois le projet pour le "
                            "produire." % os.path.basename(xvi))
            continue
        texte, encodage, fin = (lire_texte(cible) if os.path.isfile(cible)
                                else ("encoding utf-8\n", "utf-8", "\n"))
        if re.search(r"^\s*scrap\s", texte, re.M):
            messages.append("%s contient déjà des scraps : laissé tel quel."
                            % os.path.basename(cible))
            continue
        stations = stations_xvi(lire_texte(xvi)[0])
        if not stations:
            messages.append("%s : aucune station." % os.path.basename(xvi))
            continue
        bloc, noms = texte_scraps(stations, "%s-%s" % (prefixe, ident),
                                  projection, survey, par_scrap,
                                  racine=ident)
        ecrire_texte(cible, texte.rstrip() + "\n\n" + bloc, encodage, fin)
        ajoutes[carte] = noms
        messages.append("%s : %d scrap(s), %d stations."
                        % (os.path.basename(cible), len(noms), len(stations)))
    maps = os.path.join(dossier, ident + "-maps.th")
    if ajoutes and os.path.isfile(maps):
        texte, encodage, fin = lire_texte(maps)
        for carte, noms in ajoutes.items():
            m = re.search(r"^[ \t]*map[ \t]+%s\S*[^\n]*\n" % carte, texte,
                          re.M)
            if m is None:
                messages.append("Aucune map %s… dans %s."
                                % (carte, os.path.basename(maps)))
                continue
            texte = (texte[:m.end()] + "".join("  %s\n" % n for n in noms)
                     + texte[m.end():])
        ecrire_texte(maps, texte, encodage, fin)
    if ajoutes:
        activer_dessins(dossier, ident)
    return ajoutes, messages


def activer_dessins(dossier, ident):
    """Décommente dans `-tot.th` l'appel des maps et des dessins."""
    tot = os.path.join(dossier, ident + "-tot.th")
    if not os.path.isfile(tot):
        return False
    texte, encodage, fin = lire_texte(tot)
    nouveau = re.sub(
        r"^([ \t]*)#[ \t]*(input[ \t]+\S*%s-(?:maps|plan|coupe)\.th2?)[ \t]*$"
        % re.escape(ident), r"\1\2", texte, flags=re.M)
    if nouveau != texte:
        ecrire_texte(tot, nouveau, encodage, fin)
        return True
    return False


def nettoyer_th2(texte):
    """Retire les `line` et `area` vides. Rend `(texte, lignes, aires)`.

    Vide veut dire : rien d'autre que des blancs entre le début et la fin.
    """
    lignes = texte.split("\n")
    sortie, n_l, n_a, i = [], 0, 0, 0
    while i < len(lignes):
        mot = (lignes[i].split() or [""])[0]
        if mot in ("line", "area"):
            j = i + 1
            while j < len(lignes) and not lignes[j].strip():
                j += 1
            if j < len(lignes) and lignes[j].strip() == "end" + mot:
                n_l += mot == "line"
                n_a += mot == "area"
                i = j + 1
                continue
        sortie.append(lignes[i])
        i += 1
    return "\n".join(sortie), n_l, n_a


def trouver_thconfigs(racine):
    """Tous les thconfig d'une arborescence, gabarits et `.git` exclus."""
    sortie = []
    for dossier, sous, fichiers in os.walk(racine):
        sous[:] = sorted(d for d in sous if not d.startswith("."))
        for f in sorted(fichiers):
            if (f == "thconfig" or f.endswith(".thconfig")) \
                    and "CAVENAME" not in f:
                sortie.append(os.path.join(dossier, f))
    return sortie


# ═══════════════════════════════════════════════════════════════════════
#   8) COMPILER
# ═══════════════════════════════════════════════════════════════════════

def trouver_therion(regle=None):
    """Chemin de l'exécutable, ou None : réglage, PATH, puis dossiers usuels."""
    candidats = [regle, shutil.which("therion")]
    for racine in (os.environ.get("ProgramFiles"),
                   os.environ.get("ProgramFiles(x86)"), "C:\\Program Files",
                   "C:\\Program Files (x86)", "C:\\"):
        if racine:
            candidats.append(os.path.join(racine, "Therion", "therion.exe"))
    candidats += ["/usr/bin/therion", "/usr/local/bin/therion",
                  "/opt/homebrew/bin/therion", "/opt/local/bin/therion"]
    for c in candidats:
        if c and os.path.isfile(c):
            return c
    return None


def creer_dossiers_sorties(config):
    """Crée les dossiers où les exports vont écrire. Rend les nouveaux.

    Therion crée le dossier des shapefiles mais pas ses parents : sans cela,
    `-o Outputs/gis/plan` ne donne qu'un avertissement et aucun fichier.
    """
    crees = []
    for e in config.exports():
        if not e.actif or not e.sortie:
            continue
        cible = os.path.dirname(os.path.join(
            config.dossier, e.sortie.replace("\\", "/")))
        if cible and not os.path.isdir(cible):
            os.makedirs(cible, exist_ok=True)
            crees.append(cible)
    return crees


def compiler(thconfig, executable, delai=600, ini=None):
    """Lance Therion et attend. Rend `(réussi, journal)`.

    L'entrée standard est fermée : sous Windows, Therion attend « Press ENTER
    to exit! » après une erreur, et bloquerait sans fin. `ini` est un dossier
    contenant un `therion.ini` à prendre au lieu de celui de l'utilisateur.
    """
    creer_dossiers_sorties(Thconfig.lire(thconfig))
    options = {}
    if ini:
        options["env"] = dict(os.environ, THERION=ini)
    if sys.platform.startswith("win"):
        options["creationflags"] = 0x08000000        # pas de fenêtre console
    try:
        p = subprocess.run([executable, os.path.basename(thconfig)],
                           cwd=os.path.dirname(os.path.abspath(thconfig)),
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=delai, **options)
    except subprocess.TimeoutExpired:
        return False, "Therion n'a pas fini en %d secondes." % delai
    return p.returncode == 0, decoder_sortie(p.stdout)


def decoder_sortie(brut):
    for encodage in ("utf-8", "cp1252"):
        try:
            return brut.decode(encodage)
        except UnicodeDecodeError:
            continue
    return brut.decode("latin-1")


_MESURE = r"\s*([-\d.]+)\s*(?:m|ft)?"


def lire_journal(texte):
    """Tire d'un journal Therion ce qui demande une action.

    Rend un dict : `version`, `erreurs` et `avertissements` — listes de dicts
    `fichier`, `ligne`, `message` —, `boucles`, `erreur_moyenne`, `fichiers`
    écrits.
    """
    r = dict(version=None, erreurs=[], avertissements=[], boucles=[],
             erreur_moyenne=None, fichiers=[])
    m = re.search(r"^therion\s+([\d.]+)", texte, re.M)
    r["version"] = m.group(1) if m else None
    vus = set()
    for m in re.finditer(r"(?:therion:\s*)?(error|warning) -- (.*)", texte):
        genre, reste = m.group(1), m.group(2).strip()
        if (genre, reste) in vus:
            continue
        vus.add((genre, reste))
        lieu = re.match(r"(.+?) \[(\d+)\] -- (.*)", reste)
        r["erreurs" if genre == "error" else "avertissements"].append(dict(
            fichier=lieu.group(1) if lieu else None,
            ligne=int(lieu.group(2)) if lieu else None,
            message=lieu.group(3) if lieu else reste))
    # la liste des relevés sans date suit l'avertissement, un par ligne
    m = re.search(r"^undated surveys:\s*\n((?:[^\s:]+\s*\n)+)", texte, re.M)
    if m:
        for a in r["avertissements"]:
            if "used for undated surveys" in a["message"]:
                a["message"] += " -- " + ", ".join(m.group(1).split())
    # « cavern exit code » ne dit rien : la raison est dans son journal
    raisons = _erreurs_cavern(texte)
    if raisons:
        r["avertissements"] = [a for a in r["avertissements"]
                               if "cavern exit code" not in a["message"]]
        r["avertissements"] += raisons
    m = re.search(r"average loop error:\s*([\d.]+)%", texte)
    r["erreur_moyenne"] = float(m.group(1)) if m else None
    # pdfTeX coupe ses messages à 79 colonnes : on recolle avant de lire
    m = re.search(r"!pdfTeX error:(.*?)==> Fatal", texte, re.S)
    if m:
        detail = "pdfTeX: " + m.group(1).replace("\r", "").replace(
            "\n", "").strip()
        r["erreurs"] = [e for e in r["erreurs"]
                        if "pdftex exit code" not in e["message"]]
        r["erreurs"].append(dict(fichier=None, ligne=None, message=detail))
    r["fichiers"] = re.findall(r"^writing (.+?) \.\.\.", texte, re.M)
    vues = set()
    for m in re.finditer(r"^\s*([\d.]+)%" + _MESURE * 2 + r"\s+(\d+)"
                         + _MESURE * 3 + r"\s+\[(.*)\]\s*$", texte, re.M):
        if m.group(0) in vues:
            continue
        vues.add(m.group(0))
        r["boucles"].append(dict(
            relative=float(m.group(1)), absolue=float(m.group(2)),
            longueur=float(m.group(3)), visees=int(m.group(4)),
            dx=float(m.group(5)), dy=float(m.group(6)), dz=float(m.group(7)),
            stations=_stations_boucle(m.group(8)),
            pas=_pas_boucle(m.group(8))))
    r["boucles"].sort(key=lambda b: -b["absolue"])
    return r


def _erreurs_cavern(texte):
    """Erreurs de Survex, avec la station et la ligne du `.th` en cause."""
    sortie, vues = [], set()
    transcription = texte[texte.rfind("## transcription ##"):] \
        if "## transcription ##" in texte else ""
    for m in re.finditer(r"^\s*(\d+)> .*?: error: (.+)\n\s*(\d+)>\s*\*fix",
                         texte, re.M):
        if m.group(0) in vues:
            continue
        vues.add(m.group(0))
        lieu = re.search(r"^\s*%s> input:\d+ -- (.+?) \[(\d+)\]\s*$"
                         % m.group(1), transcription, re.M)
        station = re.search(r"^\s*%s> \d+ : (.+?)\s*$" % m.group(3),
                            transcription, re.M)
        sortie.append(dict(
            fichier=lieu.group(1) if lieu else None,
            ligne=int(lieu.group(2)) if lieu else None,
            message="cavern: %s -- %s" % (
                m.group(2).strip(), station.group(1) if station else "?")))
    return sortie


def _noms_boucle(texte):
    """`0@a - 2 = 1@b` → `[(nom complet, signe qui précède)]` : le survey reste
    celui d'avant tant qu'il ne change pas."""
    survey, sortie, signe = "", [], ""
    for mot in re.split(r"\s+([-=])\s+", texte.strip()):
        mot = mot.strip()
        if mot in ("-", "="):
            signe = mot
        elif mot:
            station, arobase, ou = mot.partition("@")
            if arobase:
                survey = ou
            sortie.append((station + ("@" + survey if survey else ""), signe))
    return sortie


def _stations_boucle(texte):
    return [nom for nom, _signe in _noms_boucle(texte)]


def _pas_boucle(texte):
    """Les visées de la boucle, sans les `equate` : `[(de, vers)]`."""
    noms = _noms_boucle(texte)
    return [(a[0], b[0]) for a, b in zip(noms, noms[1:]) if b[1] == "-"]


# ═══════════════════════════════════════════════════════════════════════
#   9) CAUSE DES BOUCLES QUI FERMENT MAL
# ═══════════════════════════════════════════════════════════════════════

def lire_visees_sql(texte):
    """Visées mesurées d'un `export database` : `{(de, vers): (L, az, pente)}`.

    Les autres exports ne donnent que les visées déjà corrigées par la
    fermeture des boucles ; ici, ce sont les mesures.
    """
    surveys = {int(i): (int(parent), nom) for i, parent, nom in re.findall(
        r"into SURVEY values \((\d+), (\d+), '((?:[^']|'')*)'", texte)}

    def complet(i):
        noms = []
        while i in surveys and surveys[i][1]:
            noms.append(surveys[i][1])
            i = surveys[i][0]
        return ".".join(noms)

    chemins = {}
    stations = {}
    for i, nom, survey in re.findall(
            r"into STATION values \((\d+), '((?:[^']|'')*)', (\d+),", texte):
        if survey not in chemins:
            chemins[survey] = complet(int(survey))
        stations[i] = nom.replace("''", "'") + (
            "@" + chemins[survey] if chemins[survey] else "")
    visees = {}
    for de, vers, longueur, azimut, pente in re.findall(
            r"into SHOT values \(\d+, (\d+), (\d+), \d+, ([-\d.]+), "
            r"([-\d.]+), ([-\d.]+),", texte):
        if de in stations and vers in stations:
            visees.setdefault((stations[de], stations[vers]), (
                float(longueur), float(azimut), float(pente)))
    return visees


def _vecteur(longueur, azimut, pente):
    a, p = math.radians(azimut), math.radians(pente)
    return (longueur * math.cos(p) * math.sin(a),
            longueur * math.cos(p) * math.cos(a), longueur * math.sin(p))


def cause_boucle(boucle, visees):
    """Ce qui peut expliquer l'erreur d'une boucle. Rend une liste de dicts.

    * `points_fixes` : la « boucle » relie deux stations fixées ; leurs
      coordonnées sont en cause autant que les visées ;
    * `sans_pente` : des visées qui se suivent ont toutes une pente de 0,00° :
      signe d'un relevé repris d'un plan, sans dénivelé ;
    * `faute` : en corrigeant **une** visée (sens, signe de la pente, azimut
      retourné), l'erreur tombe sous 15 %. Au-delà, le hasard en trouve autant :
      sur de vraies boucles de 50 à 240 visées, des erreurs tirées au sort en
      « expliquent » une fois sur trois à 35 %, moins d'une fois sur dix à
      15 %. Rien n'est cherché s'il y a des visées sans pente, qui suffisent à
      tout expliquer.
    """
    pas = []
    for de, vers in boucle["pas"]:
        if (de, vers) in visees:
            pas.append((de, vers, visees[(de, vers)], 1))
        elif (vers, de) in visees:
            pas.append((vers, de, visees[(vers, de)], -1))
    causes = []
    if boucle["stations"] and boucle["stations"][0] != boucle["stations"][-1]:
        causes.append(dict(genre="points_fixes",
                           stations=(boucle["stations"][0],
                                     boucle["stations"][-1])))
    # ── visées sans dénivelé ────────────────────────────────────────
    series, serie = [], []
    for p in pas + [None]:
        if p is not None and p[2][2] == 0 and p[2][0] > 0:
            serie.append(p)
            continue
        if len(serie) >= 3:
            series.append(serie)
        serie = []
    vertical = abs(boucle["dz"]) >= 0.5 * boucle["absolue"]
    if series and vertical and boucle["absolue"] >= 1:
        series.sort(key=lambda x: -sum(p[2][0] for p in x))
        causes.append(dict(
            genre="sans_pente",
            nombre=sum(len(x) for x in series),
            longueur=sum(p[2][0] for x in series for p in x),
            series=[(x[0], x[-1], len(x), sum(p[2][0] for p in x))
                    for x in series]))
    # ── faute sur une seule visée ───────────────────────────────────
    erreur = (-boucle["dx"], -boucle["dy"], -boucle["dz"])
    if boucle["absolue"] >= 1 and \
            not any(c["genre"] == "sans_pente" for c in causes):
        essais = []
        for de, vers, mesure, sens in pas:
            v = [sens * c for c in _vecteur(*mesure)]
            for genre, ecart in (
                    ("pente de signe contraire", (0, 0, 2 * v[2])),
                    ("visée notée à l'envers", [2 * c for c in v]),
                    ("azimut retourné de 180°", (2 * v[0], 2 * v[1], 0))):
                reste = math.sqrt(sum((a - b) ** 2
                                      for a, b in zip(erreur, ecart)))
                essais.append((reste, genre, de, vers, mesure))
        essais.sort(key=lambda e: e[0])
        retenus, vus = [], set()
        for e in essais:
            if e[0] > 0.15 * boucle["absolue"] or len(retenus) == 3:
                break
            if (e[2], e[3]) not in vus:
                vus.add((e[2], e[3]))
                retenus.append(dict(reste=e[0], faute=e[1], de=e[2],
                                    vers=e[3], mesure=e[4]))
        if retenus:
            causes.append(dict(genre="faute", visees=retenus))
    return causes


def thconfig_des_mesures(config, sortie):
    """Un thconfig minimal, qui ne produit que les mesures de `config`."""
    lignes = ["encoding utf-8"]
    systeme = config.generale("cs")
    if systeme:
        lignes.append("cs %s" % systeme)
    for c in config.commandes():
        if c.actif and c.nom == "source" and len(c.mots) > 1:
            chemin = os.path.join(config.dossier,
                                  nu(c.mots[1]).replace("\\", "/"))
            lignes.append('source "%s"' % chemin.replace("\\", "/"))
    lignes.append('export database -o "%s"' % sortie.replace("\\", "/"))
    return "\n".join(lignes) + "\n"


def preparer_mesures(config, dossier):
    """Écrit dans `dossier` de quoi relire les mesures. Rend `(thconfig, sql)`.

    Le `therion.ini` posé à côté fait fermer les boucles par Therion et non par
    Survex : le résultat ne sert pas ici, et sur un réseau de 10 500 visées
    (88 000 avec les antennes) cela prend 20 s au lieu de près de 3 min, pour
    des mesures identiques. Therion le trouve par la variable
    d'environnement THERION.
    """
    sortie = os.path.join(dossier, "mesures.sql")
    fichier = os.path.join(dossier, "mesures.thconfig")
    with open(fichier, "w", encoding="utf-8") as f:
        f.write(thconfig_des_mesures(config, sortie))
    with open(os.path.join(dossier, "therion.ini"), "w") as f:
        f.write("loop-closure therion\n")
    return fichier, sortie


def causes_depuis_mesures(sortie, journal, boucles):
    """Une liste de causes par boucle, depuis le SQL de `preparer_mesures`."""
    if not os.path.isfile(sortie):
        erreurs = lire_journal(journal)["erreurs"]
        raise RuntimeError(erreurs[0]["message"] if erreurs
                           else "Therion n'a pas rendu les mesures.")
    visees = lire_visees_sql(lire_texte(sortie)[0])
    return [cause_boucle(b, visees) for b in boucles]


def causes_des_boucles(config, executable, boucles):
    """Relit les mesures avec Therion et cherche la cause de chaque boucle.

    Tout se passe dans un dossier temporaire : rien n'est écrit dans le projet.
    """
    with tempfile.TemporaryDirectory(prefix="speleotools_") as dossier:
        fichier, sortie = preparer_mesures(config, dossier)
        _ok, journal = compiler(fichier, executable, ini=dossier)
        return causes_depuis_mesures(sortie, journal, boucles)


#: Traductions des erreurs les plus fréquentes, avec la marche à suivre.
_AIDES = (
    (r"invalid keyword -- (.*)",
     "Nom refusé : « {0} ». Un nom de survey, de map ou de scrap n'accepte "
     "que des lettres sans accent, des chiffres, _ et -."),
    (r"can't open file for input -- (.*)",
     "Fichier introuvable : « {0} ». Vérifiez le chemin et les majuscules."),
    (r"can not connect (.*) to centerline network",
     "La station {0} n'est reliée à rien : il manque une visée, un equate, "
     "ou un fix."),
    (r"object does not exist -- (.*)|object not found -- (.*)",
     "« {0} » n'existe pas : nom mal écrit, ou fichier non appelé par input."),
    (r"survey does not exist -- (.*)", "Le survey « {0} » n'existe pas."),
    (r"station does not exist -- (.*)", "La station « {0} » n'existe pas."),
    (r"cannot find image file (.*)",
     "Image introuvable : « {0} ». Elle est appelée par map-image, ou par un "
     "bloc de code."),
    (r"pdfTeX: .*open.*output|I can't write on file `(.*?)'",
     "Le PDF ne peut pas être écrit : fermez-le dans votre lecteur."),
    (r"(\S+) -- invalid scrap outline",
     "Contour de {0} mal fermé : ses galeries ne seront ni remplies ni "
     "découpées. Vérifiez le sens des parois et -outline."),
    (r"(\S+) -- multiple scrap outer outlines",
     "{0} a plusieurs contours extérieurs : Therion n'en garde qu'un. "
     "Coupez-le en plusieurs scraps, ou mettez -outline in ou none sur les "
     "parois intérieures."),
    (r"magnetic declination calculated for dates outside",
     "Relevé plus récent que le modèle magnétique de ce Therion : la "
     "déclinaison est extrapolée. Une version à jour l'évite."),
    (r"not georeferenced -- unable to export KML",
     "Pas de coordonnées : l'export pour Google Earth est impossible."),
    (r"can't open (.*) for output",
     "Impossible d'écrire « {0} » : le dossier n'existe pas, ou le fichier "
     "est ouvert ailleurs (PDF affiché, couche chargée dans QGIS)."),
    (r"missing scrap scale|scrap without scale|zero scaling",
     "Un scrap n'a ni échelle ni assez de stations : il en faut au moins "
     "deux."),
    (r"invalid coordinate system -- (.*)",
     "Système de coordonnées inconnu : « {0} ». En France, EPSG:2154."),
    (r"year (\d+) magnetic declination used for undated surveys(?: -- (.*))?",
     "Relevés sans date : {2}. Therion leur applique la déclinaison magnétique "
     "de {1}. Ajoutez « date » dans leur centreline."),
    (r"cavern: Station already fixed.* -- (.*)",
     "{0} est fixée deux fois, avec des coordonnées différentes. Si ce sont "
     "deux cavités, donnez-leur deux noms."),
    (r"cavern exit code",
     "Survex a signalé une erreur : voyez « cavern log file » dans "
     "therion.log. Sans gravité si le projet n'a pas de visée."),
    (r"error reading bitmap -- file not found -- (.*)",
     "Image de surface introuvable : « {0} »."),
    (r"equate used to define new station \((.*)\)",
     "L'equate cite {0}, qu'aucune visée n'atteint : nom mal écrit, ou relevé "
     "où elle manque."),
    (r"unknown option -- (.*)",
     "Option inconnue : « {0} ». Si c'est un titre, il manque -title devant."),
    (r"invalid reference -- (.*)",
     "« {0} » n'existe pas ici : nom mal écrit, ou fichier non appelé."),
    (r"layout not .*-- (.*)", "La mise en page « {0} » n'existe pas."),
)


def expliquer(message, dossier=None):
    """Le message de Therion en français, ou une chaîne vide.

    `dossier`, celui du fichier qui fait l'appel, permet de dire où se trouve
    un fichier que Therion ne voit pas.
    """
    for motif, aide in _AIDES:
        m = re.search(motif, message)
        if m:
            groupes = [(g or "").strip('" ') for g in m.groups()]
            texte = aide.format(next((g for g in groupes if g), ""), *groupes)
            if dossier and "can't open file for input" in message:
                texte += _ou_est(groupes[0], dossier)
            elif dossier and "layout not found" in message:
                texte += _layout_defini(texte.split("« ")[1].split(" »")[0],
                                        dossier)
            return texte
    return ""


def _layout_defini(nom, dossier, niveaux=6):
    """« Il est défini dans ../../config.thc », cherché en remontant."""
    motif = re.compile(r"^[ \t]*layout[ \t]+%s[ \t]*\r?$" % re.escape(nom),
                       re.M)
    ici = os.path.abspath(dossier)
    for _ in range(niveaux):
        try:
            fichiers = sorted(os.listdir(ici))
        except OSError:
            break
        for f in fichiers:
            chemin = os.path.join(ici, f)
            if f.lower().endswith(".thc") and motif.search(
                    lire_texte(chemin)[0]):
                return (" Elle est définie dans un fichier que ce thconfig "
                        "n'appelle pas : ajoutez « input %s »."
                        % os.path.relpath(chemin, dossier).replace("\\", "/"))
        if os.path.dirname(ici) == ici:
            break
        ici = os.path.dirname(ici)
    return ""


def _ou_est(fichier, dossier, limite=4000):
    """« Il est dans Data/ », ou « il s'écrit p200.th »."""
    nom = os.path.basename(fichier.replace("\\", "/")).lower()
    trouves, vus = [], 0
    for ici, sous, fichiers in os.walk(dossier):
        sous[:] = sorted(d for d in sous if not d.startswith("."))
        for f in fichiers:
            vus += 1
            if f.lower() == nom:
                trouves.append(os.path.relpath(os.path.join(ici, f), dossier)
                               .replace("\\", "/"))
        if vus > limite:
            break
    if not trouves:
        return ""
    return " Il y a un « %s » : est-ce lui ?" % min(trouves, key=len)
