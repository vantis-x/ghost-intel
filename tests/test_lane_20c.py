"""Lane 20c: memory holds the WHY about the person, and new work cannot erase old. Fake model only.

1. A sheet line is pushed out only by a line that competes with it (same area AND overlapping kind of work); room per area.
2. Lines say the taste, not the request: element-level asks (a pill, the eyebrow, this headline) stay on the project lean.
3. A request is not a dislike: "you leave X out" needs a loser that had X, or his own words.
4. How it ended: one summary line per finished build on the project lean, shown on the page.
5. Decided for you: an undo with a correction is a strong correction of the line.
"""
import hashlib, json, os, unittest

from tests.support import Base, moment
from ghost import builds, learn as learn_mod, memory, page, sleep as sleep_mod

REPLAY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "lane20c_replay.json")


def reply(*new, supports=(), contradicts=()):
    return {"supports": list(supports), "contradicts": list(contradicts), "rewrite": [], "new": list(new)}


def general(text, topic="background", stance="dark", area="look", where=""):
    return {"scope": "sheet", "topic": topic, "stance": stance, "area": area, "where": where, "text": text}


class _Learn(Base):
    def _learn(self, i, rep, project="alpha", chosen=1, note=None, descs=None, source="click", action="ask", pred=None):
        m = moment(i, [2, 9, 4, 1], project=project)
        self.fake.learn = lambda prompt: rep
        p = pred or {"pick": 0, "second": None, "reason": "r", "sure": 40, "line": "none", "pick_id": m["pick_id"], "project": project,
                     "descs": descs or ["a"] * 4, "order": [0, 1, 2, 3]}
        click = {"chosen": chosen, "ms_to_pick": 15000, "action": action, "source": source}
        if note:
            click["note"] = note
        return learn_mod.learn(m, p, click, project, self.state, descs=descs)


