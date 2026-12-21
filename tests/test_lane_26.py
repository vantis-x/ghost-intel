"""Lane 26: a good intent line never vanishes (ghost/intent.py, behind GHOST_INTENT_FILES, default off). Fake model only.

The rule, in one sentence: a line leaves an intent file only for a reason the evidence shows (a real card it does not rest on went
against it, it was merged into a line that then holds all its cards, or the cap cut it as the weakest by backing), never because the
writer did not mention it this time; and every note ends up behind a line or on a short "left out, why" list beside the file.

Cases the brief does not name (written before the build): a reply with no lines at all; a sharpen that drops a card; a merge into a line
that does not exist, into itself, or into a line that is removed; a merge chain; a removal that cites the line's own card, another
project's card or a made-up card; old words with no id; a made-up id; a new line holding all the cards of a line it did not mention (and
one holding the only card of a one-card line); a cited note the model also lists as left out; a card with no note; a project with no
file; a general line another project's writer does not mention; a general line removed by a card; a group of one project; a group an
existing line already covers; a general file written by lane 25 (no ids); ties at the cap; for-everything wordings about one screen.
"""
import json, os, re

from tests.test_lane_25 import Base, GOOD, TWO, answer, ev, gline, pline
from ghost import intent


def do(lid, act, **kw):
    return dict({"id": lid, "do": act}, **kw)


def reply(lines=(), glines=(), pdo=(), gdo=(), groups=(), pleft=(), gleft=(), **kw):
    a = answer(lines, glines, **kw)
    a["project"].update(do=list(pdo), left_out=list(pleft))
    a["general"].update(do=list(gdo), groups=list(groups), left_out=list(gleft))
    return a


class Lines(Base):
    def saved(self, project="harbor-dashboard"):
        return self.state.read_json("intent/%s.json" % project, {}) or {}

    def gsaved(self):
        return self.state.read_json("intent/general.json", {}) or {}

    def ids(self, project="harbor-dashboard"):
        return {l["id"]: l for l in self.saved(project).get("lines") or []}

    def cards(self, line):
        return {x["card"] for x in line["evidence"]}

    def row(self, text, what):
        return next((l for l in text.splitlines() if what in l), None)


class TestUnmentionedLinesStay(Lines):
    def test_a_reply_with_no_lines_keeps_every_line_word_for_word(self):
        self.harbor()
        self.run_writer(reply(GOOD, [TWO]))
        before_p, before_g = self.project_text(), self.general_text()
        self.run_writer(reply([], []))
        for what in ("Make the day readable", "Feel made for this shop", "Lead with the total"):
            self.assertEqual(self.row(self.project_text(), what), self.row(before_p, what))
        self.assertEqual(self.row(self.general_text(), "A single focus"), self.row(before_g, "A single focus"))

    def test_keep_and_sharpen(self):
        self.harbor()
        self.run_writer(reply(GOOD))
        sharp = pline("Make the whole day readable in one look", "the barber checks between clients", [ev("aaa003")], id="I1")
        self.run_writer(reply([sharp], pdo=[do("I1", "sharpen"), do("I2", "keep")]))
        t, lines = self.project_text(), self.ids()
        self.assertIn("Make the whole day readable in one look", t)
        self.assertNotIn("Make the day readable in one look", t)
        self.assertEqual(self.cards(lines["I1"]), {"aaa001", "aaa003"})        # a sharpen never drops a card
        self.assertIn("Feel made for this shop", t)
        self.assertIn("Lead with the total", t)
        self.assertEqual(sorted(lines), ["I1", "I2", "I3"])

    def test_old_words_with_no_id_are_the_same_line_not_a_second_one(self):
        self.harbor()
        self.run_writer(reply(GOOD))
        self.run_writer(reply(GOOD))
        self.assertEqual(sorted(self.ids()), ["I1", "I2", "I3"])
        self.assertEqual(self.project_text().count("Feel made for this shop"), 1)

    def test_a_made_up_id_is_a_new_line_and_never_overwrites_an_old_one(self):
        self.harbor()
        self.run_writer(reply(GOOD))
        new = [pline("Show the money first thing", "he opens it for the total", [ev("aaa002")], id="I7"),
               pline("Booking in two taps", "a client waits at the chair", [ev("aaa001")])]
        self.run_writer(reply(new))
        lines = self.ids()
        self.assertEqual(len(lines), 5)
        self.assertEqual(lines["I1"]["what"], "Make the day readable in one look")
        self.assertIn("Booking in two taps", [l["what"] for l in lines.values()])

    def test_a_new_line_on_exactly_the_cards_of_an_unmentioned_line_takes_it_in_but_a_wider_or_one_card_match_does_not(self):
        self.harbor()
        self.run_writer(reply(GOOD))
        same = pline("The day reads in one look", "one glance between clients", [ev("aaa001"), ev("aaa003")])
        wide = pline("The day and the money read in one look", "x", [ev("aaa001"), ev("aaa003"), ev("aaa002")])
        self.run_writer(reply([wide]))
        whats = [l["what"] for l in self.ids().values()]
        self.assertIn("Make the day readable in one look", whats)             # more cards than it: maybe another aim, so it stays
        self.run_writer(reply([same]))
        whats = [l["what"] for l in self.ids().values()]
        self.assertNotIn("Make the day readable in one look", whats)          # the same two cards: that line written again
        self.assertIn("Feel made for this shop", whats)                       # one card: never taken in by a guess
        self.assertIn("Lead with the total, detail below", whats)


