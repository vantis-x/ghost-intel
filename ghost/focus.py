"""Show every option WHOLE, with what differs outlined on it. Used for every page fork and every refine round, display only (learning reads
the options as given).

Lane 20b (2026-12-13, after his own test): "have the user be able to feel it himself and not be zoomed into anything, to where you can see
the full thing." Zoomed cards cut his headline mid-word ("usiness. Work like a freela"). So a card is never zoomed in on the difference
any more: the whole page is scaled to fit the card (a section card: the whole section), and a small change gets a thin accent outline
plus the existing label. Below, "framed" now means that whole view. The old history is kept for why the marks exist:

Why (the author's first customer-style build, 2026-12-11): a wording fork showed three full-page shots that differed by a few small words. At card size they looked
identical, so he picked at random. "Don't just put the text. Put the text on the page ... show me what it looks like on the page."

  plan(htmls, ref=None) -> Plan: how the options differ, read from their HTML (no browser, no model, a few ms):
      "same"   nothing a person can see differs (only comments, the <title>, whitespace): the fork is REFUSED, nothing is shown
      "local"  the differences sit in the page body (words, an element, an inline style): every card is framed on that part
      "wide"   a stylesheet, a script or the <head> differs (a theme, a chart drawn by code): the cards show the whole page
  With ref (a refine round), each option is compared with the current page `ref` only, so what is marked is what that change adds.

  prepare(htmls, ref=None, labels=None) -> the HTML the window shows, one per option:
      changed words wrapped in <mark class="ghost-diff">, changed elements given a data-ghost-diff attribute, a place where something
      was taken out given an empty <span data-ghost-gap>, and a small script that, once the page is laid out, measures those marks and
      outlines them (#ghost-outline) on the whole page, scaled to fit the card (lane 20b; it used to zoom in on them). A plan of "same"
      is drawn whole too: the caller warns, it never refuses (lane 20b).
  An optional label per card (a refine round: "Add: a due-date banner") is pinned to the card's top-left corner.
"""
import difflib, html as html_mod, json, re

MAX_ZOOM = 2.4            # never blow a region up more than this
HOVER_DWELL_MS = 700      # how long the mouse rests on a card before it shows the full page
SLOW_PAIRS = 4_000_000    # middle sizes multiplied past this use difflib's quick matcher

_TOKEN = re.compile(r"(<!--.*?-->|<script\b.*?</script\s*>|<style\b.*?</style\s*>|<title\b.*?</title\s*>|<textarea\b.*?</textarea\s*>"
                    r"|<![^>]*>|<[^>]*>)", re.S | re.I)
_VOID_SVG = re.compile(r"^<\s*svg\b", re.I)


class Plan:
    def __init__(self, verdict, why, changed, tokens):
        self.verdict, self.why, self.changed, self.tokens = verdict, why, changed, tokens

    def __repr__(self):
        return "Plan(%s: %s)" % (self.verdict, self.why)


def tokens(text):
    """The page as a flat list of (kind, raw, visible): kind is tag, end, block (script, style, comment, title), word or space.
    visible = it sits in the page body (not the <head>)."""
    out, in_head = [], False
    for piece in _TOKEN.split(text):
        if not piece:
            continue
        if piece.startswith("<"):
            low = piece[:12].lower()
            if low.startswith("<head") and not low.startswith("<header"):
                in_head = True
            elif low.startswith("</head") or low.startswith("<body"):
                in_head = False
            if low.startswith(("<!--", "<script", "<style", "<title", "<!")) and not low.startswith("<textarea"):
                out.append(("block", piece, not in_head))
            elif piece.startswith("</"):
                out.append(("end", piece, not in_head))
            else:
                out.append(("tag", piece, not in_head))
        else:
            for w in re.split(r"(\s+)", piece):
                if w:
                    out.append(("space" if w.isspace() else "word", w, not in_head))
    return out


def _key(t):
    kind, raw, _ = t
    if kind == "space":
        return " "
    if kind in ("tag", "end", "block"):
        return re.sub(r"\s+", " ", raw.strip())
    return raw


def _visible_keys(toks):
    """The page as a person could tell it apart: no whitespace, no comments, no tab title."""
    return tuple(_key(t) for t in toks if t[0] != "space" and not (t[0] == "block" and (t[1].startswith("<!--") or t[1][:6].lower() == "<title")))


