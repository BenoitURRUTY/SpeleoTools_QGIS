# -*- coding: utf-8 -*-
"""Conversion des relevés spéléo de tous les logiciels vers Therion.

    from conversion import ouvrir, convertir
    releve = ouvrir("grotte.tro")
    bilan = convertir(releve, "D:/topos")

Aucune dépendance à QGIS ; numpy pour TopoCalc'R seulement.
"""
import datetime
import os
import re
import shutil

from .modele import (ErreurFormat, Releve, Cavite, bilan, assembler,
                     lire_octets, nom_fichier, noms_distincts, nom_survey,
                     separer_isoles, texte_cavite)

__all__ = ["ErreurFormat", "FORMATS", "ouvrir", "convertir", "bilan",
           "filtre_fichiers", "reconnaitre", "nom_fichier"]


class Format:
    def __init__(self, cle, nom, extensions, module, fonction="lire",
                 controle="", note=""):
        self.cle, self.nom, self.extensions = cle, nom, extensions
        self.module, self.fonction = module, fonction
        # "reel" : comparé à de vrais fichiers ; "doc" : documentation seule
        self.controle = controle
        self.note = note

    def lire(self, chemin, **options):
        from importlib import import_module
        m = import_module("." + self.module, __name__)
        return getattr(m, self.fonction)(chemin, **options)


FORMATS = (
    Format("visualtopo", "Visual Topo", (".tro",), "visualtopo", "lire_tro",
           "reel"),
    Format("visualtopo_xml", "Visual Topo 5.13 et plus", (".trox",),
           "visualtopo", "lire_trox", "doc"),
    Format("topocalcr", "TopoCalc'R", (".cav",), "topocalcr", "lire",
           "reel"),
    Format("topodroid", "TopoDroid", (".zip", ".sql"), "topodroid", "lire",
           "reel"),
    Format("compass", "Compass", (".dat", ".dat1", ".mak", ".clp"),
           "compass", "lire", "reel"),
    Format("toporobot", "Toporobot", (".text", ".tab"), "toporobot", "lire",
           "doc"),
    Format("ghtopo", "GHTopo", (".gtx",), "toporobot", "lire_gtx", "doc"),
    Format("pockettopo", "PocketTopo", (".top",), "pockettopo", "lire_top",
           "doc"),
    Format("pockettopo_txt", "PocketTopo (export texte)", (".txt",),
           "pockettopo", "lire_txt", "doc"),
    Format("survex", "Survex", (".svx",), "survex", "lire", "doc"),
    Format("therion", "Therion", (".th", ".thconfig"), "therion", "lire",
           "reel"),
    Format("walls", "Walls", (".srv", ".wpj"), "walls", "lire", "doc"),
    Format("csurvey", "cSurvey", (".csx", ".csz"), "csurvey", "lire", "doc"),
    Format("resultat", "Survex ou Compass calculé (.3d, .plt)",
           (".3d", ".plt"), "resultat", "lire", "doc"),
    Format("tableur", "Tableur", (".xlsx", ".xls", ".ods", ".csv", ".tsv",
                                  ".txt"), "tableur", "lire", "reel"),
)
PAR_CLE = {f.cle: f for f in FORMATS}


def filtre_fichiers():
    """Filtre pour une boîte « Ouvrir » de Qt."""
    ext, t = [], []
    for f in FORMATS:
        m = ["*" + e for e in f.extensions]
        ext += [e for e in m if e not in ext]
        t.append("%s (%s)" % (f.nom.split(" (")[0], " ".join(m)))
    return ";;".join(["Topographies (%s)" % " ".join(ext)] + t
                     + ["Tous (*)"])


