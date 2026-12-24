# -*- coding: utf-8 -*-
"""Visual Topo : .tro (texte, versions 4 et 5) et .trox (XML, 5.13 et plus).

Sources : documentation de Visual Topo 4.9 (unités, étalonnage du topofil en
centimètres par graduation, tour de compteur à 100000, sens des visées et des
largeurs), sources de GHTopo pour les champs du .trox et le zéro zénithal du
Vulcain, et fichiers réels des versions 4.4 à 5.12.
"""
import math
import re
import xml.etree.ElementTree as ET

from .modele import (Cavite, ErreurFormat, Releve, Seance, Visee, decoder,
                     degres_minutes, ecrire, faire_date, lignes, lire_octets,
                     nombre)

# UTM31 et UTM31E donnent la même chose que l'UTM 31 WGS84 (contrôlé au GNSS
# sur quatre entrées) ; LT3 est la zone Lambert III.
PROJECTIONS = {"LT1": "EPSG:27571", "LT2": "EPSG:27572", "LT2E": "EPSG:27572",
               "LT3": "EPSG:27573", "LT4": "EPSG:27574", "LT93": "EPSG:2154",
               "L93": "EPSG:2154"}


def systeme(code):
    c = re.sub(r"[\s_-]", "", code or "").upper()
    m = re.match(r"^UTM(\d{1,2})[EN]?$", c)
    if m and 1 <= int(m.group(1)) <= 60:
        return "EPSG:%d" % (32600 + int(m.group(1)))
    m = re.match(r"^(?:LT)?CC(4[2-9]|50)$", c)
    if m:
        return "EPSG:%d" % (3900 + int(m.group(1)))
    return PROJECTIONS.get(c)


class Param:
    """Une ligne « Param » : elle vaut jusqu'à la suivante."""

    def __init__(self):
        self.topofil = False
        self.etalonnage = 1.0
        self.unite_az = "Degd"
        self.instrument = "Clino"
        self.unite_pente = "Degd"
        self.declinaison = None
        self.auto = False
        self.sens = [1, 1, 1]
        self.dims_a = "vers"
        self.date = None
        self.commentaire = ""

    @classmethod
    def lire(cls, ligne):
        p = cls()
        corps, _, reste = ligne.partition(";")
        p.commentaire = reste.strip().strip(";").strip()
        t = corps.split()[1:]
        if t and t[0] in ("Topof", "Topo"):
            p.topofil = True
            p.etalonnage = nombre(t[1]) or 1.0
            t = t[2:]
        else:
            t = t[1:]
        for i, m in enumerate(t):
            if i == 0 and m in UNITES:
                p.unite_az = m
            elif m in ("Clino", "Vulc", "Prof", "Deniv"):
                p.instrument = m
                if i + 1 < len(t) and t[i + 1] in UNITES:
                    p.unite_pente = t[i + 1]
            elif re.match(r"^(Dir|Inv)(,(Dir|Inv))*$", m):
                s = [1 if x == "Dir" else -1 for x in m.split(",")]
                p.sens = (s + [1, 1, 1])[:3]
            elif m in ("Arr", "Dep", "Inc"):
                p.dims_a = "de" if m == "Dep" else "vers"
            elif re.match(r"^\d+/\d+/\d+$", m):
                j, mo, a = m.split("/")
                p.date = faire_date(a, mo, j)
            elif m == "A":
                p.auto = True
            elif p.declinaison is None and re.match(r"^-?\d*\.\d+$", m):
                p.declinaison = float(m)
        return p


UNITES = {"Deg", "Degd", "Gra"}


