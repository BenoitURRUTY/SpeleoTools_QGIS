# -*- coding: utf-8 -*-
"""Compass (Larry Fish) : .dat, .mak, .clp, et sorties de MapToDat (.dat1).

Source : « Survey Data File Format » et « Project File Format » de l'aide de
Compass (fountainware.com). Le fichier est toujours en pieds et degrés
décimaux, quelle que soit la chaîne FORMAT, qui décrit seulement le carnet.
"""
import os
import re

from .modele import (Cavite, ErreurFormat, Releve, Seance, Visee, decoder,
                     faire_date, lire_octets, nombre)

PIED = 0.3048
DATUMS = {"north american 1927": 26700, "north american 1983": 26900,
          "wgs 1984": 32600, "wgs1984": 32600, "european 1950": 23000}


def lire_dat(chemin, texte=None, corriger=True):
    """Séances d'un .dat ; `corriger=False` pour un .clp, déjà corrigé."""
    if texte is None:
        texte = decoder(lire_octets(chemin))
    seances, messages, nom = [], [], None
    for bloc in re.split(r"\x0c", texte.replace("\x1a", "")):
        L = [l.rstrip("\r") for l in bloc.split("\n")]
        i = next((k for k, l in enumerate(L)
                  if re.match(r"\s*SURVEY NAME:", l, re.I)), None)
        if i is None:
            if any(l.strip() for l in L):
                messages.append("Bloc sans « SURVEY NAME » ignoré.")
            continue
        avant = [l.strip() for l in L[:i] if l.strip()]
        nom = nom or (avant[0] if avant else None)
        s = Seance(titre=L[i].split(":", 1)[1].strip())
        az_c = cl_c = lg_c = az2_c = cl2_c = 0.0
        a_vers, redondant, entete = False, False, None
        for k in range(i + 1, len(L)):
            l = L[k]
            m = re.match(r"\s*SURVEY DATE:\s*(\d+)\s+(\d+)\s+(\d+)", l, re.I)
            if m:
                s.date = faire_date(m.group(3), m.group(1), m.group(2))
                if s.date and (s.date.year, s.date.month, s.date.day) in (
                        (1900, 1, 1), (1901, 1, 1)):
                    s.date = None
                com = re.search(r"COMMENT:(.*)", l, re.I)
                if com and com.group(1).strip():
                    s.notes.append(com.group(1).strip())
            elif re.match(r"\s*SURVEY TEAM:", l, re.I):
                e = l.split(":", 1)[1].strip() or (
                    L[k + 1].strip() if k + 1 < len(L) else "")
                if e and not re.match(r"DECLINATION", e, re.I):
                    s.equipe = [p.strip() for p in re.split(r"[,;]", e)
                                if p.strip()]
            elif re.match(r"\s*DECLINATION:", l, re.I):
                s.declinaison = nombre(l.split(":", 1)[1].split()[0])
                f = re.search(r"FORMAT:\s*([A-Za-z]+)", l)
                if f:
                    f = f.group(1)
                    a_vers = len(f) >= 13 and f[-1] == "T"
                    redondant = (len(f) in (12, 13) and f[11] == "B"
                                 or len(f) >= 15 and f[13] == "B")
                    if f[3:4] == "W":
                        messages.append(
                            "%s : pentes au profondimètre dans le carnet ; "
                            "les angles écrits par Compass sont repris."
                            % s.titre)
                c = re.search(r"CORRECTIONS:\s*(\S+)\s+(\S+)\s+(\S+)", l)
                if c and corriger:
                    az_c, cl_c, lg_c = (nombre(q) or 0.0 for q in c.groups())
                c = re.search(r"CORRECTIONS2:\s*(\S+)\s+(\S+)", l)
                if c and corriger:
                    az2_c, cl2_c = (nombre(q) or 0.0 for q in c.groups())
            elif re.match(r"\s*FROM\s+TO\s", l, re.I):
                entete = k
                redondant = redondant or "AZM2" in l.upper()
                break
        if entete is None:
            continue
        for l in L[entete + 1:]:
            t = l.split()
            if len(t) < 9:
                if t:
                    messages.append("Ligne non comprise : « %s »"
                                    % l.strip()[:60])
                continue
            v = [nombre(q) for q in t[2:9]]
            if any(q is None for q in v):
                messages.append("Ligne non comprise : « %s »"
                                % l.strip()[:60])
                continue
            lg, az, cl, g, h, b, d = v
            reste = t[9:]
            az2 = cl2 = None
            if redondant and len(reste) >= 2:
                az2, cl2 = nombre(reste[0]), nombre(reste[1])
                reste = reste[2:]
            com = l.split(None, 9 + (2 if redondant else 0))
            com = com[-1] if len(com) > 9 + (2 if redondant else 0) else ""
            drapeaux = ""
            f = re.match(r"#\|([A-Za-z]*)#\s*(.*)$", com)
            if f:
                drapeaux, com = f.group(1).upper(), f.group(2)
            if "X" in drapeaux:
                continue        # exclue de tout calcul par Compass
            a = [q for q in (
                None if az <= -900 else az + az_c,
                None if az2 is None or az2 <= -900 else
                az2 + az2_c + 180.0) if q is not None]
            p = [q for q in (
                None if cl <= -900 else cl + cl_c,
                None if cl2 is None or cl2 <= -900 else
                -(cl2 + cl2_c)) if q is not None]
            if len(a) == 2:
                e = (a[1] - a[0] + 180.0) % 360.0 - 180.0
                a = [a[0] + e / 2.0]
            if not a and not (p and abs(sum(p) / len(p)) > 89.9):
                messages.append("%s → %s : azimut absent, mis à 0."
                                % (t[0], t[1]))
            dims = tuple(q * PIED if q >= 0 and q < 900 else None
                         for q in (g, d, h, b))
            # TopoDroid nomme ses antennes « 12ss0 », « 12ss1 »…
            antenne = "S" in drapeaux or (
                re.match(r"^(%s)?ss\d+$" % re.escape(t[0]), t[1])
                is not None)
            s.visees.append(Visee(
                t[0], None if antenne else t[1], (lg + lg_c) * PIED,
                (a[0] if a else 0.0) % 360.0, sum(p) / len(p) if p else 0.0,
                None if all(q is None for q in dims) else dims,
                "vers" if a_vers else "de", surface="P" in drapeaux,
                double="L" in drapeaux and not antenne,
                commentaire=com.strip()))
        seances.append(s)
    if not seances:
        raise ErreurFormat("aucun levé Compass dans ce fichier.")
    return nom, seances, messages


