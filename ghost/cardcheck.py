"""Do the cards LOOK different at the size the picker shows them? Drawn, not guessed from the HTML.

ghost/focus.py refuses options whose HTML differs only where nobody can see it. That misses options that differ in the HTML but not
to the eye at card size: a 1 px nudge, a color one step off. Here each card, exactly as the window will show it (framed on what
differs), is drawn at half size (1280 x 800 laid out, 640 x 400 pixels: about the size of a card on a laptop, the smallest the
picker draws), and every pair is compared pixel by pixel, allowing each pixel to match within 1 px (a nudge is not a change). A pair
with fewer than NEAR_PIXELS changed pixels is refused. Measured on a sample page: a 1 px nudge and a color one step off change 0;
a one-letter change, framed and zoomed like the card, changes far more than that. A refine variant is compared with the current page
framed on the same change (so a footer edit on a long page is drawn where it is, not cut off below the first screen).

  check(cards, ref=None) -> None when every pair differs enough, or (i, j, pixels) for the first pair that does not (j = "current"
                            for a refine round's current page). Raises Skip when it cannot draw (no headless shell, no `sips`,
                            or GHOST_CARD_CHECK=0): then only the HTML check has run, and the caller says nothing more.
Drawing uses only the headless shell (see ghost/see.py), never the Chrome app; nothing appears on screen. `sips` (part of macOS)
turns each picture into a plain bitmap, so no image package is needed.
"""
import base64, html as html_mod, http.server, os, re, shutil, struct, subprocess, tempfile, threading
from urllib import request as _rq
from urllib.parse import urlsplit
from concurrent.futures import ThreadPoolExecutor

from ghost import see

SCALE = 0.5          # card pixels per page pixel: a card on a 1440 px laptop is about 640 px wide (fork cards are drawn framed, like the window)
PIXEL_STEP = 24      # a pixel counts as changed when one of its channels moved more than this (of 255)
SHIFT_PAGE_PX = 2    # page pixels a match may sit away, so a nudge of a pixel or two (and the rows it pushes down) is not a visible change
NEAR_PIXELS = 8      # a pair with fewer changed pixels than this looks the same
# lane 19n: a page-wide background, texture or glow moves almost every pixel a little (the shop tracker's ember and dot-grid looks: most
# pixels moved 5 to 20 of 255, under PIXEL_STEP, so the pair read as "0 pixels differ"). A pair also differs when at least WIDE_SHARE of
# the card moved more than SOFT_STEP. A color one step off (1 of 255) and a 1 px nudge stay under it.
SOFT_STEP = 4
WIDE_SHARE = 0.03


class Skip(Exception):
    pass


LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1", "0.0.0.0")
_BASE = re.compile(r'<base href="([^"]*)">')


class _Origin:
    """Where the headless shell draws from (lane 18 round 2): http://127.0.0.1:PORT, never file://. A page on an http origin cannot open
    files on this machine (an option's <iframe src="file:///..."> stays empty), and a page saved from the running app keeps working: its
    <base> is pointed here and every other path is passed to the app on this machine, so module scripts and fetch() are same-origin, as
    in the app itself. Only the app's own local address is ever asked; nothing goes off the machine."""

    def __init__(self, work):
        self.work, self.upstream = work, None
        origin = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.path.startswith("/__ghost/"):
                    name = os.path.basename(self.path.split("?")[0])
                    p = os.path.join(origin.work, name)
                    if re.fullmatch(r"[cst]\d+\.html", name) and os.path.isfile(p):
                        with open(p, "rb") as f:
                            return self._send(200, "text/html; charset=utf-8", f.read())
                    return self._send(404, "text/plain", b"")
                if not origin.upstream:
                    return self._send(404, "text/plain", b"")
                try:
                    opener = _rq.build_opener(_rq.ProxyHandler({}), _NoRedirect)
                    with opener.open(origin.upstream + self.path, timeout=10) as r:
                        return self._send(r.status, r.headers.get("Content-Type") or "application/octet-stream", r.read())
                except Exception:
                    return self._send(502, "text/plain", b"")

            def _send(self, code, kind, body):
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d" % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def page(self, html):
        """The page as it is served from here: a <base> on the app's local address is pointed at this origin (the first such app wins)."""
        m = _BASE.search(html)
        if m:
            parts = urlsplit(html_mod.unescape(m.group(1)))
            if parts.scheme in ("http", "https") and (parts.hostname or "").lower() in LOCAL_HOSTS:
                up = "%s://%s" % (parts.scheme, parts.netloc)
                self.upstream = self.upstream or up
                if up == self.upstream:
                    href = self.url + (parts.path or "/") + ("?" + parts.query if parts.query else "")
                    html = html[:m.start()] + '<base href="%s">' % html_mod.escape(href, quote=True) + html[m.end():]
        return html

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


