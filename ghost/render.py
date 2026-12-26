"""Design traits of an option, read from the RENDERED page (headless Chrome), not from its code.

Why (review, 2026-11-25): reading the written styles misread common CSS: variables, rem and clamp()
sizes, class-based boxes, a button's color taken for the page background, stylesheet text counted as
copy. The browser resolves all of that. Here each option is drawn at 1280 x 800 in a hidden Chrome,
and the traits are measured from what is actually on the page: computed colors, real font sizes in
pixels, real boxes, real text.

  vectors(texts) -> one list of numbers per option (order = NAMES)

Each option is drawn once and remembered in ~/Library/Caches/ghost-intel/ (keyed by its exact text and VERSION), so a retrain
or a simulation does not redraw it. Needs Google Chrome; if it is missing, RenderError is raised and
the brain falls back to showing every option (it never guesses with a different kind of trait).
Local only: Chrome is started with its own empty profile, no network is needed, nothing is uploaded.
"""
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import tempfile

from .window import cache_root   # ~/Library/Caches/ghost-intel: never inside the installed plugin copy

VERSION = 2
CHROME = os.environ.get("WARMER_CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
BATCH = 8
VIEW_W, VIEW_H = 1280, 800

NAMES = [
    "dark_bg",        # the page background is dark
    "dark_area",      # share of the screen that is dark
    "empty_area",     # share of the screen that is bare background (breathing room)
    "accent_area",    # share of the screen filled with a strong color
    "gradient_area",  # share of the screen that is a gradient
    "contrast",       # how far the text stands off its background
    "n_hues",         # how many different colors are used (not greys)
    "warm",           # share of those colors that are warm
    "colored_text",   # share of the text that is colored, not grey
    "max_font",       # biggest text on the page
    "body_font",      # typical text size
    "size_range",     # how much bigger the biggest text is than the typical text
    "heavy_text",     # share of text that is bold
    "light_text",     # share of text that is thin
    "serif_text",     # share of text in a serif face
    "mono_text",      # share of text in a monospace face
    "caps_text",      # share of text in capitals
    "centered_text",  # share of text that is centered
    "words",          # how much copy
    "boxes",          # how many boxed elements (border, own background or shadow)
    "bordered",       # share of boxes that have a border line
    "shadowed",       # share of boxes that have a shadow
    "glow",           # a colored or large soft shadow is used
    "radius",         # how round the corners are
    "pills",          # share of boxes that are fully round
    "columns",        # how many things sit side by side
    "buttons",        # how many buttons
    "icons",          # how many icons
    "images",         # how many images
    "elements",       # how busy the page is
    "page_length",    # how tall the page is
]

# plain words for the prescription: (when the user leans toward it, when the user leans away)
WORDS = {
    "dark_bg": ("dark backgrounds", "light backgrounds"),
    "empty_area": ("lots of breathing room", "filled, dense screens"),
    "accent_area": ("big areas of strong color", "color used sparingly"),
    "gradient_area": ("gradients", "flat fills"),
    "contrast": ("strong contrast", "soft contrast"),
    "n_hues": ("several colors", "one or two colors"),
    "warm": ("warm colors", "cool colors"),
    "colored_text": ("colored text", "grey and white text"),
    "max_font": ("very big headlines", "modest headlines"),
    "body_font": ("larger body text", "smaller body text"),
    "size_range": ("a big jump from headline to body", "even text sizes"),
    "heavy_text": ("bold type", "regular-weight type"),
    "light_text": ("thin type", "no thin type"),
    "serif_text": ("serif type", "sans type"),
    "mono_text": ("monospace labels", "no monospace"),
    "caps_text": ("capital-letter labels", "no capitals"),
    "centered_text": ("centered text", "left-aligned text"),
    "words": ("more copy", "less copy"),
    "boxes": ("more boxes", "fewer boxes"),
    "bordered": ("outlined boxes", "boxes without outlines"),
    "shadowed": ("shadows", "flat, no shadows"),
    "glow": ("glows", "no glows"),
    "radius": ("rounder corners", "sharper corners"),
    "pills": ("pill shapes", "no pill shapes"),
    "columns": ("side-by-side layouts", "stacked layouts"),
    "buttons": ("more buttons", "fewer buttons"),
    "icons": ("icons", "no icons"),
    "images": ("images", "no images"),
    "elements": ("busier pages", "sparer pages"),
    "page_length": ("longer pages", "shorter pages"),
}

EXTRACT_JS = r"""
function vantisTraits(d) {
  var w = d.defaultView, VW = %d, VH = %d;
  function rgba(s) { var m = /rgba?\(([^)]+)\)/.exec(s || ''); if (!m) return null;
    var p = m[1].split(/[,\s\/]+/).filter(Boolean).map(parseFloat);
    return [p[0] / 255, p[1] / 255, p[2] / 255, p.length > 3 ? p[3] : 1]; }
  function lum(c) { return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]; }
  function hs(c) { var mx = Math.max(c[0], c[1], c[2]), mn = Math.min(c[0], c[1], c[2]), l = (mx + mn) / 2, dl = mx - mn;
    if (dl < 1e-6) return [0, 0, l];
    var s = dl / (1 - Math.abs(2 * l - 1) + 1e-9), h;
    if (mx === c[0]) h = ((c[1] - c[2]) / dl) %% 6; else if (mx === c[1]) h = (c[2] - c[0]) / dl + 2; else h = (c[0] - c[1]) / dl + 4;
    h = (h * 60 + 360) %% 360; return [h, Math.min(s, 1), l]; }
  function colored(c) { var x = hs(c); return x[1] > 0.3 && x[2] > 0.12 && x[2] < 0.92; }
  function ownBg(el) { var cs = w.getComputedStyle(el), c = rgba(cs.backgroundColor), g = /gradient\(/.test(cs.backgroundImage);
    if (g) { var gc = rgba(cs.backgroundImage); if (gc) return { c: gc, grad: true }; }
    if (c && c[3] > 0.5) return { c: c, grad: false };
    return null; }
  // the browser paints the page background over the whole window, even below a short <body>
  var canvas = ownBg(d.documentElement) || (d.body && ownBg(d.body)) || { c: [1, 1, 1, 1], grad: false };
  function effBg(el) { for (var e = el; e && e.nodeType === 1; e = e.parentElement) { var b = ownBg(e); if (b) return b; }
    return canvas; }
  function visible(el) { var r = el.getBoundingClientRect(); if (r.width < 1 || r.height < 1) return false;
    var cs = w.getComputedStyle(el); return cs.visibility !== 'hidden' && cs.display !== 'none' && parseFloat(cs.opacity) > 0.05; }
  function med(a) { if (!a.length) return 0; a = a.slice().sort(function (x, y) { return x - y; }); return a[Math.floor(a.length / 2)]; }
  var hues = {}; function hue(c) { if (colored(c)) hues[Math.round(hs(c)[0] / 30) %% 12] = 1; }

  // 1. the screen, sampled on a grid: what color is under each point, and is anything there at all
  var n = 0, dark = 0, empty = 0, accent = 0, grad = 0;
  for (var gx = 0; gx < 16; gx++) for (var gy = 0; gy < 10; gy++) {
    var el = d.elementFromPoint(40 + gx * (VW - 80) / 15, 40 + gy * (VH - 80) / 9); if (!el) continue;
    var b = effBg(el); n++;
    if (lum(b.c) < 0.35) dark++;
    if (el === d.body || el === d.documentElement) empty++;
    if (colored(b.c)) { accent++; hue(b.c); }
    if (b.grad) grad++;
  }
  var pageBg = canvas;

  // 2. the text, weighted by how much of it there is
  var chars = 0, words = 0, sizes = [], maxFont = 0, heavy = 0, light = 0, serif = 0, mono = 0, caps = 0, centered = 0,
      contrast = 0, coloredText = 0;
  var tw = d.createTreeWalker(d.body || d.documentElement, NodeFilter.SHOW_TEXT, null), node;
  while ((node = tw.nextNode())) {
    var t = node.nodeValue.replace(/\s+/g, ' ').trim(), p = node.parentElement;
    if (!t || !p || /^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE)$/.test(p.tagName) || !visible(p)) continue;
    var cs = w.getComputedStyle(p), k = t.length, fs = parseFloat(cs.fontSize) || 16, fw = parseInt(cs.fontWeight, 10) || 400,
        fam = (cs.fontFamily || '').toLowerCase(), first = fam.split(',')[0];
    if (cs.textTransform === 'uppercase') t = t.toUpperCase();
    chars += k; words += t.split(' ').length;
    for (var i = 0; i < k; i += 8) sizes.push(fs);
    if (k >= 3 && fs > maxFont) maxFont = fs;
    if (fw >= 600) heavy += k; if (fw <= 300) light += k;
    if (/mono|menlo|courier|consolas/.test(first)) mono += k;
    else if (/georgia|times|garamond|playfair|merriweather|baskerville|palatino|didot|bodoni/.test(first) || /^\s*"?serif/.test(first) || (/serif/.test(fam) && !/sans/.test(fam))) serif += k;
    if (k >= 3 && /[A-Z]/.test(t) && t === t.toUpperCase()) caps += k;
    if (cs.textAlign === 'center') centered += k;
    var tc = rgba(cs.color) || [0, 0, 0, 1], bg = effBg(p);
    contrast += k * Math.abs(lum(tc) - lum(bg.c));
    if (colored(tc)) { coloredText += k; hue(tc); }
  }
  var body = med(sizes) || 16;

  // 3. the boxes
  var all = (d.body || d.documentElement).querySelectorAll('*'), boxes = 0, bordered = 0, shadowed = 0, glow = 0, radii = [], pills = 0,
      buttons = 0, icons = 0, images = 0, els = 0, maxCols = 1;
  for (var j = 0; j < all.length && j < 2500; j++) {
    var e = all[j]; if (/^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE|BR)$/.test(e.tagName) || !visible(e)) continue;
    els++;
    var c2 = w.getComputedStyle(e), r = e.getBoundingClientRect();
    if (e.tagName === 'svg' || e.tagName === 'SVG') icons++;
    if (e.tagName === 'IMG' || /url\(/.test(c2.backgroundImage)) images++;
    if (r.width < 8 || r.height < 8) continue;
    var bw = parseFloat(c2.borderTopWidth) + parseFloat(c2.borderBottomWidth) + parseFloat(c2.borderLeftWidth) + parseFloat(c2.borderRightWidth),
        bc = rgba(c2.borderTopColor), hasBorder = bw >= 2 && c2.borderTopStyle !== 'none' && bc && bc[3] > 0.05,
        own = ownBg(e), parentBg = e.parentElement ? effBg(e.parentElement) : null,
        hasBg = own && parentBg && (own.grad || Math.abs(lum(own.c) - lum(parentBg.c)) > 0.02 || colored(own.c) !== colored(parentBg.c)),
        hasShadow = c2.boxShadow && c2.boxShadow !== 'none';
    if (hasBorder && bc) hue(bc);
    if (!(hasBorder || hasBg || hasShadow) || e === d.body) continue;
    boxes++; if (hasBorder) bordered++; if (hasShadow) shadowed++;
    if (hasShadow) { var sc = rgba(c2.boxShadow), nums = c2.boxShadow.replace(/rgba?\([^)]*\)/g, '').match(/-?[\d.]+px/g) || [], blur = nums.length > 2 ? parseFloat(nums[2]) : 0;
      if (sc && sc[3] > 0.04 && (colored(sc) && blur >= 8 || blur >= 24 && lum(sc) > 0.5)) glow = 1; }
    var half = Math.min(r.width, r.height) / 2, rad = Math.min(parseFloat(c2.borderTopLeftRadius) || 0, half);
    if (/%%/.test(c2.borderTopLeftRadius)) rad = Math.min(parseFloat(c2.borderTopLeftRadius) / 100 * Math.min(r.width, r.height), half);
    radii.push(rad); if (half >= 8 && rad >= half - 1) pills++;
    if (e.tagName === 'BUTTON' || e.getAttribute('role') === 'button' || (e.tagName === 'A' && (hasBg || hasBorder))) buttons++;
  }
  // side by side: the most visible children of one parent that share a row
  for (var q = 0; q < all.length && q < 2500; q++) {
    var kids = [].filter.call(all[q].children || [], function (c) { if (!visible(c)) return false; var rr = c.getBoundingClientRect(); return rr.width >= 80 && rr.height >= 24; });
    if (kids.length < 2) continue;
    var rows = {};
    kids.forEach(function (c) { var rr = c.getBoundingClientRect(), key = Math.round((rr.top + rr.height / 2) / 40); rows[key] = (rows[key] || 0) + 1; });
    for (var key in rows) if (rows[key] > maxCols) maxCols = rows[key];
  }
  var hk = Object.keys(hues).map(Number), warm = hk.filter(function (x) { return x <= 2 || x >= 11; }).length;
  function cap(v, m) { return Math.max(0, Math.min(v, m)); }
  var C = Math.max(chars, 1), B = Math.max(boxes, 1), N = Math.max(n, 1);
  return {
    dark_bg: lum(pageBg.c) < 0.35 ? 1 : 0, dark_area: dark / N, empty_area: empty / N, accent_area: accent / N, gradient_area: grad / N,
    contrast: contrast / C, n_hues: cap(hk.length, 4) / 4, warm: hk.length ? warm / hk.length : 0, colored_text: coloredText / C,
    max_font: cap((maxFont || body) / 100, 2), body_font: cap(body / 24, 2), size_range: cap(((maxFont || body) / body - 1) / 6, 1.5),
    heavy_text: heavy / C, light_text: light / C, serif_text: serif / C, mono_text: mono / C, caps_text: caps / C, centered_text: centered / C,
    words: cap(words / 150, 2), boxes: cap(boxes / 20, 1.5), bordered: bordered / B, shadowed: shadowed / B, glow: glow,
    radius: cap(med(radii) / 24, 1.5), pills: pills / B, columns: cap(maxCols, 4) / 4, buttons: cap(buttons / 5, 1.5),
    icons: cap(icons / 10, 1), images: cap(images / 5, 1), elements: cap(els / 120, 2),
    page_length: cap(Math.max(d.documentElement.scrollHeight, d.body ? d.body.scrollHeight : 0) / VH, 3)
  };
}
""" % (VIEW_W, VIEW_H)


# Entrance animations and transitions are jumped to their end, so every option is measured in its
# resting state (the look the user ends up judging), and the same option always gives the same traits.
SETTLE_CSS = ("*,*::before,*::after{animation-duration:0s!important;animation-delay:0s!important;"
              "transition-duration:0s!important;transition-delay:0s!important;scroll-behavior:auto!important}")


class RenderError(RuntimeError):
    pass


def available():
    return os.path.exists(CHROME)


def _cache_path():
    # the file name carries a fingerprint of the measuring code itself, so changing how traits are read
    # can never mix old and new readings in one brain, even if someone forgets to raise VERSION
    sig = hashlib.sha1((EXTRACT_JS + SETTLE_CSS + str((VERSION, VIEW_W, VIEW_H))).encode()).hexdigest()[:10]
    return os.path.join(cache_root(), "render-v%d-%s.json" % (VERSION, sig))


_mem = None


def _load():
    global _mem
    if _mem is None:
        try:
            with open(_cache_path()) as f:
                got = json.load(f)
        except (OSError, ValueError, RecursionError):        # no drawings yet, or a damaged file: draw again
            got = None
        _mem = {k: v for k, v in got.items() if isinstance(v, list) and len(v) == len(NAMES)} if isinstance(got, dict) else {}
    return _mem


def _save():
    p = _cache_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w") as f:
        json.dump(_mem, f)
    os.replace(tmp, p)


def _key(text):
    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()


def _doc(text):
    if re.search(r"<html[\s>]", text, re.I):
        return text
    return '<!doctype html><html><head><meta charset="utf-8"><style>body{margin:0}</style></head><body>' + text + "</body></html>"


def _render(texts):
    """draw these options in one hidden Chrome and return one trait dict per option."""
    if not available():
        raise RenderError("Google Chrome not found at %s" % CHROME)
    frames = "".join('<iframe id="f%d" style="width:%dpx;height:%dpx;border:0;display:block" srcdoc="%s"></iframe>' % (
        i, VIEW_W, VIEW_H, html.escape(_doc(t), quote=True)) for i, t in enumerate(texts))
    page = ('<!doctype html><html><head><meta charset="utf-8"></head><body style="margin:0">%s<pre id="__vantis"></pre><script>%s\n'
            'window.addEventListener("load",function(){setTimeout(function(){var out=[];'
            'for(var i=0;i<%d;i++){try{var fd=document.getElementById("f"+i).contentDocument;'
            'var st=fd.createElement("style");st.textContent=%s;(fd.head||fd.documentElement).appendChild(st);'
            '(fd.getAnimations?fd.getAnimations():[]).forEach(function(an){try{an.finish();}catch(e){}});'
            'void fd.documentElement.offsetHeight;'
            'out.push(vantisTraits(fd));}catch(e){out.push({error:String(e)});}}'
            'document.getElementById("__vantis").textContent=JSON.stringify(out);},350);});</script></body></html>') % (
                frames, EXTRACT_JS, len(texts), json.dumps(SETTLE_CSS))
    work = tempfile.mkdtemp(prefix="vantis-render-")
    try:
        path = os.path.join(work, "page.html")
        with open(path, "w") as f:
            f.write(page)
        cmd = [CHROME, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check", "--hide-scrollbars",
               "--disable-extensions", "--user-data-dir=" + os.path.join(work, "profile"),
               "--window-size=%d,%d" % (VIEW_W + 40, VIEW_H + 100), "--virtual-time-budget=4000", "--dump-dom", "file://" + path]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        except subprocess.TimeoutExpired:
            raise RenderError("Chrome took too long to draw %d options" % len(texts))
        m = re.search(r'<pre id="__vantis">(.*?)</pre>', r.stdout, re.S)
        if not m or not m.group(1).strip():
            raise RenderError("Chrome drew the page but returned no traits")
        try:
            out = json.loads(html.unescape(m.group(1)))
        except ValueError:
            raise RenderError("Chrome returned traits that could not be read")
        if len(out) != len(texts) or any("error" in o for o in out):
            raise RenderError("could not read traits: %s" % next((o["error"] for o in out if "error" in o), "wrong count"))
        return out
    finally:
        shutil.rmtree(work, ignore_errors=True)


def traits(texts):
    """one trait dict per option, drawn in Chrome the first time and remembered after."""
    cache = _load()
    need = []
    for t in texts:
        k = _key(t)
        if k not in cache and k not in [x[0] for x in need]:
            need.append((k, t))
    for i in range(0, len(need), BATCH):
        chunk = need[i:i + BATCH]
        for (k, _), tr in zip(chunk, _render([t for _, t in chunk])):
            cache[k] = [round(float(tr[n]), 4) for n in NAMES]
    if need:
        _save()
    return [dict(zip(NAMES, cache[_key(t)])) for t in texts]


def vectors(texts):
    return [[tr[n] for n in NAMES] for tr in traits(texts)]


def vector(text):
    return vectors([text])[0]