class TestMergeAndRemove(Lines):
    def test_a_merge_moves_its_cards_into_the_line_that_holds_its_aim(self):
        self.harbor()
        self.run_writer(reply(GOOD))
        self.run_writer(reply([], pdo=[do("I2", "merge", into="I1")]))
        lines = self.ids()
        self.assertNotIn("I2", lines)
        self.assertEqual(self.cards(lines["I1"]), {"aaa001", "aaa002", "aaa003"})
        self.assertNotIn("Feel made for this shop", self.project_text())

    def test_a_merge_into_nothing_into_itself_or_into_a_removed_line_is_refused(self):
        self.harbor()
        self.card("harbor-dashboard", "f20261214000020-aaa020", "no, show the money as a list after all")
        self.run_writer(reply(GOOD))
        self.run_writer(reply([], pdo=[do("I1", "merge", into="I9"), do("I2", "merge", into="I2"),
                                       do("I3", "remove", card="aaa020"), do("I1", "merge", into="I3")]))
        lines = self.ids()
        self.assertIn("I1", lines)
        self.assertIn("I2", lines)
        self.assertNotIn("I3", lines)

    def test_a_merge_chain_ends_in_one_line_holding_every_card(self):
        self.harbor()
        self.run_writer(reply(GOOD))
        self.run_writer(reply([], pdo=[do("I3", "merge", into="I2"), do("I2", "merge", into="I1")]))
        lines = self.ids()
        self.assertEqual(sorted(lines), ["I1"])
        self.assertEqual(self.cards(lines["I1"]), {"aaa001", "aaa002", "aaa003"})

    def test_a_removal_needs_a_real_later_card_of_this_project_the_line_does_not_rest_on(self):
        """Refused: a made-up card, the line's own card, another project's card, an earlier card than the line's own."""
        self.harbor()
        self.card("harbor-dashboard", "f20261214000020-aaa020", "no, it can feel like any tool, speed matters more")
        self.run_writer(reply(GOOD))
        for card in ("zzz999", "aaa002", "bbb001", "aaa001"):
            self.run_writer(reply([], pdo=[do("I2", "remove", card=card)]))
            self.assertIn("I2", self.ids(), card)
        self.run_writer(reply([], pdo=[do("I2", "remove", card="aaa020")]))
        self.assertNotIn("I2", self.ids())
        self.assertNotIn("Feel made for this shop", self.project_text())
        self.assertIn("aaa020", self.saved()["left_out"]["aaa002"])           # its note is on the left-out list, with the card why


