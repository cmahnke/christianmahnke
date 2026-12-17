import argparse
import httpx
from invenio_rest_api_client import AuthenticatedClient, models as rdm
from invenio_rest_api_client.api.drafts.reserve_a_doi import sync as rdm_reserve_doi
from invenio_rest_api_client.api.drafts.list_a_drafts_files import sync as rdm_list_files
from invenio_rest_api_client.api.drafts.delete_a_draft_file import sync as rdm_delete_file
from invenio_rest_api_client.api.drafts_files_upload.step_1_start_draft_file_uploads import sync_detailed as rdm_start_upload
from invenio_rest_api_client.api.drafts_files_upload.step_2_upload_a_draft_files_content import sync_detailed as rdm_upload_content
from invenio_rest_api_client.api.drafts_files_upload.step_3_complete_a_draft_file_upload import sync_detailed as rdm_commit_upload
from pathlib import Path
from dotenv import load_dotenv
from datetime import date, datetime, timedelta, timezone
import sys, os, logging
import json
import hashlib
import html
import re
import git
import pikepdf
import pystow
import requests
import shutil
import subprocess
import tempfile
import time
import random
import yaml
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from types import SimpleNamespace
from functools import lru_cache

sys.path.append(str(Path(__file__).resolve().parents[1] / "themes" / "projektemacher-base" / "scripts"))
from PyHugo import Content, Config, Post

DEFAULT_AUTHOR = {"name": "Christian Mahnke"}
DEFAULT_LICENSE = "cc-by-4.0"

IGNORE_KEYWORDS = ["Blog", "Projektemacher.org", "Status", "Suche", "Spaß", "Fun", ""]

SANDBOX_DOI_PREFIX = "10.5072/"

WAYBACK_AVAILABILITY_URL = "https://archive.org/wayback/available"
WAYBACK_SAVE_URL = "https://web.archive.org/save/"
ARCHIVE_MAX_AGE = timedelta(hours=3)
ARCHIVE_CHECK_TIMEOUT = 15
ARCHIVE_SAVE_TIMEOUT = 60
ARCHIVE_POLL_ATTEMPTS = 12
ARCHIVE_POLL_DELAY = 10
ARCHIVE_RETRY_ATTEMPTS = 3
ARCHIVE_RETRY_BACKOFF = 30
ARCHIVE_MAX_RETRY_DELAY = 300
ARCHIVE_RATE_LIMIT_DELAY = 60
ARCHIVE_MIN_SAVE_INTERVAL = 20
ARCHIVE_JOB_STATUS_CHECKS = 3
ARCHIVE_JOB_POLL_DELAY = 5
ARCHIVE_RETRYABLE_STATUSES = {429, 500, 502, 503, 504}
ARCHIVE_USER_AGENT = "zenodo.py"

GITHUB_API = "https://api.github.com"
DEPLOY_WORKFLOW = "gh-pages.yml"
GITHUB_TIMEOUT = 20

WIKIDATA_ENTITY_DATA_URL = "https://www.wikidata.org/wiki/Special:EntityData/{qid}.json"
WIKIDATA_USER_AGENT = "christianmahnke.de-zenodo/0.1 (https://christianmahnke.de)"
WIKIDATA_FETCH_DELAY = 0.5
WIKIDATA_MAX_RETRIES = 3
WIKIDATA_BACKOFF_BASE = 30
LANGUAGE_CODE_MAP = {"de": "deu", "en": "eng"}


class ArchiveNotFoundError(Exception):
    """Raised when archive.org reports that it cannot find a target page."""


# Logging Setup
logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')

# Wikidata entity data (labels + classification) is cached in memory only:
# the cache lives for one process run (nothing is written to disk), so
# repeated runs re-fetch with the rate-limited client below.
_wikidata_label_cache = {}

# Occupations that mark a person as an artist for the subject filter. Flat
# match against the entity's P106 values; exotic subclasses not in this set
# are treated as non-artists (privacy-safe default: living persons without a
# provably artistic occupation are removed from the record's subjects).
ARTIST_OCCUPATIONS = {
    "Q483501",   # artist
    "Q1028181",  # painter
    "Q33231",    # photographer
    "Q1288603",  # sculptor
    "Q632427",   # illustrator
    "Q1281618",  # visual artist
    "Q11569986", # printmaker
    "Q17505902", # graphic artist
    "Q1114448",  # visual artist (drawing)
}


def _wikidata_entity(qid, preferred_langs=("en", "de")):
    """Fetch an entity's label and decide whether it may become a subject.

    Returns (label, keep). The label comes from the EntityData labels (en →
    de, fallback to the QID); `keep` is False for living persons without an
    artist occupation (privacy: living private persons must not appear as
    subjects of public records). Requests are sequential with a fixed
    spacing, 429 responses honor Retry-After (else exponential backoff), and
    the in-memory cache keeps an entity's data for the rest of the run.
    """
    if qid in _wikidata_label_cache:
        return _wikidata_label_cache[qid]
    url = WIKIDATA_ENTITY_DATA_URL.format(qid=qid)
    headers = {"User-Agent": WIKIDATA_USER_AGENT, "Accept": "application/json"}
    label = None
    keep = True
    for attempt in range(1, WIKIDATA_MAX_RETRIES + 1):
        try:
            res = requests.get(url, headers=headers, timeout=30)
            if res.status_code == 429:
                retry_after = res.headers.get("Retry-After", "")
                delay = int(retry_after) if retry_after.isdigit() else WIKIDATA_BACKOFF_BASE * attempt
                logging.warning(f"Wikidata rate limit hit for {qid}, waiting {delay}s (attempt {attempt}/{WIKIDATA_MAX_RETRIES})")
                time.sleep(delay)
                continue
            res.raise_for_status()
            entity = res.json().get("entities", {}).get(qid, {})
            labels = entity.get("labels", {})
            for lang in preferred_langs:
                if lang in labels:
                    label = labels[lang]["value"]
                    break
            claims = entity.get("claims", {})
            instance_of = [c["mainsnak"].get("datavalue", {}).get("value", {}).get("id") for c in claims.get("P31", [])]
            occupations = [c["mainsnak"].get("datavalue", {}).get("value", {}).get("id") for c in claims.get("P106", [])]
            has_death = bool(claims.get("P570"))
            if "Q5" in instance_of and not has_death and not any(o in ARTIST_OCCUPATIONS for o in occupations):
                keep = False
                logging.info(f"Removing Wikidata subject {qid} ({label or qid}): living person without artist occupation")
            break
        except Exception as exc:
            logging.warning(f"Wikidata entity fetch failed for {qid}: {exc} (attempt {attempt}/{WIKIDATA_MAX_RETRIES})")
            time.sleep(WIKIDATA_BACKOFF_BASE * attempt)
    label = label or qid
    _wikidata_label_cache[qid] = (label, keep)
    time.sleep(WIKIDATA_FETCH_DELAY)
    return label, keep


@lru_cache(maxsize=1)
def _deploy_metadata(site_root):
    """Return (deployed sha, archive window) from the newest successful deploy+archive run."""
    try:
        repo = git.Repo(site_root)
        origin = next((r for r in repo.remotes if r.name == "origin"), None)
        urls = list(origin.urls) if origin else []
        url = urls[0] if urls else ""
    except Exception as e:
        logging.warning(f"Could not read git remote for deployed version: {e}")
        return None
    url = url.rstrip("/")
    if url.startswith("git@github.com:"):
        slug = url.split(":", 1)[1]
    elif "github.com/" in url:
        slug = url.split("github.com/", 1)[1]
    else:
        slug = ""
    slug = slug.removesuffix(".git")
    if "/" not in slug:
        logging.warning(f"Cannot determine GitHub repository from origin URL '{url}'")
        return None
    headers = {"User-Agent": ARCHIVE_USER_AGENT, "Accept": "application/vnd.github+json"}
    try:
        runs_url = f"{GITHUB_API}/repos/{slug}/actions/workflows/{DEPLOY_WORKFLOW}/runs"
        res = requests.get(runs_url, params={"status": "success", "per_page": 5}, headers=headers, timeout=GITHUB_TIMEOUT)
        res.raise_for_status()
        runs = res.json().get("workflow_runs", [])
        for run in runs:
            jobs_url = f"{GITHUB_API}/repos/{slug}/actions/runs/{run['id']}/jobs"
            job_res = requests.get(jobs_url, params={"per_page": 100}, headers=headers, timeout=GITHUB_TIMEOUT)
            job_res.raise_for_status()
            jobs = job_res.json().get("jobs", [])
            deploy = next((j for j in jobs if j.get("name") == "deploy" and j.get("conclusion") == "success"), None)
            archive = next((j for j in jobs if j.get("name", "").startswith("archive") and j.get("conclusion") == "success"), None)
            if not deploy or not archive:
                continue
            deploy_at = datetime.fromisoformat(deploy["completed_at"].replace("Z", "+00:00"))
            archive_at = datetime.fromisoformat(archive["completed_at"].replace("Z", "+00:00"))
            window = archive_at - deploy_at
            if window <= timedelta(0):
                continue
            logging.info(f"Deployed version {run.get('head_sha')} at {deploy_at.isoformat()}, archived at {archive_at.isoformat()} (window {window})")
            return SimpleNamespace(sha=run.get("head_sha"), window=window)
    except Exception as e:
        logging.warning(f"Could not read deploy metadata from GitHub: {e}")
    logging.warning("No successful deploy+archive run found on GitHub")
    return None


