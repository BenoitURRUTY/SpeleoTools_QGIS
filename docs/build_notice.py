"""Assemble les fiches de docs/ en une notice unique.

    python3 docs/build_notice.py [sortie.md]

Le document produit reprend, dans l'ordre, le sommaire puis chaque fiche —
notice d'utilisation et méthode. Les liens entre fiches deviennent des ancres
internes, et les traits de séparation horizontaux sont retirés.
"""
import io
import os
import re
import sys

ICI = os.path.dirname(os.path.abspath(__file__))

FICHES = [
    ("Notice.md", None),
    ("Prise_en_main.md", "prise-en-main"),
    ("Therion.md", "therion"),
    ("Conversion.md", "conversion"),
    ("Controle.md", "controle"),
    ("Atlas.md", "atlas"),
    ("Reseau.md", "reseau"),
    ("Import_Therion.md", "import-therion"),
    ("Epaisseur_roche.md", "epaisseur-roche"),
    ("Visualisations_MNT.md", "visualisations-mnt"),
    ("Prospection.md", "prospection"),
    ("Prospection_nuage.md", "prospection-nuage"),
    ("Coupe_geologique.md", "coupe-geologique"),
    ("Coupe_speleo.md", "coupe-speleo"),
    ("Reorienter.md", "reorienter"),
    ("Topo_ancienne.md", "topo-ancienne"),
    ("Calage.md", "calage"),
    ("Processing.md", "processing"),
    ("Options_thconfig.md", "options-thconfig"),
]

ANCRES = dict((nom, ancre) for nom, ancre in FICHES if ancre)


def version():
    chemin = os.path.join(os.path.dirname(ICI), "metadata.txt")
    for ligne in io.open(chemin, encoding="utf-8"):
        if ligne.startswith("version="):
            return ligne.split("=", 1)[1].strip()
    return "?"


def corps(nom):
    texte = io.open(os.path.join(ICI, nom), encoding="utf-8").read()
    texte = re.sub(r"^---\n.*?\n---\n", "", texte, flags=re.S)      # front matter
    texte = re.sub(r"^\s*---\s*$", "", texte, flags=re.M)           # filets
    for fichier, ancre in ANCRES.items():
        texte = texte.replace("(%s)" % fichier, "(#%s)" % ancre)
        texte = texte.replace("(docs/%s)" % fichier, "(#%s)" % ancre)
    return texte.strip() + "\n"


def main():
    sortie = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ICI, "Notice_SpeleoTools.md")
    morceaux = ["# SpeleoTools — notice complète\n",
                "\nPlugin QGIS pour la spéléologie et le karst — version %s.\n"
                "Document unique regroupant les fiches de `docs/` : pour chaque "
                "outil, une notice d'utilisation puis la méthode employée.\n\n"
                % version()]
    for nom, _ancre in FICHES:
        morceaux.append(corps(nom))
        morceaux.append("\n")
    io.open(sortie, "w", encoding="utf-8").write("\n".join(morceaux))
    print("Notice écrite : %s (%d caractères)"
          % (sortie, sum(len(m) for m in morceaux)))


if __name__ == "__main__":
    main()