class TestEveryNoteHasAPlace(Lines):
    def test_every_note_is_behind_a_line_or_left_out_with_why(self):
        self.harbor()
        self.card("harbor-dashboard", "f20261214000021-aaa021", "Perfect. Now move it up a bit")
        self.card("harbor-dashboard", "f20261214000022-aaa022", "the header text is too small")
        self.run_writer(reply(GOOD, [TWO], pleft=[{"card": "aaa021", "why": "a placement tweak, no aim"},
                                                  {"card": "aaa001", "why": "already said"}]))
        left = self.saved()["left_out"]
        self.assertEqual(left["aaa021"], "a placement tweak, no aim")
        self.assertIn("aaa022", left)                                          # not used and no reason given: still listed
        self.assertNotIn("aaa001", left)                                       # behind a line: never on the list
        self.assertNotIn("aaa003", left)                                       # no note: nothing to account for
        for t in (self.project_text(), self.general_text()):
            self.assertNotIn("placement tweak", t)                             # beside the file, never in it

    def test_notes_of_a_project_with_no_file_are_behind_a_general_line_or_on_the_general_list(self):
        self.harbor()
        self.run_writer(reply(GOOD, [TWO], gleft=[{"card": "ccc001", "why": "one project's look"}]))
        left = self.gsaved()["left_out"]
        self.assertEqual(left.get("ccc001"), "one project's look")
        self.assertNotIn("bbb001", left)                                       # behind the general line


class TestGeneralLinesStay(Lines):
    def test_a_general_line_survives_another_projects_writer(self):
        self.harbor()
        self.run_writer(reply(GOOD, [TWO]))
        self.reply = reply([pline("Dim what moves so the words read", "the page must read", [ev("bbb001")])], [])
        os.makedirs(os.path.join(self.tmp, "relay"))
        intent.write(self.state, "relay-landing", folder=os.path.join(self.tmp, "relay"), home=self.home)
        self.assertIn("A single focus per screen", self.general_text())

    def test_a_general_line_removed_by_a_card_moves_to_not_general(self):
        self.harbor()
        self.run_writer(reply(GOOD, [TWO]))
        gid = self.gsaved()["lines"][0]["id"]
        self.run_writer(reply([], [], gdo=[do(gid, "remove", card="ccc001")]))
        g = self.general_text()
        self.assertNotIn("A single focus per screen", g.split("NOT general")[0])
        self.assertIn("A single focus per screen", g.split("NOT general")[1])

    def test_a_group_of_two_projects_with_no_line_gets_one_and_a_group_of_one_does_not(self):
        self.harbor()
        groups = [{"aim": "Everything reads at a glance", "why": "they drop what they cannot read", "cards": ["aaa001", "bbb001"]},
                  {"aim": "Dashboards keep the eyes on the work", "why": "harbor only", "cards": ["aaa001", "aaa002"]}]
        self.run_writer(reply(GOOD, [], groups=groups))
        g = self.general_text()
        self.assertIn("Everything reads at a glance", g)
        self.assertNotIn("Dashboards keep the eyes", g)

    def test_a_group_an_existing_line_covers_adds_its_backing_not_a_second_line(self):
        self.harbor()
        self.run_writer(reply(GOOD, [TWO]))
        groups = [{"aim": "One thing in focus", "why": "x", "cards": ["aaa001", "bbb001", "ccc001"]}]
        self.run_writer(reply([], [], groups=groups))
        lines = self.gsaved()["lines"]
        self.assertEqual(len(lines), 1)
        self.assertEqual({x["project"] for x in lines[0]["evidence"]}, {"harbor-dashboard", "relay-landing", "tally-landing"})
        self.assertNotIn("One thing in focus", self.general_text())

    def test_a_group_backs_the_line_written_for_it_even_when_another_line_shares_more_cards(self):
        self.harbor()
        self.card("shop-tracker", "f20261213000030-ddd001", "give me a few backgrounds to choose from")
        self.card("relay-landing", "f20261214000032-bbb032", "the background should flow with no breaks")
        self.card("tally-landing", "f20261213000033-ccc033", "no page breaks, one background")
        options = dict(gline("Show a few backgrounds to choose from", "x", [ev("aaa001"), ev("ddd001")]), group=0)
        flow = dict(gline("One background that flows", "x", [ev("bbb032"), ev("ccc033")]), group=1)
        groups = [{"aim": "Options", "why": "x", "cards": ["aaa001", "ddd001", "bbb001"]},
                  {"aim": "Flow", "why": "x", "cards": ["bbb032", "ccc033", "aaa001", "ddd001", "bbb001"]}]
        self.run_writer(reply(GOOD, [options, flow], groups=groups))
        lines = {l["what"]: self.cards(l) for l in self.gsaved()["lines"]}
        self.assertEqual(lines["One background that flows"], {"bbb032", "ccc033", "aaa001", "ddd001", "bbb001"})
        self.assertEqual(lines["Show a few backgrounds to choose from"], {"aaa001", "ddd001", "bbb001"})
        self.assertTrue(all("group" not in l for l in self.gsaved()["lines"]))     # a pointer for this reply only, never saved

    def test_over_the_cap_the_lines_with_most_projects_stay_and_ties_keep_the_older(self):
        self.harbor()
        self.card("shop-tracker", "f20261213000030-ddd001", "make it feel alive")
        self.card("alex-finance", "f20261213000031-eee001", "even boxes")
        two = [gline("Two-project aim %d" % i, "why", [ev("aaa00%d" % (1 + i % 3)), ev("bbb001")]) for i in range(7)]
        self.run_writer(reply(GOOD, two))
        three = [gline("Three-project aim %d" % i, "why", [ev("aaa001"), ev("ccc001"), ev("ddd001")]) for i in range(2)]
        self.run_writer(reply([], three))
        whats = [l["what"] for l in self.gsaved()["lines"]]
        self.assertEqual(len(whats), intent.GENERAL_LINES)
        self.assertIn("Three-project aim 0", whats)
        self.assertIn("Three-project aim 1", whats)
        self.assertEqual([w for w in whats if w.startswith("Two")], ["Two-project aim %d" % i for i in range(6)])

    def test_a_general_file_written_by_lane_25_without_ids_is_carried(self):
        self.harbor()
        self.run_writer(reply(GOOD, [TWO]))
        g = self.gsaved()
        for l in g["lines"]:
            l.pop("id", None)
        self.state.write_json("intent/general.json", g)
        self.run_writer(reply([], []))
        self.assertIn("A single focus per screen", self.general_text())
        self.assertTrue(all(l.get("id") for l in self.gsaved()["lines"]))


