# -*- coding: utf-8 -*-
"""Walls (David McKenzie) : fichiers .srv et projets .wpj.

Source : aide de Walls 2.0 (#Units, #Fix, #Prefix, corrections, visées
inverses, suffixes d'unités) et chapitre « Walls » du manuel de Survex.
"""
import math
import os
import re

from .modele import (Cavite, ErreurFormat, Releve, Seance, Visee, decoder,
                     faire_date, lire_octets, nombre)

PIED = 0.3048
VIDE = re.compile(r"^-{2,}$|^\*$")


class Etat:
    def __init__(self, a=None):
        self.d = a.d if a else 1.0          # longueurs
        self.s = a.s if a else 1.0          # dimensions et hauteurs
        self.a = a.a if a else "d"
        self.ab = a.ab if a else "d"
        self.v = a.v if a else "d"
        self.vb = a.vb if a else "d"
        self.ordre = a.ordre if a else "DAV"
        self.ordre_rect = a.ordre_rect if a else "ENU"
        self.rect = a.rect if a else False
        self.decl = a.decl if a else 0.0
        self.grille = a.grille if a else 0.0
        self.nord_rect = a.nord_rect if a else 0.0
        self.inc = dict(a.inc) if a else {}
        self.typeab = a.typeab if a else "N"
        self.typevb = a.typevb if a else "N"
        self.lrud = a.lrud if a else ("F", "LRUD")
        self.tape = a.tape if a else "IT"
        self.casse = a.casse if a else "M"
        self.prefixe = list(a.prefixe) if a else ["", "", ""]


def longueur(t, unite):
    """« 10.5f », « 10i6.5 », « 3.2m » → mètres ; None si absent."""
    t = t.strip()
    if not t or VIDE.match(t):
        return None
    m = re.match(r"^(-?)(\d*)i(\d*\.?\d*)$", t, re.I)
    if m:
        v = (float(m.group(2) or 0) + float(m.group(3) or 0) / 12) * PIED
        return -v if m.group(1) else v
    m = re.match(r"^([-+]?\d*\.?\d+|[-+]?\d+\.)([mf]?)$", t, re.I)
    if not m:
        return None
    u = {"m": 1.0, "f": PIED}.get(m.group(2).lower(), unite)
    return float(m.group(1)) * u


def angle(t, unite, pente=False):
    """Un angle Walls en degrés ; None si absent."""
    t = t.strip()
    if not t or VIDE.match(t):
        return None
    m = re.match(r"^([NS])(.*)([EW])$", t, re.I)
    if m and not pente:
        v = angle(m.group(2) or "0", "d")
        if v is None:
            return None
        if m.group(1).upper() == "S":
            v = 180.0 - v
        return (-v if m.group(3).upper() == "W" else v) % 360.0
    m = re.match(r"^([-+]?)(\d*\.?\d*):(\d*\.?\d*)(?::(\d*\.?\d*))?$", t)
    if m:
        v = sum(float(q or 0) / k for q, k in zip(m.groups()[1:],
                                                 (1, 60, 3600)))
        return -v if m.group(1) == "-" else v
    m = re.match(r"^([-+]?(?:\d+\.?\d*|\.\d+))([dmgp]?)$", t, re.I)
    if not m:
        return None
    v, u = float(m.group(1)), (m.group(2) or unite).lower()
    if u == "m":
        return v * 0.05625
    if u == "g":
        return v * 0.9
    if u == "p":
        return math.degrees(math.atan(v / 100.0))
    return v


