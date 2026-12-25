# -*- coding: utf-8 -*-
"""Plan d'ensemble et atlas en PDF d'une cavité dessinée dans Therion.

Therion calcule et exporte ; ce paquet met en page.

- `shp`        : lit les shapefiles de Therion ;
- `lecture`    : lance l'export, lit les dessins, les chiffres et les noms ;
- `papier`     : dessine sur une feuille, en millimètres ;
- `rendu`      : galeries, symboles, légende ;
- `etiquettes` : place les noms ;
- `planches`   : découpe le réseau en pages, ou en bandes sur un plan ;
- `relief`     : ombrage et courbes d'un MNT ;
- `pages`      : le plan et l'atlas ;
- `liens`      : liens et signets dans le PDF.
"""