class TestItem1NewWorkCannotEraseOld(Base):
    def replay(self):
        data = json.load(open(REPLAY))
        sh = memory.sheet(self.state)
        rows = []                                        # the two dashboard builds' lines AS STORED: no ctx field (written before lane 20c)
        for i, b in enumerate(data["before"], 1):
            l = {k: b[k] for k in ("text", "topic", "stance", "area", "where")}
            l.update(id="S%d" % i, held=b.get("held") or 0, broke=b.get("broke") or 0, n_held=b.get("n_held") or 0,
                     n_broke=b.get("n_broke") or 0, born=0, touched=0, used=0, surprise=False, rewrites=0, challenger=None, general=True)
            self.assertNotIn("ctx", l)
            rows.append(l)
        self.state.write_json("sheet.json", {"lines": rows, "next": len(rows) + 1, "pick_no": len(rows), "learned": []})
        sh = memory.sheet(self.state)
        before = [l["text"] for l in sh.lines]
        for i, n in enumerate(data["landing"]):           # the landing-page build, strong new lines one after another
            sh.tick()
            res = sh.add(n["text"], n["topic"], n["stance"], where=n["where"], area=n["area"], general=True, ctx=["landing"])
            nid = memory_new_id(res)
            if nid and sh.get(nid):
                sh.get(nid).update(held=3.0, n_held=3)
        return sh, before, data

    def test_the_dashboard_lines_survive_a_landing_page_build(self):
        sh, before, data = self.replay()
        texts = [l["text"] for l in sh.lines]
        for t in before:
            self.assertIn(t, texts)
        self.assertIn("You go for dark charcoal app screens over cream or grey.", texts)
        self.assertIn("Cards all match in size; text never wraps to stretch one.", texts)
        self.assertFalse(any("pushed out" in r["reason"] and r["line"]["text"] in before for r in self.state.read_jsonl("archive.jsonl")))

    def test_an_old_line_with_no_kind_stays_through_the_landing_build(self):
        sh, before, _ = self.replay()
        self.assertIn("You want the plain-words page title shown, but small and discreet.", [l["text"] for l in sh.lines])
        self.assertEqual(memory.line_context({"where": "page header and title"}), set())

    def test_lines_with_no_kind_still_compete_with_each_other(self):
        a = {"area": "look", "where": "page header and title"}
        self.assertTrue(memory.competes(a, {"area": "look", "where": "buttons"}))
        self.assertFalse(memory.competes(a, {"area": "look", "where": "landing pages"}))
        self.assertFalse(memory.competes(a, {"area": "look", "where": "", "ctx": ["landing"]}))

    def test_room_is_per_area_six_each_thirty_in_all(self):
        sh, _, _ = self.replay()
        per = {}
        for l in sh.lines:
            per[memory.area_of(l)] = per.get(memory.area_of(l), 0) + 1
        self.assertLessEqual(max(per.values()), memory.AREA_MAX)
        self.assertLessEqual(len(sh.lines), memory.SHEET_ROOM)
        self.assertEqual((memory.AREA_MAX, memory.SHEET_ROOM), (6, 30))

    def test_a_competing_line_still_pushes_out_a_weaker_one(self):
        sh = memory.sheet(self.state)
        for i in range(memory.AREA_MAX):
            sh.add("You like landing thing number %d zq%d." % (i, i), "other", "s%d" % i, where="landing pages", area="motion", general=True)
        res = sh.add("You like scroll animations on landing pages.", "other", "scroll", where="landing pages", area="motion", general=True)
        sh.get(memory_new_id(res) or "S1")
        self.assertTrue(res.startswith(("replaced:", "archived-new")), res)
        self.assertEqual(len([l for l in sh.lines if memory.area_of(l) == "motion"]), memory.AREA_MAX)

    def test_a_line_about_other_work_cannot_push_one_out(self):
        sh = memory.sheet(self.state)
        for i in range(memory.AREA_MAX):
            sh.add("You like dashboard thing number %d zq%d." % (i, i), "other", "s%d" % i, where="dashboards", area="motion", general=True)
        res = sh.add("You like scroll animations.", "other", "scroll", where="landing page heroes", area="motion", general=True)
        self.assertEqual(res, "archived-new")
        self.assertEqual(len(sh.lines), memory.AREA_MAX)
        self.assertTrue(all("dashboard" in l["text"] for l in sh.lines))

    def test_sleep_holds_the_area_cap_and_never_drops_across_kinds(self):
        rows = [memory.new_line("S%d" % i, "Dash line %d zq%d." % (i, i), "other", "s%d" % i, 0, where="dashboards", area="layout")
                for i in range(1, 8)]
        rows[0]["held"] = 0
        for r in rows[1:]:
            r["held"] = 3
        self.state.write_json("sheet.json", {"lines": rows, "next": 8, "pick_no": 1, "learned": []})
        sleep_mod.run(self.state)
        left = self.state.read_json("sheet.json", {})["lines"]
        self.assertEqual(len(left), memory.AREA_MAX)
        self.assertNotIn("S1", [l["id"] for l in left])

    def test_the_page_prints_at_most_its_cap_and_fits_the_project_kind_first(self):
        rows = [memory.new_line("S%d" % i, "Dash line number %d zq%d." % (i, i), "other", "s%d" % i, 0, where="dashboards", area=a)
                for i, a in enumerate(memory.AREAS * 2, 1)]
        rows += [memory.new_line("S%d" % (i + 40), "Landing line number %d zq%d." % (i, i), "other", "t%d" % i, 0, where="landing pages",
                                 area=a) for i, a in enumerate(memory.AREAS, 1)]
        for r in rows:
            r["held"] = 3 if r["text"].startswith("Dash") else 1
        self.state.write_json("sheet.json", {"lines": rows, "next": 99, "pick_no": 1, "learned": []})
        out = page.render(self.state, "tally-landing")
        self.assertEqual(out.count("Landing line number"), len(memory.AREAS))
        self.assertEqual(out.count("line number"), memory.SHEET_MAX)


