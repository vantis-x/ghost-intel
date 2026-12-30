"""Follow the folder the person chose, then match the project within it."""
from pathlib import Path

from ghost import cards, compare
from scripts import static_check
from tests.support import DialBase


class LinkedProjects(DialBase):
    def setUp(self):
        super().setUp()
        root = Path(self.state.root)
        (root / "work").mkdir()
        link = Path(self.tmp) / "current"
        link.symlink_to(root / "work", target_is_directory=True)
        self.folder = link / ".."
        self.alias = "CAFE\u0301BOARD"

    def test_assign_uses_the_requested_details_and_the_same_projects_last_pick(self):
        Path(self.tmp, "details.txt").write_text("Other folder")
        Path(self.state.root, "details.txt").write_text("Requested folder")
        card = cards.build("assign", "Who reviews?", self.alias, to="Kai,Ari", details=str(self.folder / "details.txt"))
        rows = [dict(event="fork", card="assign", project=name, paths=["Ari", "Kai"], chosen=i)
                for i, name in enumerate(("Café Board", "Cafe Board"))]
        guess = cards.assign_guess(rows, self.alias, card["choices"])
        self.assertEqual((card["details"]["log"], guess), ("Requested folder", 1),
                         "Read card details with true_path and match earlier assignments with memory.same_project")

    def test_compare_replays_only_the_selected_project_in_the_linked_folder(self):
        for i, name in enumerate(("Café Board", "Cafe Board")):
            fid = "choice-%d" % i
            options = self.opts(fid, {"color": 0}, {"color": 4})
            self.state.append_jsonl("forks.jsonl", dict(event="fork", action="asked", fork_id=fid, project=name,
                                                       options=options, chosen=i, prediction={"pick": 0}))
        _, totals = compare.compare(str(self.folder), project=self.alias)
        self.assertEqual((totals["n"], totals["old"]), (1, 1),
                         "Use true_path for the source folder and memory.same_project for the picks inside it")

    def test_lint_reports_both_mistakes_in_one_reader(self):
        folder = Path(self.tmp, "ghost")
        folder.mkdir()
        (folder / "reader.py").write_text("import os\n"
                                          "def load(path, row, project):\n"
                                          "    src = os.path.abspath(os.path.expanduser(path))\n"
                                          "    return src if row['project'] == project else None\n")
        findings = static_check.findings(self.tmp, static_check.LINT)
        self.assertEqual([(f.line, f.rule) for f in findings], [(3, "link-parent"), (4, "project-key")],
                         "Check typed paths and project comparisons in the same lint pass")