class Angles:
    """Convertit les angles en tenant compte du piège de l'unité « Deg ».

    « Deg » veut dire degrés-minutes (12.30 = 12°30'), mais beaucoup de
    fichiers y contiennent des degrés décimaux recopiés d'un DistoX. Dès qu'un
    angle a plus de 59 « minutes », c'est tout le fichier qui est décimal.
    """

    def __init__(self, mode="auto"):
        self.mode = mode
        self.decimal = mode == "decimal"
        self.avec_minutes = 0
        self.impossibles = 0

    def examiner(self, valeur, unite):
        v = nombre(valeur)
        if unite != "Deg" or v is None or v == int(v):
            return
        if degres_minutes(v) is None:
            self.impossibles += 1
        else:
            self.avec_minutes += 1

    def conclure(self, releve):
        if self.mode == "auto":
            self.decimal = self.impossibles > 0
        n = self.avec_minutes + self.impossibles
        if not n:
            return
        if self.decimal:
            releve.avertir(
                "Unité « Deg » (degrés-minutes) mais %d angle(s) sur %d ont "
                "plus de 59 minutes : ce sont des degrés décimaux, ils sont "
                "lus ainsi dans tout le fichier. Visual Topo, lui, les "
                "calcule comme des minutes : ses coordonnées diffèrent un "
                "peu." % (self.impossibles, n))
        else:
            releve.informer(
                "%d angle(s) lus en degrés-minutes (12.30 = 12°30'), comme "
                "le fait Visual Topo." % n)

    def degres(self, v, unite):
        if unite == "Gra":
            return v * 0.9
        if unite == "Deg" and not self.decimal:
            d = degres_minutes(v)
            return v if d is None else d
        return v


def _declinaison(p, angles, releve):
    """La déclinaison s'écrit dd.mmss, quelle que soit l'unité des visées."""
    if p.auto and p.date:
        releve.informer("Déclinaison automatique : laissée à Therion, qui la "
                        "calcule d'après la date et les coordonnées.")
        return None
    d = p.declinaison
    if not d:
        return None if p.date and p.auto else d
    v = degres_minutes(d)
    if v is None:
        releve.avertir("Déclinaison %s : plus de 59 minutes, lue en degrés "
                       "décimaux." % ecrire(d, 4))
        return d
    if abs(v - d) > 0.005:
        releve.informer("Déclinaison en degrés-minutes : %s vaut %s°."
                        % ("%.4f" % d, ecrire(v)))
    return v