def memory_new_id(res):
    return learn_mod._new_id(res)


class TestItem2LinesSayTheTaste(_Learn):
    def test_the_learn_prompt_asks_for_the_quality_and_its_hash_is_recorded(self):
        self.assertIn("quality", learn_mod.LEARN_SYS)
        self.assertIn("one element of one page", learn_mod.LEARN_SYS)
        self.assertEqual(hashlib.sha256(learn_mod.LEARN_SYS.encode()).hexdigest()[:12], LEARN_SYS_HASH)

    def test_element_words_keep_a_line_on_the_lean(self):
        for t in ("You want a pill above the headline, not plain eyebrow text.", "You like this headline bigger.",
                  "You want that card darker.", "You like the stats row under the hero.", "You like a row of big figures backing up the pitch."):
            self.assertTrue(learn_mod.element_level(t, ""), t)
        for t in ("You go for calm, uncluttered pages with one clear focal point.", "You like a lot of scroll animation over static pages.",
                  "You want headlines short."):
            self.assertFalse(learn_mod.element_level(t, ""), t)

    def test_a_one_off_request_goes_to_the_lean_never_the_sheet(self):
        self._learn(1, reply(general("You want a pill above the headline, not plain eyebrow text.", topic="other", stance="pill",
                                     where="hero headlines")), project="tally")
        self.assertEqual(memory.sheet(self.state).lines, [])
        self.assertEqual([l["text"] for l in memory.lean(self.state, "tally").lines], ["You want a pill above the headline, not plain eyebrow text."])

    def test_a_second_project_saying_the_same_makes_it_general(self):
        line = general("You want a pill above the headline.", topic="other", stance="pill", where="hero headlines")
        self._learn(1, reply(line), project="tally")
        self._learn(2, reply(line), project="tally")              # the same project again is not a second project
        self.assertEqual(memory.sheet(self.state).lines, [])
        self._learn(3, reply(line), project="acme")
        self.assertEqual([l["text"] for l in memory.sheet(self.state).lines], ["You want a pill above the headline."])

    def test_a_taste_line_still_reaches_the_sheet_on_its_first_pick(self):
        self._learn(1, reply(general("You go for calm, uncluttered pages with one clear focal point.", topic="density", stance="sparse",
                                     where="landing pages")))
        self.assertEqual(len(memory.sheet(self.state).lines), 1)


class TestItem3ARequestIsNotADislike(_Learn):
    MOCK = general("You leave product mockup cards out of heroes.", topic="imagery", stance="no mockup", area="layout", where="hero sections")

    def test_a_leave_out_line_is_not_written_when_the_winner_has_it(self):
        descs = ["Centered hero, no visual", "Centered hero with a product mockup card below", "Split hero", "Dark hero"]
        out = self._learn(1, reply(self.MOCK), descs=descs, chosen=1)
        self.assertEqual(memory.sheet(self.state).lines, [])
        self.assertIn("refused-not-a-dislike", out["applied"])

    def test_a_leave_out_line_is_not_written_with_no_loser_that_had_it(self):
        self._learn(1, reply(self.MOCK), descs=["Centered hero", "Split hero", "Dark hero", "Light hero"], chosen=1)
        self.assertEqual(memory.sheet(self.state).lines, [])

    def test_it_is_written_when_he_chose_against_an_option_that_had_it(self):
        descs = ["Centered hero with a product mockup card", "Centered hero, text only", "Split hero", "Dark hero"]
        self._learn(1, reply(self.MOCK), descs=descs, chosen=1)
        self.assertEqual(len(memory.sheet(self.state).lines), 1)

    def test_it_is_written_when_his_note_says_so(self):
        self._learn(1, reply(self.MOCK), descs=["a", "b", "c", "d"], chosen=1, note="no mockup cards in the hero please")
        self.assertEqual(len(memory.sheet(self.state).lines), 1)


