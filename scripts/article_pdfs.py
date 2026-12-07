#!/usr/bin/env python3
"""Render the Hugo print segment and convert every article.html into a labeled PDF via vivliostyle-batch-cli."""

import argparse
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

from tqdm import tqdm
from tqdm.contrib.logging import logging_redirect_tqdm

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DOCS_DIR = "docs"
DEFAULT_BASE_URL = "https://christianmahnke.de/"
LOCALHOST_BASE = "http://localhost:1313/"
PDF_NAME = "article.pdf"
HTML_NAME = "article.html"
BATCH_CLI = REPO_ROOT / "node_modules" / "@projektemacher" / "vivliostyle-batch-cli" / "dist" / "vivliostyle-batch-cli.js"
PDF_LEVELS = ("1a", "1b", "2a", "2b", "2u", "3a", "3b", "3u", "4", "off")
DOI_HREF_PATTERN = re.compile(r'href="(https://doi\.org/10\.[0-9]+/[A-Za-z0-9._-]+)"')
# Grace window a conversion gets to finish after SIGINT before it is killed.
GRACE_TIMEOUT = 60
# SIGTERM -> SIGKILL escalation delay for a child ignoring the TERM signal.
KILL_ESCALATION_TIMEOUT = 5
_POSIX = os.name == "posix"

logger = logging.getLogger(__name__)


@dataclass
class Job:
    html: Path
    pdf: Path
    page_url: str
    doi: str = ""


def _terminate_proc(proc):
    """TERM the child's whole process group (vivliostyle spawns Chromium)."""
    if _POSIX:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except ProcessLookupError:
            pass
    else:
        proc.terminate()


def _kill_proc(proc):
    """Hard-kill the child's whole process group (or the child elsewhere)."""
    if _POSIX:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
    else:
        proc.kill()


def _escalate_kill(proc):
    if proc.poll() is None:
        _kill_proc(proc)


class InterruptState:
    """Graceful SIGINT shutdown for the long-running conversion children.

    The first SIGINT lets the in-flight child finish within GRACE_TIMEOUT
    while flagging the run: the remaining jobs are skipped afterwards. A
    second SIGINT kills the child immediately, and a child outliving the
    grace window is terminated (SIGTERM, escalated to SIGKILL).
    """

    def __init__(self):
        self.interrupted = False
        self.current_proc = None
        self._grace_timer = None

    def on_sigint(self):
        if not self.interrupted:
            self.interrupted = True
            logger.warning(
                "SIGINT received - finishing the current job (grace %ds), the remaining jobs will be skipped",
                GRACE_TIMEOUT,
            )
            proc = self.current_proc
            if proc is not None and proc.poll() is None:
                self._grace_timer = threading.Timer(GRACE_TIMEOUT, self._grace_expired, args=(proc,))
                self._grace_timer.daemon = True
                self._grace_timer.start()
            return
        self.cancel_grace()
        logger.warning("Second SIGINT - killing the current job")
        self.kill_current()

    def cancel_grace(self):
        if self._grace_timer is not None:
            self._grace_timer.cancel()
            self._grace_timer = None

    def _grace_expired(self, proc):
        if self.current_proc is proc and proc.poll() is None:
            logger.warning("Current job did not finish within %ds - terminating it", GRACE_TIMEOUT)
            self.kill_current()

    def kill_current(self):
        proc = self.current_proc
        if proc is None or proc.poll() is not None:
            return
        _terminate_proc(proc)
        watchdog = threading.Timer(KILL_ESCALATION_TIMEOUT, _escalate_kill, args=(proc,))
        watchdog.daemon = True
        watchdog.start()


