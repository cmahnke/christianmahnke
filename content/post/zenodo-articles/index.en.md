---
date: 2026-11-28T10:22:44+02:00
title: "Blog posts at Zenodo"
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

Selected blog posts are now also being published on Zenodo...
<!--more-->

...since the DNB’s attempts to web-archive my blogs in early 2024 were unsuccessful and the limits of the Internet Archive have been steadily reduced lately, meaning that the archiving of this blog (and the linked pages) no longer always works reliably, selected posts are now being published as PDFs on Zenodo.

For the technical implementation, [Vivliostyle](https://vivliostyle.org/) is used to generate the individual PDFs, [`pikepdf`](https://github.com/pikepdf/pikepdf) for customizing the PDF metadata, and the Python module [`invenio-rest-api-client`](https://github.com/Terradue/invenio-rest-api-client) for uploading the PDFs.

For metadata modeling, I followed the guidelines in the article [“Making your blog FAIR”](https://drmowinckels.io/blog/2024/fair-blog/) by Athanasia Mo Mowinckel.

## Technical implementation

To implement this, a custom Hugo output format was defined for PDF generation. The differences consist of replacing certain HTML constructs and providing customized CSS for the HTML. The generated output data is then located in the output directory using a simple script and passed to a wrapper for Vivliostyle to generate PDFs. This wrapper is also available via NPM under the name [`vivliostyle-batch-cli`](https://www.npmjs.com/package/@projektemacher/vivliostyle-batch-cli)). Its main purpose is to enable the rendering of more complex content (such as iFrames, JavaScript components, and Canvas), as these often require specific timing for asynchronously loaded and generated content.

However, since Vivliostyle does not support complex metadata (such as XMP), processing with [`pikepdf`](https://github.com/pikepdf/pikepdf) is necessary before uploading.

The final step is then the upload to Zenodo. Various Python modules exist for this purpose, but many only support the “old” (Deposit) API. However, since the data model has become somewhat more complex (files and links in English and German, as well as links to the Internet Archive), only the Invenio API (via [`invenio-rest-api-client`](https://github.com/Terradue/invenio-rest-api-client)) can be used.

## Articles

These articles are currently also available on Zenodo:
{{< zenodo-list >}}