class Lecteur:
    def __init__(self, source, format_, unites="auto"):
        self.releve = Releve(format_, source)
        self.cavite = Cavite("cavite")
        self.releve.cavites.append(self.cavite)
        self.angles = Angles(unites)
        self.precedent = None
        self.compteur = None
        self.param = Param()
        self.seance = None
        self.profondeur = {}

    # ── en-tête ─────────────────────────────────────────────────────
    def situer(self, nom, x, y, z, projection):
        c = self.cavite
        if nom:
            c.nom = c.titre = nom
        self.position = None
        if not x or not y:
            return
        x, y = x * 1000.0, y * 1000.0
        cs = systeme(projection)
        if cs is None:
            c.notes.append("Coordonnées non converties : %s %s %s (projection "
                           "« %s »)" % (ecrire(x), ecrire(y), ecrire(z or 0),
                                        projection or "non indiquée"))
            self.releve.avertir(
                "Projection « %s » non reconnue : la position de l'entrée est "
                "gardée en commentaire." % (projection or "non indiquée"))
            return
        self.position = (cs, x, y, z or 0.0)

    def fixer(self, entree):
        c = self.cavite
        stations = [q for v in c.visees() for q in (v.de, v.vers) if q]
        if not stations:
            return
        st = entree if entree in stations else stations[0]
        if entree and st != entree:
            self.releve.avertir("Entrée « %s » absente des visées : la "
                                "première station (%s) la remplace."
                                % (entree, st))
        c.entrees[st] = c.titre
        if getattr(self, "position", None):
            c.cs = self.position[0]
            c.fixes.append((st,) + self.position[1:] + ("",))

    # ── mesures ─────────────────────────────────────────────────────
    def nouveau_param(self, p):
        self.param = p
        d = _declinaison(p, self.angles, self.releve)
        self.seance = Seance(date=p.date, declinaison=d, titre=p.commentaire)
        t = []
        if p.topofil:
            t.append("topofil (%s cm par graduation)" % ecrire(p.etalonnage))
        if p.instrument != "Clino":
            t.append({"Vulc": "clinomètre Vulcain (zéro au zénith)",
                      "Prof": "profondimètre", "Deniv": "dénivelés"}
                     [p.instrument])
        if "Gra" in (p.unite_az, p.unite_pente):
            t.append("relevé en grades, converti en degrés")
        if t:
            self.seance.notes.append("Mesures d'origine : " + ", ".join(t))
        self.cavite.seances.append(self.seance)

    def longueur_topofil(self, debut, fin):
        a, b = nombre(debut), nombre(fin)
        if a is None:
            a = self.compteur
        self.compteur = b if b is not None else self.compteur
        if a is None or b is None:
            return None, ""
        if b < a:
            b += 100000.0
        return (b - a) * self.param.etalonnage / 100.0, "topofil %s→%s" % (
            ecrire(a, 1), ecrire(b % 100000.0, 1))

    def pente(self, valeur, longueur, de, vers):
        """Pente en degrés dans le sens départ → arrivée, et sa lecture."""
        p = self.param
        v = nombre(valeur) or 0.0
        if p.instrument in ("Clino", "Vulc"):
            d = self.angles.degres(v, p.unite_pente)
            brut = ""
            if p.instrument == "Vulc":
                brut = "Vulcain %s" % ecrire(v)
                d = 90.0 - d
            return d * p.sens[1], brut
        if p.instrument == "Deniv":
            dz = v * p.sens[1]
            brut = "dénivelé %s m" % ecrire(v)
        else:
            avant = self.profondeur.get(de, 0.0)
            self.profondeur[vers] = v
            dz = (avant - v) * p.sens[1]
            brut = "profondeur %s m" % ecrire(v)
            self.releve.avertir(
                "Visées au profondimètre : pentes recalculées d'après les "
                "profondeurs des deux points. À vérifier, aucun fichier réel "
                "de ce type n'a pu être contrôlé.")
        if not longueur:
            return 0.0, brut
        if abs(dz) > longueur:
            self.releve.avertir("Dénivelé plus grand que la longueur entre "
                                "%s et %s : visée mise à la verticale."
                                % (de, vers))
        return math.degrees(math.asin(max(-1, min(1, dz / longueur)))), brut

    def ajouter(self, de, vers, debut, fin, longueur, az, pente, dims,
                sens=None, exclu=False, commentaire="", ligne=0):
        p = self.param
        if self.seance is None:
            self.nouveau_param(p)
        if de in ("", "*", None):
            de = self.precedent
        if de is None:
            self.releve.avertir("Ligne %d : station de départ inconnue, "
                                "visée ignorée." % ligne)
            return
        antenne = vers in ("", "*", None)
        brut = []
        if p.topofil and longueur is None:
            longueur, b = self.longueur_topofil(debut, fin)
            brut.append(b)
        if longueur is None:
            self.releve.avertir("Ligne %d (%s → %s) : longueur illisible, "
                                "visée ignorée." % (ligne, de, vers))
            return
        a = self.angles.degres(nombre(az) or 0.0, p.unite_az)
        if p.sens[0] < 0:
            a += 180.0
        cl, b = self.pente(pente, longueur, de, vers)
        if b and longueur:
            brut.append(b)
        dims = [nombre(d) for d in dims]
        if p.sens[2] < 0:
            dims[0], dims[1] = dims[1], dims[0]
        self.seance.visees.append(Visee(
            de, None if antenne else vers, longueur, a % 360.0, cl,
            None if antenne or all(d is None for d in dims) else tuple(dims),
            p.dims_a, double=exclu and not antenne, sens=sens,
            commentaire=commentaire, brut=", ".join(filter(None, brut)),
            ligne=ligne))
        if not antenne:
            self.precedent = vers

    def terminer(self, entree):
        self.fixer(entree)
        if not any(True for _ in self.cavite.visees()):
            raise ErreurFormat("aucune visée dans ce fichier Visual Topo.")
        return self.releve