def _post_relative_paths(repo, post):
    paths = []
    for file in post.files.values():
        if not file:
            continue
        try:
            paths.append(os.path.relpath(str(file), repo.working_dir))
        except ValueError:
            continue
    return paths


def _is_deployed_version(repo, post, deployed_sha):
    """Return whether the post's files at HEAD are exactly the deployed version."""
    if repo is None or not deployed_sha:
        return False
    paths = _post_relative_paths(repo, post)
    if not paths:
        return False
    try:
        repo.commit(deployed_sha)
        diff = repo.git.diff("--name-only", deployed_sha, "HEAD", "--", *paths)
    except Exception as e:
        logging.warning(f"Could not compare post with deployed version {deployed_sha}: {e}")
        return False
    return not diff.strip()


def _deployed_version_date(repo, post, deployed_sha):
    """Return the commit date of the deployed version of the post's files."""
    if repo is None or not deployed_sha:
        return None
    paths = _post_relative_paths(repo, post)
    if not paths:
        return None
    try:
        for commit in repo.iter_commits(deployed_sha, paths=paths, max_count=1):
            return commit.committed_datetime
        return repo.commit(deployed_sha).committed_datetime
    except Exception as e:
        logging.warning(f"Could not determine deployed version date for {post}: {e}")
        return None


def _load_env_token(sandbox):
    env_path = Path(__file__).resolve().parents[1] / ".env"
    if env_path.is_file():
        load_dotenv(dotenv_path=env_path, override=False)
    var = "ZENODO_SANDBOX_ACCESS_TOKEN" if sandbox else "ZENODO_ACCESS_TOKEN"
    return os.environ.get(var)


def _rdm_client(token, sandbox):
    """Authenticated InvenioRDM client using Zenodo's RDM representation."""
    return AuthenticatedClient(
        base_url="https://sandbox.zenodo.org" if sandbox else "https://zenodo.org",
        token=token,
        headers={"Accept": "application/vnd.inveniordm.v1+json"},
        timeout=httpx.Timeout(120.0),
    )


def _rdm_access():
    return rdm.Access(record=rdm.AccessRecord.PUBLIC, files=rdm.AccessFiles.PUBLIC)


def _rdm_doi(record):
    pids = getattr(record, "pids", None) or {}
    doi = pids.get("doi") if isinstance(pids, dict) else None
    if isinstance(doi, dict):
        return doi.get("identifier")
    return getattr(doi, "identifier", None) or getattr(record, "doi", None)


def _rdm_request(client, method, path, *, body=None, allow_missing=False):
    """Call RDM with raw JSON: Zenodo's draft responses break the generated models."""
    res = client.get_httpx_client().request(method, path, json=body)
    if allow_missing and res.status_code in (404, 410):
        return None
    if res.status_code >= 400:
        raise RuntimeError(f"{method} {path} failed: HTTP {res.status_code}: {res.text[:300]}")
    return res.json() if res.content else {}


def _rdm_record(data):
    """Minimal record view from a raw RDM response."""
    return SimpleNamespace(id=data.get("id"), pids=data.get("pids") or {}, metadata=data.get("metadata") or {})


def _rdm_metadata(entry, publication_date):
    """Build RDM metadata from a collected post entry."""
    creators = []
    for author in entry.authors:
        parts = _format_creator_name(author["name"]).split(", ", 1)
        family, given = (parts[0], parts[1]) if len(parts) == 2 else (parts[0], "")
        identifiers = []
        if author.get("orcid"):
            identifiers.append(rdm.Identifier(scheme=rdm.PersonOrOrgIdentifierScheme.ORCID, identifier=author["orcid"]))
        if author.get("gnd"):
            identifiers.append(rdm.Identifier(scheme=rdm.PersonOrOrgIdentifierScheme.GND, identifier=author["gnd"]))
        creators.append(rdm.Creator(person_or_org=rdm.PersonOrOrg(
            type=rdm.PersonOrOrgType.PERSONAL,
            family_name=family,
            given_name=given,
            identifiers=identifiers or None,
        )))
    dates = []
    if entry.date:
        dates.append(rdm.Date(date=entry.date, type=rdm.DateType(id=rdm.DateTypeId.CREATED)))
    if entry.lastmod:
        dates.append(rdm.Date(date=entry.lastmod[:10], type=rdm.DateType(id=rdm.DateTypeId.UPDATED)))
    def related(url, relation):
        return rdm.RelatedIdentifier(
            identifier=url,
            scheme=rdm.IdentifierScheme.URL,
            relation_type=rdm.RelationType(id=relation),
            resource_type=rdm.RelatedIdentifierResourceType(id=rdm.RelatedIdentifierResourceTypeId.PUBLICATION_OTHER),
        )
    related_ids = [related(url, rdm.RelationTypeId.ISORIGINALFORMOF) for url in entry.urls.values() if url != entry.primary_url]
    related_ids += [related(url, rdm.RelationTypeId.ISORIGINALFORMOF) for url in entry.archive_urls.values()]
    if entry.blog_url:
        related_ids.append(related(entry.blog_url, rdm.RelationTypeId.ISPARTOF))
    identifiers = [rdm.AlternateIdentifier(identifier=entry.primary_url, scheme=rdm.IdentifierScheme.URL)] if entry.primary_url else None
    # Zenodo (Invenio RDM v12) takes subjects as the input for keywords: the
    # subject text lands in the record's keyword list, while identifier/scheme
    # classification is dropped (verified on the sandbox) — so the Wikidata
    # entity labels are added as plain text subjects. Tag entities keep the
    # site's own labels (tag page titles); post-level entities carry their
    # fetched Wikidata labels.
    subjects = [rdm.Subject(subject=kw) for kw in entry.keywords]
    for _qid, _url, label in (entry.wikidata or []):
        if label and not any(existing.subject.lower() == label.lower() for existing in subjects):
            subjects.append(rdm.Subject(subject=label))
    languages = []
    for lang in entry.urls:
        code = LANGUAGE_CODE_MAP.get(lang)
        if code and all(existing.id != code for existing in languages):
            languages.append(rdm.Lang(id=code))
    return rdm.Metadata(
        resource_type=rdm.ResourceType(id=rdm.ResourceTypeId.PUBLICATION_OTHER),
        publisher=entry.publisher or None,
        title=entry.title,
        description=entry.description or None,
        publication_date=publication_date,
        identifiers=identifiers,
        creators=creators,
        subjects=subjects or None,
        languages=languages or [rdm.Lang(id="deu"), rdm.Lang(id="eng")],
        dates=dates or None,
        rights=[rdm.Right(id=entry.license)] if entry.license else None,
        related_identifiers=related_ids or None,
    )


def _strip_html(value):
    """Reduce RDM metadata text (HTML-ish) to collapsed plain text."""
    if value is None:
        return ""
    if isinstance(value, dict):
        value = value.get("storage") or json.dumps(value)
    text = html.unescape(re.sub(r"<[^>]+>", " ", str(value)))
    return re.sub(r"\s+", " ", text).strip()


def _truncate(value, limit=100):
    text = str(value)
    return text if len(text) <= limit else f"{text[:limit - 3]}..."


