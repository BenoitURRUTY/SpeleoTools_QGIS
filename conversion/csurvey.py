# -*- coding: utf-8 -*-
"""cSurvey (Federico Cendron) : .csx (XML) et .csz (le même, compressé)."""
import os
import re
import xml.etree.ElementTree as ET
import zipfile

from .modele import (Cavite, ErreurFormat, Releve, Seance, Visee, faire_date,
                     lire_octets, nombre)


def _oui(e, *noms):
    return any((e.get(n) or "").lower() in ("1", "true") for n in noms)


def lire(chemin, **_):
    if zipfile.is_zipfile(chemin):
        with zipfile.ZipFile(chemin) as z:
            n = [q for q in z.namelist()
                 if q.lower().endswith((".csx", ".xml"))]
            if not n:
                raise ErreurFormat("cette archive ne contient pas de .csx.")
            b = z.read(sorted(n, key=lambda q: -z.getinfo(q).file_size)[0])
    else:
        b = lire_octets(chemin)
    try:
        racine = ET.fromstring(b)
    except ET.ParseError as e:
        raise ErreurFormat("fichier cSurvey illisible : %s" % e)
    if racine.tag.lower() != "csurvey":
        raise ErreurFormat("ce n'est pas un fichier cSurvey.")
    r = Releve("cSurvey", chemin)
    seances = {}
    for e in racine.iter("session"):
        d = re.findall(r"\d+", e.get("date", ""))
        date = None
        if len(d) >= 3:
            date = faire_date(*d[:3]) if len(d[0]) == 4 else faire_date(
                d[2], d[1], d[0])
        s = Seance(date, re.split(r"\s*[,;]\s*", e.get("team", "")),
                   nombre(e.get("declination")),
                   e.get("description") or e.get("title") or "")
        s.pieds = e.get("distancetype") == "1"
        s.grades = e.get("bearingtype") == "1"
        s.grades_pente = e.get("inclinationtype") == "1"
        s.inverse = e.get("bearingdirection") == "1"
        cle = e.get("id") or "%s_%s" % (
            "%04d%02d%02d" % (date.year, date.month, date.day)
            if date else "", (e.get("description") or "").lower())
        seances[cle] = s
    cavites = {}
    for e in racine.iter("segment"):
        de, vers = (e.get("from") or "").strip(), (e.get("to") or "").strip()
        lg = nombre(e.get("distance"))
        if not de or lg is None or _oui(e, "exclude") and not _oui(
                e, "splay"):
            continue
        nom = e.get("cave") or os.path.splitext(os.path.basename(chemin))[0]
        c = cavites.get(nom)
        if c is None:
            c = cavites[nom] = Cavite(nom)
            c.table = {}
            r.cavites.append(c)
        cle = e.get("session") or ""
        m = seances.get(cle)
        s = c.table.get(cle)
        if s is None:
            s = c.table[cle] = Seance(
                m.date, m.equipe, m.declinaison, m.titre) if m else Seance()
            c.seances.append(s)
        az = nombre(e.get("bearing")) or 0.0
        cl = nombre(e.get("inclination")) or 0.0
        if m:
            lg *= 0.3048 if m.pieds else 1.0
            az = (az * 0.9 if m.grades else az) + (
                180.0 if m.inverse else 0.0)
            cl *= 0.9 if m.grades_pente else 1.0
        antenne = _oui(e, "splay") or not vers or "(" in vers
        dims = tuple(nombre(e.get(k)) for k in "lrud")
        s.visees.append(Visee(
            de, None if antenne else vers, lg, az % 360.0, cl,
            dims if any(dims) else None, "de", _oui(e, "surface"),
            _oui(e, "duplicate") and not antenne,
            {"0": "right", "1": "left", "2": "vertical"}.get(
                e.get("direction", "")),
            (e.get("note") or "").strip()))
    if not cavites:
        raise ErreurFormat("aucune visée dans ce fichier cSurvey.")
    ou = {q: c for c in r.cavites for v in c.visees()
          for q in (v.de, v.vers) if q}
    for e in racine.iter("trigpoint"):
        k, c = e.find("coordinate"), ou.get(e.get("name"))
        if k is None or c is None:
            continue
        x, y = nombre(k.get("lon", k.get("x"))), nombre(
            k.get("lat", k.get("y")))
        if x and y:
            if abs(x) <= 180 and abs(y) <= 90:
                c.cs = "long-lat"
            c.fixes.append((e.get("name"), x, y,
                            nombre(k.get("alt", k.get("z"))) or 0.0, ""))
    vus = {}
    for c in r.cavites:
        for st in {q for v in c.visees() for q in (v.de, v.vers) if q}:
            if st in vus:
                r.egalites.append(((vus[st], st), (c, st)))
            else:
                vus[st] = c
    r.avertir("Lecture de cSurvey écrite sans vrai fichier pour la "
              "contrôler. cSurvey sait aussi exporter en Therion : comparez "
              "les deux.")
    return r