class Lecteur:
    def __init__(self, releve):
        self.r = releve
        self.macros = {}

    def options(self, e, texte, pile):
        def macro(m):
            nom, val = m.group(1), m.group(2)
            if val is None:
                return self.macros.get(nom.lower(), "")
            self.macros[nom.lower()] = val.strip('"')
            return ""
        texte = re.sub(r"\$(\w+)(?:=(\"[^\"]*\"|\S*))?", macro, texte)
        texte = re.sub(r"\$\((\w+)\)", lambda m: self.macros.get(
            m.group(1).lower(), ""), texte)
        mots = re.findall(r"(?:[^\s\"]|\"[^\"]*\")+", texte)
        for m in mots:          # traités avant les autres, dit l'aide
            k = m.upper()
            if k == "SAVE":
                pile.append(Etat(e))
            elif k == "RESTORE":
                if pile:
                    e.__dict__.update(pile.pop().__dict__)
            elif k == "RESET":
                e.__dict__.update(Etat().__dict__)
        for m in mots:
            k, _, v = m.partition("=")
            k, v = k.upper(), v.strip('"')
            u = v[:1].lower()
            if k in ("SAVE", "RESTORE", "RESET", ""):
                continue
            if k in ("M", "METERS"):
                e.d = e.s = 1.0
            elif k in ("F", "FEET"):
                e.d = e.s = PIED
            elif k == "D":
                e.d = PIED if u == "f" else 1.0
            elif k == "S":
                e.s = PIED if u == "f" else 1.0
            elif k in ("A", "AB", "V", "VB"):
                setattr(e, k.lower(), u)
            elif k == "CT":
                e.rect = False
            elif k == "RECT":
                if v:
                    e.nord_rect = angle(v, "d") or 0.0
                else:
                    e.rect = True
            elif k in ("O", "ORDER"):
                v = v.upper()
                if set(v) <= set("ENU"):
                    e.ordre_rect = v
                else:
                    e.ordre = v
            elif k == "DECL":
                e.decl = angle(v, "d") or 0.0
            elif k == "GRID":
                e.grille = angle(v, "d") or 0.0
            elif k in ("INCD", "INCH"):
                e.inc[k] = longueur(v, e.d) or 0.0
            elif k in ("INCA", "INCAB", "INCV", "INCVB"):
                e.inc[k] = angle(v, getattr(e, k[3:].lower()), True) or 0.0
            elif k in ("TYPEAB", "TYPEVB"):
                setattr(e, k.lower(), v[:1].upper())
            elif k == "LRUD":
                a, _, o = v.upper().partition(":")
                e.lrud = (a, o or "LRUD")
            elif k == "TAPE":
                e.tape = v.upper()
            elif k == "CASE":
                e.casse = v[:1].upper()
            elif re.match(r"^P(REFIX)?[123]?$", k):
                e.prefixe[int(k[-1]) - 1 if k[-1].isdigit() else 0] = v
            elif k not in ("FLAG", "UV", "UVH", "UVV", "NOTE"):
                self.r.avertir("Option Walls « %s » non prise en compte."
                               % m[:40])

    def nom(self, e, t):
        """Nom complet, préfixes compris."""
        if e.casse in "UL":
            t = t.upper() if e.casse == "U" else t.lower()
        p = t.split(":")
        p = [q for q in p]
        st, pre = p[-1], list(reversed(p[:-1]))
        niveaux = [pre[i] if i < len(pre) else e.prefixe[i]
                   for i in range(3)]
        niveaux = list(reversed(niveaux))
        while niveaux and not niveaux[0]:
            niveaux.pop(0)
        return ".".join([q or "_" for q in niveaux] + [st])

    def dims(self, e, t):
        v = [longueur(q, e.s) for q in re.split(r"[\s,]+", t.strip())[:4]]
        d = dict(zip(e.lrud[1], v))
        return tuple(d.get(k) if d.get(k) is None or d[k] >= 0 else None
                     for k in "LRUD")

    def paire(self, t, e, quoi):
        """Moyenne visée directe / inverse d'un azimut ou d'une pente."""
        a, _, b = t.partition("/")
        ua, ub = (e.a, e.ab) if quoi == "a" else (e.v, e.vb)
        pente = quoi == "v"
        x = angle(a, ua, pente)
        y = angle(b, ub, pente) if b else None
        cle = quoi.upper()
        verticale = pente and x is not None and abs(abs(x) - 90) < 1e-6
        if x is not None and not verticale:
            x += e.inc.get("INC" + cle, 0.0)
        if y is not None:
            y += e.inc.get("INC" + cle + "B", 0.0)
            if (e.typeab if quoi == "a" else e.typevb) != "C":
                y = y + 180.0 if quoi == "a" else -y
        if y is None:
            return x
        if x is None:
            return y
        if quoi == "a":
            return x + ((y - x + 180.0) % 360.0 - 180.0) / 2.0
        return (x + y) / 2.0

    def fichier(self, chemin, cavite, etat, titre=None):
        e, pile = Etat(etat), []
        seance = [None]
        date, segment, bloc = None, "", False

        def courante(nord="magnetique", decl=None):
            decl = e.decl if decl is None else decl
            s = seance[0]
            if s is None or (s.date, s.declinaison, s.nord) != (
                    date, decl, nord):
                s = seance[0] = Seance(date, (), decl, titre or
                                       os.path.basename(chemin), nord)
                cavite.seances.append(s)
            return s

        texte = decoder(lire_octets(chemin))
        for n, l in enumerate(texte.split("\n"), 1):
            brut = l.strip()
            if bloc or brut.startswith("#["):
                bloc = not brut.startswith("#]")
                continue
            l, _, com = brut.partition(";")
            l, com = l.strip(), com.strip()
            if not l:
                continue
            m = re.match(r"^#(\w+)\s*(.*)$", l)
            if m:
                c, a = m.group(1).upper(), m.group(2)
                if c in ("U", "UNITS"):
                    self.options(e, a, pile)
                elif c in ("D", "DATE"):
                    d = re.findall(r"\d+", a)
                    if len(d) >= 3:
                        date = (faire_date(*d[:3]) if len(d[0]) == 4
                                else faire_date(d[2], d[0], d[1]))
                elif re.match(r"^P(REFIX)?[123]?$", c):
                    i = int(c[-1]) - 1 if c[-1].isdigit() else 0
                    e.prefixe[i] = a.split()[0] if a else ""
                elif c in ("S", "SEG", "SEGMENT"):
                    segment = a.lstrip("/\\ ").upper()
                elif c == "FIX":
                    self.fixer(a, e, cavite, n)
                elif c == "FLAG" and re.search(r"entrance|entr[ée]e", a,
                                               re.I):
                    for st in a.split("/")[0].split():
                        cavite.entrees[self.nom(e, st)] = ""
                elif c not in ("NOTE", "N", "FLAG", "F", "SYMBOL", "SYM"):
                    self.r.avertir("Directive Walls #%s non prise en "
                                   "compte." % c)
                continue
            seg = segment
            m = re.search(r"\s#S(?:EG(?:MENT)?)?\s+(.*)$", l, re.I)
            if m:
                seg, l = m.group(1).lstrip("/\\ ").upper(), l[:m.start()]
            dims = None
            m = re.search(r"[<*]([^<>*]*)[>*]\s*$", l)
            if m and re.search(r"\d|--", m.group(1)):
                dims, l = self.dims(e, m.group(1)), l[:m.start()]
            l = re.sub(r"\([^)]*\)", " ", l)
            t = l.split()
            if len(t) == 1 and dims:
                st = self.nom(e, t[0])
                courante().visees.append(Visee(st, st, 0.0, 0.0, 0.0, dims))
                continue
            if len(t) < 3:
                self.r.avertir("%s ligne %d non comprise : « %s »" % (
                    os.path.basename(chemin), n, brut[:50]))
                continue
            self.visee(t, e, courante, dims, com, seg, chemin, n)

    def visee(self, t, e, courante, dims, com, seg, chemin, n):
        de, vers = (None if re.match(r"^-+$", q) else self.nom(e, q)
                    for q in t[:2])
        nord, decl = "magnetique", None
        if e.rect:
            v = dict(zip(e.ordre_rect, [longueur(q, e.d) or 0.0
                                        for q in t[2:]]))
            x, y, z = (v.get(k, 0.0) for k in "ENU")
            h = math.hypot(x, y)
            lg = math.hypot(h, z)
            az = math.degrees(math.atan2(x, y))
            cl = math.degrees(math.atan2(z, h))
            decl = e.nord_rect
        else:
            v = dict(zip(e.ordre, t[2:]))
            lg = longueur(v.get("D", ""), e.d)
            if lg is None:
                self.r.avertir("%s ligne %d : longueur illisible." % (
                    os.path.basename(chemin), n))
                return
            if lg:
                lg += e.inc.get("INCD", 0.0)
            cl = self.paire(v.get("V", ""), e, "v") or 0.0
            az = self.paire(v.get("A", ""), e, "a")
            if az is None:
                if abs(cl) < 89.9 and lg:
                    self.r.avertir("%s ligne %d : azimut absent, mis à 0." % (
                        os.path.basename(chemin), n))
                az = 0.0
            haut = [longueur(q, e.s) for q in t[2 + len(e.ordre):]][:2]
            dz = ((haut[0] or 0.0) if haut else 0.0) - (
                (haut[1] or 0.0) if len(haut) > 1 else 0.0)
            if abs(abs(cl) - 90) > 1e-6:
                dz += e.inc.get("INCH", 0.0)
            if dz:
                if e.tape != "IT":
                    self.r.avertir("Hauteurs d'instrument avec TAPE=%s : "
                                   "traitées comme TAPE=IT." % e.tape)
                c = math.radians(cl)
                h, z = lg * math.cos(c), lg * math.sin(c) + dz
                cl, lg = math.degrees(math.atan2(z, h)), math.hypot(h, z)
        if de is None and vers is None:
            return
        if de is None:
            de, vers, az, cl = vers, None, az + 180.0, -cl
        courante(nord, decl).visees.append(Visee(
            de, vers, lg, az % 360.0, cl, dims,
            "vers" if e.lrud[0].startswith("T") else "de",
            surface="P" in seg.split("/")[-1] if len(seg) < 6 else False,
            double=bool(re.match(r"^[CLPSX]*[LX][CLPSX]*$", seg)),
            commentaire=com, ligne=n))

    def fixer(self, a, e, cavite, n):
        a = re.sub(r"\([^)]*\)", " ", a).split("/")[0].split("#")[0]
        t = a.split()
        if len(t) < 3:
            return
        st = self.nom(e, t[0])
        m = [re.match(r"^([NSEW])([\d.:]+)$", q, re.I) for q in t[1:3]]
        if all(m):
            v = {}
            for q in m:
                x = angle(q.group(2), "d")
                k = q.group(1).upper()
                v["lat" if k in "NS" else "lon"] = -x if k in "SW" else x
            if len(v) == 2:
                cavite.cs = "long-lat"
                z = longueur(t[3], e.d) if len(t) > 3 else 0.0
                cavite.fixes.append((st, v["lon"], v["lat"], z or 0.0, ""))
            return
        v = dict(zip(e.ordre_rect, [longueur(q, e.d) for q in t[1:]]))
        if v.get("E") is None or v.get("N") is None:
            self.r.avertir("#FIX %s : coordonnées illisibles." % t[0])
            return
        cavite.fixes.append((st, v["E"], v["N"], v.get("U") or 0.0, ""))