def parse_args(argv):
    passthrough = []
    if "--" in argv:
        split = argv.index("--")
        argv, passthrough = argv[:split], argv[split + 1 :]
    parser = argparse.ArgumentParser(
        prog="article_pdfs.py",
        description="Render the Hugo print segment and convert every article.html into a PDF via vivliostyle-batch-cli.",
    )
    parser.add_argument(
        "post",
        nargs="*",
        help="Regenerate only the posts matching these URL path segments, e.g. "
        "whalebone-arch-levin-park (multiple slugs allowed)",
    )
    parser.add_argument(
        "-f",
        "--force",
        action="store_true",
        help="Rebuild PDFs even if they already exist",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Log everything to the console (default: progress bar only, failures still shown)",
    )
    parser.add_argument(
        "--pdfa",
        default="2b",
        choices=PDF_LEVELS,
        help="Label the PDFs as PDF/A, 'off' to skip labeling (default: %(default)s)",
    )
    parser.add_argument(
        "--verapdf",
        action="store_true",
        help="Additionally run the verapdf binary (must be on the PATH) against every PDF",
    )
    parser.add_argument(
        "-z",
        "--zenodo",
        action="store_true",
        help="Only convert posts enabled for Zenodo (zenodo.publish: true in every "
        "language version, the same rule scripts/zenodo.py applies for uploads)",
    )
    parser.add_argument(
        "-l",
        "--list",
        action="store_true",
        help="Print the output PDF path of every file as it is created (instead of "
        "the progress bar); stdout stays pipeable, logs go to stderr",
    )
    parser.add_argument(
        "-n",
        "--dry-run",
        action="store_true",
        help="Only print the PDFs that would be created (based on the current build "
        "in --docs-dir, honoring --zenodo, --force and <post>) and exit - no hugo "
        "run, no conversion. Combined with --list the full target set is printed, "
        "including PDFs that already exist",
    )
    parser.add_argument(
        "--pixel-ratio",
        type=float,
        default=2.0,
        metavar="N",
        help="Render at N times the output resolution (Vivliostyle pixelRatio) so "
        "canvas/WebGL and rasterized cross-origin iframes (e.g. Google Street "
        "View) print at print DPI instead of 96 dpi. Layout/CSS size is "
        "unchanged; only backing-store resolution grows. Use --no-pixel-ratio "
        "to fall back to 1x. (default: %(default)s = 192 dpi)",
    )
    parser.add_argument(
        "--no-pixel-ratio",
        dest="pixel_ratio",
        action="store_const",
        const=None,
        help="Disable oversampling (same as --pixel-ratio off): omit the flag so " "the renderer uses its 1x default (96 dpi)",
    )
    parser.add_argument(
        "--docs-dir",
        default=DEFAULT_DOCS_DIR,
        help="Rendered site directory to search for article.html (default: %(default)s)",
    )
    parser.add_argument(
        "--base-url",
        default=DEFAULT_BASE_URL,
        help="Canonical site URL written into the PDF metadata (default: %(default)s)",
    )
    parser.add_argument(
        "--pdf-name",
        default="slug",
        choices=("article", "slug"),
        help="Output file name: 'slug' names the PDF after the post directory "
        "(<slug>.pdf, the default) or 'article' keeps the legacy article.pdf "
        "next to the HTML. (default: %(default)s)",
    )
    args = parser.parse_args(argv)
    if args.pixel_ratio is not None and args.pixel_ratio <= 0:
        parser.error(f"--pixel-ratio must be > 0 (got {args.pixel_ratio})")
    args.passthrough = passthrough
    return args


def page_url_for(html_path, docs_root, base_url):
    rel_dir = html_path.parent.relative_to(docs_root)
    page_dir = "" if rel_dir == Path(".") else f"{rel_dir.as_posix()}/"
    return f"{base_url.rstrip('/')}/{page_dir}"


def repo_relative(path):
    try:
        return path.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def bare_doi(doi):
    """Canonical bare DOI (10..../...) for the DocInfo custom keys."""
    if not doi:
        return ""
    bare = re.sub(r"^(https?://(doi\.org/|dx\.doi\.org/)|doi:)", "", doi.strip(), flags=re.I)
    return bare.strip()