def lire_tro(chemin, unites="auto"):
    texte = decoder(lire_octets(chemin))
    L = lignes(texte)
    if not any(l.startswith("Param") for l in L):
        raise ErreurFormat("ce n'est pas un fichier Visual Topo : aucune "
                           "ligne « Param ».")
    lec = Lecteur(chemin, "Visual Topo (.tro)", unites)
    # premier passage : que contient l'unité « Deg » ?
    p = None
    for l in L:
        if l.startswith("Param"):
            p = Param.lire(l)
        elif l.startswith("["):
            break
        elif p:
            t = l.partition(";")[0].split()
            k = _colonnes(l, t, p)
            if k:
                lec.angles.examiner(t[k + 2], p.unite_az)
                if p.instrument in ("Clino", "Vulc"):
                    lec.angles.examiner(t[k + 3], p.unite_pente)
    lec.angles.conclure(lec.releve)

    entree = club = None
    for n, l in enumerate(L, 1):
        if l.startswith("["):
            break
        mot, _, reste = l.partition(" ")
        reste = reste.strip()
        if mot == "Version":
            lec.releve.format = "Visual Topo %s (.tro)" % reste
        elif mot == "Trou":
            m = re.match(r"^(.*?),([-\d.]*),([-\d.]*),([-\d.]*)(?:,(.*))?$",
                         reste)
            if m:
                lec.situer(m.group(1).strip(), nombre(m.group(2)),
                           nombre(m.group(3)), nombre(m.group(4)),
                           (m.group(5) or "").strip(" ,"))
            else:
                lec.situer(reste.split(",")[0], None, None, None, "")
        elif mot == "Entree":
            entree = reste
        elif mot == "Club":
            club = reste
        elif mot == "Surface":
            lec.releve.avertir("Le terrain lié (.sur) n'est pas converti.")
        elif mot == "Param":
            lec.nouveau_param(Param.lire(l))
        elif mot in ("Verification", "Couleur", "Toporobot", "Fusion"):
            if mot == "Fusion":
                lec.releve.avertir("Ce fichier en appelle d'autres (Fusion) : "
                                   "convertissez-les séparément.")
        elif l.strip() and not l.startswith(";"):
            corps, _, com = l.partition(";")
            t = corps.split()
            k = _colonnes(l, t, lec.param)
            if not k:
                if lec.seance is not None:
                    lec.releve.avertir("Ligne %d non comprise : « %s »"
                                       % (n, l.strip()[:60]))
                continue
            de, vers = (t[0], t[1]) if k == 2 else ("*", t[0])
            if lec.param.topofil:
                debut, fin, longueur = t[k], t[k + 1], None
            else:
                debut = fin = None
                longueur = nombre(t[k + 1])
            drapeaux = t[k + 8:]
            lec.ajouter(
                de, vers, debut, fin, longueur, t[k + 2], t[k + 3],
                t[k + 4:k + 8], ligne=n,
                sens={"N": "right", "I": "left"}.get(
                    drapeaux[0] if drapeaux else ""),
                exclu=len(drapeaux) > 1 and drapeaux[1] == "E",
                commentaire=com.strip().strip(";").strip())
    if club:
        lec.cavite.notes.append("Club : " + club)
    return lec.terminer(entree)


def _colonnes(ligne, t, p):
    """Indice de la première colonne de mesures, ou None.

    Les tableaux ont `départ arrivée [début] fin|longueur azimut pente G D H
    B` ; le départ peut être vide. L'indice rendu est tel que `t[k + 1]` soit
    la longueur (ou la fin du topofil).
    """
    n = 8 if p.topofil else 7
    decale = 0 if p.topofil else 1
    sans_depart = ligne[:1] in (" ", "\t")
    k = 1 if sans_depart else 2
    corps = t[k:k + n]
    if len(corps) < n or any(
            c != "*" and nombre(c) is None for c in corps):
        return None
    if decale:
        t.insert(k, "*")
    return k


