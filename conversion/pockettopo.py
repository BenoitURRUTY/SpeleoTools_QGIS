# -*- coding: utf-8 -*-
"""PocketTopo (Beat Heeb) : fichier .top et export texte .txt.

Sources : « PocketTopo File Formats » du 17.3.2010 (B. Heeb) pour le .top,
analyseur `davies` et sources de GHTopo pour l'export texte.
"""
import datetime
import os
import re
import struct

from .modele import (Cavite, ErreurFormat, Releve, Seance, Visee, decoder,
                     faire_date, lignes, lire_octets, nombre)


class _Flux:
    def __init__(self, b):
        self.b, self.o = b, 0

    def lire(self, f):
        v = struct.unpack_from("<" + f, self.b, self.o)
        self.o += struct.calcsize("<" + f)
        return v if len(v) > 1 else v[0]

    def chaine(self):
        n = k = 0
        while True:
            c = self.lire("B")
            n |= (c & 127) << k
            if c < 128:
                break
            k += 7
        t = self.b[self.o:self.o + n]
        if len(t) < n:
            raise struct.error("texte tronqué")
        self.o += n
        return t.decode("utf-8", "replace").strip()

    def station(self):
        v = self.lire("i")
        u = v & 0xffffffff
        if u in (0x80000000, 0x800fffff):
            return None
        if v < 0:
            return str(u - 0x80000001)
        return "%d.%d" % (v >> 16, v & 0xffff)


def _repetitions(r, brutes):
    """Réunit les visées répétées, notées à la suite entre mêmes stations."""
    from .topodroid import _moyenne
    sortie = []
    for t, v in brutes:
        if (sortie and v.vers is not None and sortie[-1][0] == t
                and sortie[-1][1][0].vers is not None
                and (v.de, v.vers) == (sortie[-1][1][0].de,
                                       sortie[-1][1][0].vers)):
            sortie[-1][1].append(v)
        else:
            sortie.append((t, [v]))
    for t, L in sortie:
        if len(L) > 1:
            L[0].longueur, L[0].azimut, L[0].pente = _moyenne(
                [(q.longueur, q.azimut, q.pente) for q in L])
            L[0].commentaire = " ; ".join(
                dict.fromkeys(q.commentaire for q in L if q.commentaire))
        yield t, L[0]


def lire_top(chemin, **_):
    b = lire_octets(chemin)
    if b[:3] != b"Top":
        raise ErreurFormat("ce n'est pas un fichier PocketTopo (.top).")
    if b[3] != 3:
        raise ErreurFormat("fichier PocketTopo de version %d ; seule la "
                           "version 3 est connue. Réenregistrez-le avec "
                           "PocketTopo 1.37." % b[3])
    f = _Flux(b)
    f.o = 4
    r = Releve("PocketTopo (.top)", chemin)
    c = Cavite(os.path.splitext(os.path.basename(chemin))[0])
    r.cavites.append(c)
    try:
        tours = []
        for _i in range(f.lire("i")):
            t = f.lire("q")
            com = f.chaine()
            d = f.lire("h")
            try:
                date = (datetime.datetime(1, 1, 1) + datetime.timedelta(
                    microseconds=t // 10)).date()
            except OverflowError:
                date = None
            tours.append(Seance(date=date, declinaison=d * 360.0 / 65536.0,
                                titre=com))
        sans = Seance(titre="visées sans séance")
        brutes = []
        for _i in range(f.lire("i")):
            de, vers = f.station(), f.station()
            dist, az, cl, drap, _roulis, n = f.lire("ihhBBh")
            com = f.chaine() if drap & 2 else ""
            az = (az % 65536) * 360.0 / 65536.0
            cl = cl * 360.0 / 65536.0
            if de is None and vers is None:
                continue
            if de is None:
                de, vers, az, cl = vers, None, az + 180.0, -cl
            if dist == 0 and vers is None:
                continue
            brutes.append((n, Visee(
                de, vers, dist / 1000.0, az % 360.0, cl, commentaire=com,
                sens=None if vers is None else
                ("left" if drap & 1 else "right"))))
        for n, v in _repetitions(r, brutes):
            (tours[n] if 0 <= n < len(tours) else sans).visees.append(v)
        for _i in range(f.lire("i")):
            st = f.station()
            x, y, z = f.lire("qqi")
            com = f.chaine()
            if st is not None and (x or y):
                c.fixes.append((st, x / 1000.0, y / 1000.0, z / 1000.0, com))
    except (struct.error, IndexError):
        raise ErreurFormat("fichier PocketTopo tronqué ou abîmé.")
    c.seances = tours + [sans]
    _finir(r, c)
    r.informer("Les croquis du .top ne sont pas convertis : Therion les "
               "ouvre en fond de dessin (xvi) depuis xtherion.")
    return r


def _finir(r, c):
    if not any(True for _ in c.visees()):
        raise ErreurFormat("aucune visée dans ce fichier PocketTopo.")
    if c.fixes:
        r.avertir("PocketTopo n'indique pas le système de coordonnées des "
                  "points de référence : ajoutez la ligne « cs » qui convient "
                  "au-dessus des « fix ».")


def lire_txt(chemin, **_):
    L = lignes(decoder(lire_octets(chemin)))
    m = re.match(r"^(.*)\(\s*(m|feet)\s*,\s*(360|400)\s*[,)]", L[0])
    if not m:
        raise ErreurFormat("ce n'est pas un export texte de PocketTopo.")
    ul = 1.0 if m.group(2) == "m" else 0.3048
    ua = 360.0 / float(m.group(3))
    r = Releve("PocketTopo (export texte)", chemin)
    c = Cavite(m.group(1).strip()
               or os.path.splitext(os.path.basename(chemin))[0])
    r.cavites.append(c)
    tours, brutes = {}, []
    for n, l in enumerate(L[1:], 2):
        l = l.strip()
        if not l:
            continue
        if l.startswith("["):
            t = l.split(None, 3)
            d = re.findall(r"\d+", t[1]) if len(t) > 1 else []
            tours[t[0].strip("[]:")] = Seance(
                date=faire_date(*d) if len(d) == 3 else None,
                declinaison=(nombre(t[2]) or 0.0) * ua
                if len(t) > 2 else None,
                titre=t[3].strip('"') if len(t) > 3 else "")
            continue
        corps, _, com = l.partition('"')
        com = com.rstrip('"').strip()
        corps, crochet, idt = corps.partition("[")
        drapeau = re.search(r"[<>]", corps + idt)
        t = corps.replace("<", " ").replace(">", " ").split()
        if not crochet:
            v = [nombre(q) for q in t[1:4]]
            if len(t) == 4 and None not in v and any(v[:2]):
                c.fixes.append((t[0],) + tuple(v) + (com,))
            continue
        v = [nombre(q) for q in t[-3:]]
        noms = t[:-3]
        if None in v or not 1 <= len(noms) <= 2:
            if noms:
                r.avertir("Ligne %d non comprise : « %s »" % (n, l[:60]))
            continue
        if len(noms) == 1 and v[0] == 0:
            continue                # ligne qui déclare une station
        brutes.append((idt.split("]")[0].strip(), Visee(
            noms[0], noms[1] if len(noms) == 2 else None, v[0] * ul,
            v[1] * ua % 360.0, v[2] * ua, commentaire=com,
            sens=None if len(noms) < 2 or not drapeau else
            ("left" if drapeau.group() == "<" else "right"))))
    sans = Seance()
    for k, v in _repetitions(r, brutes):
        tours.get(k, sans).visees.append(v)
    c.seances = list(tours.values()) + [sans]
    _finir(r, c)
    return r