def write_custom_properties(job):
    """Write plain-DOI and document-URL DocInfo keys into a built PDF, in place.

    Custom /DOI (plain bare DOI) and /URL keys in the information dictionary
    so readers can find the canonical identifier without parsing XMP:
    /DOI holds the bare DOI, /URL holds the DOI resolver
    (https://doi.org/10...) when a DOI exists, else the canonical page URL.
    The vendored vivliostyle-batch-cli only writes XMP dc:identifier and
    does not write these DocInfo keys, so the post-step lives here.

    The DOI is the Zenodo struct DOI only (front matter zenodo.doi).
    A bare params.doi or a DOI linked in the body is never used here.
    """
    try:
        import pikepdf
    except ImportError:
        logger.warning("pikepdf unavailable - cannot write custom properties in '%s'", repo_relative(job.pdf))
        return
    bare = bare_doi(job.doi)
    try:
        with pikepdf.open(job.pdf, allow_overwriting_input=True) as doc:
            doc.docinfo["/URL"] = pikepdf.String(f"https://doi.org/{bare}" if bare else job.page_url)
            if bare:
                doc.docinfo["/DOI"] = pikepdf.String(bare)
            elif "/DOI" in doc.docinfo:
                del doc.docinfo["/DOI"]
            doc.save(job.pdf)
    except Exception as exc:
        logger.warning("Could not write custom properties in '%s': %s", repo_relative(job.pdf), exc)


def verify_doi_links(html_path, pdf_path, job=None):
    """Warn when a DOI link in the article HTML has no clickable PDF annotation.

    When a job is given, also verify the custom /DOI and /URL DocInfo keys
    match the page URL / DOI and that /Author and /Keywords carry no
    surrounding quotes as content characters.
    """
    expected = set(DOI_HREF_PATTERN.findall(html_path.read_text(encoding="utf-8", errors="replace")))
    if not expected and job is None:
        return
    try:
        import pikepdf
    except ImportError:
        logger.warning("pikepdf unavailable - cannot verify DOI links in '%s'", repo_relative(pdf_path))
        return
    try:
        with pikepdf.open(pdf_path) as document:
            targets = set()
            for page in document.pages:
                for annotation in page.get("/Annots", []):
                    if annotation.get("/Subtype") != "/Link":
                        continue
                    action = annotation.get("/A")
                    if action is None:
                        continue
                    uri = action.get("/URI")
                    if uri is not None:
                        targets.add(str(uri))
    except Exception as exc:
        logger.warning("Could not inspect '%s': %s", repo_relative(pdf_path), exc)
        return
    missing = expected - targets
    if missing:
        logger.warning(
            "DOI link(s) in '%s' are not clickable in '%s': %s",
            repo_relative(html_path),
            repo_relative(pdf_path),
            ", ".join(sorted(missing)),
        )
    if job is not None:
        quote = chr(34)
        try:
            with pikepdf.open(pdf_path) as document:
                info = document.docinfo
                bare = bare_doi(job.doi)
                expected_url = f"https://doi.org/{bare}" if bare else job.page_url
                if str(info.get("/URL", "")) != expected_url:
                    logger.warning(
                        "Custom /URL in '%s' is %r, expected %r",
                        repo_relative(pdf_path),
                        str(info.get("/URL", "")),
                        expected_url,
                    )
                if bare and str(info.get("/DOI", "")) != bare:
                    logger.warning(
                        "Custom /DOI in '%s' is %r, expected %r",
                        repo_relative(pdf_path),
                        str(info.get("/DOI", "")),
                        bare,
                    )
                for key in ("/Author", "/Keywords"):
                    value = str(info.get(key, ""))
                    if value.startswith(quote) or value.endswith(quote):
                        logger.warning(
                            "Custom %s in '%s' carries surrounding quotes: %r",
                            key,
                            repo_relative(pdf_path),
                            value,
                        )
        except Exception as exc:
            logger.warning("Could not verify custom properties in '%s': %s", repo_relative(pdf_path), exc)


def pdf_path_for(html, pdf_name):
    """Return the output PDF path for a built article.html.

    In 'slug' mode the output file is named after the post directory
    (<slug>.pdf, e.g. docs/post/<slug>/<slug>.pdf); in 'article' mode it
    is article.pdf next to the HTML. html.parent.name is the slug in
    both docs/post/<slug>/ and docs/en/post/<slug>/.
    """
    if pdf_name == "slug":
        return html.parent / f"{html.parent.name}.pdf"
    return html.with_suffix(".pdf")