def _changed_vs(a, b):
    """Positions in a that are not matched in b, and positions in a where something of b is missing (a gap)."""
    ka, kb = [_key(t) for t in a], [_key(t) for t in b]
    # the same start and end are cut off first: most differences are local, so the slow matcher only sees the middle
    lo, n = 0, min(len(ka), len(kb))
    while lo < n and ka[lo] == kb[lo]:
        lo += 1
    hi = 0
    while hi < n - lo and ka[len(ka) - 1 - hi] == kb[len(kb) - 1 - hi]:
        hi += 1
    ma, mb = ka[lo:len(ka) - hi], kb[lo:len(kb) - hi]
    # a big scattered middle: the quick (approximate) matcher, so a fork never waits seconds here
    sm = difflib.SequenceMatcher(None, ma, mb, autojunk=len(ma) * len(mb) > SLOW_PAIRS)
    changed, gaps = set(), set()
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            continue
        if i2 > i1:
            changed.update(range(lo + i1, lo + i2))
        elif any(b[lo + j][0] in ("word", "tag") and b[lo + j][2] for j in range(j1, j2)):
            gaps.add(lo + i1)
    return changed, gaps


def _seen(t):
    """Would a person see this token change? Words and start tags in the body. Spaces and end tags alone never count."""
    return t[2] and t[0] in ("word", "tag")


def plan(htmls, ref=None):
    toks = [tokens(h) for h in htmls]
    others = [[tokens(ref)] for _ in htmls] if ref is not None else [[toks[j] for j in range(len(toks)) if j != i] for i in range(len(toks))]
    changed = []
    wide = None
    for i, a in enumerate(toks):
        c, g = set(), set()
        for b in others[i]:
            ci, gi = _changed_vs(a, b)
            c |= ci
            g |= gi
        changed.append((c, g))
        for k in c:
            kind, raw, visible = a[k]
            if kind == "block" and not raw.startswith("<!--") and not raw[:6].lower() == "<title":
                wide = wide or ("a %s differs" % ("stylesheet" if raw[:6].lower() == "<style" else "script"))
            elif kind == "tag" and not visible:
                wide = wide or "the <head> differs (%s)" % re.sub(r"\s+", " ", raw)[:60]
    if ref is not None:
        same = [i for i, (c, g) in enumerate(changed) if not any(_seen(toks[i][k]) for k in c) and not g
                and not any(toks[i][k][0] == "block" and not toks[i][k][1].startswith("<!--") and toks[i][k][1][:6].lower() != "<title" for k in c)]
        if same:
            return Plan("same", "option %s is the current page with nothing a person can see changed"
                        % ", ".join(str(i + 1) for i in same), changed, toks)
    elif not wide and not any(_seen(toks[i][k]) for i, (c, g) in enumerate(changed) for k in c) and not any(g for _, g in changed):
        return Plan("same", "the options differ only where nobody can see it (whitespace, comments or the tab title)", changed, toks)
    if len(htmls) > 1:                                   # also in a refine round: two variants the same as EACH OTHER
        keys = [_visible_keys(a) for a in toks]
        if len(set(keys)) < len(keys):
            i, j = next((i, j) for i in range(len(keys)) for j in range(i + 1, len(keys)) if keys[i] == keys[j])
            return Plan("same", "options %d and %d are the same page to the eye" % (i + 1, j + 1), changed, toks)
    if wide:
        return Plan("wide", wide + ": the cards show the whole page", changed, toks)
    return Plan("local", "the options differ inside the page: each card is framed on that part", changed, toks)


def _mark_tag(raw):
    if "data-ghost-diff" in raw:
        return raw
    return re.sub(r"\s*(/?)>$", r" data-ghost-diff\1>", raw, count=1)


