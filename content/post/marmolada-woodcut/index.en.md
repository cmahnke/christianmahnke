---
date: 2024-09-15T18:07:44+02:00
title: 'Climate change in art...'
keywords: Marmolada, Dolomites, Alps, Glacier, Elevation profile
description: "Visually determine camera positions with geodata in Blender"
params:
  pdfDownload: false
  cite: true
  preview: img/print.jpg
  linkedart:
    description: "A colour woodcut of Mount Marmolada in the Dolomites"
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

...is "old news" by now: Neither when it comes to the effects that can be recognised in old works, nor as an object of art itself.
<!--more-->

While the last approach had perhaps already reached its climax with ["Soylent Green "](https://en.wikipedia.org/wiki/Soylent_Green), today I have the opportunity to point out the melting of the glaciers in the [Dolomites](https://en.wikipedia.org/wiki/Dolomites).

{{< gallery >}}
[
  {"src": "img/print.jpg", "alt": "Print"},
  {"src": "img/monogram.jpg", "alt": "Monogram"}
]
{{</ gallery >}}

I acquired this woodcut a few weeks ago and I couldn't find out anything about the monogram and thus the artist. Even the respected experts Gerbrand Caspers (curator of [Das Haus der Frau](https://www.dashausderfrau.nl/) and [The Linosaurus](https://gerrie-thefriendlyghost.blogspot.com/)) and [Wolfgang Barina](http://www.wolfgang-barina.de/kunst/) were unable to identify it. But Wolfgang was able to determine the motif, i.e. the mountain, many thanks for that!

## Perspective

{{< image-compare image1="img/print.jpg" caption1="Holzschnitt" image2="img/render.jpg" caption2="3D Bild aus Höhenprofil" caption="Comparison: woodcut and 3D view from the height profile" >}}

The picture shows the mountain [Marmolata](https://de.wikipedia.org/wiki/Marmolata), which had a turbulent history, for example during the First World War, from the north, very probably from the vicinity of "falesia Col Rodella" near [Canazei](https://de.wikipedia.org/wiki/Canazei). An elevation profile converted into a 3D view (using [Blender](https://www.blender.org/)) helped to determine the perspective more precisely. Minor inconsistencies certainly fall under artistic liberty. For comparison, here is a current all-round view from the specific position:

{{< html/iframe-consent preview="<img class='video-preview' src='img/preview.jpg' alt='Preview'>" >}}
  {{< streetview url="https://www.google.com/maps/embed?pb=!4v1726427311620!6m8!1m7!1sCAoSLEFGMVFpcE1hWDRoN0Z5NExFdlpaSFFQUXh4NV9MZ3g0aHRYY1d0d0NKMWVS!2m2!1d46.495287!2d11.7513511!3f98.78276099443083!4f4.4556945190209944!5f1.4219312166764295" caption="Location: View of the Marmolata from near Col Rodella, Canazei" >}}
{{< /html/iframe-consent >}}

## The glacier

The retreat of the glacier in the centre of the picture is a dramatic contrast to the war. It seems so present here because it is the only part of the picture for which no colour has been used. Something that was represented by an omission is soon really gone:

This glacier, like most in the Alps, is affected by ["glacier retreat"](https://en.wikipedia.org/wiki/Retreat_of_glaciers_since_1850). It is currently estimated that it will have disappeared by 2040 - in around 15 years!

As illustrations are more appealing than statistics, here is a comparison with a photo taken in August 2024:

{{< image-compare image1="img/print.jpg" caption1="Woodcut" image2="img/august-2024.jpg" caption2=`Photo August 2024 by <a href="https://maps.app.goo.gl/vFW7pE6TXFaHUbgp7">Marco Beretta</a><br>(sky cut)` caption="Comparison: woodcut and photo taken in August 2024 (sky cut)" >}}

## Notes and acknowledgements
* [&lt;img-comparison-slider&gt;](https://img-comparison-slider.sneas.io/examples.html) is used for the image comparison.
* The [Blender Relief Tutorial](https://somethingaboutmaps.wordpress.com/blender-relief-tutorial-getting-set-up/) by Daniel Huffman was the basis for determining the location.
* The height information originates from [Tinitaly](https://tinitaly.pi.ingv.it/){{< footnote label="Tarquini S., I. Isola, M. Favalli, A. Battistini, G. Dotta (2023). TINITALY, a digital elevation model of Italy with a 10 meters cell size (Version 1.1). Istituto Nazionale di Geofisica e Vulcanologia (INGV)." url="https://doi.org/10.13127/tinitaly/1.1" />}}{{< footnote label="Tarquini S., I. Isola, M. Favalli, F. Mazzarini, M. Bisson, M.T. Pareschi, E. Boschi (2007). TINITALY/01: a new triangular irregular network of Italy. Annals of Geophysics." url="https://doi.org/10.4401/ag-4424" />}}:

**P.S.:** If anyone recognises the monogram, I would be grateful for a hint.
