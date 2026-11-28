"""Owner A: the tracking page an emergency contact opens from a shared link.

Served by the backend at ``GET /t/{token}`` so a contact needs no app or
account. The page itself holds no data: it reads the token from its own URL and
polls ``GET /track/{token}`` every 5 seconds. Read-only, no cookies, no
referrer, not indexed, and it stops showing anything once the share ends.

Its text lives in the shared locale files like the rest of the product, so a
missing translation fails the tests. Sinhala and Tamil still need fluent review.
"""

import json
import secrets

from app.core.i18n import t

LANGUAGES = ("en", "si", "ta")

LEAFLET = "https://unpkg.com/leaflet@1.9.4/dist"
LEAFLET_JS_SRI = "sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo="
LEAFLET_CSS_SRI = "sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY="

# The page's own names for the shared-locale strings ("tracking_<name>").
KEYS = {"title": "title", "loading": "loading", "unavailable": "unavailable", "noFix": "no_fix",
        "accuracy": "accuracy", "caveat": "caveat", "onTheWay": "on_the_way", "arrived": "arrived",
        "updated": "updated", "expires": "expires", "confirmed": "confirmed", "call": "call", "stale": "stale"}
# No new position for this long is said out loud to the contact.
STALE_AFTER_SECONDS = 120


def strings(languages: tuple[str, ...] = LANGUAGES) -> dict[str, dict[str, str]]:
    """The page text per language, read from the shared locale files."""
    return {lang: {name: t(f"tracking_{key}", lang) for name, key in KEYS.items()} for lang in languages}


