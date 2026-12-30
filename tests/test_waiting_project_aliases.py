"""Every way of looking up waiting cards must check the saved card before matching the requested project."""
from ghost import builds, cards, fork
from ghost.state import State
from tests.support import Base, FakeWindow


class WaitingProjectAliases(Base):
    def test_lookup_aliases_cannot_mask_a_mismatch_in_the_saved_card(self):
        question = "Approve the export?"
        card = cards.build("approve", question, "Oak Shop", what="Export the project list")
        result = fork.ask("oakshop", question, [], self.state, card=card, runner=FakeWindow({"later": True}))
        self.assertEqual(result["action"], "away")
        st = State(self.state.root)
        self.assertEqual(fork.waiting_list(st, "Oak Shop"), [],
                         "Check that the saved approval shows the exact project text recorded with the request")
        answer, = fork.later_status(st, [result["fork_id"]])["picks"]
        self.assertEqual((answer["action"], answer["chosen"], answer["change"]), ("unanswered", None, False))

    def test_an_alias_finds_only_intact_cards_and_leaves_the_other_project_waiting(self):
        project, alias, other = "Café Shop", "CAFE\u0301SHOP", "Cafe Shop"
        build = "release-2.1"

        def defer(name):
            question = "Approve the export?"
            card = cards.build("approve", question, name, what="Export the project list")
            result = fork.ask(name, question, [], self.state, card=card, build=build, runner=FakeWindow({"later": True}))
            self.assertEqual(result["action"], "away")
            return result["fork_id"]

        for first in ("list", "status", "finish"):
            with self.subTest(first=first):
                self.fresh_state(first)
                for name in (project, other):
                    builds.plan(self.state, name, build)
                intact, older, neighbor = defer(project), defer(project), defer(other)
                rel = "later/%s.json" % older
                saved = self.state.read_json(rel, None)
                saved.pop("seal", None)
                self.state.write_json(rel, saved)
                st = State(self.state.root)
                if first == "list":
                    rows = fork.waiting_list(st, alias)
                elif first == "status":
                    rows = fork.later_status(st, project=alias)["waiting"]
                else:
                    builds.finish(st, alias, build, st.read_jsonl(fork.FORKS))
                    rows = fork.close_build_later(st, alias, build, ended=True)
                self.assertEqual([r["fork_id"] for r in rows], [intact],
                                 "Validate the saved card before matching the project with memory.same_project")
                reopened = State(st.root)
                answer, = fork.later_status(reopened, [older])["picks"]
                self.assertEqual((answer["action"], answer["chosen"], answer["change"]), ("unanswered", None, False))
                self.assertIn("ask again", answer["why"])
                self.assertEqual([r["fork_id"] for r in fork.waiting_list(reopened, other)], [neighbor])
                self.assertEqual([r["fork_id"] for r in fork.waiting_list(reopened, project)],
                                 [] if first == "finish" else [intact])
