# -*- coding: utf-8 -*-
"""
SpeleoTools — détection de l'encodage des attributs d'un shapefile.

Un shapefile stocke ses attributs dans un fichier DBF dont l'encodage est
déclaré — mal — à deux endroits : le fichier .cpg, souvent absent, et l'octet
29 de l'en-tête DBF (« language driver »). Therion écrit ses attributs en
UTF-8 mais laisse cet octet à 0x57, c'est-à-dire ANSI : QGIS lit alors des
octets UTF-8 comme du Windows-1252 et « é » (0xC3 0xA9) s'affiche « Ã© ».
Le fichier ment sur son contenu ; aucun réglage de QGIS n'y change rien.

Ce module fait donc primer le contenu sur les déclarations :
  1. les octets sont-ils du UTF-8 valide avec des caractères accentués ?
     → UTF-8, quelles que soient les déclarations (cas de Therion) ;
  2. sinon, le fichier .cpg s'il existe et qu'il n'annonce pas de l'UTF-8 ;
  3. sinon, l'octet « language driver » de l'en-tête DBF ;
  4. sinon, Windows-1252.

Aucune dépendance QGIS : testable seul.
"""

import os

# Correspondances LDID (octet 29 de l'en-tête DBF) → encodage Python.
# Table dBASE, limitée ici aux valeurs que l'on rencontre en pratique.
LDID = {
    0x01: "cp437",
    0x02: "cp850",
    0x03: "cp1252",
    0x08: "cp865",
    0x09: "cp437",
    0x0A: "cp850",
    0x0B: "cp437",
    0x57: "cp1252",   # ANSI Windows
    0x58: "cp1252",
    0x59: "cp1252",
    0x64: "cp852",
    0x65: "cp866",
    0x6A: "cp737",
    0x87: "cp852",
    0xC8: "cp1250",
    0xC9: "cp1251",
    0xCA: "cp1254",
    0xCB: "cp1253",
}

# Noms rencontrés dans les .cpg → encodage Python
CPG_ALIASES = {
    "utf8": "UTF-8", "utf-8": "UTF-8", "65001": "UTF-8",
    "latin1": "ISO-8859-1", "iso-8859-1": "ISO-8859-1", "iso8859-1": "ISO-8859-1",
    "8859": "ISO-8859-1", "28591": "ISO-8859-1",
    "ansi": "cp1252", "cp1252": "cp1252", "windows-1252": "cp1252", "1252": "cp1252",
}

DEFAULT_FALLBACK = "cp1252"


def read_cpg(shp_path):
    """Encodage déclaré par le .cpg (ou .CPG), ou None."""
    base = os.path.splitext(shp_path)[0]
    for ext in (".cpg", ".CPG"):
        path = base + ext
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="ascii", errors="ignore") as fh:
                txt = fh.read().strip().lower()
        except OSError:
            return None
        if not txt:
            return None
        return CPG_ALIASES.get(txt, txt.upper())
    return None


def read_ldid(dbf_path):
    """Encodage déduit de l'octet 29 de l'en-tête DBF, ou None si 0 / inconnu."""
    try:
        with open(dbf_path, "rb") as fh:
            header = fh.read(32)
    except OSError:
        return None
    if len(header) < 30:
        return None
    return LDID.get(header[29])


def textes_dbf(data):
    """Octets des valeurs de texte d'un DBF, sans l'en-tête ni les nombres.

    L'en-tête contient des octets quelconques (longueurs, nombre
    d'enregistrements) : l'examiner avec le reste faisait prendre pour de
    l'ANSI des fichiers en UTF-8, selon leur seule taille.
    """
    if len(data) < 33:
        return []
    n = int.from_bytes(data[4:8], "little")
    entete = int.from_bytes(data[8:10], "little")
    taille = int.from_bytes(data[10:12], "little")
    colonnes, place, i = [], 1, 32
    while i + 32 <= entete and data[i] != 0x0D:
        largeur = data[i + 16]
        if data[i + 11:i + 12] == b"C":
            colonnes.append((place, largeur))
        place += largeur
        i += 32
    sortie = []
    for k in range(n):
        debut = entete + k * taille
        for p, largeur in colonnes:
            v = data[debut + p:debut + p + largeur].rstrip(b" \0")
            if v:
                sortie.append(v)
    return sortie


