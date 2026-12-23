"""Habillage des couches de la coupe : un terrain qui se lit d'un coup d'œil.

La couche Terrain porte trois lignes par galerie : le sol le plus bas, le sol
médian et le sol le plus haut autour de chaque station. Dessinées telles
quelles, elles font croire à trois terrains. Ici, seule la médiane se voit :
c'est le trait du sol. L'écart entre les deux autres est la couche Bande.
"""
from qgis.core import (
    QgsFillSymbol, QgsLineSymbol, QgsProcessingLayerPostProcessorInterface,
    QgsRuleBasedRenderer, QgsSingleSymbolRenderer,
)

SOL, BANDE, GALERIE, LIAISON = "#7a5524", "214,178,120,120", "#1f3a44", "#9aa5a9"

def _trait(couleur, largeur, style="solid"):
    return QgsLineSymbol.createSimple({
        "color": couleur, "width": str(largeur), "line_style": style,
        "capstyle": "round", "joinstyle": "round"})


def _terrain():
    racine = QgsRuleBasedRenderer.Rule(None)
    for symbole, filtre, nom in (
            (_trait("190,165,125,190", 0.3),
             "\"niveau\"='mediane' AND \"trajet\"='autre'",
             "Sol au-dessus des autres galeries"),
            (_trait(SOL, 0.7),
             "\"niveau\"='mediane' AND \"trajet\"='principal'",
             "Sol au-dessus de la galerie principale")):
        racine.appendChild(QgsRuleBasedRenderer.Rule(
            symbole, filterExp=filtre, label=nom))
    return QgsRuleBasedRenderer(racine)


def habiller(couche, role):
    """Pose le style de `role` : terrain, bande, galeries ou liaisons."""
    if role == "terrain":
        rendu = _terrain()
        for i, regle in enumerate(rendu.rootRule().children()):
            regle.symbol().symbolLayer(0).setRenderingPass(i)
        rendu.setUsingSymbolLevels(True)        # le trait épais par-dessus
    elif role == "bande":
        rendu = QgsSingleSymbolRenderer(QgsFillSymbol.createSimple(
            {"color": BANDE, "outline_style": "no"}))
    elif role == "galeries":
        rendu = QgsSingleSymbolRenderer(_trait(GALERIE, 0.4))
    else:
        rendu = QgsSingleSymbolRenderer(_trait(LIAISON, 0.25, "dot"))
    couche.setRenderer(rendu)
    couche.triggerRepaint()


class _Habilleur(QgsProcessingLayerPostProcessorInterface):
    def __init__(self, role):
        super().__init__()
        self.role = role

    def postProcessLayer(self, layer, context, feedback):
        if layer is not None and layer.isValid():
            habiller(layer, self.role)


_HABILLEURS = {}            # gardés en vie : QGIS n'en prend pas possession


def habiller_au_chargement(context, identifiant, role):
    if identifiant and context.willLoadLayerOnCompletion(identifiant):
        if role not in _HABILLEURS:
            _HABILLEURS[role] = _Habilleur(role)
        context.layerToLoadOnCompletionDetails(
            identifiant).setPostProcessor(_HABILLEURS[role])