class TestItem4HowItEnded(Base):
    ROWS = [
        {"event": "fork", "build": "tally-1", "project": "tally", "ts": 1, "action": "asked", "chosen": 2, "question": "Which look?",
         "prediction": {"descs": ["Dark split", "Cream split", "Centered one-line hero, light: soft multicolor mesh, airy."]}},
        {"event": "fork", "build": "tally-1", "project": "tally", "ts": 2, "action": "asked", "chosen": 1, "card": "loopback",
         "question": "card:loopback Moved the mesh glows onto one continuous page",
         "prediction": {"descs": ['On a loopback card: "Not yet", the left (hold) choice.', 'On a loopback card: "Looks good", the right (action) choice.']}},
        {"event": "fork", "build": "tally-1", "project": "tally", "ts": 3, "action": "asked", "chosen": 0, "card": "loopback",
         "question": "card:loopback Added a stats strip",
         "prediction": {"descs": ['On a loopback card: "Not yet", the left (hold) choice.', 'On a loopback card: "Looks good", the right (action) choice.']}},
    ]

    def test_finish_writes_one_summary_line_on_the_lean(self):
        builds.finish(self.state, "tally", "tally-1", self.ROWS)
        builds.finish(self.state, "tally", "tally-1", self.ROWS)          # the same build again: still one line
        ended = memory.lean(self.state, "tally").ended
        self.assertEqual(len(ended), 1)
        t = ended[0]["text"]
        self.assertTrue(t.startswith("Finished: centered one-line hero"), t)
        self.assertIn("moved the mesh glows onto one continuous page", t)
        self.assertNotIn("stats strip", t)                                  # "Not yet" did not land

    def test_at_most_three_kept_oldest_leaves_and_the_page_shows_them(self):
        for i in range(5):
            rows = [dict(r, build="b%d" % i) for r in self.ROWS]
            builds.finish(self.state, "tally", "b%d" % i, rows)
        ended = memory.lean(self.state, "tally").ended
        self.assertEqual([e["build"] for e in ended], ["b2", "b3", "b4"])
        out = page.render(self.state, "tally")
        self.assertIn(page.ENDED, out)
        self.assertEqual(out.count("- Finished: "), 3)

    def test_learn_keeps_the_ended_lines(self):
        builds.finish(self.state, "alpha", "a-1", [dict(r, build="a-1", project="alpha") for r in self.ROWS])
        ln = memory.lean(self.state, "alpha")
        ln.save()
        self.assertEqual(len(memory.lean(self.state, "alpha").ended), 1)


class TestItem5DecidedForYou(_Learn):
    def test_a_line_and_undo_hint_for_an_act(self):
        s = learn_mod.decided_line("f1", {"reason": "a calm hero", "line": "S3"}, "You go for calm, uncluttered pages.")
        self.assertEqual(s, "Decided for you: a calm hero (because: You go for calm, uncluttered pages.). Undo: ghost-fork undo --fork-id f1")

    def test_an_undo_with_a_correction_is_a_strong_break_on_the_line(self):
        self._learn(1, reply(general("You go for dark pages.", where="dashboards")))
        sh = memory.sheet(self.state)
        pred = {"pick": 0, "second": None, "reason": "r", "sure": 90, "line": "S1", "pick_id": "x", "project": "alpha",
                "descs": ["a"] * 4, "order": [0, 1, 2, 3]}
        self._learn(2, reply(), chosen=1, source="override", action="act", pred=dict(pred, pick_id="p2"))
        l = memory.sheet(self.state).get("S1")
        self.assertEqual(l["n_broke"], 1)
        self.assertGreaterEqual(l["broke"], 1.5)


# bumped on purpose in lane 21d (notes learned on their own merits; rule + why + his words, not 12 words); lane 20c's was b3133e2daf11
LEARN_SYS_HASH = "82c13cc5bf3f"      # bumped on purpose in lane 20c: the learn prompt now asks for the taste, not the request


if __name__ == "__main__":
    unittest.main()