class TestTheCap(Lines):
    """The general file: up to 8 lines and 3,000 characters. A general line always keeps its why (without it a line is a choice, not
    intent). To fit: quotes first, then card ids beyond two per project, then the weakest line. Never a why."""

    def strip(self, g, two=False):
        bare = json.loads(json.dumps(g))
        for l in bare["lines"]:
            for x in l["evidence"]:
                x["words"], x["saw"] = None, ""
            if two:
                l["evidence"] = [x for i, x in enumerate(l["evidence"])
                                 if sum(y["project"] == x["project"] for y in l["evidence"][:i]) < 2]
        return bare

    def test_the_general_file_holds_eight_lines_in_3000_characters(self):
        self.assertEqual((intent.GENERAL_MAX, intent.GENERAL_LINES, intent.PROJECT_MAX, intent.LINES_MAX), (3000, 8, 3000, 6))
        self.harbor()
        lines = [gline("Shared aim %d" % i, "both projects asked for it", [ev("aaa001"), ev("bbb001")]) for i in range(9)]
        self.run_writer(reply(GOOD, lines))
        g = self.general_text()
        self.assertEqual(len(re.findall(r"^\d\. Shared aim", intent.read_block(g, "general"), re.M)), 8)
        self.assertNotIn("Shared aim 8", g)                                    # the ninth: the newest of a tie, cut by the cap

    def test_quotes_go_first_then_cards_beyond_two_per_project_then_the_weakest_line_never_a_why(self):
        self.harbor()
        for i in range(4):
            self.card("harbor-dashboard", "f2026121400006%d-aaa06%d" % (i, i), "a harbor note number %d" % i)
        self.card("tally-landing", "f20261213000050-ccc050", "the whole page should feel like one calm product")
        lines = [gline("Aim number %d that two projects share" % i, "a reading of the picks " * 3,
                       [ev("aaa001", "you're supposed to not take your eyes off the dashboard"), ev("aaa060"), ev("aaa061"),
                        ev("bbb001", "dim the bubbles so the page reads")] +
                       ([ev("ccc050", "the whole page should feel like one calm product")] if i == 0 else [])) for i in range(8)]
        _, g = intent.verify(reply(GOOD, lines), intent.evidence(self.state), "harbor-dashboard")
        full, quoteless, two = (len(intent.render_general(x)) for x in (g, self.strip(g), self.strip(g, two=True)))
        self.assertGreater(full, quoteless)
        self.assertGreater(quoteless, two)
        text = intent._fit(intent.render_general, g, quoteless)              # quotes gone, every card and every line still there
        self.assertNotIn('"', text.split("NOT general")[0].split("\n", 2)[2])
        self.assertEqual(text.count("[aaa061]"), intent.render_general(self.strip(g)).count("[aaa061]"))
        self.assertGreaterEqual(text.count("[aaa061]"), 7)
        text = intent._fit(intent.render_general, g, two)                    # then the third harbor card of each line
        rows = [l for l in text.splitlines() if re.match(r"\d\. ", l)]
        self.assertEqual(len(rows), 8)
        self.assertEqual(text.count("[aaa061]"), 0)
        text = intent._fit(intent.render_general, g, two - 1)                # then a whole line, the weakest, never a why
        rows = [l for l in text.splitlines() if re.match(r"\d\. ", l)]
        self.assertEqual(len(rows), 7)
        self.assertTrue(all("Why: " in r and "(inferred)" in r for r in rows))
        self.assertIn("Aim number 0", text)                                    # three projects: the strongest stays
        self.assertNotIn("Aim number 7", text)                                 # a tie at two projects: the newest goes first

    def test_their_words_and_every_inferred_why_stay_however_tight(self):
        self.harbor()
        lines = [gline("Aim %d shared by two" % i, "a long reading of the picks " * 3, [ev("aaa001"), ev("bbb001")]) for i in range(3)]
        lines.append(gline("Feel made for this shop", "x", [ev("aaa002"), ev("bbb001")], why_words="make it feel like our own tool"))
        _, g = intent.verify(reply(GOOD, lines), intent.evidence(self.state), "harbor-dashboard")
        for cap in range(len(intent.render_general(g)), 600, -40):
            rows = [l for l in intent._fit(intent.render_general, g, cap).splitlines() if re.match(r"\d\. ", l)]
            self.assertTrue(all("Why: " in r for r in rows), cap)
            self.assertTrue(all("(their words)" in r for r in rows if "Feel made" in r), cap)

    def test_at_the_general_cap_projects_then_cards_decide_and_only_a_tie_keeps_the_standing_line(self):
        self.harbor()
        for i in range(12):
            self.card("harbor-dashboard", "f202612140001%02d-aaa1%02d" % (i, i))
            self.card("relay-landing", "f202612140002%02d-bbb1%02d" % (i, i))
        self.card("shop-tracker", "f20261213000030-ddd001", "make it feel alive")
        old = [gline("Old aim %d" % i, "why", [ev("aaa1%02d" % i), ev("bbb1%02d" % i)]) for i in range(intent.GENERAL_LINES)]
        self.run_writer(reply(GOOD, old))
        self.run_writer(reply([], [gline("New aim, as many cards", "why", [ev("aaa108"), ev("bbb108")])]))
        whats = [l["what"] for l in self.gsaved()["lines"]]
        self.assertNotIn("New aim, as many cards", whats)                    # a tie: the standing line keeps its place
        self.assertEqual(len(whats), intent.GENERAL_LINES)
        self.run_writer(reply([], [gline("New aim, more cards", "why", [ev("aaa109"), ev("bbb109"), ev("aaa110")])]))
        whats = [l["what"] for l in self.gsaved()["lines"]]
        self.assertIn("New aim, more cards", whats)                          # more backing: it takes the weakest place
        self.assertNotIn("Old aim %d" % (intent.GENERAL_LINES - 1), whats)
        self.run_writer(reply([], [gline("New aim of three projects", "why", [ev("aaa111"), ev("bbb111"), ev("ddd001")])]))
        whats = [l["what"] for l in self.gsaved()["lines"]]
        self.assertIn("New aim of three projects", whats)                    # more projects beats more cards
        self.assertIn("New aim, more cards", whats)
        self.assertNotIn("Old aim %d" % (intent.GENERAL_LINES - 2), whats)

    def test_the_writer_keeps_one_aim_per_line_and_never_merges_two_aims_for_room(self):
        self.assertNotIn("merge the two closest", intent.SYS)
        self.assertIn("one line, one aim", intent.SYS.lower())