def looks_like_utf8(data):
    """True si les octets se décodent en UTF-8 ET contiennent au moins un
    caractère non ASCII (sinon, l'encodage n'a aucune importance).

    `data` est une suite d'octets ou une liste de valeurs. Un texte coupé par
    la largeur du champ peut finir au milieu d'un caractère : on le tolère."""
    accents = False
    for v in ([data] if isinstance(data, (bytes, bytearray)) else data):
        try:
            texte = v.decode("utf-8")
        except UnicodeDecodeError as e:
            if e.start < len(v) - 3 or e.reason != "unexpected end of data":
                return False
            texte = v[:e.start].decode("utf-8")
        accents = accents or any(ord(c) > 127 for c in texte)
    return accents


def detect_dbf_encoding(shp_path, fallback=DEFAULT_FALLBACK):
    """Encodage probable des attributs d'un shapefile.

    Retourne (encodage, explication). L'explication est destinée au journal :
    l'utilisateur doit pouvoir savoir POURQUOI cet encodage a été retenu.

    Le contenu prime sur les déclarations. Therion écrit ses attributs en
    UTF-8 mais laisse l'octet « language driver » du DBF à 0x57 (ANSI) : lues
    telles quelles, ces déclarations font afficher « Ã© » à la place de « é ».
    Or une suite d'octets réellement Windows-1252 accentués n'est presque
    jamais valide en UTF-8, alors qu'un texte UTF-8 est toujours lisible en
    Windows-1252 : le test « ces octets sont-ils du UTF-8 valide ? » tranche
    donc dans le bon sens, et une déclaration contraire est un mensonge.
    """
    dbf = os.path.splitext(shp_path)[0] + ".dbf"
    if not os.path.isfile(dbf):
        dbf_alt = os.path.splitext(shp_path)[0] + ".DBF"
        if os.path.isfile(dbf_alt):
            dbf = dbf_alt

    cpg = read_cpg(shp_path)
    try:
        with open(dbf, "rb") as fh:
            data = fh.read()
    except OSError:
        if cpg:
            return cpg, "fichier .dbf illisible, encodage du .cpg"
        return fallback, "fichier .dbf illisible, valeur par défaut"

    ldid = read_ldid(dbf)

    # 1) le contenu est-il du UTF-8 ? Cas de Therion, dont l'en-tête ment.
    textes = textes_dbf(data)
    if looks_like_utf8(textes):
        declare = []
        if cpg and cpg.upper().replace("_", "-") not in ("UTF-8", "UTF8"):
            declare.append(".cpg annonçait %s" % cpg)
        if ldid and ldid != "utf-8":
            declare.append("en-tête DBF annonçait %s" % ldid)
        why = "octets valides en UTF-8 (caractères accentués détectés)"
        if declare:
            why += " — déclaration ignorée : " + ", ".join(declare)
        return "UTF-8", why

    # 2) sinon, on fait confiance aux déclarations, .cpg d'abord
    if cpg:
        if cpg.upper().replace("_", "-") in ("UTF-8", "UTF8"):
            # le .cpg annonce de l'UTF-8 que le contenu dément
            return (ldid or fallback,
                    "le .cpg annonce UTF-8 mais les octets ne le sont pas — "
                    "encodage %s retenu" % (ldid or fallback))
        return cpg, "déclaré par le fichier .cpg"

    if ldid:
        return ldid, "octet « language driver » de l'en-tête DBF"

    # 3) aucun caractère non ASCII : le choix n'a aucune conséquence
    if not any(b > 127 for v in textes for b in v):
        return "UTF-8", "aucun caractère non ASCII"

    return fallback, "octets non valides en UTF-8, encodage Windows supposé"
