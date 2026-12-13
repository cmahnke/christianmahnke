---
date: 2026-07-01T11:33:44+02:00
title: "Kundenbuch des Ländlichen Einkaufszentrums Darlingerode"
keywords:
description: ""
params:
  cite: true
  iiifContext: http://iiif.io/api/image/2/context.json
  wikidata:
    - https://www.wikidata.org/wiki/Q504034
    - https://www.wikidata.org/wiki/Q879923
tags:
  - History
  - DigitalEdition
draft: true
outputs:
  - html
  - iiif-manifest
  - pdf-article
resources:
  - src: "front.jxl"
    name: front
    params:
      iiif: front/info.json
      label: uncounted
  - src: "front-verso.jxl"
    params:
      iiif: front-verso/info.json
      label: uncounted
  - src: "page001.jxl"
    params:
      iiif: page001/info.json
      label: uncounted
  - src: "page002.jxl"
    params:
      iiif: page002/info.json
      label: uncounted
  - src: "page002a.jxl"
    params:
      iiif: page002a/info.json
      label: uncounted
  - src: "page003.jxl"
    params:
      iiif: page003/info.json
      label: uncounted
  - src: "page004-verso.jxl"
    params:
      iiif: page004-verso/info.json
      label: 4
  - src: "page004-recto.jxl"
    params:
      iiif: page004-recto/info.json
      label: 4
  - src: "page005-verso.jxl"
    params:
      iiif: page005-verso/info.json
      label: 5
  - src: "page005-recto.jxl"
    params:
      iiif: page005-recto/info.json
      label: 5
  - src: "page006-verso.jxl"
    params:
      iiif: page006-verso/info.json
      label: 6
  - src: "page006-recto.jxl"
    params:
      iiif: page006-recto/info.json
      label: 6
  - src: "page007-verso.jxl"
    params:
      iiif: page007-verso/info.json
      label: 7
  - src: "page007-recto.jxl"
    params:
      iiif: page007-recto/info.json
      label: 7
  - src: "page008-verso.jxl"
    params:
      iiif: page008-verso/info.json
      label: 8
  - src: "page008-recto.jxl"
    params:
      iiif: page008-recto/info.json
      label: 8
  - src: "page009-verso.jxl"
    params:
      iiif: page009-verso/info.json
      label: 9
  - src: "page009-recto.jxl"
    params:
      iiif: page009-recto/info.json
      label: 9
  - src: "page010-verso.jxl"
    params:
      iiif: page010-verso/info.json
      label: 10
  - src: "page010-recto.jxl"
    params:
      iiif: page010-recto/info.json
      label: 10
  - src: "page011-verso.jxl"
    params:
      iiif: page011-verso/info.json
      label: 11
  - src: "page011-recto.jxl"
    params:
      iiif: page011-recto/info.json
      label: 11
---
In der DDR wurden Läden, besonders auf dem Land, von Konsumgenossenschaften getragen...
<!--more-->

...daher wurden sie kurz einfach "[Konsum](https://de.wikipedia.org/wiki/Konsum_(Unternehmen))" genannt. Jedes dieser Geschäfte führte ein Kundenbuch, in dem Anregungen und Kritik gesammlet wurden. Anders als beim "[Kummerkasten](https://de.wikipedia.org/wiki/Kummerkasten)" war dabei explizit auch eine Antwort vorgesehen. Zu diesem Zweck wurde extra die "[Anordnung über die Führung von Kundenbüchern in den Verkaufseinrichtungen und Gaststätten des sozialistischen Einzelhandels vom 2. Januar 1969](https://ddrgbl.mkrst.net/data/DDR-GBl%201969%20II.pdf#page=92)"{{< footnote label="Anordnung über die Führung von Kundenbüchern in den Verkaufseinrichtungen und Gaststätten des sozialistischen Einzelhandels vom 2. Januar 1969. Gesetzblatt der DDR, Teil II 1969, S. 92." url="https://ddrgbl.mkrst.net/data/DDR-GBl%201969%20II.pdf#page=92" >}} erlassen. Diese Anordnung lässt sich auf der Seite [DDR-GBl-Viewer](https://ddrgbl.mkrst.net/) (Gesetzblatt der Deutschen Demokratischen Republik (1949—1990)) von Maximilian Christian ansehen.   

Das [Museum Utopie und Alltag. Alltagskultur und Kunst aus der DDR](https://www.utopieundalltag.de/) in Eisenhüttenstadt, präsentiert auf museum-digital ein weiteres [Kundenbuch aus Storkow](https://brandenburg.museum-digital.de/object/3563).

## Kundenbuch

Beim vorliegende Kundenbuch handelt es sich um das des Ländliche Einkaufszentrum (LEZ) bzw. der Kaufhalle [Darlingerode](https://de.wikipedia.org/wiki/Darlingerode), das ca. 1984 eröffnet wurde.

Im Jahre 2016 wurde die [ehemalige Kaufhalle in ein Wohnhaus](https://www.volksstimme.de/lokal/wernigerode/ex-kaufhalle-wird-zum-wohnhaus-748024) umgebaut.

### Personen

Ein Teil der persönlichen Daten wurde unkenntlich gemacht, da nicht ausgeschlossen werden kann, dass Personen noch leben. So lies sich mindestens eine Person für 2019 noch im Netz nachweisen.

Da Frauen in der DDR [mit 60 in Rente gehen konnten](https://www.dhm.de/archiv/ausstellungen/lebensstationen/ddr_15.htm) und die letzten Einträg von 1988 bis 1990 entstanden sein müssen, wären die Rentnerinnen nach 36 Jahren in zwischen mindestens 96 Jahre alt. Daher kann davon ausgegangen werden, dass diese nicht mehr leben.

Für Rentnerinen https://de.statista.com/statistik/daten/studie/249309/umfrage/lebenserwartung-in-der-ddr/


https://imkerverband-st.de/wp-content/uploads/2019/02/Agenda_Werniger%C3%B6der_ImkertagJuli-2019.pdf


## Technische Umsetzung


### Auszeichnung

Für die weitere Bearbeitung und Auszeichnung der OCR Ergebnisse wurde [Label Studio]() eingesetzt. Der Vorteil war, das sich damit sehr schnell (weil relativ generisch) Nutzerschnittstellen zur annotation erstellen lassen. Sobald die Daten in Label Studio eingespielt waren, musste für das Projekt nur eine sehr einfache Eingabemaske konfiguriert werden. Dazu kommt ein XML Fragment zum Einsatz:

```xml
<View>
	<Image name="image" value="$ocr"/>
	<Labels name="label" toName="image">
		<Label value="Text" background="green"/>
		<Label value="Handwriting" background="blue"/>
		<Label value="Typewriter" background="beige"/>
		<Label value="Stamp" background="red"/>
	</Labels>
	<Labels name="features" toName="image">
		<Label value="Underline" background="#CAD2C5"/>
		<Label value="Date" background="#84A98C"/>
		<Label value="Time" background="#52796F"/>
		<Label value="Place" background="#354F52"/>
		<Label value="Person" background="#354F52"/>
		<Label value="Signature" background="#2F3E46"/>
	</Labels>
	<Rectangle name="bbox" toName="image" strokeWidth="3"/>
	<TextArea name="transcription" toName="image"
            editable="true" perRegion="true" transcription="true"
            maxSubmissions="1" rows="2" placeholder="Recognized Text"
            displayMode="tag"/>
</View>
```

Die daraus resultieren Eingabemaske sieht dann in Verbindung mit den OCR Inhalten so aus

{{< figure src="./label-studio.png" caption="Label Studio Eingabemaske" >}}
