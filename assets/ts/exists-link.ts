/*
 * exists-link runtime.
 *
 * The template (layouts/_partials/shortcodes/exists-link.html, used by the
 * exists-link shortcode and the pdf-download-link partial) emits placeholder
 * spans for urls that are not guaranteed to exist at build time. This script
 * HEAD-checks every url in the browser and replaces the placeholder with a
 * real link only when the server answers with a success status. Anything
 * else — an error status, a network failure, a cross-origin host without
 * CORS headers — removes the placeholder and stays quiet except for a
 * console warning.
 *
 * Bundled into main.ts, so it runs on every page. The readyState guard keeps
 * it safe if it is ever loaded while the document is still parsing.
 */

function renderLink(placeholder: HTMLElement, wonUrl?: string) {
  const url = wonUrl || placeholder.getAttribute("data-exists-link-url");
  const label = placeholder.getAttribute("data-exists-link-label");
  if (!url) {
    placeholder.remove();
    return;
  }
  const link = document.createElement("a");
  link.href = url;
  link.className = placeholder.className || "exists-link";
  link.textContent = label || url;
  try {
    if (new URL(url, window.location.href).origin !== window.location.origin) {
      link.target = "_blank";
    }
  } catch (err) {
    /* invalid url — leave the link without target */
  }
  placeholder.replaceWith(link);
}

function candidateUrls(placeholder: HTMLElement): string[] {
  try {
    const raw = placeholder.getAttribute("data-exists-link-urls");
    if (raw) {
      // Template emits URL-safe JSON (percent-encoded quotes/brackets);
      // normalize opaque % encodings and then parse.
      const parsed = JSON.parse(decodeURIComponent(raw));
      if (Array.isArray(parsed)) {
        return parsed.filter(Boolean).map((u) => decodeURIComponent(String(u)));
      }
    }
  } catch (err) {
    /* invalid JSON — fall through to the single-url attribute */
  }
  const single = placeholder.getAttribute("data-exists-link-url");
  return single ? [decodeURIComponent(single)] : [];
}

function check(placeholder: HTMLElement) {
  const urls = candidateUrls(placeholder);
  if (!urls.length) {
    placeholder.remove();
    return;
  }
  let index = 0;
  function tryNext() {
    const url = urls[index];
    fetch(url, { method: "HEAD" })
      .then((response) => {
        if (response.ok) {
          renderLink(placeholder, url);
        } else {
          console.warn("[exists-link] " + response.status + " — trying next: " + url);
          advance();
        }
      })
      .catch((err) => {
        console.warn("[exists-link] unreachable: " + url, err);
        advance();
      });
  }
  function advance() {
    index += 1;
    if (index < urls.length) {
      tryNext();
    } else {
      console.warn("[exists-link] no candidate exists, removing: " + urls.join(", "));
      placeholder.remove();
    }
  }
  tryNext();
}

export function initExistsLinks() {
  const placeholders = document.querySelectorAll<HTMLElement>("[data-exists-link-url]");
  placeholders.forEach((placeholder) => check(placeholder));
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", () => initExistsLinks());
} else {
  initExistsLinks();
}