def _marked(toks, changed, gaps):
    """The page with every changed word wrapped (runs of words, not across tags), changed start tags flagged, and gaps placed."""
    out, i, n, svg = [], 0, len(toks), 0
    last_tag = None
    while i < n:
        kind, raw, vis = toks[i]
        if i in gaps and vis and not svg:
            out.append('<span data-ghost-gap></span>')
        if kind == "tag" and _VOID_SVG.match(raw):
            svg += 1
        elif kind == "end" and raw[:5].lower() == "</svg":
            svg = max(0, svg - 1)
        if kind == "word" and vis and i in changed:
            if svg:                                   # <mark> does not draw inside an svg: flag the svg element holding the word
                if last_tag is not None:
                    out[last_tag] = _mark_tag(out[last_tag])
                out.append(raw)
                i += 1
                continue
            j, run = i, []
            while j < n and toks[j][0] in ("word", "space") and (toks[j][0] == "space" or j in changed):
                run.append(j)
                j += 1
            while run and toks[run[-1]][0] == "space":
                run.pop()
            out.append('<mark class="ghost-diff">' + "".join(toks[k][1] for k in run) + "</mark>")
            i = run[-1] + 1
            continue
        if kind == "tag" and vis and i in changed and not raw[:5].lower() in ("<html", "<body"):
            raw = _mark_tag(raw)
        out.append(raw)
        if kind == "tag":
            last_tag = len(out) - 1
        i += 1
    return "".join(out)


FOCUS_CSS = """
mark.ghost-diff{background:none;color:inherit;font:inherit;padding:0 .08em;border-radius:.18em;
  box-shadow:inset 0 -.42em 0 rgba(255,196,0,.55),0 0 0 2px rgba(255,196,0,.9)}
html.ghost-full mark.ghost-diff{box-shadow:none;padding:0}
body.ghost-focus{transform-origin:0 0}
.ghost-chip{position:fixed;z-index:2147483647;font:600 26px/1.2 -apple-system,system-ui,sans-serif;color:#fff;
  background:rgba(10,10,10,.86);border:1px solid rgba(255,255,255,.35);border-radius:10px;padding:10px 16px;pointer-events:none;
  box-sizing:border-box;max-width:min(1100px,calc(100vw - 36px));white-space:nowrap;overflow:hidden;text-overflow:ellipsis;letter-spacing:0}
#ghost-label{top:18px;left:18px}
#ghost-where{bottom:18px;right:18px;font-weight:500;font-size:20px;color:rgba(255,255,255,.85)}
/* lane 19e: a section card outlines its part and dims the rest, so each part's picture is visibly its own; a part that cannot be
   framed says its name large over the dimmed page instead of passing the top of the page off as it */
#ghost-spot{position:absolute;z-index:2147483646;pointer-events:none;border-radius:8px;outline:6px solid #3783f0;outline-offset:-6px;
  box-shadow:0 0 0 300vmax rgba(10,10,12,.58)}
html.ghost-full #ghost-spot{display:none}
/* lane 20b: a small change outlined on the whole page: a thin accent line (its width is set in page pixels so it draws ~3 px on the card) */
#ghost-outline{position:absolute;z-index:2147483646;pointer-events:none;border-radius:6px;outline:3px solid #3783f0;outline-offset:4px}
#ghost-lost{position:fixed;inset:0;z-index:2147483646;pointer-events:none;background:rgba(10,10,12,.66);display:flex;flex-direction:column;
  align-items:center;justify-content:center;gap:22px;padding:60px;text-align:center;color:#fff;font:700 84px/1.08 -apple-system,system-ui,sans-serif;letter-spacing:-.02em}
#ghost-lost small{font:500 28px/1.35 -apple-system,system-ui,sans-serif;color:rgba(255,255,255,.8);letter-spacing:0}
html.ghost-full #ghost-lost{display:none}
html.ghost-slice-n .ghost-chip,html.ghost-slice-n #ghost-lost{display:none}
"""

