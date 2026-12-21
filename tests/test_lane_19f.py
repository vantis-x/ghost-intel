"""Lane 19f (outside review of lane 19b, findings 2 and 3): `ask --section` frames the section it reports, or says it is not there.
  1. The first match is hidden (a mobile copy, display:none) and the visible one sits below the fold in a scroll shell: the card
     frames the VISIBLE match, never the top of the page while reporting ok.
  2. The BODY is the scroller (html/body 100vh, body overflow scroll): the body is scrolled to the section, so the card is not blank.
Each card is drawn in the headless shell; a probe on the page reads what is really under the middle of the framed section."""
import json, os, re, subprocess, tempfile, unittest
from tests.support import patient

from tests.test_wire_every_popup import SHELL
from ghost import cardcheck, focus

FILLER = "".join('<p style="height:120px;margin:0">Filler row %d</p>' % i for i in range(30))

# After the card has settled, write down what the eye sees in the middle of the first VISIBLE match (or nothing, if none is visible).
PROBE = """<script>setTimeout(function(){
  var els=[].slice.call(document.querySelectorAll(%s)), el=null;
  for(var i=0;i<els.length;i++){ var b=els[i].getBoundingClientRect(); if(b.width&&b.height){ el=els[i]; break; } }
  var out={section: document.documentElement.getAttribute('data-ghost-section'), seen:false};
  if(el){ var r=el.getBoundingClientRect(), x0=Math.max(r.left,0), x1=Math.min(r.right,innerWidth), y0=Math.max(r.top,0), y1=Math.min(r.bottom,innerHeight);
    if(x1>x0 && y1>y0){ var hit=document.elementFromPoint((x0+x1)/2,(y0+y1)/2); out.seen=!!hit && el.contains(hit); } }
  document.documentElement.setAttribute('data-probe', JSON.stringify(out));
}, 2000);</script>"""


def shell_page(body_css, html_css="", wrap=False):
    inner = (FILLER + '<section class="promo" style="height:200px;background:#3783f0;color:#fff">Spring sale</section>' + FILLER)
    hidden = '<section class="promo" style="display:none">Spring sale (phone)</section>'
    if wrap:
        inner = '<div class="shell" style="height:100vh;overflow:auto">' + hidden + inner + '</div>'
    return ('<!doctype html><html style="%s"><head><meta charset="utf-8"></head><body style="%s">%s</body></html>'
            % (html_css, body_css, inner))


@unittest.skipUnless(SHELL, "needs the headless shell to draw the cards")
class TestSectionFraming(unittest.TestCase):
    def probe(self, page, selector):
        html = focus.section(page, selector, "Change: Promo")
        html = html.replace("</body>", PROBE % json.dumps(selector) + "</body>")
        work = tempfile.mkdtemp()
        origin = cardcheck._Origin(work)
        try:
            with open(os.path.join(work, "c0.html"), "w") as f:
                f.write(origin.page(html))
            r = subprocess.run([SHELL, "--disable-gpu", "--user-data-dir=" + os.path.join(work, "d"), "--window-size=1280,800",
                                "--virtual-time-budget=4000", "--dump-dom", "%s/__ghost/c0.html" % origin.url], capture_output=True, timeout=patient(60))
        finally:
            origin.close()
        dom = r.stdout.decode("utf-8", "replace")
        m = re.search(r"data-probe=\"([^\"]*)\"", dom)
        self.assertTrue(m, "the probe never ran")
        return json.loads(m.group(1).replace("&quot;", '"').replace("&amp;", "&"))

    def assertFramedOrSaid(self, got):
        if got["section"] == "ok":
            self.assertTrue(got["seen"], "the card reports ok but the section is not on it: %r" % got)
        else:
            self.assertEqual(got["section"], "missing", got)

    def test_a_hidden_first_match_frames_the_visible_one(self):
        got = self.probe(shell_page("margin:0", wrap=True), ".promo")
        self.assertEqual(got["section"], "ok", got)
        self.assertTrue(got["seen"], "the visible match is not on the card: %r" % got)

    def test_only_hidden_matches_say_the_section_was_not_found(self):
        page = shell_page("margin:0", wrap=True).replace('class="promo" style="height:200px', 'class="promo" style="display:none;height:200px')
        got = self.probe(page, ".promo")
        self.assertEqual(got["section"], "missing", got)

    def test_a_body_scroller_is_scrolled_to_the_section(self):
        got = self.probe(shell_page("margin:0;height:100vh;overflow-y:scroll", "height:100vh;overflow:hidden"), ".promo")
        self.assertEqual(got["section"], "ok", got)
        self.assertTrue(got["seen"], "the card is blank or off the section: %r" % got)

    def test_a_plain_page_still_frames_its_section(self):
        got = self.probe(shell_page("margin:0"), ".promo")
        self.assertEqual(got["section"], "ok", got)
        self.assertTrue(got["seen"], got)

    def test_never_ok_on_a_blank_frame(self):
        for page in (shell_page("margin:0", wrap=True), shell_page("margin:0;height:100vh;overflow-y:scroll", "height:100vh;overflow:hidden")):
            self.assertFramedOrSaid(self.probe(page, ".promo"))


if __name__ == "__main__":
    unittest.main()
