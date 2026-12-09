---
date: 2026-12-10T18:22:44+02:00
title: "Blog Beiträge bei Zenodo"
params:
  cite: true
  wikidata:
    - https://www.wikidata.org/wiki/Q96473517
draft: true
tags:
  - Blog
  - Archive
  - Zenodo
---

Ausgewählte Blogbeiträge werden nun auch auf Zenodo veröffentlicht...
<!--more-->

...nachdem Experimente seitens der DNB zur Webarchivierung meiner Blogs Anfang 2024 nicht erfolgreich waren und die Limits des Internetarchivs in letzter Zeit immer weiter reduziert wurden, sodass die Archivierung dieses Blogs (und der verlinkten Seiten) nicht mehr immer zuverlässig funktioniert, werden nun ausgewählte Beiträge als PDF auf Zenodo veröffentlicht.

Für die technische Umsetzung werden [Vivliostyle](https://vivliostyle.org/) für die Erzeugung der einzelnen PDFs, [`pikepdf`](https://github.com/pikepdf/pikepdf) für die Anpassung der PDF-Metadaten und das Python-Modul [`invenio-rest-api-client`](https://github.com/Terradue/invenio-rest-api-client) zum Hochladen der PDFs genutzt.

Für die Metadatenmodellierung habe ich mich am Artikel ["Making your blog FAIR"](https://drmowinckels.io/blog/2024/fair-blog/) von Athanasia Mo Mowinckel orientiert.

## Technische Umsetzung

Zur Umsetzung wurde ein eigenes Hugo-Ausgabeformat für die PDF-Generierung definiert. Die Unterschiede bestehen darin, einige HTML-Konstrukte zu ersetzen und angepasstes CSS für HTML bereitzustellen. Die erzeugten Ausgabedaten werden dann mit einem einfachen Skript im Ausgabeverzeichnis gesucht und an einen Wrapper für Vivliostyle übergeben, um daraus PDFs zu generieren. Dieser Wrapper ist auch via NPM unter dem Namen [`vivliostyle-batch-cli`](https://www.npmjs.com/package/@projektemacher/vivliostyle-batch-cli)) verfügbar. Seine Hauptaufgabe besteht darin, das Rendering von komplexeren Inhalten (wie iFrames, JavaScript-Komponenten und Canvas) zu ermöglichen, da diese häufig ein spezifisches Timing für asynchron geladene und generierte Inhalte benötigen.

Da Vivliostyle jedoch keine komplexen Metadaten (wie XMP) unterstützt, ist vor dem Upload noch eine Bearbeitung mit [`pikepdf`](https://github.com/pikepdf/pikepdf) notwendig.

Der letzte Schritt ist dann der Upload zu Zenodo. Dafür existieren verschiedene Python-Module, aber viele unterstützen nur die „alte” (Deposit-)API. Da das Datenmodell jedoch etwas komplexer geworden ist (Dateien und Links in Englisch und Deutsch sowie Links zum Internetarchiv), kann nur die Invenio API (über [`invenio-rest-api-client`](https://github.com/Terradue/invenio-rest-api-client)) genutzt werden.

## Beiträge

Diese Beiträge sind derzeit auch über Zenodo verfügbar:
{{< zenodo-list >}}