FOCUS_JS = r"""
(function(){
  var DWELL=%(dwell)d, MAXZ=%(maxz)s, LOCAL=%(local)s, LABEL=%(label)s, SEL=%(sel)s, RETRIES=%(retries)d, RETRY_MS=%(retry_ms)d, AUTO=%(auto)s;
  // lane 21c: ?ghost-slice=K draws the K-th screen of a tall card (ghost/cardcheck.py stacks them into one picture that scrolls inside
  // the card); ?ghost-fit=page shrinks a whole page to fit one screen again (only the look-alike check uses it, so a change far down a
  // long page still counts there)
  var Q=location.search||'', SLICE=+((/[?&]ghost-slice=(\d+)/.exec(Q)||[])[1]||0), FITPAGE=/[?&]ghost-fit=page/.test(Q), PAD=24;
  var reduce = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  var d=document, html=d.documentElement, body=d.body, focusT='', fullT='', timer=null, state={};
  function chip(id, text){ var c=d.createElement('div'); c.id=id; c.className='ghost-chip'; c.textContent=text; html.appendChild(c); return c; }
  function rectOf(els){ var x0=1e9,y0=1e9,x1=-1e9,y1=-1e9,n=0;
    els.forEach(function(e){ var r=e.getBoundingClientRect(); if(!r.width&&!r.height&&!e.hasAttribute('data-ghost-gap')) return;
      x0=Math.min(x0,r.left); y0=Math.min(y0,r.top); x1=Math.max(x1,r.right); y1=Math.max(y1,r.bottom); n++; });
    return n ? {x:x0+scrollX, y:y0+scrollY, w:Math.max(x1-x0,1), h:Math.max(y1-y0,1)} : null; }
  function common(els){ var a=els[0]; if(!a) return null; a=a.parentElement||a;
    while(a && a!==body && !els.every(function(e){ return a.contains(e); })) a=a.parentElement; return a; }
  // lane 19b: a page that scrolls inside a shell (the document itself does not scroll): every scrolling box around the section is
  // scrolled until the section sits at its top, so the section is on screen before it is measured and framed
  function reveal(el){
    // lane 19f: the body itself counts (html/body 100vh with the body as the scroller), or the card frames a blank, shifted body
    for(var a=el.parentElement; a && a!==html; a=a.parentElement){
      var oy=getComputedStyle(a).overflowY;
      if((oy==='auto'||oy==='scroll'||oy==='overlay') && a.scrollHeight>a.clientHeight+1)
        a.scrollTop += el.getBoundingClientRect().top - a.getBoundingClientRect().top;
    }
  }
  // a section card: 'ok' = the selector found a drawn element and the card is framed on it; 'invalid' = not a CSS selector;
  // 'missing' = nothing drawn matches (yet). The answer is also written on <html data-ghost-section>, where ghost/cardcheck.py reads it.
  function frame(){
    var st='ok';
    if(SEL){ var found; try{ found=d.querySelectorAll(SEL); }catch(e){ found=null; st='invalid'; }
      // lane 19f: only the first DRAWN match is the section (a hidden phone copy before it is not); none drawn = missing
      if(found){ var hit=[].filter.call(found, drawn)[0]; if(hit) hit.setAttribute('data-ghost-diff',''); else st='missing'; } }
    state.box=null;
    var t=measure();
    focusT = (st==='ok' && t) || '';
    if(SEL && st==='ok' && !state.box) st='missing';       // it matched, but nothing of it is drawn (display:none, no size)
    apply(focusT, false);
    if(SEL && st==='ok' && !onCard(d.querySelector('[data-ghost-diff]'))){ st='missing'; focusT=''; apply('', false); }  // never ok on a blank frame
    if(SEL) html.setAttribute('data-ghost-section', st);
    // lane 32 (ghost/cardcheck.py): a change none of whose parts is drawn (hidden, display:none) is said on <html data-ghost-undrawn>
    var ch=LOCAL && !SEL ? [].slice.call(d.querySelectorAll('mark.ghost-diff,[data-ghost-diff],[data-ghost-gap]')) : [];
    if(ch.length && !rectOf(ch)) html.setAttribute('data-ghost-undrawn','1'); else html.removeAttribute('data-ghost-undrawn');
    html.setAttribute('data-ghost-tall', String(Math.max(state.vh||innerHeight, Math.ceil(focusT ? (state.tall||0) : (state.vh||innerHeight)))));
    return st;
  }
  function drawn(e){ var r=e.getBoundingClientRect(); return r.width>0 && r.height>0 && getComputedStyle(e).visibility!=='hidden'; }
  // lane 19f: what the eye sees in the middle of the framed section is the section itself (not a blank or shifted page)
  function onCard(e){ if(!e) return false; var r=e.getBoundingClientRect(),
      x0=Math.max(r.left,0), x1=Math.min(r.right,innerWidth), y0=Math.max(r.top,0), y1=Math.min(r.bottom,innerHeight);
    if(x1<=x0 || y1<=y0) return false;
    var h=d.elementFromPoint((x0+x1)/2,(y0+y1)/2);   // its own box, or something laid over it, is fine; a box around it = blank
    return !h || h===e || !h.contains(e); }
  function measure(){
    var vw=innerWidth, vh=innerHeight, docW=Math.max(html.scrollWidth, vw), docH=Math.max(html.scrollHeight, body?body.scrollHeight:0, vh);
    // lane 21c (finding 39, his Test C): a long page shrunk to fit the card's HEIGHT was a thin unreadable strip. A whole page now fits
    // the card's WIDTH and runs on below (the card scrolls through it); only the look-alike check still fits it to one screen
    var full=FITPAGE ? Math.min(1, vh/docH, vw/docW) : Math.min(1, vw/docW);
    fullT='translate('+((vw-docW*full)/2)+'px,0px) scale('+full+')';
    state={vw:vw, vh:vh, docH:docH, docW:docW, full:full, tall:Math.ceil(docH*full)};
    if(!LOCAL) return SEL ? null : fullT;          // lane 20b: a whole page is drawn whole at rest (lane 21c: at the card's width)
    var els=[].slice.call(d.querySelectorAll('mark.ghost-diff,[data-ghost-diff],[data-ghost-gap]'));
    if(!els.length) return null;
    if(SEL) reveal(els[0]);
    var r=rectOf(els); if(!r) return null;
    { var b0=body.getBoundingClientRect(), bs=getComputedStyle(body);     // lane 20b: every card (the outline uses it too)   // lane 19e: the part itself, outlined on its card, in the
      state.rect={x:r.x-(b0.left+scrollX)-(parseFloat(bs.borderLeftWidth)||0)+body.scrollLeft, y:r.y-(b0.top+scrollY)-(parseFloat(bs.borderTopWidth)||0)+body.scrollTop, w:r.w, h:r.h}; }  // body's own coordinates (measured before the frame's transform)
    // context: climb from the marks to the block that holds them, while it still fits the card
    var c=common(els), box=r;
    while(c && c!==body){ var cr=c.getBoundingClientRect();
      if(cr.width>vw*0.5 || cr.height>vh*0.35) break;
      box={x:cr.left+scrollX, y:cr.top+scrollY, w:cr.width, h:cr.height}; c=c.parentElement; }
    if(box!==r){ box={x:Math.min(box.x,r.x), y:Math.min(box.y,r.y), w:0, h:0, x1:Math.max(box.x+box.w,r.x+r.w), y1:Math.max(box.y+box.h,r.y+r.h)};
      box.w=box.x1-box.x; box.h=box.y1-box.y; }
    if(box.w<vw*0.3){ var cx=box.x+box.w/2; box.w=vw*0.3; box.x=cx-box.w/2; }
    if(box.h<vh*0.18){ var cy=box.y+box.h/2; box.h=vh*0.18; box.y=cy-box.h/2; }
    state.mark=state.rect;
    if(!SEL){
      // lane 21c: a change inside ONE section (his hero, his pricing) is shown as that section, filling the card's width, the change
      // outlined in it; a change spread over the page (or no section around it) is the whole page at the card's width (lane 20b)
      var reg=AUTO ? region(els) : null;
      if(!reg){ state.zoom=full; state.box=r; return fullT; }   // lane 20b: never zoomed in on the change: the WHOLE page, it outlined
      var rr=reg.getBoundingClientRect();
      box={x:rr.left+scrollX, y:rr.top+scrollY, w:rr.width, h:rr.height};
      state.auto=true; state.region=bodyRect(box);
    }
    // lane 21c: the section fills the card's WIDTH (readable, never shrunk to fit its height), its top at the top of the card; a section
    // taller than the card runs on below and the card scrolls through it (it was fitted to the card's height: a strip again)
    var padX=box.w>=vw*0.9 ? 0 : 40, s=Math.min(MAXZ, vw/(box.w+2*padX));
    state.zoom=s; state.box=box;
    var tx=(vw-box.w*s)/2-box.x*s, ty=PAD-box.y*s;
    tx=Math.min(0, Math.max(tx, vw-docW*s)); ty=Math.min(0, Math.max(ty, Math.min(0, vh-docH*s)));
    state.tall=Math.ceil(Math.min((box.y+box.h)*s+ty+PAD, docH*s+ty));
    return 'translate('+tx+'px,'+ty+'px) scale('+s+')';
  }
  function bodyRect(r){ var b0=body.getBoundingClientRect(), bs=getComputedStyle(body);   // a page rect in the body's own coordinates
    return {x:r.x-(b0.left+scrollX)-(parseFloat(bs.borderLeftWidth)||0)+body.scrollLeft, y:r.y-(b0.top+scrollY)-(parseFloat(bs.borderTopWidth)||0)+body.scrollTop, w:r.w, h:r.h}; }
  // lane 21c: the section a change sits in: the nearest block around ALL the marks that is a section of the page (a <section>, <header>,
  // <footer>, <nav>, <article>, <aside>, <form>, a block with an id, or a child of <body> or <main>) at least half the page wide and a
  // quarter of a card tall (a lone heading is not a section: it climbs on). None when the marks only meet at <body> or <main>, or the
  // block is most of the page: then the card is the whole page
  function region(els){
    var c=common(els), docH=state.docH||html.scrollHeight;
    for(var a=c; a && a!==body && a!==html; a=a.parentElement){
      if(a.tagName==='MAIN') return null;
      var rr=a.getBoundingClientRect(), p=a.parentElement;
      var sectionish=/^(SECTION|HEADER|FOOTER|NAV|ARTICLE|ASIDE|FORM)$/.test(a.tagName) || !!a.id || p===body || (p && p.tagName==='MAIN');
      if(sectionish && rr.width>=innerWidth*0.5 && rr.height>=innerHeight*0.25) return rr.height>docH*0.7 ? null : a;
    }
    return null;
  }
  function spot(r){
    var old=d.getElementById('ghost-spot'); if(old) old.remove();
    var s=d.createElement('div');
    s.id='ghost-spot';                               // the body is the frame's transformed box, so the outline moves and zooms with it
    s.style.left=r.x+'px'; s.style.top=r.y+'px';
    s.style.width=r.w+'px'; s.style.height=r.h+'px';
    body.appendChild(s);
  }
  function outline(r){                              // lane 20b: in the body's own coordinates, like spot(); scaled with the page
    var k=state.full||1, o=d.getElementById('ghost-outline'); if(o) o.remove();
    if(r.w*r.h > 0.5*(state.docW||innerWidth)*(state.docH||innerHeight)) return;    // the whole page changed: nothing small to point at
    o=d.createElement('div'); o.id='ghost-outline';
    o.style.left=r.x+'px'; o.style.top=r.y+'px'; o.style.width=r.w+'px'; o.style.height=r.h+'px';
    o.style.outlineWidth=Math.max(2,3/k)+'px'; o.style.outlineOffset=Math.max(4,4/k)+'px';
    body.appendChild(o);
  }
  function lostName(){
    if(d.getElementById('ghost-lost')) return;
    var o=d.createElement('div'); o.id='ghost-lost'; o.textContent=LABEL||SEL;
    var m=d.createElement('small'); m.textContent='This part could not be found on the page ('+SEL+'), so it cannot be framed'; o.appendChild(m);
    html.appendChild(o);
  }
  function apply(t, animate){
    if(!body) return;
    body.style.transition = animate && !reduce ? 'transform 260ms cubic-bezier(0.22,1,0.36,1)' : 'none';
    // lane 21c: screen K of a tall card is the same view moved up K screens
    body.style.transform = SLICE ? 'translate(0px,'+(-SLICE*innerHeight)+'px) '+(t||'') : (t || 'none');
  }
  function setup(){
    if(!body) return;
    body.classList.add('ghost-focus');
    var ZTXT = 'This section \u00b7 O opens the whole page';
    if(SLICE) html.classList.add('ghost-slice-n');   // lane 21c: a later screen of a tall card: the tags sit on the first screen only
    if(LABEL) chip('ghost-label', LABEL);
    var where = chip('ghost-where', ''), tries=0, lost=false;
    // lane 19b: a section that is not there yet (drawn by a script after load) is looked for again for a second; one that never
    // comes is SAID on the card, never passed off as the top of the page
    (function settle(){
      var st = frame();
      if(SEL && st==='missing' && tries++ < RETRIES){ setTimeout(settle, RETRY_MS); return; }
      lost = !!SEL && st!=='ok';
      if(lost) ZTXT = 'Section not found: '+SEL+' \u00b7 this is the top of the page';
      if(SEL && st==='ok' && state.rect) spot(state.rect);
      if(!SEL && state.auto && state.region) spot(state.region);
      if(!SEL && state.mark) outline(state.mark);
      if(lost) lostName();
      var zoomed = (!!SEL || !!state.auto) && !!focusT;   // lane 20b: only a section card is framed; a whole page needs no tag
      where.textContent = zoomed || lost ? ZTXT : 'Full page';
      where.style.display = zoomed || lost ? '' : 'none';
      window.__ghostState = {focused: zoomed, whole: !SEL && !state.auto, zoom: state.zoom||1, box: state.box||null, full: state.full, label: LABEL,
                             section: SEL ? st : null, auto: !!state.auto, tall: +html.getAttribute('data-ghost-tall'), slice: SLICE};
    })();
    window.__ghostHover = function(on, now){
      clearTimeout(timer);
      if(!SEL && !state.auto) return;               // lane 20b: a whole page is already whole: hovering changes nothing
      if(!on && !html.classList.contains('ghost-full')) return;
      if(on){ timer=setTimeout(function(){ html.classList.add('ghost-full'); apply(fullT, !now); where.textContent='Full page'; where.style.display=''; }, now?0:DWELL); }
      else { html.classList.remove('ghost-full'); apply(focusT, true);
        where.textContent = zoomed || lost ? ZTXT : 'Full page';
        if(!zoomed && !lost) where.style.display = 'none'; }
    };
  }
  if(d.readyState==='complete') setTimeout(setup, 60); else window.addEventListener('load', function(){ setTimeout(setup, 60); });
})();
"""