def _verifier(r, c):
    if not any(True for _ in c.visees()):
        raise ErreurFormat("aucune visée dans ce fichier Walls.")
    if c.fixes and c.cs is None:
        r.avertir("Le système de coordonnées des #FIX n'est pas indiqué : "
                  "ajoutez la ligne « cs » qui convient au-dessus des "
                  "« fix ».")
    r.informer("Lecture de Walls écrite d'après son aide, sans vrai fichier "
               "pour la contrôler : comparez le développement à celui de "
               "Walls.")


def lire(chemin, **_):
    if chemin.lower().endswith(".wpj"):
        return lire_wpj(chemin)
    r = Releve("Walls (.srv)", chemin)
    c = Cavite(os.path.splitext(os.path.basename(chemin))[0])
    r.cavites.append(c)
    Lecteur(r).fichier(chemin, c, None)
    _verifier(r, c)
    return r


def lire_wpj(chemin):
    from .compass import _trouver
    r = Releve("Walls (.wpj)", chemin)
    base = os.path.dirname(chemin)
    c = Cavite(os.path.splitext(os.path.basename(chemin))[0])
    r.cavites.append(c)
    lec = Lecteur(r)
    pile = [dict(dossier=base, etat=Etat())]
    element = None

    def clore():
        nonlocal element
        if element and element["genre"] == "SURVEY" and element.get("nom"):
            d = element.get("dossier", pile[-1]["dossier"])
            p = _trouver(d, element["nom"] + ".srv")
            if p is None:
                r.avertir("Fichier « %s.srv » du projet introuvable."
                          % element["nom"])
            else:
                lec.fichier(p, c, element["etat"], element["titre"])
        element = None

    for l in decoder(lire_octets(chemin)).split("\n"):
        m = re.match(r"^\s*\.(\w+)\s*(.*?)\s*$", l)
        if not m:
            continue
        k, v = m.group(1).upper(), m.group(2)
        if k == "BOOK":
            clore()
            if len(pile) == 1 and c.titre == c.nom and v:
                c.titre = v
            pile.append(dict(dossier=pile[-1]["dossier"],
                             etat=Etat(pile[-1]["etat"])))
        elif k == "ENDBOOK":
            clore()
            if len(pile) > 1:
                pile.pop()
        elif k in ("SURVEY", "OTHER"):
            clore()
            element = dict(genre=k, titre=v, etat=Etat(pile[-1]["etat"]))
        elif k == "NAME" and element:
            element["nom"] = v
        elif k == "PATH":
            d = os.path.join(pile[-1]["dossier"], v.replace("\\", "/"))
            if element:
                element["dossier"] = d
            else:
                pile[-1]["dossier"] = d
        elif k == "OPTIONS":
            lec.options(element["etat"] if element else pile[-1]["etat"],
                        v, [])
        elif k == "REF":
            t = v.split()
            z = [q for q in t[2:3] if nombre(q)]
            if z and "WGS84" in v.replace(" ", "").upper().replace(
                    "WGS1984", "WGS84"):
                n = int(nombre(z[0]))
                c.cs = "EPSG:%d" % ((32600 if n > 0 else 32700) + abs(n))
    clore()
    _verifier(r, c)
    return r