def reconnaitre(chemin):
    """Format d'un fichier, d'après son contenu puis son extension."""
    e = os.path.splitext(chemin)[1].lower()
    b = lire_octets(chemin)[:6000]
    if b[:3] == b"Top" and e == ".top":
        return PAR_CLE["pockettopo"]
    if re.search(rb"Version\d{2,3}", b[:80]) and e != ".tro":
        return PAR_CLE["topocalcr"]
    if b[:4] == b"PK\x03\x04":
        if e == ".csz":
            return PAR_CLE["csurvey"]
        import zipfile
        try:
            with zipfile.ZipFile(chemin) as z:
                n = [os.path.basename(q).lower() for q in z.namelist()]
        except zipfile.BadZipFile:
            n = []
        if "survey.sql" in n:
            return PAR_CLE["topodroid"]
        if "workbook.xml" in n or "content.xml" in n:
            return PAR_CLE["tableur"]
    if b[:4] == b"\xd0\xcf\x11\xe0":
        return PAR_CLE["tableur"]
    if re.search(rb"SURVEY NAME:", b) and re.search(rb"DECLINATION:", b):
        return PAR_CLE["compass"]
    if re.search(rb"(?m)^Param\s+(Deca|Topo)", b) and re.search(
            rb"(?m)^Version", b):
        return PAR_CLE["visualtopo"]
    if b"<VisualTopo" in b:
        return PAR_CLE["visualtopo_xml"]
    if re.search(rb"<csurvey", b, re.I):
        return PAR_CLE["csurvey"]
    if b"INSERT into surveys" in b or b"INSERT into shots" in b:
        return PAR_CLE["topodroid"]
    if re.match(rb"(\xef\xbb\xbf)?[^\r\n]*\(\s*(m|feet)\s*,\s*(360|400)", b):
        return PAR_CLE["pockettopo_txt"]
    if re.search(rb"(?m)^\s*-6\s+1\s+1\s", b) and e != ".csv":
        return PAR_CLE["toporobot"]
    if e in (".th", ".thconfig", ".thc"):
        return PAR_CLE["therion"]
    if b[:9] == b"Survex 3D":
        return PAR_CLE["resultat"]
    if e in NON_LUS:
        raise ErreurFormat(NON_LUS[e])
    for f in FORMATS:
        if e in f.extensions and f.cle not in ("pockettopo_txt",):
            return f
    raise ErreurFormat("extension « %s » inconnue. Formats lus : %s." % (
        e or "aucune", ", ".join(f.nom for f in FORMATS)))


NON_LUS = {
    ".xtb": "GHTopo : enregistrez-le au format .gtx ou exportez-le en .tab.",
    ".tdr": "un croquis TopoDroid seul ne contient pas de visées : prenez "
            "l'archive .zip du levé.",
    ".lox": "un modèle Loch ne contient plus les mesures.",
    ".kml": "un KML ne contient plus les mesures.",
    ".dxf": "un DXF ne contient plus les mesures."}


def ouvrir(chemin, format_=None, **options):
    """Lit un fichier et rend un `Releve`."""
    if not os.path.isfile(chemin):
        raise ErreurFormat("fichier introuvable : %s" % chemin)
    f = PAR_CLE[format_] if format_ else reconnaitre(chemin)
    r = f.lire(chemin, **options)
    r.cle = f.cle
    r.controle = f.controle
    return r


# ── écriture d'un dossier Therion ───────────────────────────────────────
def _ecrire(chemin, lignes_):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8", newline="\n") as f:
        f.write(lignes_ if isinstance(lignes_, str)
                else "\n".join(lignes_).rstrip("\n") + "\n")


def _reference(c, station):
    return "%s@%s" % (c.noms(station), c.ident)


def _copies(sources):
    """Nom de chaque fichier d'origine dans le dossier Source, sans doublon."""
    r, pris = {}, set()
    for s in sources:
        b = n = os.path.basename(s)
        k = 1
        while n.lower() in pris:
            k += 1
            n = "%d_%s" % (k, b)
        pris.add(n.lower())
        r[s] = n
    return r