def delete_matching_pdfs(docs_root, posts, pdf_name="slug"):
    """Delete PDFs for the given posts in the output-name mode in use.

    In 'slug' mode each post's <slug>.pdf is removed per post (a single glob
    cannot cover multiple slugs); in 'article' mode the article.pdf files
    are removed. Only the file matching the active mode is touched: the
    other naming's files are left untouched.
    """
    deleted = 0
    if pdf_name == "slug":
        for post in posts:
            for pdf in sorted(docs_root.rglob(f"{post}.pdf")):
                if f"/{post}/" in pdf.as_posix():
                    pdf.unlink()
                    deleted += 1
        return deleted
    for pdf in sorted(docs_root.rglob(PDF_NAME)):
        if any(f"/{post}/" in pdf.as_posix() for post in posts):
            pdf.unlink()
            deleted += 1
    return deleted


def pairwise_order_key(html, docs_root):
    rel = html.relative_to(docs_root).parts
    language = 0 if rel and rel[0] == "post" else 1
    return html.parent.name.lower(), language, html.as_posix()


_ZENODO_CONFIG_CACHE = {}
_ZENODO_CONTENT_CACHE = {}


def _zenodo_conf(site_root):
    """Cached PyHugo Config for a site root."""
    key = str(site_root)
    if key not in _ZENODO_CONFIG_CACHE:
        from PyHugo import Config

        _ZENODO_CONFIG_CACHE[key] = Config(str(site_root))
    return _ZENODO_CONFIG_CACHE[key]


def _zenodo_content(site_root, sub_path):
    """Cached PyHugo posts for a site root and content sub path.

    Content is a one-shot iterator (its __next__ mutates iterPos), so the
    posts are materialized into a list once and that list is reused.
    """
    key = (str(site_root), sub_path)
    if key not in _ZENODO_CONTENT_CACHE:
        from PyHugo import Content

        conf = _zenodo_conf(site_root)
        _ZENODO_CONTENT_CACHE[key] = list(
            Content(str(site_root / conf.contentDir()), sub_path=sub_path, config=conf, sections=False)
        )
    return _ZENODO_CONTENT_CACHE[key]


def _zenodo_info(site_root, html_path, docs_root):
    """Return (Zenodo struct DOI, publish flag) for a built article page.

    The DOI is the front matter zenodo.doi only (params.doi and body DOI
    links are never used). The publish flag is True only when every language
    version carries `zenodo.publish: true`, mirroring zenodo.py's upload
    rule. Front matter is read via PyHugo's Content like zenodo.py does.
    Returns ('', False) when the post or its zenodo metadata cannot be read.
    """
    try:
        sys.path.append(str(REPO_ROOT / "themes" / "projektemacher-base" / "scripts"))
        from PyHugo import Config  # noqa: F401  (availability check, real use in _zenodo_conf)
    except Exception as exc:
        logger.debug("PyHugo unavailable for Zenodo lookup: %s", exc)
        return "", False
    try:
        conf = _zenodo_conf(site_root)
        # sub_path is the first non-language component below the output root
        # (e.g. 'post'); language-prefixed output dirs (docs/en/post/...) start
        # with the language code, which Content does not filter by.
        try:
            rel = html_path.relative_to(docs_root)
            candidates = rel.parts[:-2] if len(rel.parts) > 2 else ()
            sub_path = next((p for p in candidates if p not in conf.langs), "post")
        except ValueError:
            sub_path = "post"
        content = _zenodo_content(site_root, sub_path)
        for post in content:
            # Match by output dir (post/{slug}/article.html)
            try:
                outputs = post.getOutputDirs()
                if any(Path(p).resolve() == html_path.parent.resolve() for p in outputs.values()):
                    doi = ""
                    publish = {}
                    for lang in conf.langs:
                        try:
                            metadata = post.getMetadata(lang)
                        except Exception:
                            continue
                        block = metadata.get("zenodo")
                        if not isinstance(block, dict):
                            params = metadata.get("params")
                            if isinstance(params, dict) and isinstance(params.get("zenodo"), dict):
                                block = params["zenodo"]
                        if not isinstance(block, dict):
                            continue
                        if not doi and block.get("doi"):
                            doi = str(block["doi"]).strip()
                        publish[lang] = block.get("publish") is True
                    return doi, all(publish.get(lang) is True for lang in conf.langs)
            except Exception:
                continue
    except Exception as exc:
        logger.debug("Zenodo lookup failed for '%s': %s", repo_relative(html_path), exc)
    return "", False