class _NoRedirect(_rq.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None                                  # a redirect is never followed: it could point off this machine


def _bmp(path):
    """(width, height, rows) from a 24 or 32 bit BMP: rows top to bottom, each a bytes object of B, G, R(, A) per pixel."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:2] != b"BM":
        raise Skip("sips gave no bitmap")
    off = struct.unpack_from("<I", data, 10)[0]
    w, h = struct.unpack_from("<ii", data, 18)
    bpp = struct.unpack_from("<H", data, 28)[0]
    if bpp not in (24, 32):
        raise Skip("unexpected bitmap depth %d" % bpp)
    step = bpp // 8
    stride = (w * step + 3) & ~3
    rows = [data[off + r * stride: off + r * stride + w * step] for r in range(abs(h))]
    if h > 0:
        rows.reverse()                       # bottom-up on disk
    return w, abs(h), step, rows


_SECTION = re.compile(rb"<html\b[^>]*\bdata-ghost-section=\"([a-z]+)\"")


def _draw(html, work, i, shell, scale, height=800, origin=None, found=None):
    """found (lane 19b): a dict that gets found[i] = what a section card said about its section at the moment of the picture ("ok",
    "missing", "invalid"), read from the same run's --dump-dom; None when the page said nothing (not a section card)."""
    page = os.path.join(work, "c%d.html" % i)
    png = os.path.join(work, "c%d.png" % i)
    bmp = os.path.join(work, "c%d.bmp" % i)
    with open(page, "w", encoding="utf-8") as f:
        f.write(origin.page(html))
    run = subprocess.run([shell, "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--disable-extensions",
                          "--user-data-dir=" + os.path.join(work, "p%d" % i), "--window-size=1280,%d" % height,
                          "--force-device-scale-factor=%s" % scale, "--virtual-time-budget=1500", "--screenshot=" + png]
                         + (["--dump-dom"] if found is not None else []) + ["%s/__ghost/c%d.html?ghost-fit=page" % (origin.url, i)],
                         capture_output=True, timeout=60)
    if not os.path.exists(png) or os.path.getsize(png) < 200:
        raise Skip("the headless shell drew nothing")
    if found is not None:
        m = _SECTION.search(run.stdout or b"")
        found[i] = m.group(1).decode() if m else None
    r = subprocess.run(["sips", "-s", "format", "bmp", png, "--out", bmp], capture_output=True, timeout=30)
    if r.returncode != 0 or not os.path.exists(bmp):
        raise Skip("sips could not read the picture")
    return _bmp(bmp)


def changed_pixels(a, b, stop=None, shift=1, step=PIXEL_STEP):
    """How many pixels changed: any channel moved more than `step` (PIXEL_STEP unless told), and no pixel within `shift` of it in the other picture
    matches (so a 1 px nudge, which moves every edge below it by a pixel, does not count as a visible change). Different sizes count
    as completely different."""
    wa, ha, sa, ra = a
    wb, hb, sb, rb = b
    if (wa, ha) != (wb, hb):
        return wa * ha

    def same(x, i, y, j):
        return abs(x[i] - y[j]) <= step and abs(x[i + 1] - y[j + 1]) <= step and abs(x[i + 2] - y[j + 2]) <= step

    n = 0
    for r in range(ha):
        x, y = ra[r], rb[r]
        if x == y:
            continue
        for p in range(wa):
            if same(x, p * sa, y, p * sb):
                continue
            hit = False
            for dr in range(-shift, shift + 1):
                if hit or not 0 <= r + dr < ha:
                    continue
                yy = rb[r + dr]
                for dp in range(-shift, shift + 1):
                    if 0 <= p + dp < wa and same(x, p * sa, yy, (p + dp) * sb):
                        hit = True
                        break
            n += not hit
            if stop is not None and n >= stop:
                return n                            # enough to know the pair differs
    return n


def wide_change(a, b, shift=1):
    """Lane 19n: did a page-wide background, texture or glow change? True when at least WIDE_SHARE of the card's pixels moved more than
    SOFT_STEP (with the same 1 px give as changed_pixels). Only asked when changed_pixels found too few: a clear change never pays for it."""
    w, h = a[0], a[1]
    need = max(NEAR_PIXELS, int(w * h * WIDE_SHARE))
    return changed_pixels(a, b, stop=need, shift=shift, step=SOFT_STEP) >= need


PICTURE_H = 1190     # the card window's frame is 1280 x 1190 page pixels (window/card.html, the large window)
# lane 21c (finding 39): a card taller than one frame (a whole page at the card's width, or a tall section) is drawn as up to MAX_SCREENS
# frames stacked into one tall picture, which scrolls inside its card. Each frame is the card page itself in a 1280 x 1190 window (an
# iframe), moved up by whole screens (focus.py ?ghost-slice=K), so a hero sized 100vh keeps its real height: a taller window would
# stretch it. The page says how tall it runs on <html data-ghost-tall>.
MAX_SCREENS = 5
_TALL = re.compile(rb"<html\b[^>]*\bdata-ghost-tall=\"(\d+)\"")
STACK = ('<!doctype html><html><head><meta charset="utf-8"><style>html,body{margin:0;background:#fff}'
         'iframe{display:block;border:0;width:1280px;height:%dpx}</style></head><body>%s</body></html>')


def _shoot(shell, work, i, url, png, height, prefix="q", dom=False):
    return subprocess.run([shell, "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--disable-extensions",
                           "--user-data-dir=" + os.path.join(work, "%s%d" % (prefix, i)), "--window-size=1280,%d" % height,
                           "--virtual-time-budget=1500", "--screenshot=" + png] + (["--dump-dom"] if dom else []) + [url],
                          capture_output=True, timeout=90)


def _stacked(work, i, shell, origin, tall, png):
    """Draw card i as ceil(tall / PICTURE_H) stacked frames (at most MAX_SCREENS), `tall` pixels high. True when it worked."""
    n = min(MAX_SCREENS, -(-tall // PICTURE_H))
    with open(os.path.join(work, "t%d.html" % i), "w", encoding="utf-8") as f:
        f.write(STACK % (PICTURE_H, "".join('<iframe src="%s/__ghost/s%d.html?ghost-slice=%d"></iframe>' % (origin.url, i, k)
                                            for k in range(n))))
    big = os.path.join(work, "t%d.png" % i)
    # the window is exactly as tall as the card runs (the last frame is cut by the window's edge, never by stretching it)
    _shoot(shell, work, i, "%s/__ghost/t%d.html" % (origin.url, i), big, min(tall, n * PICTURE_H), prefix="r")
    if not os.path.exists(big) or os.path.getsize(big) < 200:
        return False
    os.replace(big, png)
    return True


def _picture(html, work, i, shell, origin, tall=True, small=None):
    """One card as the person will see it, drawn after its scripts ran (lane 18): a JPEG data URL, or None when it cannot be drawn.
    tall (lane 21c): a card that runs on below its frame is drawn whole down to MAX_SCREENS frames; tall=False keeps one frame.
    small (lane 32): a dict that gets small[i] = this picture as a BLANK_W wide bitmap."""
    page = os.path.join(work, "s%d.html" % i)
    png = os.path.join(work, "s%d.png" % i)
    jpg = os.path.join(work, "s%d.jpg" % i)
    with open(page, "w", encoding="utf-8") as f:
        f.write(origin.page(html))
    run = _shoot(shell, work, i, "%s/__ghost/s%d.html" % (origin.url, i), png, PICTURE_H, dom=tall)
    if not os.path.exists(png) or os.path.getsize(png) < 200:
        return None
    m = _TALL.search(run.stdout or b"") if tall else None
    if m and int(m.group(1)) > PICTURE_H + 8:
        _stacked(work, i, shell, origin, int(m.group(1)), png)      # it cannot be stacked: the first frame stays, as before
    if small is not None:
        small["undrawn%d" % i] = bool(re.search(rb"<html\b[^>]*\bdata-ghost-undrawn=", run.stdout or b""))   # its change is drawn nowhere
        bmp = os.path.join(work, "b%d.bmp" % i)
        subprocess.run(["sips", "-s", "format", "bmp", "--resampleWidth", str(BLANK_W), png, "--out", bmp], capture_output=True, timeout=30)
        try:
            small[i] = _bmp(bmp)
        except (OSError, Skip, struct.error):
            pass
    subprocess.run(["sips", "-s", "format", "jpeg", "-s", "formatOptions", "84", png, "--out", jpg], capture_output=True, timeout=30)
    with open(jpg if os.path.exists(jpg) else png, "rb") as f:
        data = f.read()
    return "data:image/%s;base64,%s" % ("jpeg" if os.path.exists(jpg) else "png", base64.b64encode(data).decode())


def check(cards, refs=None, pictures=None, out=None, sections=None, tall=True, blank=None, words=None):
    """cards: the framed cards the window will show (labels off). refs: for a refine round, the current page framed on the SAME
    change as each card (focus.prepare([current], ref=variant)), so a change anywhere on a long page is compared where it is.
    pictures (lane 18): the cards exactly as shown (labels on); each is drawn in the same pass, after its scripts ran, and its data URL
    is appended to the list `out` (None where it could not be drawn). The window shows these, so what passed this check is what is seen.
    sections (lane 19b): a list that gets, per card, what the section card said about its section when its picture was taken: "ok",
    "missing", "invalid", or None when the page said nothing. Filled before any pair is compared.
    blank (lane 32): a list that gets the blank options (blank_options); words: what each option says it is (file name, refine label)."""
    if os.environ.get("GHOST_CARD_CHECK", "1").strip() == "0":
        raise Skip("turned off")
    shell = see.headless_shell()
    if not shell or not shutil.which("sips"):
        raise Skip("no headless shell or no sips")
    n = len(cards)
    todo = list(cards) + list(refs or [])
    # lane 22c: what each card does over 1 s is read in the same pass (see.motion, two frames, no model): the cards as shown (the window
    # plays a moving one live, ghost/cards.py) and the cards compared here (a pair whose stills match but whose motion differs is not
    # "the same"). Cached by input, so a card read before costs nothing
    src = list(pictures) if pictures is not None and len(pictures) == n else list(cards)
    moving = list(dict.fromkeys(list(pictures or []) + src))
    work = tempfile.mkdtemp(prefix="ghost-cards-")
    origin = None
    try:
        origin = _Origin(work)
        with ThreadPoolExecutor(max_workers=max(1, len(todo) + len(pictures or []) + len(moving))) as ex:
            for h in moving:
                ex.submit(see.motion, h)
            small = {} if blank is not None and not refs and pictures is not None and len(pictures) == n else None
            shown = [ex.submit(_picture, h, work, i, shell, origin, tall, small) for i, h in enumerate(pictures or [])]
            found = {} if sections is not None else None
            pics = list(ex.map(lambda t: _draw(t[1], work, t[0], shell, SCALE, origin=origin, found=found), enumerate(todo)))
            if out is not None:
                out.extend(f.result() for f in shown)
            if sections is not None:
                sections.extend(found.get(i) for i in range(n))
            if blank is not None:
                shown_small = [small.get(i) for i in range(n)] if small is not None else []
                blank.extend(blank_options(shown_small if all(shown_small) else [], [(pics[i], pics[n + i]) for i in range(n)] if refs else None,
                                           words, [bool(small and small.get("undrawn%d" % i)) for i in range(n)]))
    except (OSError, subprocess.SubprocessError) as e:
        raise Skip("could not draw: %s" % e)
    finally:
        if origin is not None:
            origin.close()
        shutil.rmtree(work, ignore_errors=True)
    pairs = [(i, n + i) for i in range(len(refs or []))] + [(i, j) for i in range(n) for j in range(i + 1, n)]   # each against the current page, and against each other
    shift = max(1, int(round(SHIFT_PAGE_PX * SCALE)))
    for i, j in pairs:
        n_changed = changed_pixels(pics[i], pics[j], stop=NEAR_PIXELS, shift=shift)
        if n_changed < NEAR_PIXELS and not wide_change(pics[i], pics[j], shift):
            if see.moves_apart(src[i], src[j] if j < n else refs[j - n]):
                continue                                     # lane 22c: the same still, but they move differently
            return i, ("current" if j >= n else j), n_changed
    return None


# ---------------------------------------------------------------- lane 32: a blank option (test F, 2026-12-16)
# Two Harbor cards had an option whose part was missing (a variant made by replacing a word everywhere also broke the CSS rule that shows
# it). Read from the pictures drawn above: two pictures matched from the top and the bottom leave "the part that differs"; it is empty
# when hardly a cell of it holds content while the other's is full. A page shorter than the window, or an option whose own words say it
# removes something, says nothing. The agent may ask again with --blank-ok: a refusal never costs an option.
BLANK_W, CELL, CELL_SPAN = 320, 4, 40       # read at a quarter of the page in 4x4 cells: texture blurs away, text stays
ROW_NOISE, ROW_RUN = 0.05, 3                 # a row still matches with 5% moved; the part starts at 3 rows in a row that do not
BLANK_CELLS, BLANK_SHARE, FULL_CELLS = 16, 0.02, 60     # blank: at most 16 cells and 2% of the other's, which holds at least 60
REMOVES = re.compile(r"\b(remov(e|es|ed|ing|al)|delet(e|es|ed|ing)|drop(s|ped)?|hid(e|es|den|ing)|without|no(?= [a-z])|none|cut(s|ting)?|"
                     r"strip(s|ped)?|less|fewer|trim(s|med)?|omit(s|ted)?|empty)\b(?! (of|shadow))", re.I)


def _half(bmp):
    """A 640 wide card-check picture as BLANK_W wide luminance rows (or a BLANK_W one as it is)."""
    w, h, step, rows = bmp
    k = 2 if w > BLANK_W + 8 else 1
    lum = lambda r, p: (r[p * step + 2] * 54 + r[p * step + 1] * 183 + r[p * step] * 19) >> 8
    return [[sum(lum(rows[y + d], x + e) for d in range(k) for e in range(k)) // (k * k) for x in range(0, w - k + 1, k)]
            for y in range(0, h - k + 1, k)]


def _matched(a, b, from_bottom):
    """Rows of a and b that match from the top (or the bottom) before ROW_RUN rows in a row do not."""
    n, i = min(len(a), len(b)), 0
    differs = lambda k: sum(abs(x - y) > PIXEL_STEP for x, y in zip(a[~k] if from_bottom else a[k], b[~k] if from_bottom else b[k])) > ROW_NOISE * len(a[0])
    while i < n:
        k = 0
        while k < ROW_RUN and i + k < n and differs(i + k):
            k += 1
        if k == ROW_RUN or i + k >= n:
            return i
        i += k + 1
    return n


def _content(a, b, r0, r1):
    """Cells of a in rows [r0, r1) that hold content and are not drawn the same in b, top- or bottom-aligned."""
    n, cells = 0, [(d, e) for d in range(CELL) for e in range(CELL)]
    for y in range(r0, r1 - CELL + 1, CELL):
        for x in range(0, len(a[0]) - CELL + 1, CELL):
            v = [a[y + d][x + e] for d, e in cells]
            n += max(v) - min(v) >= CELL_SPAN and not any(0 <= y + o <= len(b) - CELL and all(
                abs(a[y + d][x + e] - b[y + o + d][x + e]) <= PIXEL_STEP for d, e in cells) for o in {0, len(b) - len(a)})
    return n


def empty_part(a, b):
    """Is the part where luminance rows a differ from b empty in a while it is full in b?"""
    if not a or not b or len(a[0]) != len(b[0]):
        return False
    t = _matched(a, b, False)
    bot = min(_matched(a, b, True), len(a) - t, len(b) - t)
    theirs = _content(b, a, t, len(b) - bot)
    return theirs >= FULL_CELLS and _content(a, b, t, len(a) - bot) <= min(BLANK_CELLS, BLANK_SHARE * theirs)


def blank_options(shown, pairs=None, words=None, undrawn=None):
    """Blank option indexes. shown: the pictures as the window shows them, each against the others (two that are both no taller than
    the window say nothing), or whose change is drawn nowhere (`undrawn`); pairs (a refine round): per variant, (its picture, the
    current page drawn on the same change)."""
    says = lambda i: bool(words and REMOVES.search(re.sub(r"[_.\-]+", " ", words[i])))
    if undrawn and all(undrawn):     # lane 35: a change only inside things with no box (an SVG gradient) marks every option: say nothing
        undrawn = None
    if pairs:
        return [i for i, (v, cur) in enumerate(pairs) if not says(i) and empty_part(_half(v), _half(cur))]
    lums = [_half(b) for b in shown]
    short = [len(a) <= PICTURE_H * BLANK_W // 1280 + 2 for a in lums]     # no taller than the window: a short page or a framed card
    return [i for i, a in enumerate(lums) if not says(i) and ((undrawn or [])[i:i + 1] == [True] or any(
        not (short[i] and short[j]) and empty_part(a, b) for j, b in enumerate(lums) if j != i))]


# ---------------------------------------------------------------- lane 21c: how far apart are variations? (finding 40)
#
# His "five background variations" came out nearly the same (Test C, 2026-12-13): a faint grid, a faint glow, an off-white, a pinstripe,
# plus marks, all on the same near-white page. Variations must be as far apart as directions are. Each option is drawn at card size and
# placed on four named axes (0 to 1), and every pair gets a gap: the average change per pixel (0 to 255) at card size.
AXES = ("light to dark", "quiet to loud", "flat to textured", "warm to cool")
SAMPLE = 3           # every 3rd pixel each way is plenty for an average


def drawn(cards):
    """Each card drawn at card size (as check() draws them, a whole page fitted to one screen): bitmaps. Raises Skip when it cannot."""
    if os.environ.get("GHOST_CARD_CHECK", "1").strip() == "0":
        raise Skip("turned off")
    shell = see.headless_shell()
    if not shell or not shutil.which("sips"):
        raise Skip("no headless shell or no sips")
    work = tempfile.mkdtemp(prefix="ghost-spread-")
    origin = None
    try:
        origin = _Origin(work)
        with ThreadPoolExecutor(max_workers=max(1, 2 * len(cards))) as ex:
            for h in dict.fromkeys(cards):
                ex.submit(see.motion, h)                     # lane 22c: read while they are drawn, for see.moves_apart and the card
            return list(ex.map(lambda t: _draw(t[1], work, t[0], shell, SCALE, origin=origin), enumerate(cards)))
    except (OSError, subprocess.SubprocessError) as e:
        raise Skip("could not draw: %s" % e)
    finally:
        if origin is not None:
            origin.close()
        shutil.rmtree(work, ignore_errors=True)


def _pixels(bmp):
    w, h, step, rows = bmp
    for r in range(0, h, SAMPLE):
        row = rows[r]
        for p in range(0, w, SAMPLE):
            i = p * step
            yield row[i + 2], row[i + 1], row[i]          # R, G, B (the bitmap is B, G, R)


def place(bmp):
    """Where one drawn option sits on AXES, each 0 to 1: dark share of the light, how much strong color, how much fine texture, how
    cool its color leans (0.5 = neutral)."""
    w, h, step, rows = bmp
    n = lum = chroma = warm = 0.0
    for R, G, B in _pixels(bmp):
        n += 1
        lum += 0.2126 * R + 0.7152 * G + 0.0722 * B
        chroma += max(R, G, B) - min(R, G, B)
        warm += R - B
    tex = m = 0.0
    for r in range(0, h - SAMPLE, SAMPLE):                # fine texture: how much each sampled pixel differs from its neighbours
        a, b = rows[r], rows[r + 1]
        for p in range(0, w - 1, SAMPLE):
            i = p * step
            la = a[i] + a[i + 1] + a[i + 2]
            tex += abs(la - (a[i + step] + a[i + step + 1] + a[i + step + 2])) + abs(la - (b[i] + b[i + 1] + b[i + 2]))
            m += 1
    n, m = max(n, 1), max(m, 1)
    return {"light to dark": round(1 - lum / n / 255, 3), "quiet to loud": round(min(1.0, chroma / n / 128), 3),
            "flat to textured": round(min(1.0, tex / m / 60), 3), "warm to cool": round(min(1.0, max(0.0, 0.5 - warm / n / 255)), 3)}


def gap(a, b):
    """How far apart two drawn options look: the average change per sampled pixel, 0 (the same) to 255. Different sizes: 255."""
    if a[:2] != b[:2]:
        return 255.0
    t = n = 0
    for (r1, g1, b1), (r2, g2, b2) in zip(_pixels(a), _pixels(b)):
        t += abs(r1 - r2) + abs(g1 - g2) + abs(b1 - b2)
        n += 1
    return round(t / max(n, 1) / 3, 2)
