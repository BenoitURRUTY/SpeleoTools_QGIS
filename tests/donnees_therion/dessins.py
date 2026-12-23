"""Régénère les exports de référence avec le vrai Therion.

    python3 tests/donnees_therion/dessins.py

`reseau.th` est un petit réseau inventé : deux topographies reliées par un
`equate`, une entrée, des antennes, une visée de surface. Il est exporté deux
fois, sans dessin puis avec des scraps, parce que Therion n'écrit pas la coupe
développée dans le même repère dans les deux cas.
"""
import os
import re
import subprocess
import sys
import types

ICI = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(os.path.dirname(ICI))
paquet = types.ModuleType("SpeleoTools")
paquet.__path__ = [PLUGIN]
sys.modules["SpeleoTools"] = paquet
from SpeleoTools import therion_core as tc                    # noqa: E402


def therion(nom, texte):
    with open(os.path.join(ICI, nom), "w", encoding="utf-8") as f:
        f.write(texte)
    tc.creer_dossiers_sorties(tc.Thconfig.lire(os.path.join(ICI, nom)))
    subprocess.run(["therion", nom], cwd=ICI, stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, check=True)
    os.remove(os.path.join(ICI, nom))


EXPORTS = """cs EPSG:2154
export map -projection plan -fmt esri -o %(d)s/plan
export model -fmt esri -o %(d)s/plan
export map -projection extended -fmt esri -o %(d)s/coupe
export map -projection [elevation 60] -fmt esri -o %(d)s/elevation
"""
XVI = """layout x
  scale 1 100
  grid-size 1 1 1 m
  grid bottom
endlayout
"""
therion("a.thconfig", "source reseau.th\n" + EXPORTS % {"d": "nu"} + XVI
        + "".join("export map -projection %s -fmt xvi -layout x -o %s.xvi\n"
                  % (p, n) for p, n in (("extended", "coupe"),
                                        ("[elevation 60]", "elevation"))))
bloc = "encoding utf-8\n"
partiel = bloc
for nom, projection in (("coupe", "extended"),
                        ("elevation", "[elevation 60]")):
    stations = tc.stations_xvi(open(os.path.join(ICI, nom + ".xvi")).read())
    for topo in ("amont", "aval"):
        liste = [p for p in stations if p[2].endswith("@%s.reseau" % topo)]
        texte, _ = tc.texte_scraps(liste, "S%s-%s" % (nom[0], topo),
                                   projection, None, 50, racine="reseau")
        xs, ys = [p[0] for p in liste], [p[1] for p in liste]
        cadre = [(min(xs) - 40, min(ys) - 40), (max(xs) + 40, min(ys) - 40),
                 (max(xs) + 40, max(ys) + 40), (min(xs) - 40, max(ys) + 40)]
        mur = "  line wall -close on\n%s  endline\nendscrap" % "".join(
            "    %.1f %.1f\n" % p for p in cadre + cadre[:1])
        bloc += texte.replace("endscrap", mur)
        if (nom, topo) == ("coupe", "amont"):
            partiel += texte.replace("endscrap", mur)
with open(os.path.join(ICI, "dessins.th2"), "w", encoding="utf-8") as f:
    f.write(bloc)
source = open(os.path.join(ICI, "reseau.th"), encoding="utf-8").read()
source = re.sub(r"\nendsurvey reseau", "\n  input dessins.th2\nendsurvey reseau",
                source)
with open(os.path.join(ICI, "avec.th"), "w", encoding="utf-8") as f:
    f.write(source)
therion("b.thconfig", "source avec.th\n" + EXPORTS % {"d": "scraps"})
# Coupe commencée : seule la topo « amont » est dessinée. Therion n'exporte
# plus que ses stations, le XVI garde tout.
with open(os.path.join(ICI, "dessins.th2"), "w", encoding="utf-8") as f:
    f.write(partiel)
therion("c.thconfig", """source avec.th
export map -projection extended -fmt esri -o partiel/coupe
export map -projection extended -fmt xvi -layout x -o partiel/coupe.xvi
""" + XVI)
os.remove(os.path.join(ICI, "dessins.th2"))
for f in ("coupe.xvi", "elevation.xvi", "avec.th", "therion.log"):
    if os.path.exists(os.path.join(ICI, f)):
        os.remove(os.path.join(ICI, f))