class _Dessins:
    """Bilan des dessins écrits pendant une conversion."""

    def __init__(self, releve):
        self.releve = releve
        self.contours, self.scraps = [0, 0, 0], []
        self.long = self.couvert = 0.0
        self.perdus = 0

    def ajouter(self, c, d):
        if d.get("erreur"):
            self.releve.avertir("%s : dessin fermé par la méthode simple (%s)."
                                % (c.titre, d["erreur"]))
        self.perdus += d["perdus"]
        self.long += d.get("long", 0.0)
        self.couvert += d.get("couverture", 0.0)
        self.contours = [a + b for a, b in zip(self.contours, d.get(
            "contours", (0, 0, 0)))]
        if c.appelee:
            self.scraps += [dict(s, ref="%s@%s" % (s["nom"], c.ident))
                            for s in d["scraps"]]

    def conclure(self):
        if self.scraps:
            self.releve.informer("Dessin en plan : %d scraps%s%s." % (
                len(self.scraps), ", galerie fermée entre ses parois sur "
                "%.0f %% du cheminement dessiné" % (
                    100 * self.couvert / self.long) if self.long else "",
                ", contours %d bons, %d partiels, %d à reprendre à la main"
                % tuple(self.contours) if any(self.contours) else ""))
        if self.perdus:
            self.releve.avertir(
                "%d trait(s) de dessin trop loin de toute galerie fermée, non "
                "repris : à redessiner." % self.perdus)


def _ecrire_cavite(c, base, entete, releve, D, dessins=True):
    """Écrit le .th d'une cavité, et son .th2 si elle a un dessin."""
    texte_cavite(c)                     # fixe les noms de stations
    suite, fichiers = [], []
    if dessins and c.dessin is not None:
        from .topocalcr_dessin import carte
        noms = c.noms
        if c.stations is not None:      # visées reprises d'une autre source
            noms = lambda n: c.noms(n) if n in c.stations or c.raccord(
                n) else None
        d = c.dessin.ecrire(c.ident, noms)
        D.ajouter(c, d)
        if d["scraps"]:
            _ecrire(base + ".th2", d["texte"])
            fichiers.append(base + ".th2")
            suite = ["  input %s.th2" % c.ident, "", "  map M-%s" % c.ident
                     ] + ["    " + n for n in carte(d["scraps"])] + [
                         "  endmap", ""]
            if c.stations is not None:
                releve.egalites += [((c, n), c.raccord(n)) for n in sorted(
                    c.dessin.employees - c.stations)]
    _ecrire(base + ".th", entete + texte_cavite(c, suite=suite))
    return fichiers + [base + ".th"]


