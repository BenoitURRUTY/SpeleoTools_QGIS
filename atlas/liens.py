# -*- coding: utf-8 -*-
"""Ajouter des liens internes et des signets à un PDF écrit par Qt.

Qt ne sait pas le faire, et pypdf n'est pas livré avec QGIS. Le format prévoit
l'ajout à la fin du fichier : on redéfinit les pages touchées, sans relire le
reste. Les liens sont donnés en millimètres depuis le coin haut-gauche.
"""
import re

_PT = 72 / 25.4


def _texte(t):
    return b"<FEFF" + t.encode("utf-16-be").hex().upper().encode() + b">"


def ajouter(chemin, hauteur, liens=(), signets=(), numeros=()):
    """`liens` : [(page, x0, y0, x1, y1, page visée)] ; `signets` :
    [(titre, page)]. Les pages comptent à partir de 1. `numeros` : [(page,
    style, premier)], pour que le lecteur de PDF affiche les numéros imprimés ;
    style « r » : i, ii ; « D » : 1, 2 ; « A » : A, B.

    Rend False, sans rien changer, si le fichier n'a pas la forme attendue.
    """
    with open(chemin, "rb") as f:
        brut = f.read()
    try:
        ancien = int(re.findall(rb"startxref\s+(\d+)", brut)[-1])
        queue = brut[ancien:]
        if not queue.startswith(b"xref"):
            return False
        taille = int(re.search(rb"/Size\s+(\d+)", queue)[1])
        racine = int(re.search(rb"/Root\s+(\d+) 0 R", queue)[1])
        info = re.search(rb"/Info\s+(\d+) 0 R", queue)
        positions = _positions(queue)

        def objet(n):
            m = re.compile(rb"\s*%d 0 obj\s*(.*?)\s*endobj" % n, re.S).match(
                brut, positions[n])
            return m[1]
        catalogue = objet(racine)
        pages = objet(int(re.search(rb"/Pages\s+(\d+) 0 R", catalogue)[1]))
        feuilles = [int(n) for n in re.findall(rb"(\d+) 0 R", re.search(
            rb"/Kids\s*\[(.*?)\]", pages, re.S)[1])]
    except (IndexError, TypeError, ValueError, KeyError):
        return False
    par_page = {}
    for p, x0, y0, x1, y1, vers in liens:
        if 1 <= p <= len(feuilles) and 1 <= vers <= len(feuilles):
            par_page.setdefault(p, []).append(
                b"<</Type/Annot/Subtype/Link/Border[0 0 0]/Rect[%.2f %.2f "
                b"%.2f %.2f]/Dest[%d 0 R/Fit]>>" % (
                    x0 * _PT, (hauteur - y1) * _PT, x1 * _PT,
                    (hauteur - y0) * _PT, feuilles[vers - 1]))
    neufs = {}
    for p, L in par_page.items():
        page = objet(feuilles[p - 1])
        page = re.sub(rb"/Annots\s*(\d+ 0 R|\[.*?\])", b"", page, flags=re.S)
        if not page.endswith(b">>"):
            return False
        neufs[feuilles[p - 1]] = page[:-2] + b"\n/Annots[" + b"\n".join(
            L) + b"]\n>>"
    signets = [s for s in signets if 1 <= s[1] <= len(feuilles)]
    if signets:
        tete = taille
        for i, (titre, p) in enumerate(signets):
            q = b"<</Title %s/Parent %d 0 R/Dest[%d 0 R/Fit]" % (
                _texte(titre), tete, feuilles[p - 1])
            if i:
                q += b"/Prev %d 0 R" % (tete + i)
            if i + 1 < len(signets):
                q += b"/Next %d 0 R" % (tete + i + 2)
            neufs[tete + 1 + i] = q + b">>"
        neufs[tete] = b"<</Type/Outlines/First %d 0 R/Last %d 0 R/Count %d>>" \
            % (tete + 1, tete + len(signets), len(signets))
        taille = tete + 1 + len(signets)
        neufs[racine] = re.sub(rb"/(Outlines\s+\d+ 0 R|PageMode\s*/\w+)", b"",
                               catalogue)[:-2] + \
            b"/Outlines %d 0 R/PageMode/UseOutlines>>" % tete
    numeros = [q for q in numeros if 1 <= q[0] <= len(feuilles)]
    if numeros:
        neufs[racine] = re.sub(
            rb"/PageLabels\s*(\d+ 0 R|<<.*?>>\s*\]\s*>>)", b"",
            neufs.get(racine, catalogue), flags=re.S)[:-2] + \
            b"/PageLabels<</Nums[" + b"".join(
                b"%d<</S/%s/St %d>>" % (p - 1, s.encode(), n)
                for p, s, n in numeros) + b"]>>>>"
    if not neufs:
        return True
    bloc, table = b"\n", b"xref\n0 1\n0000000000 65535 f \n"
    for n in sorted(neufs):
        table += b"%d 1\n%010d 00000 n \n" % (n, len(brut) + len(bloc))
        bloc += b"%d 0 obj\n%s\nendobj\n" % (n, neufs[n])
    fin = b"trailer\n<</Size %d/Root %d 0 R/Prev %d" % (taille, racine, ancien)
    if info:
        fin += b"/Info %s 0 R" % info[1]
    fin += b">>\nstartxref\n%d\n%%%%EOF\n" % (len(brut) + len(bloc))
    with open(chemin, "ab") as f:
        f.write(bloc + table + fin)
    return True


def _positions(queue):
    """Table des objets : `{numéro: position}`."""
    sortie, p = {}, re.match(rb"xref\s*", queue).end()
    tete = re.compile(rb"(\d+) (\d+)\s*\n")
    while True:
        m = tete.match(queue, p)
        if not m:
            return sortie
        p = m.end()
        for i in range(int(m[2])):
            ligne = queue[p + 20 * i:p + 20 * i + 20]
            if ligne[17:18] == b"n":
                sortie[int(m[1]) + i] = int(ligne[:10])
        p += 20 * int(m[2])