def collect_jobs(docs_root, posts, base_url, force=False, site_root=None, pdf_name="slug", zenodo_only=False, dry_run=False):
    """Collect conversion jobs from a built docs tree.

    posts is a list of slug filters; an empty list collects every page.
    """
    jobs = []
    skipped_existing = skipped_redirect = skipped_filter = skipped_zenodo = 0
    for html in sorted(docs_root.rglob(HTML_NAME)):
        if posts and not any(f"/{post}/" in html.as_posix() for post in posts):
            skipped_filter += 1
            continue
        pdf = pdf_path_for(html, pdf_name)
        if pdf.exists():
            if not force:
                skipped_existing += 1
                logger.debug("Skipping '%s' (already exists)", repo_relative(pdf))
                continue
            # Dry runs list the PDF as "would be created" but never touch the file.
            if not dry_run:
                pdf.unlink()
                logger.debug("Removing existing '%s'", repo_relative(pdf))
        text = html.read_text(encoding="utf-8", errors="replace")
        if 'http-equiv="refresh"' in text:
            skipped_redirect += 1
            logger.debug("Skipping '%s' (alias redirect page)", repo_relative(html))
            continue
        # Zenodo struct DOI only: never params.doi, never a body DOI link.
        doi, zenodo_enabled = _zenodo_info(site_root, html, docs_root) if site_root is not None else ("", False)
        if zenodo_only and site_root is not None and not zenodo_enabled:
            skipped_zenodo += 1
            logger.debug("Skipping '%s' (not enabled for Zenodo)", repo_relative(html))
            continue
        jobs.append(
            Job(
                html=html,
                pdf=pdf,
                page_url=page_url_for(html, docs_root, base_url),
                doi=doi,
            )
        )
    jobs.sort(key=lambda job: pairwise_order_key(job.html, docs_root))
    return jobs, skipped_existing, skipped_redirect, skipped_filter, skipped_zenodo


def docs_prefix(args):
    docs = Path(args.docs_dir)
    prefix = docs.as_posix().rstrip("/")
    if not docs.is_absolute():
        prefix = f"./{prefix}"
    return f"{prefix}/"


def build_command(job, args):
    prefix = docs_prefix(args)
    cmd = [
        "node",
        BATCH_CLI.as_posix(),
        "-i",
        repo_relative(job.html),
        "--static",
        f"/:{prefix}",
        "--asset-base",
        f"{args.base_url.rstrip('/')}/={prefix}",
        "--asset-base",
        f"{LOCALHOST_BASE}={prefix}",
        "--ignore-asset",
        "/livereload.js",
        "--fetch-missing",
    ]
    # Google Street View panoramas boot their WebGL canvas seconds after the
    # frame shell loads; the settle gate reads network/DOM quietness, which
    # the cross-origin pano does not emit. The per-embed load+5s hold in the
    # print twin (__vivReady) is the only painted-content signal; without
    # the explicit ceiling the auto-settle (10s) expires before it fires on
    # cold network and the raster is a white pre-paint box. 25s is the CLI
    # cap (resolveSettleGate), and matches the upstream fixture recipe
    # (20s + 15s fallback + script 5s post-load hold).
    cmd += ["--wait-for-content", "25000"]
    if args.pixel_ratio is not None:
        cmd += ["--pixel-ratio", f"{args.pixel_ratio:g}"]
    if args.pdfa != "off":
        cmd += ["--pdfa", args.pdfa]
    if args.verapdf:
        cmd += ["--verapdf"]
    cmd += ["--url", job.page_url]
    if job.doi:
        # vivliostyle normalizes to doi:{bare DOI} and prefers it over --url (xmp.ts:153-157)
        cmd += ["--doi", job.doi]
    cmd += ["-o", repo_relative(job.pdf)]
    cmd += args.passthrough
    return cmd


def run_conversion(cmd, state, **popen_kwargs):
    """Run a child process tracked by the InterruptState.

    On POSIX the child runs in its own session, so a terminal SIGINT reaches
    only this script and the InterruptState decides whether the child gets
    to finish (grace window) or is killed. Returns (returncode, output) -
    output is empty when stdout was not captured.
    """
    popen_kwargs.setdefault("cwd", REPO_ROOT)
    if _POSIX:
        popen_kwargs["start_new_session"] = True
    state.current_proc = subprocess.Popen(cmd, **popen_kwargs)
    try:
        stdout, _ = state.current_proc.communicate()
        state.cancel_grace()
        return state.current_proc.returncode, stdout or ""
    finally:
        state.current_proc = None