def lire(chemin, **_):
    if chemin.lower().endswith(".mak"):
        return lire_mak(chemin)
    nom, seances, messages = lire_dat(
        chemin, corriger=not chemin.lower().endswith(".clp"))
    r = Releve("Compass (%s)" % os.path.splitext(chemin)[1].lower(), chemin)
    c = Cavite(nom or os.path.splitext(os.path.basename(chemin))[0])
    c.seances = seances
    r.cavites.append(c)
    for m in messages:
        r.avertir(m)
    if not any(s.visees for s in seances):
        raise ErreurFormat("aucune visée dans ce fichier Compass.")
    r.informer("Un .dat ne contient pas de coordonnées : elles sont dans le "
               "projet .mak.")
    return r


def _trouver(dossier, nom):
    """Fichier cité par un .mak, sans tenir compte de la casse."""
    nom = nom.replace("\\", "/")
    p = os.path.join(dossier, nom)
    if os.path.isfile(p):
        return p
    d = os.path.dirname(p) or "."
    if os.path.isdir(d):
        for f in os.listdir(d):
            if f.lower() == os.path.basename(p).lower():
                return os.path.join(d, f)
    return None


def lire_mak(chemin):
    texte = decoder(lire_octets(chemin))
    texte = re.sub(r"/[^/\r\n]*(/|(?=[\r\n])|$)", " ", texte)
    r = Releve("Compass (.mak)", chemin)
    base = nom = os.path.splitext(os.path.basename(chemin))[0]
    zone = datum = None
    fichiers = []           # (nom, liens, fixes)
    for cmd in re.findall(r"([#@&%$!*\[\]])([^;]*);", texte):
        c, a = cmd[0], " ".join(cmd[1].split())
        if c == "@":
            t = [nombre(q) for q in a.split(",")]
            if len(t) >= 4 and t[3]:
                zone = int(t[3])
        elif c == "$":
            zone = int(nombre(a) or 0) or None
        elif c == "&":
            datum = a
        elif c == "#":
            liens, fixes = [], []
            f, _, suite = a.partition(",")
            for m in re.finditer(r"([^,\[\]]+)(?:\[([^\]]*)\])?(?:,|$)",
                                 suite):
                st = m.group(1).strip()
                if m.group(2):
                    t = m.group(2).split(",")
                    u = PIED if t[0].strip().lower() == "f" else 1.0
                    v = [nombre(q) for q in t[1:4]]
                    if len(v) == 3 and None not in v:
                        fixes.append((st, v[0] * u, v[1] * u, v[2] * u, ""))
                elif st:
                    liens.append(st)
            fichiers.append((f.strip(), liens, fixes))
    if not fichiers:
        raise ErreurFormat("ce projet Compass n'appelle aucun fichier .dat.")
    cs = None
    code = DATUMS.get((datum or "").strip().lower())
    if zone and code:
        cs = "EPSG:%d" % (code + abs(zone) + (
            100 if zone < 0 and code == 32600 else 0))
    # Compass isole les fichiers dès que des stations de liaison sont données
    separes = any(l for _, l, _ in fichiers)
    dossier = os.path.dirname(chemin)
    commune = Cavite(nom)
    ou = {}
    for f, liens, fixes in fichiers:
        p = _trouver(dossier, f)
        if p is None:
            r.avertir("Fichier « %s » cité par le projet mais introuvable."
                      % f)
            continue
        titre, seances, messages = lire_dat(
            p, corriger=not p.lower().endswith(".clp"))
        for m in messages:
            r.avertir("%s : %s" % (f, m))
        if separes:
            c = Cavite(os.path.splitext(os.path.basename(p))[0], titre)
            c.cs = cs
            r.cavites.append(c)
            for st in liens:
                if st in ou:
                    r.egalites.append(((ou[st], st), (c, st)))
                elif st not in [q[0] for q in fixes]:
                    r.avertir("%s : station de liaison %s absente des "
                              "fichiers précédents." % (f, st))
            for v in (v for s in seances for v in s.visees):
                for st in (v.de, v.vers):
                    if st:
                        ou[st] = c
        else:
            c = commune
            for s in seances:
                s.notes.insert(0, "fichier " + os.path.basename(p))
        c.seances += seances
        c.fixes += fixes
    if not separes:
        commune.cs = cs
        r.cavites.append(commune)
    if not any(True for c in r.cavites for _ in c.visees()):
        raise ErreurFormat("aucune visée dans les fichiers de ce projet.")
    if any(c.fixes for c in r.cavites) and cs is None:
        r.avertir("Datum « %s » / zone %s non reconnus : coordonnées écrites "
                  "sans système (cs)." % (datum or "?", zone or "?"))
    del base
    return r