class TestReviewFixes(Lines):
    """Review round 1: a removed general line never comes back the same call; a reworded standing line keeps its place; a note behind
    only a removed general line names the line and the card."""

    def test_a_removed_general_line_is_not_brought_back_by_a_group_of_the_same_aim(self):
        self.harbor()
        self.run_writer(reply(GOOD, [TWO]))
        gid = self.gsaved()["lines"][0]["id"]
        groups = [{"aim": "One thing in focus on every screen", "why": "x", "cards": ["aaa001", "bbb001"]}]
        self.run_writer(reply([], [], gdo=[do(gid, "remove", card="ccc001")], groups=groups))
        self.assertEqual(self.gsaved()["lines"], [])
        body, nots = self.general_text().split("NOT general")
        self.assertNotIn("focus", body)
        self.assertEqual(nots.count("A single focus per screen"), 1)

    def test_against_on_a_standing_general_line_removes_it_once_by_id_or_by_its_words(self):
        for by_id in (True, False):
            self.state = self.fresh_state("a%d" % by_id)
            self.harbor()
            self.run_writer(reply(GOOD, [TWO]))
            gid = self.gsaved()["lines"][0]["id"]
            back = dict(gline(TWO["what"], TWO["why"], TWO["evidence"], against=["ccc001"]), id=gid if by_id else None)
            self.run_writer(reply([], [back]))
            self.assertEqual(self.gsaved()["lines"], [], by_id)
            body, nots = self.general_text().split("NOT general")
            self.assertNotIn("A single focus per screen", body, by_id)
            self.assertEqual(nots.count("A single focus per screen"), 1, by_id)

    def test_a_reworded_standing_line_on_the_same_cards_keeps_its_id_and_its_place_at_the_cap(self):
        self.harbor()
        for i in range(10):
            self.card("harbor-dashboard", "f202612140001%02d-aaa1%02d" % (i, i))
            self.card("relay-landing", "f202612140002%02d-bbb1%02d" % (i, i))
        standing = [gline("Standing aim %d" % i, "why", [ev("aaa1%02d" % i), ev("bbb1%02d" % i)]) for i in range(intent.GENERAL_LINES)]
        self.run_writer(reply(GOOD, standing))
        ids = {l["what"]: l["id"] for l in self.gsaved()["lines"]}
        brand_new = gline("Brand-new aim", "why", [ev("aaa109"), ev("bbb109")])
        reworded = gline("Standing aim three, said better", "why", [ev("aaa103"), ev("bbb103")])
        self.run_writer(reply([], [brand_new, reworded]))
        now = {l["what"]: l["id"] for l in self.gsaved()["lines"]}
        self.assertEqual(now.get("Standing aim three, said better"), ids["Standing aim 3"])
        self.assertNotIn("Standing aim 3", now)
        self.assertNotIn("Brand-new aim", now)                                  # the newest line loses the tie, not the standing one
        self.assertEqual(len(now), intent.GENERAL_LINES)

    def test_a_note_behind_only_a_removed_general_line_names_the_line_and_the_card(self):
        self.harbor()
        self.run_writer(reply(GOOD, [TWO]))
        gid = self.gsaved()["lines"][0]["id"]
        self.run_writer(reply([], [], gdo=[do(gid, "remove", card="ccc001")]))
        why = self.gsaved()["left_out"]["bbb001"]
        self.assertIn("A single focus per screen", why)
        self.assertIn("ccc001", why)