def _inject(page, css, js):
    style = "<style>%s</style>" % css
    script = "<script>%s</script>" % js
    if re.search(r"</head\s*>", page, re.I):
        page = re.sub(r"</head\s*>", lambda m: style + m.group(0), page, count=1, flags=re.I)
    else:
        page = style + page
    if re.search(r"</body\s*>", page, re.I):
        idx = [m.start() for m in re.finditer(r"</body\s*>", page, re.I)][-1]
        return page[:idx] + script + page[idx:]
    return page + script


def base_tag(page, base):
    """Put <base href> first in the head, so a page saved from a running app loads its own CSS, scripts and data from there."""
    tag = '<base href="%s">' % html_mod.escape(base, quote=True)
    m = re.search(r"<head[^>]*>", page, re.I)
    if m:
        return page[:m.end()] + tag + page[m.end():]
    return tag + page


def whole(page, label=None):
    """One page shown as it is (the "Satisfied with this?" card): no marks, the full page when the card is hovered."""
    return _inject(page, FOCUS_CSS, _js(False, label))


SECTION_RETRIES, SECTION_RETRY_MS = 10, 100      # a section drawn late is looked for again this often: 1 s in all, inside the
                                                 # 1.5 s the headless shell gives a page before its picture (ghost/cardcheck.py)