def discard_partial_pdf(job):
    """Remove a truncated output PDF left behind by a killed conversion."""
    if job.pdf.exists():
        job.pdf.unlink()
        logger.info("Removed partial '%s'", repo_relative(job.pdf))


def run_hugo(args, state):
    cmd = ["hugo", "--renderSegments", "print"]
    if args.verbose:
        returncode, _ = run_conversion(cmd, state)
        if returncode != 0 and not state.interrupted:
            logger.error("hugo --renderSegments print failed")
        return returncode
    returncode, output = run_conversion(cmd, state, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if returncode != 0 and not state.interrupted:
        logger.error("hugo --renderSegments print failed:\n%s", output)
    return returncode


def convert_jobs(jobs, args, state):
    """Convert every job, stopping early when a SIGINT was received.

    The in-flight conversion finishes (or is killed after the grace window);
    on success its post-processing still runs. Returns (failures, converted).
    """
    failures = []
    converted = 0
    if args.verbose:
        for job in jobs:
            if state.interrupted:
                break
            logger.info("Converting '%s' to '%s'...", repo_relative(job.html), repo_relative(job.pdf))
            returncode, _ = run_conversion(build_command(job, args), state)
            if returncode == 0:
                converted += 1
                logger.info("'%s' created successfully", repo_relative(job.pdf))
                write_custom_properties(job)
                verify_doi_links(job.html, job.pdf, job)
            elif state.interrupted:
                logger.error("Interrupted while converting '%s'", repo_relative(job.html))
                discard_partial_pdf(job)
                failures.append(job)
                break
            else:
                logger.error("Error converting '%s'", repo_relative(job.html))
                failures.append(job)
        return failures, converted
    if args.list:
        # Progress-bar-free listing mode: print every created PDF to stdout
        # (pipeable), keep logs on stderr.
        for job in jobs:
            if state.interrupted:
                break
            returncode, output = run_conversion(
                build_command(job, args),
                state,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            if returncode == 0:
                converted += 1
                write_custom_properties(job)
                verify_doi_links(job.html, job.pdf, job)
                print(repo_relative(job.pdf), flush=True)
            elif state.interrupted:
                logger.error("Interrupted while converting '%s'", repo_relative(job.html))
                discard_partial_pdf(job)
                failures.append(job)
                break
            else:
                logger.error("Error converting '%s':\n%s", repo_relative(job.html), output)
                failures.append(job)
        return failures, converted
    with logging_redirect_tqdm():
        bar = tqdm(jobs, unit="pdf", desc="Converting")
        for job in bar:
            if state.interrupted:
                break
            bar.set_postfix_str(job.html.parent.name)
            returncode, output = run_conversion(
                build_command(job, args),
                state,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            if returncode == 0:
                converted += 1
                write_custom_properties(job)
                verify_doi_links(job.html, job.pdf, job)
            elif state.interrupted:
                logger.error("Interrupted while converting '%s'", repo_relative(job.html))
                discard_partial_pdf(job)
                failures.append(job)
                break
            else:
                logger.error("Error converting '%s':\n%s", repo_relative(job.html), output)
                failures.append(job)
        bar.close()
    return failures, converted


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s: %(message)s",
    )
    state = InterruptState()
    signal.signal(signal.SIGINT, lambda signum, frame: state.on_sigint())

    docs_root = Path(args.docs_dir).resolve() if Path(args.docs_dir).is_absolute() else (REPO_ROOT / args.docs_dir).resolve()

    if args.dry_run:
        # Dry run works without node/hugo: inspect the current build, list
        # what would be converted, exit.
        if not docs_root.is_dir():
            logger.error("Docs directory '%s' not found - run a build first", repo_relative(docs_root))
            return 1
        # With --list the full target set is printed, including PDFs that
        # already exist; without it only the missing PDFs (what a real run
        # without --force would convert). dry_run=True guarantees collect_jobs
        # never deletes existing files.
        jobs, skipped_existing, skipped_redirect, skipped_filter, skipped_zenodo = collect_jobs(
            docs_root,
            args.post,
            args.base_url,
            args.force or args.list,
            site_root=REPO_ROOT,
            pdf_name=args.pdf_name,
            zenodo_only=args.zenodo,
            dry_run=True,
        )
        for job in jobs:
            print(repo_relative(job.pdf))
        existing = sum(1 for job in jobs if job.pdf.exists()) if args.list else skipped_existing
        logger.info(
            "Dry run: %d PDF(s) would be created, %d already exist, %d alias redirect page(s), "
            "%d filtered, %d not Zenodo-enabled",
            len(jobs),
            existing,
            skipped_redirect,
            skipped_filter,
            skipped_zenodo,
        )
        if args.post and args.zenodo:
            jobs_by_slug = {job.html.parent.name for job in jobs}
            for post in args.post:
                if post not in jobs_by_slug:
                    logger.warning(
                        "Post '%s' is not enabled for Zenodo (zenodo.publish: true missing in at least one language version)",
                        post,
                    )
        return 0

    for tool in ("node", "hugo"):
        if shutil.which(tool) is None:
            logger.error("'%s' not found on the PATH", tool)
            return 1
    if not BATCH_CLI.exists():
        logger.error("vivliostyle-batch-cli not found at '%s', run 'npm install' first", repo_relative(BATCH_CLI))
        return 1

    if docs_root.is_dir() and not args.force and not args.post:
        jobs, skipped_existing, skipped_redirect, skipped_filter, skipped_zenodo = collect_jobs(
            docs_root, args.post, args.base_url, site_root=REPO_ROOT, pdf_name=args.pdf_name, zenodo_only=args.zenodo
        )
        if not jobs:
            logger.info(
                "Nothing to do: %d article page(s) already have PDFs, %d alias redirect page(s) skipped, "
                "%d not Zenodo-enabled - skipping hugo",
                skipped_existing,
                skipped_redirect,
                skipped_zenodo,
            )
            return 0
        logger.info("%d article page(s) without PDF found in '%s' - running hugo first", len(jobs), repo_relative(docs_root))

    if state.interrupted:
        logger.warning("Interrupted before the Hugo render - nothing converted")
        return 130
    if run_hugo(args, state) != 0:
        return 130 if state.interrupted else 1
    if state.interrupted:
        logger.warning("Interrupted after the Hugo render - no PDFs converted")
        return 130

    if args.post:
        deleted = delete_matching_pdfs(docs_root, args.post, pdf_name=args.pdf_name)
        logger.info(
            "Selective mode: regenerating %s (%d existing PDF(s) deleted)",
            ", ".join(f"'{post}'" for post in args.post),
            deleted,
        )

    jobs, skipped_existing, skipped_redirect, skipped_filter, skipped_zenodo = collect_jobs(
        docs_root, args.post, args.base_url, args.force, site_root=REPO_ROOT, pdf_name=args.pdf_name, zenodo_only=args.zenodo
    )
    logger.info(
        "Searching '%s' for 'article.html': %d to convert, %d already exist, %d alias redirect page(s), "
        "%d filtered, %d not Zenodo-enabled",
        repo_relative(docs_root),
        len(jobs),
        skipped_existing,
        skipped_redirect,
        skipped_filter,
        skipped_zenodo,
    )
    if args.post and args.zenodo:
        jobs_by_slug = {job.html.parent.name for job in jobs}
        for post in args.post:
            if post not in jobs_by_slug:
                logger.warning(
                    "Post '%s' is not enabled for Zenodo (zenodo.publish: true missing in at least one language version)",
                    post,
                )

    failures, converted = convert_jobs(jobs, args, state)
    if state.interrupted:
        remaining = len(jobs) - converted - len(failures)
        logger.warning(
            "Interrupted: %d converted, %d failed, %d remaining",
            converted,
            len(failures),
            remaining,
        )
        return 130
    logger.info("Finished: %d converted, %d failed", len(jobs) - len(failures), len(failures))
    return 1 if failures else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        # SIGINT outside the handler's coverage (e.g. during startup) -
        # exit like the graceful path would.
        sys.exit(130)