def _rdm_fetch_record(deposition_id, token, sandbox):
    """Fetch a record's RDM JSON: published record first, then its draft.

    Published records are public, so the token is optional; staged drafts
    (publish=False runs) need it. Returns None when neither exists."""
    host = "https://sandbox.zenodo.org" if sandbox else "https://zenodo.org"
    headers = {"Accept": "application/vnd.inveniordm.v1+json", "User-Agent": "zenodo.py"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    for path in (f"/api/records/{deposition_id}", f"/api/records/{deposition_id}/draft"):
        res = requests.get(f"{host}{path}", headers=headers, timeout=30)
        if res.status_code == 200:
            return res.json()
        if res.status_code not in (404, 410):
            raise RuntimeError(f"fetching {host}{path} failed: HTTP {res.status_code}")
    return None


def _rdm_record_diff(entry, publication_date, token, sandbox):
    """Compare an entry's metadata against its Zenodo record field by field.

    Fetches the record for the entry's deposition_id (falling back to the
    draft endpoint for staged-but-unpublished deposits) and diffs it against
    the metadata zenodo_push would upload now (same models, same
    serialisation). Returns a list of (field, record_value, entry_value)
    tuples for every differing field, or None when the record cannot be
    fetched. Archive.org snapshot URLs are ignored on both sides because
    their timestamps change between runs."""
    data = _rdm_fetch_record(entry.deposition_id, token, sandbox)
    if data is None:
        return None
    record = data.get("metadata") or {}
    current = _rdm_metadata(entry, publication_date).model_dump(mode="json", by_alias=True, exclude_unset=True)
    diffs = []

    def add(field, record_value, entry_value):
        if record_value != entry_value:
            diffs.append((field, record_value, entry_value))

    add("title", _strip_html(record.get("title")), _strip_html(current.get("title")))
    add("description", _strip_html(record.get("description")), _strip_html(current.get("description")))

    def subject_texts(items):
        return sorted({(s.get("subject") or s.get("id") or "").strip().casefold() for s in items or [] if isinstance(s, dict)} - {""})

    add("subjects", subject_texts(record.get("subjects")), subject_texts(current.get("subjects")))

    def date_map(items):
        return {((d.get("type") or {}).get("id")): d.get("date") for d in items or [] if isinstance(d, dict)}

    add("dates", date_map(record.get("dates")), date_map(current.get("dates")))

    def creator_names(items):
        names = []
        for item in items or []:
            if not isinstance(item, dict):
                continue
            person = item.get("person_or_org") or {}
            name = ", ".join(part for part in (person.get("family_name"), person.get("given_name")) if part)
            names.append(name or person.get("name") or "")
        return sorted(names)

    add("creators", creator_names(record.get("creators")), creator_names(current.get("creators")))

    def right_ids(items):
        return sorted(r.get("id") for r in items or [] if isinstance(r, dict) and r.get("id"))

    add("rights", right_ids(record.get("rights")), right_ids(current.get("rights")))

    add("publisher", _strip_html(record.get("publisher")), _strip_html(current.get("publisher")))

    def lang_ids(items):
        return sorted(l.get("id") for l in items or [] if isinstance(l, dict) and l.get("id"))

    add("languages", lang_ids(record.get("languages")), lang_ids(current.get("languages")))

    def identifier_values(items):
        return sorted(i.get("identifier") for i in items or [] if isinstance(i, dict) and i.get("identifier"))

    add("identifiers", identifier_values(record.get("identifiers")), identifier_values(current.get("identifiers")))

    def related_pairs(items):
        pairs = set()
        for item in items or []:
            if not isinstance(item, dict) or not item.get("identifier"):
                continue
            identifier = str(item["identifier"])
            if "web.archive.org" in identifier:
                continue
            relation = item.get("relation_type")
            relation_id = relation.get("id") if isinstance(relation, dict) else relation
            # Zenodo answers with camelCase relation ids ("isPartOf") while
            # the request serialisation is lowercase ("ispartof")
            pairs.add((identifier, str(relation_id or "").casefold()))
        return sorted(pairs)

    add("related_identifiers", related_pairs(record.get("related_identifiers")), related_pairs(current.get("related_identifiers")))

    return diffs


def _tag_keywords(post, conf, lang='en'):
    """Use only the post's tags (translated via i18n) as keywords."""
    keywords = []
    for tag in post.getTags(lang):
        translated = conf.translate(tag, lang)
        keyword = translated if translated else tag
        if keyword not in keywords:
            keywords.append(keyword)
    return keywords


def _get_zenodo_block(post, lang):
    """Read the zenodo block from top-level front matter or params."""
    metadata = post.getMetadata(lang)
    block = metadata.get("zenodo")
    if block is None:
        params = metadata.get("params")
        if isinstance(params, dict) and isinstance(params.get("zenodo"), dict):
            block = params["zenodo"]
    return block if isinstance(block, dict) else {}


def _yaml_scalar(value):
    """Minimal YAML scalar rendering that reads back unchanged.

    Strings are single-quoted unless a plain scalar round-trips exactly
    (so numeric-looking ids keep string type and datetimes keep the 'T')."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "''"
    text = str(value)
    if re.fullmatch(r"[A-Za-z0-9._/+-]+", text):
        try:
            parsed = yaml.safe_load(text)
        except yaml.YAMLError:
            parsed = None
        if isinstance(parsed, str) and parsed == text:
            return text
    return "'" + text.replace("'", "''") + "'"


def _yaml_key_lines(indent, key, value):
    """Render the front matter lines for one key/value pair."""
    pad = " " * indent
    if isinstance(value, list):
        return [pad + key + ":"] + [pad + "  - " + _yaml_scalar(item) for item in value]
    return [pad + key + ": " + _yaml_scalar(value)]


def _set_zenodo_block(post, lang, block):
    """Add missing or changed keys to the params.zenodo front matter block.

    Surgical line-level patch: only zenodo key lines are inserted or
    replaced in place; key order, quoting, comments, date formats, the
    body and the trailing newline stay byte-identical, and the file is not
    written at all when the block already matches. A full re-serialization
    (frontmatter.dump via addMetadata) would sort keys alphabetically,
    reformat datetimes and drop comments - never use it for this."""
    path = Path(str(post.getFile(lang)))
    with open(path, "r", encoding="utf-8", newline="") as f:
        text = f.read()
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        raise RuntimeError(f"{path}: no YAML front matter found")
    close = None
    for i in range(1, len(lines)):
        if lines[i].strip() in ("---", "..."):
            close = i
            break
    if close is None:
        raise RuntimeError(f"{path}: unterminated YAML front matter")
    fm_lines = lines[1:close]

    try:
        current = yaml.safe_load("\n".join(fm_lines)) or {}
    except yaml.YAMLError as e:
        raise RuntimeError(f"{path}: cannot parse front matter: {e}") from e
    zenodo = (current.get("params") or {}).get("zenodo") or {}
    changes = {}
    for key, value in block.items():
        if key not in zenodo or zenodo[key] != value:
            changes[key] = value
    if not changes:
        return

    def block_end(start, level):
        end = start + 1
        while end < len(fm_lines):
            line = fm_lines[end]
            indent = len(line) - len(line.lstrip(" "))
            if line.strip() and indent <= level and not line.lstrip().startswith("#"):
                break
            end += 1
        return end

    # Only an indented zenodo block counts as params.zenodo; a top-level
    # zenodo copy is left alone instead of being relocated.
    zenodo_at = None
    params_at = None
    for i, line in enumerate(fm_lines):
        stripped = line.strip()
        indent = len(line) - len(line.lstrip(" "))
        if indent > 0 and stripped.startswith("zenodo:"):
            if stripped != "zenodo:":
                raise RuntimeError(f"{path}: unsupported inline zenodo block")
            zenodo_at = i
        elif indent == 0 and stripped == "params:":
            params_at = i
    if zenodo_at is not None:
        zenodo_indent = len(fm_lines[zenodo_at]) - len(fm_lines[zenodo_at].lstrip(" "))
        end = block_end(zenodo_at, zenodo_indent)
        child_indent = zenodo_indent + 2
        for key, value in changes.items():
            prefix = " " * child_indent + key + ":"
            child_at = None
            for i in range(zenodo_at + 1, end):
                if fm_lines[i] == prefix or fm_lines[i].startswith(prefix + " "):
                    child_at = i
                    break
            new_lines = _yaml_key_lines(child_indent, key, value)
            if child_at is None:
                fm_lines[end:end] = new_lines
                end = end + len(new_lines)
            else:
                fm_lines[child_at:child_at + 1] = new_lines
                end = end + len(new_lines) - 1
    elif params_at is not None:
        end = block_end(params_at, 0)
        new_lines = ["  zenodo:"]
        for key, value in changes.items():
            new_lines = new_lines + _yaml_key_lines(4, key, value)
        fm_lines[end:end] = new_lines
    else:
        new_lines = ["params:", "  zenodo:"]
        for key, value in changes.items():
            new_lines = new_lines + _yaml_key_lines(4, key, value)
        fm_lines = fm_lines + new_lines

    result = lines[:1] + fm_lines + lines[close:]
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write("\n".join(result))
    metadata = post.getMetadata(lang)
    params = metadata.get("params") or {}
    if isinstance(params, dict):
        params["zenodo"] = dict(params.get("zenodo") or {})
        params["zenodo"].update(block)


@dataclass
class ZenodoEntry:
    title: str
    key: str
    authors: list
    description: str
    keywords: list
    license: str
    upload_files: dict
    posts: dict
    urls: dict
    deposition_id: str
    doi: str
    wikidata: list = None
    primary_lang: str = ""
    lastmods: dict = None
    lastmod: str = ""
    date: str = ""
    primary_url: str = ""
    archive_urls: dict = None
    changed: bool = False
    deployed_at: str = ""
    titles: dict = None
    blog_url: str = ""
    publisher: str = ""

    def to_json(self):
        from dataclasses import asdict

        def custom_serializer(o):
            if isinstance(o, Post):
                return str(o.path)
            if isinstance(o, Path):
                return str(o)
            raise TypeError(f"Object of type {o.__class__.__name__} is not JSON serializable")

        entry_dict = asdict(self)
        return json.dumps(entry_dict, indent=4, default=custom_serializer)

def prepare_entry(conf: Config):
    author = conf.config.get("params", {}).get("author", DEFAULT_AUTHOR).get("name")
    license = conf.config.get("params", {}).get("license", DEFAULT_LICENSE)
    blog_url = (conf.config.get("baseURL") or "").rstrip("/") + "/"
    publisher = conf.config.get("title") or DEFAULT_AUTHOR["name"]
    # TODO: check if those better should return None instead of "N/A"
    orcid = conf.config.get("params", {}).get("social", {}).get("orcid", {}).get("username", "N/A")
    gnd = conf.config.get("params", {}).get("social", {}).get("gnd", {}).get("username", "N/A")
    logging.info(f"Global Fallbacks - Author: {author}, License: {license}, ORCID: {orcid}, GND: {gnd}")
    author_data = {"name": author}
    if orcid != "N/A":
        author_data["orcid"] = orcid
    if gnd != "N/A":
        author_data["gnd"] = gnd
    entry = ZenodoEntry(
        title="",
        key="",
        authors=[author_data],
        description="",
        keywords=[],
        license=license,
        upload_files={},
        posts={},
        urls={},
        deposition_id="",
        doi="",
        wikidata=[],
        primary_lang=conf.defaultLanguage or "de",
        lastmods={},
        lastmod="",
        date="",
        primary_url="",
        archive_urls={},
        changed=False,
        blog_url=blog_url,
        publisher=publisher
    )
    return entry

def _parse_lastmod(value, source):
    if value is None or value == "":
        return None
    try:
        if isinstance(value, datetime):
            dt = value
        elif isinstance(value, date):
            dt = datetime.combine(value, datetime.min.time())
        else:
            dt = datetime.fromisoformat(str(value))
    except (ValueError, TypeError) as e:
        logging.error(f"Invalid lastmod value '{value}' in {source}: {e}")
        sys.exit(1)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt

def _publication_date(entry, already_published):
    """Return the Zenodo publication date, aborting when a required date is missing."""
    if already_published or entry.lastmod:
        if not entry.lastmod:
            logging.error(f"Entry '{entry.title}' is published but has no lastmod, cannot set publication_date")
            sys.exit(1)
        return entry.lastmod[:10]
    if entry.date:
        return entry.date[:10]
    logging.error(f"Entry '{entry.title}' has neither lastmod nor date, cannot set publication_date")
    sys.exit(1)

def _wayback_snapshot(url):
    """Return the timestamp of the closest Wayback snapshot, or None."""
    try:
        res = requests.get(
            WAYBACK_AVAILABILITY_URL,
            params={"url": url},
            timeout=ARCHIVE_CHECK_TIMEOUT,
            headers={"User-Agent": "zenodo.py"},
        )
        res.raise_for_status()
        snapshots = res.json().get("archived_snapshots") or {}
        closest = snapshots.get("closest")
        if not closest or not closest.get("available", True):
            return None
        return datetime.strptime(closest["timestamp"], "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError) as e:
        logging.warning(f"Could not check archive.org snapshot for {url}: {e}")
        return None

def _wayback_fresh(timestamp, max_age=ARCHIVE_MAX_AGE):
    return timestamp is not None and datetime.now(timezone.utc) - timestamp <= max_age


_snapshot_urls = {}
_capture_timestamps = {}


def _wayback_url(url, timestamp):
    """Build the Wayback Machine URL for a snapshot timestamp."""
    stamp = timestamp.strftime("%Y%m%d%H%M%S") if isinstance(timestamp, datetime) else str(timestamp)
    return f"https://web.archive.org/web/{stamp}/{url}"


_last_archive_save = None


def _load_archive_keys():
    """Return the optional Internet Archive S3 keys for authenticated saves."""
    env_path = Path(__file__).resolve().parents[1] / ".env"
    if env_path.is_file():
        load_dotenv(dotenv_path=env_path, override=False)
    access_key = os.environ.get("IA_ACCESS_KEY")
    secret_key = os.environ.get("IA_SECRET_KEY")
    if access_key and secret_key:
        return access_key, secret_key
    return None


def _pace_archive_save():
    """Keep capture submissions below archive.org's anonymous rate limit."""
    global _last_archive_save
    now = time.monotonic()
    if _last_archive_save is not None:
        wait = ARCHIVE_MIN_SAVE_INTERVAL - (now - _last_archive_save)
        if wait > 0:
            logging.info(f"Pausing {wait:.0f}s before the next archive.org save request")
            time.sleep(wait)
    _last_archive_save = time.monotonic()


def _retry_after_seconds(response):
    """Return the Retry-After delay in seconds (clamped), or None if absent/invalid."""
    value = response.headers.get("Retry-After")
    if not value:
        return None
    try:
        delay = float(value)
    except ValueError:
        try:
            target = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None
        if target.tzinfo is None:
            target = target.replace(tzinfo=timezone.utc)
        delay = (target - datetime.now(timezone.utc)).total_seconds()
    return max(0, min(delay, ARCHIVE_MAX_RETRY_DELAY))


def _archive_retry_delay(attempt, response):
    """Return (seconds, reason) for the next retry."""
    retry_after = _retry_after_seconds(response) if response is not None else None
    if retry_after is not None:
        return retry_after, "Retry-After header"
    if response is not None and response.status_code == 429:
        return ARCHIVE_RATE_LIMIT_DELAY, "no Retry-After header, 429 fallback"
    delay = min(ARCHIVE_RETRY_BACKOFF * (2 ** attempt), ARCHIVE_MAX_RETRY_DELAY)
    return min(delay + random.uniform(0, 1), ARCHIVE_MAX_RETRY_DELAY), "exponential backoff"


def _archive_request(method, url, *, params=None, data=None, headers=None, timeout, label, pace=False):
    """Request an archive.org endpoint, retrying throttling and transient errors."""
    for attempt in range(ARCHIVE_RETRY_ATTEMPTS + 1):
        if pace:
            _pace_archive_save()
        try:
            res = requests.request(
                method,
                url,
                params=params,
                data=data,
                headers=headers or {"User-Agent": ARCHIVE_USER_AGENT},
                timeout=timeout,
            )
        except requests.RequestException as e:
            if attempt >= ARCHIVE_RETRY_ATTEMPTS:
                logging.error(f"{label}: archive.org request failed after {attempt + 1} attempts: {e}")
                return None
            delay, reason = _archive_retry_delay(attempt, None)
            logging.warning(f"{label}: archive.org request failed ({e}), retrying in {delay:.0f}s ({reason}) [{attempt + 1}/{ARCHIVE_RETRY_ATTEMPTS}]")
            time.sleep(delay)
            continue
        if res.status_code not in ARCHIVE_RETRYABLE_STATUSES:
            return res
        if attempt >= ARCHIVE_RETRY_ATTEMPTS:
            logging.error(f"{label}: HTTP {res.status_code} from archive.org after {attempt + 1} attempts, not retrying")
            return res
        delay, reason = _archive_retry_delay(attempt, res)
        if res.status_code == 429:
            retry_after = _retry_after_seconds(res)
            header = f"{retry_after:.0f}s" if retry_after is not None else "not provided"
            logging.warning(f"Rate limited (429) for {label}; Retry-After: {header}, waiting {delay:.0f}s ({reason}) [{attempt + 1}/{ARCHIVE_RETRY_ATTEMPTS}]")
        else:
            logging.warning(f"{label}: HTTP {res.status_code} from archive.org, retrying in {delay:.0f}s ({reason}) [{attempt + 1}/{ARCHIVE_RETRY_ATTEMPTS}]")
        time.sleep(delay)
    return None


def _archive_save_anonymous(url):
    """Submit an anonymous inline capture, retrying throttling and transient errors."""
    res = _archive_request("GET", f"{WAYBACK_SAVE_URL}{url}", timeout=ARCHIVE_SAVE_TIMEOUT, label=url, pace=True)
    if res is None:
        logging.error(f"Could not save {url} to archive.org: no response")
        return False
    if res.status_code == 404:
        raise ArchiveNotFoundError(f"archive.org cannot find {url}: HTTP 404")
    if res.status_code >= 400:
        logging.error(f"Could not save {url} to archive.org: HTTP {res.status_code}")
        return False
    return True


def _archive_save_authenticated(url, keys):
    """Submit a capture via SPN2, checking briefly for errors before snapshot polling."""
    access_key, secret_key = keys
    headers = {
        "User-Agent": ARCHIVE_USER_AGENT,
        "Accept": "application/json",
        "Authorization": f"LOW {access_key}:{secret_key}",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    res = _archive_request(
        "POST",
        "https://web.archive.org/save",
        data={"url": url},
        headers=headers,
        timeout=ARCHIVE_SAVE_TIMEOUT,
        label=url,
        pace=True,
    )
    if res is None:
        logging.error(f"Could not save {url} to archive.org: no response")
        return False
    if res.status_code >= 400:
        logging.error(f"Could not save {url} to archive.org: HTTP {res.status_code}")
        return False
    try:
        job_id = res.json().get("job_id")
    except ValueError:
        job_id = None
    if not job_id:
        logging.error(f"Could not save {url} to archive.org: no job_id in response")
        return False
    logging.info(f"Archive.org capture job {job_id} started for {url}")
    status_url = f"https://web.archive.org/save/status/{job_id}"
    for attempt in range(ARCHIVE_JOB_STATUS_CHECKS):
        time.sleep(ARCHIVE_JOB_POLL_DELAY)
        res = _archive_request("GET", status_url, headers=headers, timeout=ARCHIVE_CHECK_TIMEOUT, label=f"status {job_id}")
        if res is None or res.status_code >= 400:
            logging.warning(f"Could not check archive.org capture job {job_id} for {url}: {res.status_code if res is not None else 'no response'}")
            break
        try:
            status = res.json()
        except ValueError:
            logging.warning(f"Invalid archive.org status response for job {job_id}: {res.text[:200]}")
            break
        state = status.get("status")
        if state == "success":
            logging.info(f"Archive.org captured {url} (timestamp {status.get('timestamp', 'unknown')})")
            if status.get("timestamp"):
                _capture_timestamps[url] = status["timestamp"]
            return True
        if state == "error":
            message = status.get("message") or status.get("status_ext") or state
            if "404" in str(message) or status.get("status_ext") == "error:not-found":
                raise ArchiveNotFoundError(f"archive.org cannot find {url}: {message}")
            logging.error(f"Archive.org capture failed for {url}: {message}")
            return False
    logging.info(f"Checking archive.org snapshot availability for {url}")
    return True


def _archive_url(url, dry_run=False, keys=None, max_age=ARCHIVE_MAX_AGE):
    """Ensure a Wayback snapshot within max_age exists for url."""
    timestamp = _wayback_snapshot(url)
    if _wayback_fresh(timestamp, max_age):
        _snapshot_urls[url] = _wayback_url(url, timestamp)
        logging.info(f"Recent archive.org snapshot found for {url}")
        return True
    if dry_run:
        logging.info(f"[DRY RUN] No recent archive.org snapshot for {url}, would save it")
        return False
    logging.info(f"No recent archive.org snapshot for {url}, requesting a save")
    if keys:
        submitted = _archive_save_authenticated(url, keys)
        timestamp = _capture_timestamps.get(url)
        if timestamp:
            _snapshot_urls[url] = _wayback_url(url, timestamp)
            return True
        if not submitted:
            return False
    elif not _archive_save_anonymous(url):
        return False
    for attempt in range(ARCHIVE_POLL_ATTEMPTS):
        time.sleep(ARCHIVE_POLL_DELAY)
        timestamp = _wayback_snapshot(url)
        if _wayback_fresh(timestamp, max_age):
            _snapshot_urls[url] = _wayback_url(url, timestamp)
            logging.info(f"Fresh archive.org snapshot confirmed for {url}")
            return True
        logging.info(f"Waiting for archive.org snapshot for {url} ({attempt + 1}/{ARCHIVE_POLL_ATTEMPTS})")
    logging.error(f"No archive.org snapshot within {max_age} for {url}")
    return False

def ensure_archived(entry, dry_run=False, max_age=ARCHIVE_MAX_AGE):
    """Gate uploads on a fresh Wayback snapshot for every article URL."""
    if not entry.urls:
        logging.error(f"No article URLs available for '{entry.title}', cannot check archive.org")
        return False
    keys = None if dry_run else _load_archive_keys()
    if keys:
        logging.info("Using authenticated archive.org Save Page Now (IA_ACCESS_KEY/IA_SECRET_KEY)")
    results = []
    for lang, url in entry.urls.items():
        result = _archive_url(url, dry_run, keys, max_age)
        if result and url in _snapshot_urls:
            entry.archive_urls[lang] = _snapshot_urls[url]
        results.append(result)
    return all(results)

def check_post_committed(repo, post):
    """Check that every content file of a post is identical to HEAD (fully committed).

    Returns (committed, reason) - reason is only set if committed is False."""
    reasons = []
    for file in sorted(set(str(f) for f in post.files.values())):
        rel = os.path.relpath(file, repo.working_dir)
        try:
            repo.head.commit.tree[rel]
        except KeyError:
            reasons.append(f"{rel} is not committed (missing from HEAD)")
            continue
        staged = repo.index.diff("HEAD", paths=[rel])
        unstaged = repo.index.diff(None, paths=[rel])
        if len(unstaged) > 0:
            reasons.append(f"{rel} has unstaged changes")
        elif len(staged) > 0:
            reasons.append(f"{rel} has staged but uncommitted changes")
    if reasons:
        return False, "; ".join(reasons)
    return True, None

def _format_creator_name(name):
    """Zenodo requires the 'Family name, given names' format."""
    if "," in name:
        return name
    parts = name.rsplit(" ", 1)
    if len(parts) == 2:
        return f"{parts[1]}, {parts[0]}"
    return name

def patch_pdf_metadata(pdf_path, doi_url, title, entry):
    """Write the DOI and descriptive metadata into a PDF in place.

    XMP and DocInfo are written consistently (pikepdf's update_docinfo) to keep
    the PDF/A conformance intact. The plain DOI and its resolver URL also go
    into the custom /DOI and /URL DocInfo keys (mirroring article_pdfs.py);
    PDFs already carrying the DOI and title are left untouched.

    The DOI is the Zenodo struct DOI only (front matter zenodo.doi). The
    reserved DOI returned by the RDM API is written back into that struct by
    zenodo_push(); a bare params.doi is never used here."""
    bare_doi = doi_url[len("doi:"):] if doi_url.startswith("doi:") else doi_url
    with pikepdf.open(pdf_path, allow_overwriting_input=True) as pdf:
        with pdf.open_metadata() as meta:
            if meta.get("dc:identifier") == doi_url and meta.get("dc:title") == title:
                try:
                    if str(pdf.docinfo.get("/DOI", "")) == bare_doi:
                        logging.info(f"{pdf_path} already carries {doi_url} and title '{title}', not patching.")
                        return
                except Exception:
                    pass
        with pdf.open_metadata(set_pikepdf_as_editor=False, update_docinfo=True) as meta:
            meta["dc:title"] = title
            meta["dc:creator"] = [_format_creator_name(a["name"]) for a in entry.authors]
            meta["dc:description"] = entry.description
            meta["dc:identifier"] = doi_url
            if entry.keywords:
                meta["pdf:Keywords"] = ", ".join(entry.keywords)
        pdf.docinfo["/DOI"] = pikepdf.String(bare_doi)
        pdf.docinfo["/URL"] = pikepdf.String(f"https://doi.org/{bare_doi}")
        pdf.save(pdf_path)
    logging.info(f"Patched {pdf_path} with DOI {doi_url} and title '{title}'")

def _patch_entry_pdfs(entry, doi):
    """Write the DOI and entry metadata into all PDF files of the entry in place.

    Uses the doi: form to match vivliostyle-batch-cli output (xmp.ts:153-154),
    so PDFs built in GitHub Actions and those patched here share the same XMP."""
    doi_url = f"doi:{doi}"
    titles = entry.titles or {}
    for lang, path in entry.upload_files.items():
        patch_pdf_metadata(path, doi_url, titles.get(lang) or entry.title, entry)

def _verapdf_validate(entry):
    """Mandatory PDF/A conformance check of every PDF that is about to be uploaded.

    Runs the veraPDF CLI (auto flavour detection, same as the CI build check)
    against each file. A missing binary or a failed validation raises
    RuntimeError, which skips the upload for this entry without touching the
    front matter. Pass --no-verapdf to opt out."""
    binary = shutil.which("verapdf")
    if binary is None:
        raise RuntimeError("veraPDF binary not found on PATH; install it or pass --no-verapdf")
    for lang, path in entry.upload_files.items():
        logging.info(f"Running veraPDF conformance check on {path} ...")
        try:
            res = subprocess.run([binary, str(path)], capture_output=True, text=True, timeout=300)
        except subprocess.TimeoutExpired as e:
            raise RuntimeError(f"veraPDF check for {path} timed out after {e.timeout}s") from e
        if res.returncode != 0:
            output = ((res.stdout or "") + (res.stderr or "")).strip().splitlines()
            tail = "\n".join(output[-10:]) if output else "(no output)"
            raise RuntimeError(f"veraPDF validation failed for {path} (exit {res.returncode}):\n{tail}")
        logging.info(f"veraPDF: {path} valid")

def _prepare_upload_paths(entry, workdir):
    """Return the paths to upload for an entry.

    Language versions share the basename (article.pdf or <slug>.pdf), and the
    Zenodo bucket is keyed by filename – without renaming, the last upload
    silently replaces the previous ones. Multilingual entries therefore get
    renamed copies (<stem>-<lang>.pdf) in workdir; single language entries
    upload the file as-is."""
    if len(entry.upload_files) <= 1:
        return list(entry.upload_files.values())
    paths = []
    for lang, path in entry.upload_files.items():
        stem = Path(path).stem
        target = Path(workdir) / f"{stem}-{lang}.pdf"
        shutil.copyfile(path, target)
        paths.append(target)
    return paths

def _rdm_reserve_doi(client, draft, entry, target):
    """Return the draft's DOI, reserving one via the RDM API if needed."""
    doi = _rdm_doi(draft)
    if doi:
        return doi
    logging.info(f"Reserving DOI for '{entry.title}' on {target}...")
    result = rdm_reserve_doi(str(draft.id), client=client)
    if not isinstance(result, dict):
        raise RuntimeError(f"reserving a DOI on {target} failed: {result}")
    doi = (result.get("pids") or {}).get("doi", {}).get("identifier")
    if not doi:
        raise RuntimeError(f"no DOI in the reservation response from {target}")
    return doi


def _rdm_upload_files(client, draft_id, paths):
    """Initialize, upload and commit each PDF in a draft's file bucket.

    Uses the detailed responses because the generated client's commit parser
    expects HTTP 201 while Zenodo answers 200. Unchanged completed files are
    kept; changed or half-uploaded ones are replaced so a resumed draft carries
    the freshly patched PDFs."""
    existing = rdm_list_files(str(draft_id), client=client)
    entries = existing.get("entries", []) if isinstance(existing, dict) else []
    completed = {}
    for entry in entries:
        key = entry.get("key")
        if not key:
            continue
        if entry.get("status") == "completed":
            completed[key] = entry.get("checksum")
        else:
            rdm_delete_file(str(draft_id), key, client=client)
    def local_checksum(path):
        digest = hashlib.md5()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                digest.update(chunk)
        return f"md5:{digest.hexdigest()}"
    todo = []
    for path in paths:
        key = Path(path).name
        checksum = local_checksum(path)
        if key in completed and completed[key] == checksum:
            continue
        if key in completed:
            logging.info(f"Replacing changed PDF {key} in draft {draft_id}")
            rdm_delete_file(str(draft_id), key, client=client)
        todo.append(path)
    if not todo:
        logging.info(f"All PDFs already uploaded to draft {draft_id}, skipping upload")
        return
    result = rdm_start_upload(str(draft_id), client=client, body=[rdm.FileTransferItem(key=Path(p).name) for p in todo])
    if result.status_code not in (200, 201):
        raise RuntimeError(f"could not start file uploads for draft {draft_id}: HTTP {result.status_code}")
    for path in todo:
        key = Path(path).name
        with open(path, "rb") as f:
            content = rdm_upload_content(str(draft_id), key, client=client, body=rdm.File(payload=f))
        if content.status_code not in (200, 201):
            raise RuntimeError(f"content upload failed for {key}: HTTP {content.status_code}")
        commit = rdm_commit_upload(str(draft_id), key, client=client)
        if commit.status_code not in (200, 201, 204):
            raise RuntimeError(f"file commit failed for {key}: HTTP {commit.status_code}")


def _default_preview_key(entry):
    """File key of the German (primary-language) PDF in the draft's bucket.

    Mirrors _prepare_upload_paths: multilingual entries are renamed
    <stem>-<lang>.pdf, single-language entries keep the plain name. The
    record page previews exactly this file."""
    primary = entry.primary_lang or "de"
    if len(entry.upload_files) > 1:
        for lang, path in entry.upload_files.items():
            if lang == primary:
                return f"{Path(path).stem}-{lang}.pdf"
    for _lang, path in entry.upload_files.items():
        return f"{Path(path).stem}.pdf"
    return None


def _rdm_stage_or_publish(entry, metadata, workdir, token, sandbox, target, publish=False, verapdf=True):
    """Create or resume an RDM draft, patch PDFs with its DOI, upload files.

    Returns (record, doi). The record is a draft unless publish is requested."""
    client = _rdm_client(token, sandbox)
    module = "zenodo:sandbox" if sandbox else "zenodo"
    draft_id = pystow.get_config(module, entry.key)
    draft = None
    resumed = False
    if draft_id:
        logging.info(f"Found unfinished draft {draft_id} for key '{entry.key}', resuming.")
        try:
            data = _rdm_request(client, "GET", f"/api/records/{draft_id}/draft", allow_missing=True)
            draft = _rdm_record(data) if data is not None else None
            resumed = draft is not None
        except Exception as e:
            logging.warning(f"Could not fetch draft {draft_id} on {target}: {e}")
        if draft is None:
            logging.warning(f"Draft {draft_id} no longer exists on {target}, creating a new one.")
    if draft is None:
        body = rdm.CreateADraftRecordBody(access=_rdm_access(), files=rdm.Files(enabled=True), metadata=metadata)
        data = _rdm_request(client, "POST", "/api/records", body=body.model_dump(mode="json", by_alias=True, exclude_unset=True))
        draft = _rdm_record(data)
        if not draft.id:
            raise RuntimeError(f"creating a draft on {target} failed")
        pystow.write_config(module, entry.key, str(draft.id))
    elif resumed:
        body = rdm.UpdateDraftRecord(access=_rdm_access(), files=rdm.Files(enabled=True), metadata=metadata)
        data = _rdm_request(client, "PUT", f"/api/records/{draft.id}/draft", body=body.model_dump(mode="json", by_alias=True, exclude_unset=True))
        draft = _rdm_record(data)
    doi = _rdm_reserve_doi(client, draft, entry, target)
    _patch_entry_pdfs(entry, doi)
    if verapdf:
        _verapdf_validate(entry)
    paths = _prepare_upload_paths(entry, workdir)
    _rdm_upload_files(client, draft.id, paths)
    preview_key = _default_preview_key(entry)
    if preview_key:
        body = rdm.UpdateDraftRecord(
            access=_rdm_access(),
            files=rdm.Files(enabled=True, default_preview=preview_key),
            metadata=metadata,
        )
        _rdm_request(client, "PUT", f"/api/records/{draft.id}/draft", body=body.model_dump(mode="json", by_alias=True, exclude_unset=True))
        logging.info(f"Default preview set to {preview_key} for draft {draft.id}")
    logging.info(f"Uploaded files to draft {draft.id} on {target} ({'will publish' if publish else 'leaving it in draft'})...")
    if publish:
        record = _rdm_record(_rdm_request(client, "POST", f"/api/records/{draft.id}/draft/actions/publish"))
        return record, doi
    return draft, doi


def _rdm_new_version(entry, metadata, workdir, token, sandbox, target, publish=False, verapdf=True):
    """Create a new RDM version draft, update its metadata, upload files."""
    client = _rdm_client(token, sandbox)
    data = _rdm_request(client, "POST", f"/api/records/{entry.deposition_id}/versions")
    draft = _rdm_record(data)
    if not draft.id:
        raise RuntimeError(f"creating a new version on {target} failed")
    body = rdm.UpdateDraftRecord(access=_rdm_access(), files=rdm.Files(enabled=True), metadata=metadata)
    data = _rdm_request(client, "PUT", f"/api/records/{draft.id}/draft", body=body.model_dump(mode="json", by_alias=True, exclude_unset=True))
    draft = _rdm_record(data)
    doi = _rdm_reserve_doi(client, draft, entry, target)
    _patch_entry_pdfs(entry, doi)
    if verapdf:
        _verapdf_validate(entry)
    paths = _prepare_upload_paths(entry, workdir)
    _rdm_upload_files(client, draft.id, paths)
    preview_key = _default_preview_key(entry)
    if preview_key:
        body = rdm.UpdateDraftRecord(
            access=_rdm_access(),
            files=rdm.Files(enabled=True, default_preview=preview_key),
            metadata=metadata,
        )
        _rdm_request(client, "PUT", f"/api/records/{draft.id}/draft", body=body.model_dump(mode="json", by_alias=True, exclude_unset=True))
        logging.info(f"Default preview set to {preview_key} for draft {draft.id}")
    logging.info(f"Uploaded files to new version draft {draft.id} on {target} ({'will publish' if publish else 'leaving it in draft'})...")
    if publish:
        record = _rdm_record(_rdm_request(client, "POST", f"/api/records/{draft.id}/draft/actions/publish"))
        return record, doi
    return draft, doi

def zenodo_push(entry: ZenodoEntry, token, sandbox=True, dry_run=True, update=False, archive=True, publish=False, archive_window=ARCHIVE_MAX_AGE, verapdf=True):
    if not entry.upload_files or not entry.key or not entry.title:
        logging.warning(f"Missing required fields for entry '{entry.title}', skipping.")
        return True

    target = "Zenodo sandbox" if sandbox else "Zenodo production"

    if entry.deployed_at:
        archive_window = datetime.now(timezone.utc) - datetime.fromisoformat(entry.deployed_at)
        logging.info(f"Archive window for '{entry.title}': {archive_window} since deployed version {entry.deployed_at}")

    already_published = bool(entry.deposition_id or entry.doi)

    # A sandbox DOI (10.5072/...) can never be updated on production – start over there
    if already_published and not sandbox and entry.doi.startswith(SANDBOX_DOI_PREFIX):
        logging.warning(f"Entry '{entry.title}' has a Zenodo sandbox DOI ({entry.doi}) but target is {target}, treating it as unpublished and creating a new deposit.")
        entry.deposition_id = ""
        entry.doi = ""
        entry.changed = False
        already_published = False

    publication_date = _publication_date(entry, already_published)

    # Without --update the front matter never records the upload, so changes
    # found on existing posts are only reported, never persisted: compare the
    # entry against its Zenodo record and warn about every differing field.
    if already_published and entry.deposition_id and not update:
        try:
            diffs = _rdm_record_diff(entry, publication_date, token, sandbox)
            if diffs is None:
                logging.warning(f"Post '{entry.key}': Zenodo record {entry.deposition_id} not found, cannot compare metadata")
        except Exception as e:
            diffs = None
            logging.warning(f"Post '{entry.key}': could not fetch Zenodo record {entry.deposition_id}, cannot compare metadata: {e}")
        if diffs:
            for field, record_value, entry_value in diffs:
                logging.warning(f"Post '{entry.key}': {field} differs from Zenodo record {entry.doi}: record={_truncate(record_value)!r}, post={_truncate(entry_value)!r}")

    if dry_run:
        if already_published and not entry.changed:
            logging.info(f"[DRY RUN] '{entry.title}' already published and unchanged, would skip.")
        elif already_published:
            logging.info(f"[DRY RUN] Would create a new Zenodo version for '{entry.title}' (lastmod {entry.lastmod or 'unknown'}).")
        else:
            logging.info(f"[DRY RUN] Would reserve a DOI for '{entry.title}' on {target}, write it into the PDF metadata, then upload and {'publish' if publish else 'stage as a draft'}.")
        logging.info(f"[DRY RUN] Files to be uploaded: {list(entry.upload_files.values())}")
        if archive:
            ensure_archived(entry, dry_run=True, max_age=archive_window)
        return True

    if already_published and not entry.changed:
        logging.info(f"Entry '{entry.title}' already has a deposition ID or DOI and is unchanged, skipping upload.")
        return True

    if archive and not ensure_archived(entry, max_age=archive_window):
        logging.error(f"Archive.org gate failed for '{entry.title}', skipping Zenodo upload.")
        return False

    metadata = _rdm_metadata(entry, publication_date)
    logging.info(f"Related identifiers for '{entry.title}': {len(metadata.related_identifiers or [])}")

    with tempfile.TemporaryDirectory() as tmp:
        try:
            if already_published:
                logging.info(f"Entry '{entry.title}' changed since last upload (lastmod {entry.lastmod or 'unknown'}), creating new Zenodo version on {target}...")
                record, doi = _rdm_new_version(entry, metadata, tmp, token, sandbox, target, publish, verapdf)
            else:
                logging.info(f"Uploading '{entry.title}' to {target}...")
                record, doi = _rdm_stage_or_publish(entry, metadata, tmp, token, sandbox, target, publish, verapdf)
        except Exception as e:
            logging.error(f"Upload to {target} failed for {entry.posts}, not updating front matter: {e}")
            return False

    record_id = str(getattr(record, "id", "") or "")
    if record_id:
        host = "https://sandbox.zenodo.org" if sandbox else "https://zenodo.org"
        url_path = "records" if publish else "uploads"
        logging.info(f"{'Published' if publish else 'Staged draft'} on {target}: {host}/{url_path}/{record_id}")

    if already_published:
        zenodo_post_metadata = {
            "deposition_id": record_id or entry.deposition_id,
        }
    else:
        zenodo_post_metadata = {
            "doi": doi,
            "deposition_id": record_id,
        }
    if entry.lastmod:
        zenodo_post_metadata["lastmod"] = entry.lastmod

    updates = []
    for lang, post in entry.posts.items():
        zenodo = _get_zenodo_block(post, lang)
        post_metadata = {**zenodo, **zenodo_post_metadata}
        updates.append((lang, post, post_metadata))

    # Phase 3: write front matter; stop on the first failure and report state
    written, skipped = [], []
    for index, (lang, post, post_metadata) in enumerate(updates):
        if update:
            try:
                _set_zenodo_block(post, lang, post_metadata)
                written.append(lang)
            except Exception as e:
                remaining = [l for l, _, _ in updates[index + 1:]]
                logging.error(
                    f"Error while writing front matter of {post} (language '{lang}') after successful upload to {target}, "
                    f"not updating front matter: {e}. Written: {written or 'none'}, not written: {[lang] + remaining}"
                )
                return False

        logging.info(f"Success! DOI {post_metadata.get('doi', 'unchanged')} in {post} added.")

    return True

def check_hugo_posts(site_root, subdir, pattern, update=False, deployed_sha=None):
    conf = Config(site_root)
    if deployed_sha is None:
        meta = _deploy_metadata(str(site_root))
        deployed_sha = meta.sha if meta else None
    langs = conf.langs
    logging.info(f"Site languages: {langs}, default: {conf.defaultLanguage}")
    content = Content(os.path.join(site_root, Content.DEFAULT_CONTENT_DIR), sub_path=subdir, config=conf, sections=False)
    entries = []
    base_url = conf.baseURL()
    content_root = os.path.join(site_root, conf.publishDir())
    post_root = os.path.join(site_root, conf.contentDir(), subdir)

    try:
        repo = git.Repo(site_root)
    except (git.InvalidGitRepositoryError, git.NoSuchPathError):
        repo = None
        logging.warning(f"No git repository found at {site_root}, skipping committed-state checks")

    post_files = {}
    for post in content:
        if post.draft:
            logging.info(f"Skipping draft post: {post.path}")
            continue
        upload = {}
        entry = prepare_entry(conf)
        entry_lastmods = {}
        titles = {}
        descriptions = {}
        stored_lastmod = None
        if not post.path or not post.getURL():
            logging.warning(f"Post {post} has no path or URL, skipping.")
            continue
        relative = post.path.relative_to(site_root)
        logging.info(f"Processig post: {post.path} | Output Dirs: {post.getOutputDirs()} | URL: {post.getURL()}")
        if not str(relative) in post_files:
            post_files[str(relative)] = {}
        post_files[str(relative)]["URL"] = post.getURL()

        for lang, search_path in post.getOutputDirs().items():
            search_path = os.path.join(site_root, search_path)
            logging.info(f"Checking for files in {search_path} for language '{lang}'")
            # Try article.pdf first, then the slug-named PDF (<slug>.pdf);
            # the first existing file wins for this language.
            slug = Path(str(post.path)).name
            found_file = None
            for candidate in dict.fromkeys(["article.pdf", f"{slug}.pdf"]):
                candidate_path = Path(search_path) / candidate
                if candidate_path.is_file():
                    found_file = candidate_path
                    break
            if found_file is None:
                files = list(Path(search_path).rglob(pattern))
                if files:
                    found_file = files[-1]
                    logging.info(f"Using fallback file '{found_file}' for language '{lang}'")
                if found_file:
                    entry.upload_files[lang] = str(found_file)
                    entry.posts[lang] = post
                    logging.info(f"Using PDF candidate file '{found_file}' for language '{lang}'")
            else:
                entry.upload_files[lang] = str(found_file)
                entry.posts[lang] = post
                logging.info(f"Using PDF candidate file '{found_file}' for language '{lang}'")
            post_relative_path = Path(post.getFile(lang)).relative_to(post_root)
            url_path = f"{subdir.strip('/')}/{os.path.dirname(post_relative_path)}".strip("/")
            if lang == conf.defaultLanguage:
                full_url = f"{base_url.rstrip('/')}/{url_path}".rstrip("/") + "/"
                entry.primary_url = full_url
                entry.primary_lang = lang
                date_dt = _parse_lastmod(post.getMetadata(lang).get("date"), post.getFile(lang))
                if date_dt:
                    entry.date = date_dt.date().isoformat()
            else:
                full_url = f"{base_url.rstrip('/')}/{lang}/{url_path}".rstrip("/") + "/"
            entry.urls[lang] = full_url

            keywords = _tag_keywords(post, conf, 'en')
            keywords = list(set(keywords) - set(IGNORE_KEYWORDS))
            description = post.getMetadata(lang).get("description", "")
            if "cite" in post.getMetadata(lang):
                logging.info("Post is set to be citeable")
            title = post.getMetadata(lang).get("title", "")
            zenodo = _get_zenodo_block(post, lang)
            entry_lastmods[lang] = _parse_lastmod(post.getMetadata(lang).get("lastmod"), post.getFile(lang))
            if "lastmod" in zenodo:
                stored_lastmod = _parse_lastmod(zenodo["lastmod"], post.getFile(lang))
            if "publish" in zenodo and zenodo["publish"] is True:
                upload[lang] = True
            else:
                upload[lang] = False
            if "description" in zenodo:
                description = zenodo["description"]
            if "keywords" in zenodo:
                keywords = zenodo["keywords"]
            if "doi" in zenodo:
                entry.doi = zenodo["doi"]
            if "deposition_id" in zenodo:
                entry.deposition_id = zenodo["deposition_id"]

            titles[lang] = title
            descriptions[lang] = description
            entry.keywords.extend(keywords)
            if entry.description != "" and description != "":
                entry.description = f"{entry.description}\n\n---\n\n{description}"
            elif description != "":
                entry.description = description

            if entry.title != "" and title != "":
                entry.title = f"{entry.title} / {title}"
            elif title != "":
                entry.title = title
        entry.titles = titles
        if not all(upload.get(lang) is True for lang in conf.langs):
            logging.warning(f"Post {post.path} with pattern '{pattern}' not marked for upload in all languages, skipping!")
            continue

        for lang, description in descriptions.items():
            if not description:
                logging.warning(f"Post {post.path} has no description for language '{lang}'")

        # Wikidata entities for the record's subjects: the post's own
        # params.wikidata plus the entities of the post's tag pages
        # (content/tags/<tag> carries params.wikidata and the human-readable
        # label in its title — those keep the site's own labels). Post-level
        # entities without a tag page have no local label; their labels are
        # fetched from Wikidata (in-memory cache, rate-limited, QID fallback).
        seen_qids = {qid for qid, _, _ in entry.wikidata}
        meta_default = post.getMetadata(conf.defaultLanguage) or {}
        post_params = meta_default.get("params") or {}
        wiki_urls = meta_default.get("wikidata") or post_params.get("wikidata") or []
        if isinstance(wiki_urls, str):
            wiki_urls = [wiki_urls]
        elif isinstance(wiki_urls, dict):
            wiki_urls = list(wiki_urls.keys())
        for url in wiki_urls:
            qid = str(url).rstrip("/").rsplit("/", 1)[-1]
            if not (qid.startswith("Q") and qid[1:].isdigit()) or qid in seen_qids:
                continue
            label, keep = _wikidata_entity(qid)
            if not keep:
                continue
            entry.wikidata.append((qid, str(url).rstrip("/"), label))
            seen_qids.add(qid)
        for tag in post.getTags(conf.defaultLanguage) or []:
            tag_dir = Path(conf.contentDir()) / "tags" / tag
            if not tag_dir.is_dir():
                logging.warning(f"Tag page for '{tag}' not found for '{post.path}', skipping its Wikidata entities")
                continue
            label = tag
            tag_urls = []
            for lang_file, lang in (("_index.en.md", "en"), ("_index.md", conf.defaultLanguage)):
                page_file = tag_dir / lang_file
                if not page_file.is_file():
                    continue
                try:
                    tag_post = Post({lang: str(page_file)}, config=conf)
                    tag_metadata = tag_post.getMetadata(lang) or {}
                except Exception as exc:
                    logging.warning(f"Could not read tag page '{page_file}': {exc}")
                    continue
                label = tag_metadata.get("title") or label
                tag_urls = tag_metadata.get("params", {}).get("wikidata") or []
                if isinstance(tag_urls, str):
                    tag_urls = [tag_urls]
                elif isinstance(tag_urls, dict):
                    tag_urls = list(tag_urls.keys())
                break
            for url in tag_urls:
                qid = str(url).rstrip("/").rsplit("/", 1)[-1]
                if not (qid.startswith("Q") and qid[1:].isdigit()):
                    logging.warning(f"Ignoring non-Wikidata URL '{url}' on tag page '{tag}'")
                    continue
                if qid in seen_qids:
                    continue
                # Tag entities keep the site's own label (the tag page title);
                # the entity fetch only drives the living-person filter.
                _, keep = _wikidata_entity(qid)
                if not keep:
                    continue
                entry.wikidata.append((qid, str(url).rstrip("/"), label))
                seen_qids.add(qid)

        if repo is not None:
            committed, reason = check_post_committed(repo, post)
            if not committed:
                logging.error(f"Post {post.path} has uncommitted content: {reason}, aborting run")
                sys.exit(1)

        if not _is_deployed_version(repo, post, deployed_sha):
            logging.warning(f"Post {post.path} is not the successfully deployed version (deployed {deployed_sha or 'unknown'}), skipping Zenodo upload")
            continue

        deployed_at = _deployed_version_date(repo, post, deployed_sha)
        if deployed_at is None:
            logging.warning(f"Post {post.path} has no deployed version date, skipping Zenodo upload")
            continue
        entry.deployed_at = deployed_at.isoformat()
        logging.info(f"Deployed version of {post.path} committed at {entry.deployed_at}")

        for field, values in (("title", titles), ("description", descriptions)):
            present = [value for value in values.values() if value]
            if len(present) > 1 and len(set(present)) == 1:
                logging.error(f"Post {post.path} has an identical {field} in all languages: {present[0]}")
                sys.exit(1)

        # Fail on divergent lastmod dates between the language versions
        present_lastmods = {lang: dt for lang, dt in entry_lastmods.items() if dt is not None}
        if present_lastmods:
            if len(present_lastmods) != len(entry_lastmods) or len(set(present_lastmods.values())) > 1:
                details = ", ".join(
                    f"{lang}: {dt.isoformat() if dt is not None else 'missing'}" for lang, dt in entry_lastmods.items()
                )
                logging.error(f"Divergent lastmod dates for post {post.path}: {details}")
                sys.exit(1)
            lastmod_dt = max(present_lastmods.values())
            entry.lastmods = {lang: dt.isoformat() for lang, dt in entry_lastmods.items() if dt is not None}
            entry.lastmod = lastmod_dt.isoformat()
            if entry.deposition_id or entry.doi:
                if stored_lastmod is None:
                    logging.warning(
                        f"Post {post.path} is published but has no zenodo.lastmod recorded, cannot detect changes, will not create new versions"
                    )
                elif lastmod_dt > stored_lastmod:
                    entry.changed = True
                    message = f"Post {post.path} changed since last upload: lastmod {lastmod_dt.isoformat()} > zenodo.lastmod {stored_lastmod.isoformat()}"
                    if update:
                        logging.info(message)
                    else:
                        logging.warning(f"{message} (--update not enabled, front matter will not be updated)")

        if not entry.key:
            entry.key = str(relative.with_suffix(""))
            logging.info(f"Using post path as Zenodo key: {entry.key}")

        entry.keywords = list(set(entry.keywords))
        logging.info(f"Entry for {post.path} - {entry.to_json()}")
        entries.append(entry)

    return entries

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Push Hugo posts to Zenodo.")
    parser.add_argument("--basedir", "-b", default=".", help="The base directory of the Hugo project.")
    parser.add_argument("--sub", default="post", help="Subdirectory inside publishDir to scan")
    parser.add_argument("--pattern", default="article.pdf", help="File pattern to search")
    parser.add_argument("--limit", type=int, default=0, help="Process at most N posts (0 = all)")
    parser.add_argument("--dry-run", "-n", action="store_true", help="Perform a dry run without uploading or changing files.")
    parser.add_argument("--token", help="Zenodo API Token")
    parser.add_argument("--production", "-p", action="store_false", dest="sandbox", default=True, help="Upload to production Zenodo instead of the sandbox")
    parser.add_argument("--update", "-u", action=argparse.BooleanOptionalAction, default=None, help="Write the returned doi and deposition_id back into the post front matter (default: on for production, off for sandbox; --no-update disables)")
    parser.add_argument("--publish", action="store_true", default=False, help="Publish the staged Zenodo deposits (default: leave them as drafts)")
    parser.add_argument("--no-archive", dest="archive", action="store_false", default=True, help="Skip the archive.org freshness check before uploading")
    parser.add_argument("--no-verapdf", dest="verapdf", action="store_false", default=True, help="Skip the mandatory veraPDF conformance check before uploading")
    parser.add_argument("--debug", "-d", action="store_true", help="Enable debug logging")
    args = parser.parse_args()

    if args.debug:
        logging.basicConfig(level=logging.DEBUG)

    if args.update is None:
        args.update = not args.sandbox
        if args.update:
            logging.info("Production mode: front matter updates enabled by default (--no-update to disable)")

    site_root = Path(args.basedir).resolve()
    logging.info(f"Trying to load config from {site_root} and process posts in subdir '{args.sub}' with pattern '{args.pattern}'")
    logging.info(f"Target: {'Zenodo sandbox' if args.sandbox else 'Zenodo production'}")
    token = args.token
    if token is None:
        token = _load_env_token(args.sandbox)
        if token:
            logging.info("Using Zenodo token from environment or local .env file")
        elif not args.dry_run:
            var = "ZENODO_SANDBOX_ACCESS_TOKEN" if args.sandbox else "ZENODO_ACCESS_TOKEN"
            logging.error(f"No Zenodo API token found. Pass --token or set {var} in the environment or a local .env file.")
            sys.exit(1)
    deploy = _deploy_metadata(str(site_root))
    archive_window = deploy.window if deploy else ARCHIVE_MAX_AGE
    logging.info(f"Archive freshness window: {archive_window}")
    posts = check_hugo_posts(site_root, args.sub, args.pattern, args.update, deployed_sha=deploy.sha if deploy else None)
    if args.limit > 0:
        posts = posts[:args.limit]
    failed = False
    for entry in posts:
        try:
            if not zenodo_push(entry, token=token, sandbox=args.sandbox, dry_run=args.dry_run, update=args.update, archive=args.archive, publish=args.publish, archive_window=archive_window, verapdf=args.verapdf):
                failed = True
        except ArchiveNotFoundError as e:
            logging.error(f"{e}, aborting run")
            sys.exit(1)
    if failed:
        sys.exit(1)