def section(page, selector, label=None):
    """One section of a finished page as its own card: framed on the element the CSS selector finds, the full page on hover.
    The page says on <html data-ghost-section> whether it found it: "ok", "missing" or "invalid" (lane 19b)."""
    return _inject(page, FOCUS_CSS, _js(True, label, selector))


def _js(local, label=None, selector=None, auto=False):
    esc = lambda v: json.dumps(v).replace("</", "<\\/")
    return FOCUS_JS % {"dwell": HOVER_DWELL_MS, "maxz": MAX_ZOOM, "local": "true" if local else "false", "label": esc(label), "sel": esc(selector),
                       "retries": SECTION_RETRIES, "retry_ms": SECTION_RETRY_MS, "auto": "true" if auto else "false"}


def prepare(htmls, ref=None, labels=None, p=None):
    """The HTML the window shows, one per option: each page whole, its change outlined. A plan of "same" is drawn whole too (lane 20b:
    the caller warns; it used to raise ValueError and refuse the fork)."""
    p = p or plan(htmls, ref)
    out = []
    for i, h in enumerate(htmls):
        label = (labels[i] if labels and i < len(labels) else None) or None
        if p.verdict == "local":
            c, g = p.changed[i]
            h = _marked(p.tokens[i], c, g)
        # lane 21c: a change inside one section is framed on that section (auto); a change across the page stays the whole page
        out.append(_inject(h, FOCUS_CSS, _js(p.verdict == "local", label, auto=p.verdict == "local")))   # lane 20b: "same" is drawn whole
    return out