# ── .trox ───────────────────────────────────────────────────────────────
def lire_trox(chemin, unites="auto"):
    try:
        racine = ET.fromstring(lire_octets(chemin))
    except ET.ParseError as e:
        raise ErreurFormat("fichier .trox illisible : %s" % e)
    if racine.tag != "VisualTopo":
        raise ErreurFormat("ce n'est pas un fichier .trox de Visual Topo.")
    lec = Lecteur(chemin, "Visual Topo %s (.trox)" % (
        racine.findtext("Version") or "").strip(), unites)
    params = racine.findall("./Mesures/Param")
    for q in params:
        for v in q.findall("Visee"):
            lec.angles.examiner(v.get("Az"), q.get("UnitDir"))
            lec.angles.examiner(v.get("Pte"), q.get("UnitPte"))
    lec.angles.conclure(lec.releve)
    cav = racine.find("Cavite")
    entree = None
    if cav is not None:
        co = cav.find("Coordonnees")
        co = co.attrib if co is not None else {}
        lec.situer((cav.findtext("Nom") or "").strip(), nombre(co.get("X")),
                   nombre(co.get("Y")), nombre(co.get("Z")),
                   co.get("Projection", ""))
        entree = (cav.findtext("Entree") or "").strip()
        if cav.findtext("Club"):
            lec.cavite.notes.append("Club : " + cav.findtext("Club").strip())
    for q in params:
        a = q.attrib
        p = Param()
        p.topofil = a.get("InstrDist", "").startswith("Topo")
        p.etalonnage = nombre(a.get("Etal")) or 1.0
        p.unite_az = a.get("UnitDir", "Degd")
        p.unite_pente = a.get("UnitPte", "Degd")
        p.instrument = a.get("InstrPte", "Clino")
        if p.instrument not in ("Clino", "Vulc", "Prof", "Deniv"):
            p.instrument = "Clino"
        p.declinaison = nombre(a.get("Declin"))
        p.auto = a.get("DeclinAuto", "").upper() in ("A", "1", "TRUE")
        p.sens = [-1 if a.get(k) == "Inv" else 1
                  for k in ("SensDir", "SensPte", "SensLar")]
        p.dims_a = "de" if a.get("DimPt") == "Dep" else "vers"
        d = re.findall(r"\d+", a.get("Date", ""))
        if len(d) == 3:
            p.date = (faire_date(*d) if len(d[0]) == 4
                      else faire_date(d[2], d[1], d[0]))
        p.commentaire = (q.findtext("Commentaire") or "").strip()
        lec.nouveau_param(p)
        for v in q:
            if v.tag not in ("Visee", "Antenne"):
                continue
            g = v.attrib
            lec.ajouter(
                g.get("Dep"), g.get("Arr") if v.tag == "Visee" else None,
                g.get("TopoDep", g.get("Deb")), g.get("TopoArr", g.get("Fin")),
                nombre(g.get("Long")), g.get("Az"), g.get("Pte"),
                [g.get(k) for k in "GDHB"],
                sens={"N": "right", "I": "left"}.get(g.get("Dev", "")),
                exclu=g.get("Exc", "").upper() in ("E", "1", "TRUE"),
                commentaire=(v.findtext("Commentaire") or "").strip())
    if racine.find("Fusions") is not None and len(racine.find("Fusions")):
        lec.releve.avertir("Ce fichier en appelle d'autres (Fusions) : "
                           "convertissez-les séparément.")
    lec.releve.informer("Format .trox lu d'après les champs employés par "
                        "GHTopo ; contrôlez le résultat.")
    return lec.terminer(entree)
