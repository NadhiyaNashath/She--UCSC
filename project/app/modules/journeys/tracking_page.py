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
        "updated": "updated", "expires": "expires", "confirmed": "confirmed", "call": "call", "overdue": "overdue", "stale": "stale",
        "live": "live", "to": "to", "left": "left", "recenter": "recenter", "progress": "progress"}
# No new position for this long is said out loud to the contact.
STALE_AFTER_SECONDS = 120


def strings(languages: tuple[str, ...] = LANGUAGES) -> dict[str, dict[str, str]]:
    """The page text per language, read from the shared locale files."""
    return {lang: {name: t(f"tracking_{key}", lang) for name, key in KEYS.items()} for lang in languages}


_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="robots" content="noindex, nofollow">
<meta name="referrer" content="no-referrer">
<title>SafeStep</title>
<link rel="stylesheet" href="__LEAFLET__/leaflet.css" integrity="__CSS_SRI__" crossorigin="anonymous">
<style>
  :root { --navy:#133148; --coral:#E9736B; --coral-soft:#FBE7E4; --mint:#8DC3B2; --mint-soft:#EAF4F0;
          --muted:#4A5C6C; --bg:#FEFCF7; }
  * { box-sizing:border-box; }
  html, body { height:100%; }
  body { margin:0; font-family:system-ui,-apple-system,"Noto Sans Sinhala","Noto Sans Tamil",sans-serif;
         background:var(--bg); color:var(--navy); }
  /* The map fills the screen; what matters sits on a card at its foot. */
  main { height:100vh; height:100dvh; display:flex; flex-direction:column; max-width:40rem; margin:0 auto; }
  .stage { position:relative; flex:1; min-height:14rem; }
  #map { position:absolute; inset:0; }
  .badge { position:absolute; z-index:500; top:12px; left:12px; display:flex; align-items:center; gap:8px;
           padding:8px 14px; border-radius:999px; background:#fff; font-weight:700; font-size:.9rem;
           box-shadow:0 4px 14px rgba(19,49,72,.18); }
  .badge i { width:10px; height:10px; border-radius:50%; background:var(--coral); animation:beat 1.6s ease-out infinite; }
  #recenter { position:absolute; z-index:500; right:12px; bottom:36px; border:0; cursor:pointer; padding:10px 16px;
              border-radius:999px; background:#fff; color:var(--navy); font:inherit; font-weight:600; font-size:.9rem;
              box-shadow:0 4px 14px rgba(19,49,72,.18); }
  .card { position:relative; z-index:600; margin-top:-20px; border-radius:24px 24px 0 0; background:#fff;
          padding:18px 18px calc(16px + env(safe-area-inset-bottom)); display:flex; flex-direction:column; gap:12px;
          box-shadow:0 -6px 22px rgba(19,49,72,.14); }
  .hero { display:flex; flex-direction:column; gap:10px; padding:14px; border-radius:18px; background:var(--mint-soft); }
  .hero.waiting { background:var(--coral-soft); }
  h1 { margin:0; font-size:.8rem; letter-spacing:.08em; text-transform:uppercase; color:var(--muted); }
  #state { margin:0; font-family:Georgia,"Noto Sans Sinhala","Noto Sans Tamil",serif; font-size:1.5rem;
           font-weight:700; line-height:1.25; }
  #dest { margin:0; font-weight:600; }
  /* The journey as a little road: travelled in mint, the traveller moving to the pin. */
  .road { position:relative; height:28px; margin-right:26px; }
  .road .lane { position:absolute; left:0; right:0; top:10px; height:8px; border-radius:4px; overflow:hidden;
                background-color:var(--navy); background-repeat:no-repeat; background-position:0 3px; background-size:100% 2px;
                background-image:repeating-linear-gradient(90deg, transparent 0 10px, rgba(255,255,255,.75) 10px 18px, transparent 18px 26px); }
  .road .done { position:absolute; left:0; top:0; bottom:0; width:0; background:var(--mint); transition:width .8s ease; }
  .road .me { position:absolute; top:2px; left:0; width:24px; height:24px; border-radius:50%; background:var(--coral);
              border:3px solid #fff; box-shadow:0 2px 6px rgba(19,49,72,.3); transition:left .8s ease, transform .8s ease; }
  .road .end { position:absolute; right:-24px; top:2px; width:18px; height:18px; border-radius:50% 50% 50% 0;
               transform:rotate(-45deg); background:var(--coral); }
  .road .end::after { content:""; position:absolute; inset:5px; border-radius:50%; background:#fff; }
  #left { margin:0; font-weight:700; }
  #warning { margin:0; padding:12px 14px; border-radius:14px; background:var(--coral-soft); color:#7A1F20; font-weight:600; }
  p.small { margin:0; color:var(--muted); font-size:.85rem; line-height:1.45; }
  .error { color:#9E2A2B; font-weight:600; }
  /* The traveller on the map, with a ring that pulses while positions arrive. */
  .here { position:relative; }
  .here b { position:absolute; inset:0; border-radius:50%; background:var(--coral); border:4px solid #fff;
            box-shadow:0 2px 8px rgba(19,49,72,.35); }
  .here s { position:absolute; inset:0; border-radius:50%; background:var(--coral); animation:ripple 1.8s ease-out infinite; }
  .here.old b { background:var(--muted); }
  .here.old s { display:none; }
  .flag b { position:absolute; inset:0; border-radius:50% 50% 50% 0; transform:rotate(-45deg); background:var(--navy);
            border:3px solid #fff; box-shadow:0 2px 8px rgba(19,49,72,.35); }
  @keyframes ripple { from { transform:scale(1); opacity:.55; } to { transform:scale(3); opacity:0; } }
  @keyframes beat { 0%,100% { opacity:1; } 50% { opacity:.35; } }
  @media (prefers-reduced-motion: reduce) { * { animation:none !important; transition:none !important; } }
  [hidden] { display:none !important; }
</style>
</head>
<body>
<main>
  <div class="stage" id="stage" hidden>
    <div id="map"></div>
    <div class="badge" id="badge" hidden><i></i><span id="badgeText"></span></div>
    <button type="button" id="recenter" hidden></button>
  </div>
  <div class="card">
    <h1 id="title"></h1>
    <p id="status" role="status" aria-live="polite"></p>
    <div class="hero" id="hero" hidden>
      <p id="state" aria-live="polite"></p>
      <p id="dest"></p>
      <div class="road" id="road" role="progressbar" aria-valuemin="0" aria-valuemax="100">
        <div class="lane"><div class="done" id="done"></div></div>
        <div class="me" id="me"></div><div class="end"></div>
      </div>
      <p id="left" hidden></p>
    </div>
    <p id="warning" role="alert" hidden></p>
    <p class="small" id="fix"></p>
    <p class="small" id="times"></p>
    <p class="small" id="caveat"></p>
  </div>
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
  $("badgeText").textContent = S.live; $("recenter").textContent = S.recenter;
  $("road").setAttribute("aria-label", S.progress);
  var token = location.pathname.split("/").filter(Boolean).pop() || "";
  var api = new URL("../track/" + encodeURIComponent(token), location.href);
  var map, line, done, dot, ring, here, framed = false, timer;
  var time = function (iso) { return new Date(iso).toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" }); };
  var ll = function (c) { return [c.lat, c.lng]; };
  var icon = function (name, size) {
    return L.divIcon({ className: name, html: "<s></s><b></b>", iconSize: [size, size],
      iconAnchor: [size / 2, name === "flag" ? size : size / 2] });
  };

  // How far along the planned route they are: 0 to 1, with the line travelled so far. The closest
  // place is usually partway along a stretch, so a long straight road fills in steadily.
  function along(route, at) {
    var scale = Math.cos(at.lat * Math.PI / 180);
    var gap = function (a, b) { var x = (b.lng - a.lng) * scale, y = b.lat - a.lat; return Math.sqrt(x * x + y * y); };
    var total = 0, upTo = 0, best = Infinity, index = 0, here = route[0];
    for (var i = 0; i < route.length - 1; i++) {
      var a = route[i], b = route[i + 1], length = gap(a, b);
      var dx = (b.lng - a.lng) * scale, dy = b.lat - a.lat;
      var t = length ? Math.min(1, Math.max(0, ((at.lng - a.lng) * scale * dx + (at.lat - a.lat) * dy) / (length * length))) : 0;
      var near = { lat: a.lat + t * (b.lat - a.lat), lng: a.lng + t * (b.lng - a.lng) };
      var away = gap(at, near);
      if (away < best) { best = away; index = i; here = near; upTo = total + t * length; }
      total += length;
    }
    return { share: total ? upTo / total : 0, line: route.slice(0, index + 1).concat([here]) };
  }

  function gone() {
    clearInterval(timer);
    $("status").textContent = S.unavailable; $("status").className = "error";
    ["stage", "hero", "warning", "badge", "recenter"].forEach(function (id) { $(id).hidden = true; });
    $("fix").textContent = ""; $("times").textContent = "";
  }

  function frame(j) {
    var bounds = line.getBounds();
    if (j.position && j.status !== "confirmed") { bounds.extend(ll(j.position)); }
    map.fitBounds(bounds, { padding: [40, 40] });
  }

  function draw(j) {
    $("status").textContent = ""; $("stage").hidden = false; $("hero").hidden = false;
    var confirmed = j.status === "confirmed";
    var quiet = j.updated_at ? Math.floor((Date.now() - new Date(j.updated_at).getTime()) / 1000) : 0;
    var stale = !confirmed && quiet >= __STALE__;
    var warning = confirmed ? "" : j.overdue ? S.overdue : j.call_suggested ? S.call
      : stale ? S.stale.replace("{m}", Math.floor(quiet / 60)) : "";
    $("warning").textContent = warning; $("warning").hidden = !warning;
    $("state").textContent = { arrived: S.arrived, confirmed: S.confirmed }[j.status] || S.onTheWay;
    $("hero").className = warning ? "hero waiting" : "hero";
    $("dest").textContent = j.destination_label ? S.to.replace("{d}", j.destination_label) : "";
    // "Live" is only said while positions are really arriving.
    $("badge").hidden = !(j.position && !confirmed && !stale);
    if (!map) {
      map = L.map("map", { attributionControl: true, zoomControl: false });
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19,
        attribution: "&copy; OpenStreetMap contributors" }).addTo(map);
      L.polyline(j.geometry.map(ll), { color: "#fff", weight: 11, opacity: .95 }).addTo(map);
      line = L.polyline(j.geometry.map(ll), { color: "#133148", weight: 6 }).addTo(map);
      done = L.polyline([], { color: "#8DC3B2", weight: 6 }).addTo(map);
      L.marker(ll(j.destination), { icon: icon("flag", 24), keyboard: false }).addTo(map);
      $("recenter").addEventListener("click", function () { if (here) { map.setView(here, 16); } });
    }
    var travelled = confirmed ? { share: 1, line: j.geometry }
      : j.position ? along(j.geometry, j.position) : { share: 0, line: [] };
    var percent = Math.round(travelled.share * 100);
    $("done").style.width = percent + "%";
    $("me").style.left = percent + "%"; $("me").style.transform = "translateX(-" + percent + "%)";
    $("road").setAttribute("aria-valuenow", String(percent));
    done.setLatLngs(travelled.line.map(ll));
    // An estimate from the planned time, offered only while the position is current.
    var minutes = Math.max(1, Math.round(j.eta_minutes * (1 - travelled.share)));
    var showLeft = j.status === "active" && !!j.position && !stale && j.eta_minutes > 0;
    $("left").hidden = !showLeft; $("left").textContent = showLeft ? S.left.replace("{m}", minutes) : "";
    if (confirmed) {
      if (dot) { map.removeLayer(dot); map.removeLayer(ring); dot = ring = here = null; }
      $("recenter").hidden = true; $("fix").textContent = "";
    } else if (j.position) {
      here = ll(j.position);
      if (!dot) {
        ring = L.circle(here, { radius: j.accuracy_m || 0, color: "#E9736B", weight: 1, opacity: .5, fillOpacity: .12 }).addTo(map);
        dot = L.marker(here, { icon: icon("here", 22), keyboard: false }).addTo(map);
      } else { dot.setLatLng(here); ring.setLatLng(here).setRadius(j.accuracy_m || 0); }
      if (dot.getElement()) { dot.getElement().classList.toggle("old", stale); }
      $("recenter").hidden = false;
      $("fix").textContent = j.accuracy_m ? S.accuracy.replace("{m}", Math.round(j.accuracy_m)) : "";
    } else {
      $("fix").textContent = S.noFix;
    }
    // Framed once, and again when the first position appears; after that the viewer is in charge.
    if (!framed || (here && framed === "route")) { frame(j); framed = here ? true : "route"; }
    else if (here && !map.getBounds().contains(here)) { map.panTo(here, { animate: true }); }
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
