# -*- coding: utf-8 -*-
"""TopoDroid : archive .zip d'un levé, ou son `survey.sql`.

Le .zip est la sauvegarde complète que TopoDroid partage. Les versions
récentes n'y mettent plus de .th : on relit donc la base `survey.sql`.
Contrôlé sur des archives des versions 4.1, 5.1 et 6.4, en comparant aux .th
que TopoDroid avait lui-même exportés.
"""
import math
import os
import re
import zipfile

from .modele import (Cavite, ErreurFormat, Releve, Seance, Visee, decoder,
                     faire_date, nombre)

_VALEUR = re.compile(r'"([^"]*)"|([^\s,()]+)')
SENS = {-1: "left", 1: "right", 0: "vertical"}


def _lignes_sql(texte):
    for m in re.finditer(r"INSERT\s+into\s+(\w+)\s+values\s*\((.*?)\)\s*;"
                         r"[ \t]*\r?(?:\n|$)", texte, re.I | re.S):
        yield m.group(1).lower(), [
            a if b == "" else b for a, b in _VALEUR.findall(m.group(2))]


def _moyenne(L):
    """Moyenne des répétitions d'une visée, comme des vecteurs."""
    if len(L) == 1:
        return L[0]
    x = y = z = 0.0
    for l, a, p in L:
        a, p = math.radians(a), math.radians(p)
        x += l * math.cos(p) * math.sin(a)
        y += l * math.cos(p) * math.cos(a)
        z += l * math.sin(p)
    n = len(L)
    x, y, z = x / n, y / n, z / n
    return (sum(q[0] for q in L) / n,
            math.degrees(math.atan2(x, y)) % 360.0,
            math.degrees(math.atan2(z, math.hypot(x, y))))


def lire(chemin, **_):
    dessins = []
    if zipfile.is_zipfile(chemin):
        with zipfile.ZipFile(chemin) as z:
            noms = z.namelist()
            sql = [n for n in noms
                   if os.path.basename(n).lower() == "survey.sql"]
            if not sql:
                raise ErreurFormat("cette archive n'est pas une sauvegarde "
                                   "TopoDroid : pas de survey.sql.")
            texte = z.read(sql[0]).decode("utf-8", "replace")
            dessins = [n for n in noms if n.lower().endswith(".tdr")]
    else:
        with open(chemin, "rb") as f:
            texte = decoder(f.read())
    tables = {}
    for nom, v in _lignes_sql(texte):
        tables.setdefault(nom, []).append(v)
    if not tables.get("shots") or not tables.get("surveys"):
        raise ErreurFormat("aucune visée TopoDroid dans ce fichier.")
    r = Releve("TopoDroid", chemin)
    for s in tables["surveys"]:
        _un_leve(r, s, tables)
    if dessins:
        r.informer("%d croquis TopoDroid (.tdr) dans l'archive : ils ne sont "
                   "pas convertis. Exportez-les en .th2 depuis TopoDroid."
                   % len(dessins))
    return r


def _un_leve(r, s, tables):
    ident, nom = s[0], s[1]
    c = Cavite(nom)
    d = re.findall(r"\d+", s[2])
    decl = nombre(s[4])
    seance = Seance(date=faire_date(*d[:3]) if len(d) >= 3 else None,
                    equipe=re.split(r"\s*[,;/]\s*", s[3]) if s[3] else [],
                    declinaison=None if decl is None or abs(decl) > 360
                    else decl)
    if len(s) > 5 and s[5].strip():
        seance.notes.append(s[5].strip())
    c.seances.append(seance)
    courante, supprimees, orphelines = None, 0, 0
    for v in tables["shots"]:
        if v[0] != ident or len(v) < 15:
            continue
        de, vers = v[2].strip(), v[3].strip()
        l, a, p = (nombre(q) for q in v[4:7])
        ext, drap, rep, statut = (int(nombre(q) or 0) for q in v[11:15])
        if statut:
            supprimees += 1
            continue
        if None in (l, a, p):
            continue
        if not de and not vers:
            # répétition de la visée courante ; sans la marque « leg », c'est
            # une mesure que TopoDroid a jugée aberrante
            if courante is not None and rep == 1:
                courante["m"].append((l, a, p))
            else:
                orphelines += 1
            continue
        com = v[15].strip() if len(v) > 15 else ""
        if de and vers:
            courante = dict(de=de, vers=vers, m=[(l, a, p)], ext=ext,
                            drap=drap, com=com)
            seance.visees.append(courante)
        elif de:
            courante = None
            seance.visees.append(Visee(de, None, l, a, p, commentaire=com))
        else:
            courante = None     # antenne mesurée depuis l'arrivée
            seance.visees.append(Visee(vers, None, l, (a + 180.0) % 360.0,
                                       -p, commentaire=com))
    ecarts = 0
    for i, v in enumerate(seance.visees):
        if isinstance(v, dict):
            l, a, p = _moyenne(v["m"])
            if len(v["m"]) > 1 and max(q[0] for q in v["m"]) - min(
                    q[0] for q in v["m"]) > 0.3:
                ecarts += 1
            seance.visees[i] = Visee(
                v["de"], v["vers"], l, a, p, surface=bool(v["drap"] & 1),
                double=bool(v["drap"] & 2), sens=SENS.get(v["ext"]),
                commentaire=v["com"])
    if ecarts:
        r.avertir("%s : %d visée(s) dont les répétitions diffèrent de plus "
                  "de 30 cm." % (nom, ecarts))
    if supprimees:
        r.informer("%s : %d mesure(s) supprimée(s) ou de contrôle dans "
                   "TopoDroid, non reprises." % (nom, supprimees))
    if orphelines:
        r.informer("%s : %d mesure(s) sans station, laissées de côté comme "
                   "le fait TopoDroid." % (nom, orphelines))
    for f in tables.get("fixeds", []):
        if f[0] != ident or len(f) < 7:
            continue
        x, y = nombre(f[3]), nombre(f[4])
        alt, asl = nombre(f[5]), nombre(f[6])
        if x is None or y is None or (x == 0 and y == 0):
            continue
        c.cs = "long-lat"
        c.fixes.append((f[2], x, y, asl if asl and asl > -900 else alt or 0,
                        "GPS de TopoDroid, altitude sur le géoïde"))
        c.entrees.setdefault(f[2], nom)
    for t in tables.get("stations", []):
        if t[0] == ident and len(t) > 3 and t[3].strip():
            c.notes.append("station %s : %s" % (t[2], t[3].strip()))
    if seance.visees:
        r.cavites.append(c)
