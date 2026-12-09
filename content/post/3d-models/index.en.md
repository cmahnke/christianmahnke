---
date: 2024-02-24T10:16:44+02:00
title: "3D Models in the browser"
keywords: Fat Lava Vase, GLTF, GLB, A-Frame
description: "3D representation of a 60s vase in the browser"
params:
  iiif:
    presentationVersion: 4
    behavior: individuals
  preview:
    image: preview.png
    hide: true
  scss:
    - scss/3d/3d-model.scss
  js:
    - ts/aframe.ts
  wikidata:
    - https://www.wikidata.org/wiki/Q3010266
    - https://www.wikidata.org/wiki/Q28135989
    - https://www.wikidata.org/wiki/Q3525922
tags:
  - Light
  - Licht2024
  - 3D
  - Three.js
  - Blender
  - Photogrammetry
outputs:
  - html
  - iiif-manifest
  - pdf-article
resources:
  - src: preview.png
    name: preview
  - src: /applications/digitalkoordinator/vase1/model/LavaVase.glb
    params:
      label: Fat Lava Vase
---

Maybe it will become a virtual exhibition about orange ceramics...

<!--more-->

In my office there is a small collection of orange ceramics from the 60s / 70s (mostly summarised as ‘Fat Lava’).  

## Digitisation

The process is called [photogrammetry](https://de.wikipedia.org/wiki/Photogrammetrie), whereby a 3D model (and the texture) is reconstructed from individual images from different viewing directions. Despite the relatively simple geometry and low (shown) spatial resolution, between 50 and 70 images were required for each of the exhibits shown.

{{< details summary="Data editing and conversion" >}}

* The created models were post-processed in [Blender](https://www.blender.org/).
* The conversion to GLTF/GLB format was done with [`obj2gltf`](https://github.com/CesiumGS/obj2gltf).
* The metadata was added with [`gltf-transform`](https://gltf-transform.dev/).
{{< /details >}}

## Presentation

The exhibits shown can be rotated and enlarged, and a full-screen display is also possible. The presentation using VR glasses could not be tested due to a lack of appropriate equipment. The prototype was realised using the JavaScript library [A-Frame](https://aframe.io/), so minor problems such as blurred perspectives are possible.
The display was tested with Chrome and Safari, in Firefox and Edge the objects may be slightly distorted.

## Result

{{< aframe-3d-model src="/applications/digitalkoordinator/vase1/model/LavaVase.glb" initialPosition="0 0.5 6" minDistance=5 preview="preview.png" caption="Fat Lava vase" >}}