class TestReviewRound2(Lines):
    """A project file's lines all rest on one project, so cards are their backing: a well-backed new line is never cut for a one-card
    standing line, neither by the 6-line cap nor by the 3,000 character cap (origin/main ranked by cards there too)."""

    def five_cards_and_six_standing(self):
        self.harbor()
        for i in range(4, 12):
            self.card("harbor-dashboard", "f2026121400%04d-aaa%03d" % (i, i), "harbor note %d" % i)
        standing = [pline("Standing aim %d" % i, "why", [ev("aaa%03d" % (4 + i))]) for i in range(intent.LINES_MAX)]
        wide = pline("A well backed aim", "five picks show it", [ev("aaa001"), ev("aaa002"), ev("aaa003"), ev("aaa010"), ev("aaa011")])
        return standing, wide

    def test_the_six_line_cap_keeps_a_five_card_line_over_a_one_card_standing_line(self):
        standing, wide = self.five_cards_and_six_standing()
        self.run_writer(reply(standing))
        self.run_writer(reply([wide]))
        whats = [l["what"] for l in self.ids().values()]
        self.assertIn("A well backed aim", whats)
        self.assertEqual(len(whats), intent.LINES_MAX)
        self.assertNotIn("Standing aim %d" % (intent.LINES_MAX - 1), whats)  # one card each: the newest of them goes
        self.assertTrue(any("cut by the cap" in w for w in self.saved()["left_out"].values()))

    def test_the_character_cap_cuts_a_one_card_line_before_a_five_card_line(self):
        standing, wide = self.five_cards_and_six_standing()
        p, _ = intent.verify(reply(standing[:5] + [wide]), intent.evidence(self.state), "harbor-dashboard")
        render = lambda d: intent.render_project("harbor-dashboard", d, None, 15, 10)
        small = json.loads(json.dumps(p))
        for l in small["lines"]:
            l["evidence"] = [dict(x, words=None, saw="") for x in l["evidence"][:2]]
        small["unknown"] = small["unknown"][:1]
        text = intent._fit(render, p, len(render(small)) - 1)
        self.assertIn("A well backed aim", text)
        self.assertNotIn("Standing aim 4", text)                               # the weakest: one card, the newest of those
        self.assertEqual(len(re.findall(r"^\d\. ", text, re.M)), 5)


