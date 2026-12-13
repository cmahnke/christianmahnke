---
date: 2024-09-15T18:07:44+02:00
title: 'Der Klimawandel in der Kunst...'
keywords: Marmolata, Dolomiten, Alpen, Gletscher, Höhenprofil
description: "Kamerapositionen visuell bestimmen mit Geodaten in Blender"
params:
  pdfDownload: false
  cite: true
  preview: img/print.jpg
  linkedart:
    description: "Ein Farbholzschnitt des Berges Marmolata in den Dolomiten"
    owner:
      wikidata: https://www.wikidata.org/wiki/Q137668638
  wikidata:
    - https://www.wikidata.org/wiki/Q203241
    - https://www.wikidata.org/wiki/Q137668018
    - https://www.wikidata.org/wiki/Q137661693
    - https://www.wikidata.org/wiki/Q258031
    - https://www.wikidata.org/wiki/Q903816
    - https://www.wikidata.org/wiki/Q3682472
    - https://www.wikidata.org/wiki/Q1674866
    - https://www.wikidata.org/wiki/Q124719690
tags:
  - Art
  - Alps
  - ClimateChange
  - WoodblockPrint
  - Geodata
  - Blender
  - UnknownArtist
  - Visualisation
  - _ArtCollection
outputs:
  - bibtex
  - html
  - linkedart
  - pdf-article
resources:
  - src: img/preview.jpg
    params:
      linkedart:
        skip: true
  - src: img/render.jpg
    params:
      linkedart:
        skip: true
  - src: img/august-2024.jpg
    params:
      linkedart:
        skip: true
---

...ist kein neues Thema mehr: Weder wenn es um die Auswirkungen geht, die sich in alten Werken erkennen lassen, noch als Gegenstand von Kunst selber.
<!--more-->

Während letzter Ansatz vielleicht schon mit ["… Jahr 2022 … die überleben wollen"](https://de.wikipedia.org/wiki/%E2%80%A6_Jahr_2022_%E2%80%A6_die_%C3%BCberleben_wollen) seinen Höhepunkt erreicht hatte, bietet sich mir heute die Möglichkeit auf die Gletscherschmelze in den [Dolomiten](https://de.wikipedia.org/wiki/Dolomiten) hinzuweisen.

{{< gallery >}}
[
  {"src": "img/print.jpg", "alt": "Druck"},
  {"src": "img/monogram.jpg", "alt": "Monogramm"}
]
{{</ gallery >}}

Diesen Holzschnitt habe ich vor einigen Wochen erworben und es lies sich nichts über das Monogramm und damit den Künstler herausfinden. Auch die geschätzten Experten Gerbrand Caspers (Betreiber von [Das Haus der Frau](https://www.dashausderfrau.nl/) und [The Linosaurus](https://gerrie-thefriendlyghost.blogspot.com/)) und [Wolfgang Barina](http://www.wolfgang-barina.de/kunst/) konnten es nicht zuordnen. Aber Wolfgang konnte das Motiv, also den Berg bestimmen, vielen Dank an dieser Stelle dafür!

## Perspektive

{{< image-compare image1="img/print.jpg" caption1="Holzschnitt" image2="img/render.jpg" caption2="3D Bild aus Höhenprofil" caption="Vergleich: Holzschnitt und 3D-Ansicht aus dem Höhenprofil" >}}

Das Bild zeigt den Berg [Marmolata](https://de.wikipedia.org/wiki/Marmolata), der z.B. im Ersten Weltkrieg eine bewegte Geschichte hatte, aus nördlicher Richtung, sehr wahrscheinlich aus der Nähe von "falesia Col Rodella" bei [Canazei](https://de.wikipedia.org/wiki/Canazei). Zur genaueren Bestimmung der Perspektive half ein mit Hilfe von [Blender](https://www.blender.org/) in eine 3D Ansicht umgewandeltes Höhenprofil. Kleinere Ungereimtheiten fallen sicher unter künstlerische Freiheit. Zum Vergleich hier eine aktuelle Rundumansicht aus der bestimmten Position:

{{< html/iframe-consent preview="<img class='video-preview' src='img/preview.jpg' alt='Vorschau'>" >}}
  {{< streetview url="https://www.google.com/maps/embed?pb=!4v1726427311620!6m8!1m7!1sCAoSLEFGMVFpcE1hWDRoN0Z5NExFdlpaSFFQUXh4NV9MZ3g0aHRYY1d0d0NKMWVS!2m2!1d46.495287!2d11.7513511!3f98.78276099443083!4f4.4556945190209944!5f1.4219312166764295" caption="Standort: Blick auf die Marmolata von der Col Rodella bei Canazei" >}}
{{< /html/iframe-consent >}}

## Der Gletscher

Anders dramatisch als der Krieg ist der Rückgang des Gletschers in der Bildmitte. Dieser wirkt hier so präsent, weil der einzige Teil des Bildes ist, für das keine Farbe verwendet wurde. Etwas, das durch eine Auslassung dargestellt wurde, ist bald wirklich weg:

Dieser Gletscher ist, wie die meisten in den Alpen, vom ["Gletscherschwund"](https://de.wikipedia.org/wiki/Gletscherschwund_seit_1850) betroffen. Derzeit geht man davon aus, dass er um 2040 - in ca. 15 Jahren - verschwunden sein wird!

Da Abbildungen eingängiger sind als Statistiken, hier der Vergleich mit einer Aufnahme aus dem August 2024:

{{< image-compare image1="img/print.jpg" caption1="Holzschnitt" image2="img/august-2024.jpg" caption2=`Aufnahme August 2024 von <a href="https://maps.app.goo.gl/vFW7pE6TXFaHUbgp7">Marco Beretta</a><br>(Himmel beschnitten)` caption="Vergleich: Holzschnitt und Aufnahme von August 2024 (Himmel beschnitten)" >}}

## Anmerkungen und Danksagungen
* Für den Bildvergleich kommt [&lt;img-comparison-slider&gt;](https://img-comparison-slider.sneas.io/examples.html) zum Einsatz.
* Das [Blender Relief Tutorial](https://somethingaboutmaps.wordpress.com/blender-relief-tutorial-getting-set-up/) von Daniel Huffman war die Grundlage für die Ortsbestimmung.
* Die Höheninformationen stammen aus [Tinitaly](https://tinitaly.pi.ingv.it/){{< footnote label="Tarquini S., I. Isola, M. Favalli, A. Battistini, G. Dotta (2023). TINITALY, a digital elevation model of Italy with a 10 meters cell size (Version 1.1). Istituto Nazionale di Geofisica e Vulcanologia (INGV)." url="https://doi.org/10.13127/tinitaly/1.1" />}}{{< footnote label="Tarquini S., I. Isola, M. Favalli, F. Mazzarini, M. Bisson, M.T. Pareschi, E. Boschi (2007). TINITALY/01: a new triangular irregular network of Italy. Annals of Geophysics." url="https://doi.org/10.4401/ag-4424" />}}:

**P.S.:** Fall jemand das Monogramm wieder erkennt, bin ich für einen Hinweis dankbar.
