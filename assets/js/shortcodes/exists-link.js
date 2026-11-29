/*
 * exists-link shortcode runtime.
 *
 * The shortcode (layouts/_shortcodes/exists-link.html) emits placeholder
 * spans for urls that are not guaranteed to exist at build time. This script
 * HEAD-checks every url in the browser and replaces the placeholder with a
 * real link only when the server answers with a success status. Anything
 * else — an error status, a network failure, a cross-origin host without
 * CORS headers — removes the placeholder and stays quiet except for a
 * console warning.
 *
 * Loaded as a module, so the DOM is already parsed when it runs; the
 * readyState guard keeps it safe if that ever changes.
 */

(function () {
  "use strict";

  function renderLink(placeholder, wonUrl) {
    var url = wonUrl || placeholder.getAttribute("data-exists-link-url");
    var label = placeholder.getAttribute("data-exists-link-label");
    if (!url) {
      placeholder.remove();
      return;
    }
    var link = document.createElement("a");
    link.href = url;
    link.className = "exists-link";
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

  function candidateUrls(placeholder) {
    try {
      var raw = placeholder.getAttribute("data-exists-link-urls");
      if (raw) {
        // Template emits URL-safe JSON (percent-encoded quotes/brackets);
        // normalize opaque % encodings and then parse.
        var parsed = JSON.parse(decodeURIComponent(raw));
        if (Array.isArray(parsed)) {
          return parsed.filter(Boolean).map(function (u) {
            return decodeURIComponent(u);
          });
        }
      }
    } catch (err) {
      /* invalid JSON — fall through to the single-url attribute */
    }
    var single = placeholder.getAttribute("data-exists-link-url");
    return single ? [decodeURIComponent(single)] : [];
  }

  function check(placeholder) {
    var urls = candidateUrls(placeholder);
    if (!urls.length) {
      placeholder.remove();
      return;
    }
    var index = 0;
    function tryNext() {
      var url = urls[index];
      fetch(url, { method: "HEAD" })
        .then(function (response) {
          if (response.ok) {
            renderLink(placeholder, url);
          } else {
            console.warn("[exists-link] " + response.status + " — trying next: " + url);
            advance();
          }
        })
        .catch(function (err) {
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

  function run() {
    var placeholders = document.querySelectorAll("[data-exists-link-url]");
    Array.prototype.forEach.call(placeholders, check);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", run);
  } else {
    run();
  }
})();
