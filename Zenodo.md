# Zenodo Workflow

Selected blog posts are published as PDFs on [Zenodo](https://zenodo.org/) to keep them
citeable and permanently archived (see the background in
`content/post/zenodo-articles/`). The pipeline has four stages:

1. Hugo renders a print-optimised HTML version of the post (`pdf-article` output format).
   The template (`layouts/baseof.pdf-article.html`) emits the PDF metadata as HTML
   `<head>` tags: `<link rel="canonical">` (the `html` output URL, e.g. `/post/x/` or
   `/en/post/x/`), `<meta name="citation_doi">` (when `zenodo.doi` is set),
   `author`/`dc.creator` in Zenodo form (`Family, Given`), `description`
   (`zenodo.description` if set, else `.Description`), and `keywords` (tags translated
   via `i18n` in the page's own language, deduplicated, minus `IGNORE_KEYWORDS`;
   `zenodo.keywords` wins if set). `layouts/single.pdf-article.html` titles the page
   with the plain post title so the extracted `<title>` matches the post title.
2. [Vivliostyle](https://vivliostyle.org/) (`scripts/article_pdfs.py`) converts that HTML
   into a PDF, extracting title/author/subject/keywords from the `<head>` and writing
   them to both the DocInfo dictionary and the XMP packet. It always receives `--url`
   (the canonical HTML page URL) and `--doi` only when the post's Zenodo struct
   (`zenodo.doi` in the front matter) carries one — a bare `params.doi` or a DOI
   linked in the body is never used. XMP `dc:identifier` is then `doi:{bare DOI}`
   when a DOI exists, otherwise the HTML page URL. This is the same metadata
   `zenodo.py` patches locally, so GitHub Actions rebuilds keep it without
   needing pikepdf.
3. [`zenodo-client`](https://github.com/cthoyt/zenodo-client) reserves a DOI on a draft
   deposit, writes it into the PDF's XMP metadata/DocInfo ([pikepdf](https://pikepdf.readthedocs.io/))
   in the matching `doi:` form, then uploads the PDF with proper metadata (author,
   ORCID, keywords, license, related identifiers) and publishes it, which activates
   the DOI.

The metadata model follows the article
["Making your blog FAIR"](https://drmowinckels.io/blog/2024/fair-blog/) by Athanasia Mo
Mowinckel.

## Requirements

* Hugo (extended, Dart Sass) – for the `pdf-article` output format
* `vivliostyle-batch-cli` (`@projektemacher/vivliostyle-batch-cli`, in `package.json`)
* Python dependencies from `requirements.txt`, notably `zenodo-client`, `GitPython`,
  `pikepdf` (writes the DOI into the PDF metadata) plus the theme's `PyHugo` module
  (`themes/projektemacher-base/scripts`)
* A Zenodo account

## API Keys

Zenodo requires a personal access token for uploads. **Production and sandbox are
separate systems with separate accounts and separate tokens**:

| Target     | Host                  | Token / env var                |
| ---------- | --------------------- | ------------------------------ |
| Sandbox    | `sandbox.zenodo.org`  | `ZENODO_SANDBOX_ACCESS_TOKEN`  |
| Production | `zenodo.org`          | `ZENODO_ACCESS_TOKEN`          |

Create the tokens under *Account → Applications → Personal access tokens* on the
respective host with the `deposit:write` (and `deposit:actions`) scopes.

The script loads a `.env` file in the repository root if it exists and reads the
token for the selected target from it (`ZENODO_SANDBOX_ACCESS_TOKEN` by default,
`ZENODO_ACCESS_TOKEN` with `--production`). A value in the shell environment takes
precedence over the file, and an explicit `--token` takes precedence over both:

```shell
python scripts/zenodo.py                                            # token from .env / environment
python scripts/zenodo.py --token "$ZENODO_SANDBOX_ACCESS_TOKEN"    # explicit override
```

Tokens must never be committed – the root `.gitignore` excludes `.env`; keep the
token in your shell environment or a local untracked `.env` file.

## Sandbox vs. Production

`scripts/zenodo.py` **defaults to the sandbox**. Sandbox deposits get fake DOIs
(`10.5072/...`) and can be freely deleted – always test there first.

* Default (sandbox):

  ```shell
  python scripts/zenodo.py
  ```

* Production (real, permanent DOI):

  ```shell
  python scripts/zenodo.py --production   # short form: -p
  ```

The flag is defined in `scripts/zenodo.py:515`
(`action="store_false", dest="sandbox", default=True`) and is forwarded to
`ensure_zenodo(..., sandbox=sandbox)` in `zenodo_push()`. The target is logged at
startup: `Target: Zenodo sandbox` / `Target: Zenodo production`.

Other useful flags:

| Flag             | Effect                                                                        |
| ---------------- | ----------------------------------------------------------------------------- |
| `-n` `--dry-run` | Log what would be uploaded without contacting Zenodo or changing files        |
| `-u` `--update`  | Write the returned `doi` and `deposition_id` back into the post front matter. **Default: on for production, off for the sandbox**; an explicit `--update`/`--no-update` always wins. Without it, every difference found on published posts is logged as a warning |
| `--no-archive`   | Skip the archive.org freshness check that runs before each upload             |
| `--no-verapdf`   | Skip the mandatory veraPDF PDF/A conformance check that runs before each upload |
| `-b` `--basedir` | Hugo project root (default `.`)                                               |
| `--sub`          | Content subdirectory to scan (default `post`)                                 |
| `--pattern`      | File pattern to upload per language (default `article.pdf`)                   |
| `-d` `--debug`   | Debug logging                                                                 |

### Archive.org gate

Before every Zenodo upload (a new deposit or a new version), the script checks each
canonical article URL against the Wayback availability API. A snapshot must be no older
than three hours. If none is recent, the URL is submitted to the anonymous Save Page Now
endpoint and the availability API is polled until a fresh snapshot appears. No
archive.org credentials are required. Unchanged posts are not uploaded and therefore not
checked.

If a URL cannot be archived in time, that article's upload is skipped, the remaining
articles are still processed, and the script exits with status 1 when it finishes.
`--no-archive` disables the check entirely. `--dry-run` checks availability read-only: it
reports missing or stale snapshots but never saves and never fails the run.

### Sandbox test run

A full trial run against the sandbox with all defaults – real API calls, but fake
DOIs, draft deposits instead of published records and no front-matter changes:

```shell
python scripts/zenodo.py
```

This is equivalent to the following parameters:

| Parameter    | Value                                  | Meaning                                                                                      |
| ------------ | -------------------------------------- | -------------------------------------------------------------------------------------------- |
| Target       | `sandbox.zenodo.org` (default)         | `--production` would switch to `zenodo.org`                                                  |
| Token        | `.env` (`ZENODO_SANDBOX_ACCESS_TOKEN`) | environment or `--token` take precedence                                                     |
| `--update`   | off                                    | the front matter is never written, the DOI only lands in the PDFs                            |
| `--publish`  | off (default)                          | deposits are staged as drafts, the DOIs stay inactive                                        |
| Archive gate | on                                     | Wayback check runs before each upload, saves stale pages                                     |
| Scope        | all zenodo-enabled posts               | no `--limit`/`<post>`; posts differing from the deployed version are skipped                 |

Expected behaviour:

* Every post passing the gates gets a draft deposit with a reserved `10.5072/...`
  DOI – interrupted runs resume the same draft instead of creating a duplicate.
* Both language PDFs are uploaded as `article-<lang>.pdf`.
* The PDFs under `docs/` are patched **in place** with the sandbox DOI
  (XMP + DocInfo) even without `--update` – revert with `git checkout -- docs/`
  or commit them to keep the sandbox DOIs.
* Exit status 0 on success, 1 when the archive gate or an upload fails
  (remaining posts are still processed).

Cleanup: sandbox deposits can be deleted freely on sandbox.zenodo.org. Because the
front matter is not updated, a later production run sees no DOI and creates fresh
production deposits.

## Internal Workings

### 1. Hugo side: the `pdf-article` output format

`hugo.toml` defines a dedicated HTML output format used only for print rendering
(hugo.toml:241):

```toml
[outputFormats.pdf-article]
  mediaType = "text/html"
  baseName = "article"     # → article.html
  permalinkable = true
```

The build is scoped to blog posts via the `print` segment (hugo.toml:364): only pages
under `/post/**` get the `pdf-article` output, everything else (links, maps, about,
collections, …) is excluded. `scripts/article_pdfs.py` triggers it with:

```shell
hugo --renderSegments print
```

A post opts in through its front matter:

```yaml
outputs:
  - html
  - bibtex
  - codemeta
  - pdf-article
```

The templates involved:

* `layouts/single.pdf-article.html` – renders the header plus the `article/page.html`
  partial into the standalone page
* `layouts/baseof.pdf-article.html` – bare skeleton: sets `author`/`subject`/`date` meta
  tags, compiles `scss/article-pdf.scss` to `css/article.css`, and loads `ts/print.ts`
  as `js/print.js`. Asset URLs honour the site parameter `print.relative`
* PDF-friendly shortcode overrides live next to the regular ones, e.g.
  `layouts/_shortcodes/figure.pdf-article.html`, `footnote.pdf-article.html`,
  `gallery.pdf-article.html`, plus `_markup/render-link.pdf-article.html`
* `graph-viz` is one of them: `graph-viz.pdf-article.html` replaces the WASM
  web component (which cannot finish rendering in the print build) with the
  static 2048 px webp of `graph.pdf.jpg` – the fallback PDF that
  `scripts/render-graph-pdf.mjs` regenerates together with its derivatives –
  plus a `.media-print-note` card linking the interactive version
* `no-print` is a pure suppression shortcode: `no-print.html` renders the
  inner markdown on screen, `no-print.pdf-article.html` emits nothing, so
  browser-only notes (e.g. blog-visualisation's "Es kann etwas dauern, bis
  der Graph geladen und berechnet wurde.") stay out of the print HTML and PDF

### 2. PDF generation: `scripts/article_pdfs.py`

After the segmented Hugo build the script searches `docs/` (the `publishDir`) for every
`article.html` and converts each one to a PDF via `vivliostyle-batch-cli`. The default
output name is `<slug>.pdf` (named after the post directory); the legacy `article.pdf`
naming is available with `--pdf-name article`:

```shell
npx vivliostyle-batch-cli -i "$html_file" --static /:./docs/ \
  --asset-base https://christianmahnke.de/=./docs/ \
  --asset-base http://localhost:1313/=./docs/ \
  --ignore-asset /livereload.js -o "$pdf_file"
```

### 3. Upload: `scripts/zenodo.py`

The script uses the theme's `PyHugo` module to read posts and metadata.

**Preconditions for processing a post:**

* Drafts are skipped
* The post's content files must be **fully committed** (identical to `HEAD`): the script
  checks each language file with [GitPython](https://github.com/gitpython-developers/GitPython)
  (no git CLI is invoked) and skips posts that are untracked, have unstaged changes or
  staged-but-uncommitted changes, with a warning stating the reason. If `basedir` is not
  a git repository, the check is skipped with a warning.
  Because `--update` writes `doi`/`deposition_id`/`lastmod` back into the front matter,
  those changes have to be committed before the *next* run will process the post again
  (the check runs before any writes).
* A post is only uploaded if **every** language version has `zenodo.publish: true`
* The `lastmod` front matter must be **identical in every language version** – on a
  mismatch (including `lastmod` present in only one language) the script fails with an
  error and exits

**Change detection and new versions:**

* The post's effective `lastmod` (the latest across all languages) is compared against
  the `zenodo.lastmod` value recorded in the front matter at the time of the last upload
* Published posts that are unchanged are skipped
* Published posts whose `lastmod` is newer than the recorded `zenodo.lastmod` get a **new
  Zenodo version**: `zenodo_client`'s `update_zenodo()` opens a new version of the
  existing deposition and re-uploads the files (metadata is carried over unchanged)
* Posts published before `zenodo.lastmod` tracking was introduced are skipped with a
  warning – they cannot be change-detected until a version is created once manually
* Posts missing a `description` in any language version log a warning (the Zenodo
  record requires one)
* Without `--update` the script audits published posts instead of recording state:
  a raised `lastmod` logs a **warning** instead of an info, and the published record
  is fetched from Zenodo (`GET /api/records/{deposition_id}`, draft endpoint as
  fallback for staged-but-unpublished deposits) and compared field by field –
  title, description, subjects, publication date, dates, creators, rights,
  publisher, languages, identifiers and related identifiers – against the metadata
  the post would produce now. Every difference logs a warning naming the field and
  both values (truncated); an unfetchable record logs a single warning. Archive.org
  snapshot URLs are excluded from the comparison because their timestamps change
  between runs
* A failed upload (API error or unusable response, on the sandbox and in production)
  never modifies the post's front matter; if a front-matter write fails after a
  successful upload, the remaining languages are left untouched and reported

**Reserve, patch, publish (new posts):**

For a post without a `zenodo.doi`/`deposition_id` the script runs three steps in one go
– no PDF rebuild is needed to get the DOI into the PDF:

1. **Reserve**: a draft deposit is created with `prereserve_doi: true`
   (`create_zenodo(..., publish=False)`). The response contains the reserved DOI
   (`10.5281/zenodo.XXXXXX` in production, `10.5072/...` on the sandbox), which only
   becomes resolvable once the deposit is published
2. **Patch**: every generated PDF of the post (`<slug>.pdf` by default,
   legacy `article.pdf`) is rewritten **in place** with
   [pikepdf](https://pikepdf.readthedocs.io/): XMP `dc:identifier` gets `doi:{doi}`
   (matching the `vivliostyle-batch-cli` form so CI rebuilds don't churn), plus
   `dc:title`, `dc:creator`, `dc:description` and `pdf:Keywords`; DocInfo
   (Title/Author/Subject/Keywords) is kept in sync via `update_docinfo=True` so the
   PDF/A-2b conformance stays valid. The custom DocInfo keys `/DOI`
   (plain bare DOI) and `/URL` (`https://doi.org/{doi}`) mirror
   `scripts/article_pdfs.py`, so freshly reserved DOIs are findable without
   parsing XMP. PDFs that already carry the DOI and `/DOI` are left untouched
3. **Validate**: every PDF that is about to be uploaded is checked with
   [veraPDF](https://verapdf.org/) for PDF/A conformance (automatic flavour
   detection, the same check the CI build runs). The check is **mandatory**: a
   failed validation or a missing `verapdf` binary skips the upload for that
   post (front matter stays untouched) and the run exits with status 1.
   `--no-verapdf` disables the check
4. **Publish**: the patched PDFs are uploaded to the draft and the deposit is published,
   activating the DOI

Notes:

* The German (primary-language) PDF is marked as the draft's **default preview** file
  (`files.default_preview` via the RDM API) after upload, so the record page previews
  the German version
* An interrupted run (draft reserved, publish failed) resumes the **same** draft on the
  next run instead of creating a duplicate – the script tracks the draft via the same
  `pystow` key mapping `zenodo_client` uses
* Multilingual posts upload both `article.pdf` files – they are renamed to
  `article-<lang>.pdf` for the deposit, because the Zenodo bucket is keyed by filename
  and the last upload would otherwise silently replace the previous ones
* The DOI is only in the PDF **file metadata** (XMP/DocInfo), the rendered page shows no
  DOI row unless the PDF was built when `zenodo.doi` was already in the front matter
* A production run that finds a sandbox DOI (`10.5072/...`) in the front matter treats
  the post as unpublished and creates a fresh production deposit (a sandbox deposition
  can never be updated on production)
* The patched PDFs under `docs/` are committed build artifacts – commit them together
  with the front-matter changes written by `--update`
* `scripts/article_pdfs.py` writes the same custom DocInfo keys at build
  time: `/DOI` = plain bare DOI and `/URL` = `https://doi.org/{doi}` when a
  DOI is known — only from the Zenodo struct (`zenodo.doi` in the front matter,
  read via PyHugo, never from `params.doi` or a body DOI link) — otherwise
  `/URL` alone = the canonical page URL. `zenodo.py` back-fills `/DOI`+`/URL`
  for freshly reserved DOIs, so both paths are indistinguishable to readers.

**`check_hugo_posts()`** collects one `ZenodoEntry` per post (all languages):

* For each language it looks for the PDF (`article.pdf` by default) in the language's
  output directory
* Metadata assembly:
  * Author and ORCID come from the site config (`params.author`,
    `params.social.orcid`), license defaults to `cc-by-4.0`
  * Keywords are the union of all language tags minus `IGNORE_KEYWORDS`
    (`Blog`, `Projektemacher.org`, `Status`, `Suche`, `Spaß`, `Fun`, `""`)
  * Descriptions of all languages are concatenated (separated by `---`), titles are
    joined with ` / `
  * The primary URL (default language) is stored as an *alternate identifier*, the
    URLs of additional language versions are added as `isOriginalFormOf` related
    identifiers (`resource_type: publication-other`) — the deposit is the original
    (primary-language) form of the translated pages
  * The archive.org snapshots of the post URLs are added as `isOriginalFormOf` related
    identifiers — the deposit is the original form of the preserved snapshots
  * Wikidata entities are added as keywords: the entities of the post's tags (the
    tag pages in `content/tags/<tag>` carry their own `params.wikidata`) keep the
    site's own labels (the tag page titles), post-level entities (`params.wikidata`
    on the post) get their Wikidata labels — fetched once per run from the
    EntityData API (in-memory cache, sequential requests with spacing, 429
    backoff, QID fallback)
  * Living persons without an artist occupation are filtered out of the
    Wikidata subjects (P31: human, no P570 death date, P106 not in the artist
    occupation set) — private persons must not appear as subjects of public
    records; deceased persons and artists are kept
  * The record's languages are derived from the post's language versions
    (`de` → `deu`, `en` → `eng`); single-language records no longer claim both
  * The site's base URL (`baseURL` in `hugo.toml`) is added as an `isPartOf` related
    identifier, marking the blog as the container/source of the article
  * The site title (`title` in `hugo.toml`) is set as the record's `publisher`, so
    citation exports name the blog author instead of Zenodo
* The Zenodo *key* (used by `zenodo-client` for idempotency) is the post's content
  path; if a `deposition_id` already exists, it becomes the key instead

**`zenodo_push()`** then:

* Skips entries that already have a `doi` or `deposition_id` and are unchanged
  (uploads are never duplicated)
* For new entries, reserves a DOI on a draft deposit, patches the PDFs with it and
  publishes (see *Reserve, patch, publish* above); for changed entries with an existing
  deposition, creates a new version via `update_zenodo()`
* Extracts `doi` and `deposition_id` from the API response
* With `--update`, merges `{doi, deposition_id, lastmod}` into the `zenodo` front matter
  block of every language version of the post (default for production runs, `--no-update`
  to disable; sandbox runs never write the front matter unless `--update` is passed
  explicitly)

### 4. Front matter contract

To mark a post for publication:

```yaml
zenodo:
  publish: true
```

Optional overrides per language: `zenodo.description` and `zenodo.keywords` (replace the
derived values). The `lastmod` front matter is used to detect changes and **must be
identical in all language versions** of a post. After a successful upload the script adds:

```yaml
zenodo:
  publish: true
  doi: 10.5281/zenodo.XXXXXX
  deposition_id: "12345678"
  lastmod: 2026-11-18T00:00:00+01:00
```

`zenodo.lastmod` records the post's `lastmod` at upload time; if the post's `lastmod`
is later raised, the next run creates a new Zenodo version with the rebuilt PDF.
Remember to commit these front-matter changes afterwards, otherwise the next run skips
the post (see the committed-state check above).

`check-post.html` emits a build warning for any post with a `zenodo` block but no
`zenodo.doi` ("Zenodo metadata without DOI"), so unpublished-but-marked posts are easy
to spot.

### 5. Rendering the DOI on the site

* `layouts/_partials/article/page.html:45` – if `zenodo.doi` is set, the DOI is shown in
  the post metadata block via the shared `doi.html` partial, labelled with the i18n key
  `zenodoDoiPrefix` ("DOI dieses Artikels" / "DOI of this article", i18n/de.toml:72,
  i18n/en.toml:68)
* `layouts/_shortcodes/zenodo.html` – the `{{< zenodo doi="..." >}}` shortcode renders
  the official Zenodo DOI badge
  (`https://zenodo.org/badge/DOI/<doi>.svg`) inside a `div.zenodo-badge`
* `layouts/single.bib` – the BibTeX export includes the Zenodo DOI as the citation DOI

## SCSS Files

### `assets/scss/zenodo.scss`

Styles the shortcode badge: right-aligned within the post and with the site's usual
`_` link decorations stripped:

```scss
.post {
  .zenodo-badge {
    text-align: end;

    a {
      &:before,
      &:after {
        content: '' !important;
      }
    }
  }
}
```

It is imported by the main stylesheet at `assets/scss/base.scss:21` (`@use "./zenodo"`).

### `assets/scss/article-pdf.scss`

The print stylesheet compiled by `layouts/baseof.pdf-article.html:26-28` to
`css/article.css` (Dart Sass, compressed, fingerprinted). It is what Vivliostyle
renders into the PDF:

* `@page` setup: A4, 1 cm margins, page counter in the bottom centre, footnote area
  (`float: bottom`) with a separator rule
* Post header/meta: centred title, description, author + ORCID icon, URL and DOI rows,
  bordered tag chips; the citation container is hidden
* Body: two-column layout (`column-count: 2`), justified text, STIX Two Text for body
  copy and Strichpunkt Sans for accents, first paragraph italic, figures/tables/code
  blocks span all columns and avoid page breaks
* Footnotes: real CSS footnotes (`float: footnote`) with `::footnote-call` and
  `::footnote-marker` counters, hidden on screen
* Figure captions get automatic `Fig. N:` numbering via a `figure` counter, galleries
  reuse the same counter
* Table of contents and related-posts blocks are hidden for the PDF

### `themes/projektemacher-base/assets/scss/icons.scss`

Lines 137–139 define the Zenodo logo as URL-encoded SVG data URIs, recoloured through
the theme's `encodecolor()` function:

* `$zenodo-light` – filled with `$color-light` (`#d3d3d3`)
* `$zenodo-dark` – filled with `$color-dark` (`#333`)

They follow the same pattern as the other icon variables (bars, picture, tag, …) and are
currently defined but not yet referenced anywhere – reserved for a Zenodo link icon in
the footer/social sections.

## Usage Examples

Typical workflow for a new post:

```shell
# 1. Build HTML + render the print segment
python scripts/article_pdfs.py

# 2. Preview what would be uploaded (no API call)
python scripts/zenodo.py --dry-run

# 3. Reserve a DOI, patch the PDFs with it, upload and publish, then write the
#    DOI back into the front matter – all in one run
python scripts/zenodo.py --production --token "$ZENODO_ACCESS_TOKEN" --update

# 4. Commit the front matter and the patched PDFs, then rebuild/deploy the site
#    so the DOI badge/row appears on the HTML pages
```

For a trial run first, repeat step 3 without `--production` against the sandbox
(`--token "$ZENODO_SANDBOX_ACCESS_TOKEN"`); a later production run detects the sandbox
DOI and creates a fresh production deposit with a production DOI (the PDFs get re-patched
before that upload).

## Updating an already published post

1. Change the post content **and** raise `lastmod` in **all** language versions
   (identical values, otherwise the script fails)
2. Commit the changes
3. Rebuild the PDFs: `python scripts/article_pdfs.py`
4. Run the upload again – the script detects `lastmod` > `zenodo.lastmod` and creates a
   new Zenodo version with the updated PDF (`doi` in the front matter stays valid)
5. Commit the front-matter changes written by `--update`, then rebuild/deploy the site