_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<meta name="referrer" content="no-referrer">
<title>SafeStep</title>
<link rel="stylesheet" href="__LEAFLET__/leaflet.css" integrity="__CSS_SRI__" crossorigin="anonymous">
<style>
  :root { --navy:#133148; --coral:#E9736B; --mint:#D5EAE3; --muted:#4A5C6C; --bg:#FEFCF7; }
  * { box-sizing:border-box; }
  body { margin:0; font-family:system-ui,-apple-system,"Noto Sans Sinhala","Noto Sans Tamil",sans-serif;
         background:var(--bg); color:var(--navy); }
  main { max-width:56rem; margin:0 auto; padding:16px; display:flex; flex-direction:column; gap:12px; }
  h1 { margin:0; font-size:1.5rem; }
  .row { display:flex; flex-wrap:wrap; gap:8px; }
  .pill { border-radius:999px; padding:6px 14px; font-weight:600; font-size:.9rem; background:var(--mint); }
  .pill.live { background:var(--navy); color:#fff; }
  #map { height:min(60vh,30rem); border-radius:12px; border:1px solid #DCD8CB; }
  p { margin:0; color:var(--muted); }
  .error { color:#9E2A2B; font-weight:600; }
  [hidden] { display:none !important; }
</style>
</head>
<body>
<main>
  <h1 id="title"></h1>
  <p id="status" role="status" aria-live="polite"></p>
  <div class="row" id="pills" hidden><span class="pill" id="dest"></span><span class="pill live" id="state"></span></div>
  <div id="map" hidden></div>
  <p id="warning" class="error" role="alert" hidden></p>
  <p id="fix"></p>
  <p id="times"></p>
  <p id="caveat"></p>
</main>
<script src="__LEAFLET__/leaflet.js" integrity="__JS_SRI__" crossorigin="anonymous"></script>
<script nonce="__NONCE__">
(function () {
  var ALL = __STRINGS__;
  var lang = (navigator.languages || [navigator.language || "en"]).map(function (l) { return l.slice(0, 2); })
    .find(function (l) { return ALL[l]; }) || "en";
  var S = ALL[lang];
  document.documentElement.lang = lang;
  var $ = function (id) { return document.getElementById(id); };
  $("title").textContent = S.title; $("status").textContent = S.loading; $("caveat").textContent = S.caveat;
  var token = location.pathname.split("/").filter(Boolean).pop() || "";
  var api = new URL("../track/" + encodeURIComponent(token), location.href);
  var map, line, dot, ring, pin, framed = false, timer;
  var time = function (iso) { return new Date(iso).toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" }); };
  var ll = function (c) { return [c.lat, c.lng]; };

  function gone() {
    clearInterval(timer);
    $("status").textContent = S.unavailable; $("status").className = "error";
    ["pills", "map", "warning"].forEach(function (id) { $(id).hidden = true; });
    $("fix").textContent = ""; $("times").textContent = "";
  }

  function draw(j) {
    $("status").textContent = ""; $("pills").hidden = false; $("map").hidden = false;
    $("dest").textContent = j.destination_label || "\\u2691";
    $("state").textContent = { arrived: S.arrived, confirmed: S.confirmed }[j.status] || S.onTheWay;
    var quiet = j.updated_at ? Math.floor((Date.now() - new Date(j.updated_at).getTime()) / 1000) : 0;
    var warning = j.status === "confirmed" ? "" : j.call_suggested ? S.call
      : quiet >= __STALE__ ? S.stale.replace("{m}", Math.floor(quiet / 60)) : "";
    $("warning").textContent = warning; $("warning").hidden = !warning;
    if (!map) {
      map = L.map("map", { attributionControl: true });
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19,
        attribution: "&copy; OpenStreetMap contributors" }).addTo(map);
      L.polyline(j.geometry.map(ll), { color: "#fff", weight: 10, opacity: .9 }).addTo(map);
      line = L.polyline(j.geometry.map(ll), { color: "#133148", weight: 6 }).addTo(map);
      pin = L.circleMarker(ll(j.destination), { radius: 9, color: "#133148", weight: 3, fillColor: "#E9736B",
        fillOpacity: 1 }).addTo(map);
    }
    if (j.status === "confirmed") {
      if (dot) { map.removeLayer(dot); map.removeLayer(ring); dot = ring = null; }
      $("fix").textContent = "";
      if (!framed) { map.fitBounds(line.getBounds(), { padding: [24, 24] }); framed = true; }
    } else if (j.position) {
      var p = ll(j.position);
      if (!dot) {
        ring = L.circle(p, { radius: j.accuracy_m || 0, color: "#133148", weight: 1, opacity: .4, fillOpacity: .12 }).addTo(map);
        dot = L.circleMarker(p, { radius: 9, color: "#fff", weight: 4, fillColor: "#133148", fillOpacity: 1 }).addTo(map);
      } else { dot.setLatLng(p); ring.setLatLng(p).setRadius(j.accuracy_m || 0); }
      $("fix").textContent = j.accuracy_m ? S.accuracy.replace("{m}", Math.round(j.accuracy_m)) : "";
      if (!framed) { map.fitBounds(line.getBounds().extend(p), { padding: [24, 24] }); framed = true; }
      else { map.panTo(p, { animate: true }); }
    } else {
      $("fix").textContent = S.noFix;
      if (!framed) { map.fitBounds(line.getBounds(), { padding: [24, 24] }); framed = true; }
    }
    $("times").textContent = [j.updated_at ? S.updated.replace("{t}", time(j.updated_at)) : "",
      S.expires.replace("{t}", time(j.expires_at))].filter(Boolean).join(" \\u00b7 ");
  }

  function poll() {
    fetch(api, { cache: "no-store", credentials: "omit", referrerPolicy: "no-referrer" })
      .then(function (r) { if (!r.ok) { throw new Error(String(r.status)); } return r.json(); })
      .then(draw)
      .catch(function (e) { if (e.message === "404") { gone(); } });
  }
  poll(); timer = setInterval(poll, 5000);
})();
</script>
</body>
</html>
"""


def render() -> tuple[str, str]:
    """Return (html, csp). A fresh nonce per response; no token is embedded server side."""
    nonce = secrets.token_urlsafe(16)
    html = (_TEMPLATE.replace("__NONCE__", nonce).replace("__LEAFLET__", LEAFLET)
            .replace("__JS_SRI__", LEAFLET_JS_SRI).replace("__CSS_SRI__", LEAFLET_CSS_SRI)
            .replace("__STRINGS__", json.dumps(strings(), ensure_ascii=False))
            .replace("__STALE__", str(STALE_AFTER_SECONDS)))
    csp = ("default-src 'none'; "
           # Leaflet positions tiles with inline styles, so styles allow inline;
           # scripts stay nonce-only.
           f"script-src 'nonce-{nonce}' https://unpkg.com; style-src 'unsafe-inline' https://unpkg.com; "
           "img-src https://tile.openstreetmap.org data:; connect-src 'self'; "
           "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
    return html, csp