def convertir(releve, dossier, nom=None, version="", dessins=True):
    """Écrit le relevé dans `dossier/nom` ; rend un dict.

    - `nom.th` : le relevé, ou la liste des cavités s'il y en a plusieurs ;
    - `nom.thconfig` : prêt à compiler (modèle 3D, base de données) ;
    - `Source/` : copie du fichier d'origine ;
    - `CONVERSION.txt` : ce qui a été lu, supposé, laissé de côté.

    Le dossier ne doit pas exister : rien n'est jamais écrasé.
    """
    ident = nom_survey(nom or nom_fichier(releve.source), "releve")
    cible = os.path.join(dossier, ident)
    if os.path.isdir(cible) and os.listdir(cible):
        raise FileExistsError(
            "Le dossier « %s » existe déjà et n'est pas vide : choisissez un "
            "autre nom. Rien n'a été écrit." % cible)
    nulles = [v for c in releve.toutes() for v in c.visees()
              if v.vers == v.de and v.longueur > 0.05]
    if nulles:
        releve.avertir("%d visée(s) d'une station vers elle-même, non "
                       "écrites : %s." % (len(nulles), ", ".join(
                           "%s (%.2f m)" % (v.de, v.longueur)
                           for v in nulles[:5])))
    chiffres = bilan(releve)
    jour = datetime.date.today().strftime("%d/%m/%Y")
    sources = getattr(releve, "sources", None) or [releve.source]
    copies = _copies(sources)

    def entete(c=None):
        s = c is not None and c.source
        return ["encoding utf-8", "# %s par SpeleoTools %s le %s" % (
            releve.format if len(sources) > 1 else
            "Converti de " + releve.format, version, jour)] + [
                "# Fichier d'origine : Source/%s" % copies[q]
                for q in ([s] if s else sources)] + [""]
    isolees, fichiers = list(getattr(releve, "isolees", ())), []
    for c in releve.cavites if not hasattr(releve, "isolees") else ():
        n = len(c.fixes)
        for s, L in separer_isoles(c):
            isolees += [(c, s, v) for v in L]
        if len(c.fixes) < n:
            releve.avertir("%s : %d point(s) de coordonnées sur des stations "
                           "absentes des visées, gardés en commentaire."
                           % (c.titre, n - len(c.fixes)))
    plusieurs = len(releve.cavites) > 1
    noms_distincts(releve.cavites)
    if not plusieurs:
        releve.cavites[0].ident = ident
    D = _Dessins(releve)
    for c in releve.cavites:
        base = os.path.join(cible, "Cavites", c.ident) if plusieurs \
            else os.path.join(cible, ident)
        fichiers += _ecrire_cavite(c, base, entete(c), releve, D, dessins)
    scraps = D.scraps
    principal = os.path.join(cible, ident + ".th")
    from .topocalcr_dessin import carte
    dessinees = [c for c in releve.cavites if c.appelee
                 and os.path.isfile(os.path.join(
                     cible, "Cavites" if plusieurs else "", c.ident
                     + ".th2"))]
    if plusieurs:
        o = entete() + ["survey %s -title \"%s\"" % (
            ident, ident.replace("_", " ")), ""]
        o += ["  %sinput Cavites/%s.th%s" % (
            ("", c.ident, "") if c.appelee else
            ("# ", c.ident, "  # sans lien avec le reste : ajoutez un equate, "
             "puis enlevez le #")) for c in releve.cavites]
        o.append("")
        for (a, x), (b, y) in releve.egalites:
            o.append("  %sequate %s %s" % (
                "" if a.appelee and b.appelee else "# ",
                _reference(a, x), _reference(b, y)))
        if dessinees:
            o += ["", "  # De haut en bas ; « break » passe à la couche du "
                  "dessous.", "  map M-tout"] + [
                "    " + n for n in carte(scraps)] + ["  endmap"]
        _ecrire(principal, o + ["", "endsurvey"])
        fichiers.append(principal)
    if isolees:
        p = os.path.join(cible, "visees_sans_lien.th")
        o = entete() + ["# Visées qu'aucun lien ne rattache au reste : Therion "
                      "ne peut pas les placer.", "# Ce fichier n'est appelé "
                      "nulle part. Retrouvez le lien, puis recopiez-les.", ""]
        for c, s, v in isolees:
            o.append("# %s : %s %s %.2f %.1f %.1f %s" % (
                c.titre, v.de, v.vers or ".", v.longueur, v.azimut or 0,
                v.pente or 0, v.commentaire))
        _ecrire(p, o)
        fichiers.append(p)
        n = len([1 for _c, _s, v in isolees if v.vers])
        releve.avertir("%d visée(s) et %d antenne(s) sans lien avec le reste "
                       "du réseau, mises à part dans visees_sans_lien.th."
                       % (n, len(isolees) - n))
    config = os.path.join(cible, ident + ".thconfig")
    _ecrire(config, _thconfig(ident, releve, dessinees, plusieurs))
    os.makedirs(os.path.join(cible, "Outputs"), exist_ok=True)
    os.makedirs(os.path.join(cible, "Source"), exist_ok=True)
    for q in sources:
        shutil.copy2(q, os.path.join(cible, "Source", copies[q]))
    for c in releve.toutes():
        for f in c.imports:
            d = os.path.join(cible, f)
            if not os.path.isfile(d):
                shutil.copy2(releve.source, d)
    _boucles(releve)
    D.conclure()
    changes = [q for c in releve.toutes() if hasattr(c, "noms")
               for q in c.noms.changes()]
    if changes:
        releve.informer("%d nom(s) de station modifiés pour Therion : %s%s"
                        % (len(changes), ", ".join(
                            "%s → %s" % q for q in changes[:6]),
                           "…" if len(changes) > 6 else ""))
    if hasattr(releve, "synthese"):
        releve.synthese.provenance(os.path.join(cible, "PROVENANCE.csv"))
    rapport = os.path.join(cible, "CONVERSION.txt")
    _ecrire(rapport, compte_rendu(releve, chiffres, version, jour))
    return dict(dossier=cible, thconfig=config, th=principal,
                rapport=rapport, fichiers=fichiers + [config, rapport],
                bilan=chiffres)