class TestForEverything(Lines):
    ALL = ["always give me five variations, on every project", "everything I build should feel premium",
           "for all my apps, add smooth hover motion", "I always want smooth motion on buttons",
           "every time you show me options, show five", "never use gradients anywhere"]
    ONE = ["All of the drop-downs should not be like the generic default Apple drop-downs",
           "the button should always be visible", "Everything else looks really good, though",
           "Hear every customer, read one page", "every screen here needs a back button", "all the cards should be the same size"]

    def test_one_project_is_for_everything_only_when_the_words_cover_all_their_work(self):
        for i, note in enumerate(self.ALL + self.ONE):
            self.state = self.fresh_state("e%d" % i)
            self.harbor()
            self.card("harbor-dashboard", "f20261214000040-aaa040", note)
            line = gline("Lead line %d" % i, "they said so", [ev("aaa040")], everything=note)
            self.run_writer(reply(GOOD, [line]))
            self.assertEqual("Lead line %d" % i in self.general_text(), note in self.ALL, note)


class TestPrompt(Lines):
    def test_the_writer_sees_every_note_of_a_project_with_no_file(self):
        self.harbor()
        for i in range(20):
            self.card("tally-landing", "f2026121300%04d-cc%04d" % (100 + i, i), "tally note number %d" % i)
        self.run_writer(reply(GOOD, [TWO]))
        for i in range(20):
            self.assertIn('"tally note number %d"' % i, self.calls[-1])

    def test_the_writer_is_shown_each_existing_line_by_id(self):
        self.harbor()
        self.run_writer(reply(GOOD, [TWO]))
        self.run_writer(reply([], []))
        prompt = self.calls[-1]
        for lid in ("I1", "I2", "I3"):
            self.assertIn('"id": "%s"' % lid, prompt)
        self.assertIn('"id": "%s"' % self.gsaved()["lines"][0]["id"], prompt)


if __name__ == "__main__":
    import unittest
    unittest.main()