def _boucles(releve):
    """Signale les boucles qui ferment très mal : souvent un nom en double."""
    M = []
    for c in releve.toutes():
        if not c.seances:
            continue
        for e, l, a, b in assembler(c)[2]:
            if e > 2 and e > 0.05 * l:
                M.append((e, l, a, b, c.titre))
    M.sort(reverse=True)
    if M:
        releve.avertir(
            "%d boucle(s) ferment mal, à plus de 5 %% et 2 m : le même nom "
            "sert peut-être à deux stations. %s" % (len(M), " ; ".join(
                "%s, vers %s–%s : %.1f m sur %.0f m" % (t, a, b, e, l)
                for e, l, a, b, t in M[:5])))


def _thconfig(ident, releve, dessinees, plusieurs):
    o = ["encoding utf-8", "source %s.th" % ident, "",
         "export model -o Outputs/%s.lox" % ident,
         "export model -fmt survex -o Outputs/%s.3d" % ident,
         "export database -fmt sql -o Outputs/%s.sql" % ident,
         "# couches 3D pour QGIS", "export model -fmt esri -o Outputs/gis"]
    if dessinees:
        cs = next((c.cs for c in releve.cavites if c.cs), None)
        carte = "M-tout" if plusieurs else "M-" + ident
        o += ["", "layout dessin"] + (["  cs " + cs] if cs else []) + [
            "  scale 1 1000", "  base-scale 1 500",
            "  # une seule teinte : les galeries du dessus masquent en partie "
            "celles du dessous", "  color map-fg [100 100 80]",
            "  transparency on", "  opacity 85", "  symbol-hide point "
            "station", "  legend off", "  scale-bar 100 m", "endlayout", "",
            "# Plan : enlevez les « # » des deux lignes. Long sur un grand "
            "réseau.",
            "# select %s@%s" % (carte, ident),
            "# export map -proj plan -layout dessin -o Outputs/%s_plan.pdf"
            % ident]
    return o + [""]


def compte_rendu(releve, b, version, jour):
    o = ["CONVERSION VERS THERION", "",
         "Fichier : " + os.path.basename(releve.source)
         if not hasattr(releve, "synthese") else "Sources, par priorité : "
         + ", ".join(os.path.basename(s) for s in releve.sources),
         "Format : " + releve.format,
         "Converti le %s par SpeleoTools %s" % (jour, version), ""]
    if getattr(releve, "controle", "") == "doc":
        o += ["ATTENTION : la lecture de ce format suit sa documentation, "
              "mais n'a pas pu être essayée", "sur un vrai fichier. Comparez "
              "ces chiffres à ceux du logiciel d'origine.", ""]
    o += ["Cavités : %d" % b["cavites"], "Séances : %d" % b["seances"],
          "Visées : %d" % b["visees"], "Antennes : %d" % b["antennes"],
          "Stations : %d" % b["stations"],
          "Longueur topographiée : %.1f m" % b["longueur"],
          "Dénivelé du plus grand morceau : %.1f m" % b["denivele"],
          "Boucles : %d" % b["boucles"],
          "Points de coordonnées connues : %d" % b["fixes"], ""]
    for titre, L in (("À VÉRIFIER", releve.avertissements),
                     ("POUR INFORMATION", releve.infos)):
        if L:
            o += [titre, ""] + ["- " + q for q in L] + [""]
    o += ["DÉTAIL", ""]
    for c in releve.toutes():
        n = [v for v in c.visees() if v.vers is not None]
        if n or c.imports:
            o.append("- %s : %d visées, %.1f m, %d séances%s" % (
                c.titre, len(n), sum(v.longueur for v in n
                                     if not v.surface and not v.double),
                len([s for s in c.seances if s.visees]),
                "" if c.fixes else ", sans coordonnées"))
    return o


del Releve, Cavite
