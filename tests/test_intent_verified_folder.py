import io
import json
import os
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from ghost import adapters, fork, intent, reflect
from tests import support

NOTE = "Keep the Juniper launch under wraps until Friday"


class VerifiedFolder(support.Base):
    def setUp(self):
        super().setUp()
        self.home = Path(self.tmp).resolve()
        self.root = self.home / "prototype"
        self.root.mkdir()
        (self.home / ".claude").mkdir()
        support.seed_pick(self.state, 1, "Which headline?", project="spruce")
        os.environ.update(GHOST_INTENT_FILES="1", GHOST_INTENT_AGENTS="claude")

    def write(self, path, note=None):
        lines = []
        if note:
            fid = "f20261218000002-abc002"
            self.state.append_jsonl("forks.jsonl", dict(event="fork", project="spruce", fork_id=fid, question="Which headline?",
                                                        options=["A", "B"], card="taste"))
            self.state.append_jsonl("record.jsonl", dict(project="spruce", pick_id=fid, chosen=1, n=2, note=note))
            lines.append(dict(what="Restrict visibility before launch", why="Avoid an early announcement",
                              evidence=[dict(card="abc002", words=note)]))
        reply = json.dumps(dict(project=dict(lines=lines), general=dict(lines=[])))
        with patch.object(intent.llm, "call", return_value=reply):
            return intent.write(self.state, "spruce", folder=str(path) if path else None, home=str(self.home))

    def test_moved_legacy_project_updates_the_existing_root_from_deep_inside(self):
        file = self.root / "CLAUDE.md"
        self.write(self.root)
        self.assertIn("# spruce: project intent", file.read_text())
        self.state.write_json("intent/spruce.json", {"folder": str(self.root)})
        moved = self.root.rename(self.home / "renamed")
        self.root.mkdir()
        sub = moved / "src" / "ui"
        sub.mkdir(parents=True)
        self.write(sub, NOTE)
        self.assertEqual(list(sub.iterdir()), [], "Find the project's marked block above the pick before starting a new file.")
        self.assertIn(NOTE, (moved / "CLAUDE.md").read_text(), "Update the existing block in the moved project.")
        self.assertEqual(list(self.root.iterdir()), [], "Never write to the old location after a move.")

    def test_an_unconfirmed_root_cannot_be_forgotten_by_a_skipped_update(self):
        self.state.write_json("intent/spruce.json", {"folder": str(self.root)})
        sub = self.root / "src"
        sub.mkdir()
        for folder in (None, sub, sub):
            self.write(folder)
        self.assertEqual(list(sub.iterdir()), [], "Keep the old root as a restriction until its ownership can be verified.")
        self.assertFalse((self.root / "CLAUDE.md").exists(), "A path without an identity cannot authorize an update.")
        self.assertIn("general-intent:start", (self.home / ".claude" / "CLAUDE.md").read_text())

    def test_other_project_block_without_state_protects_the_whole_folder(self):
        file = self.root / "AGENTS.md"
        adapters.put(str(self.root), file.name, b"", "project-intent", "# fir: project intent")
        before = file.read_bytes()
        for _ in range(2):
            self.write(self.root)
        self.assertEqual(file.read_bytes(), before)
        self.assertEqual(list(self.root.iterdir()), [file], "Check the marked project even when the active agent changed.")
        self.assertIsNone(self.state.read_json("intent/spruce.json", {}).get("folder"), "Do not claim another project's folder.")

    def test_pick_below_another_projects_legacy_root_is_not_a_new_project_home(self):
        alias = self.home / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        self.state.write_json("intent/elm.json", {"folder": str(alias)})
        sub = self.root / "src"
        sub.mkdir()
        self.write(sub, NOTE)
        self.assertEqual(list(sub.iterdir()), [], "Check older project records above the pick, including aliases.")
        self.assertIsNone(self.state.read_json("intent/spruce.json", {}).get("folder"), "Do not claim a folder in another project.")

    def test_background_command_cannot_turn_a_path_only_into_a_new_claim(self):
        self.root.rename(self.home / "moved")
        self.root.mkdir()
        os.environ.update(GHOST_STATE=self.state.root, CLAUDE_CONFIG_DIR=str(self.home / ".claude"))
        with patch.object(intent.llm, "call", side_effect=['{"actions":[]}', '{"project":{},"general":{}}']), redirect_stdout(io.StringIO()):
            self.assertEqual(fork.main(["reflect", "--project", "spruce", "--dir", str(self.root)]), 0)
        self.assertIn("general-intent:start", (self.home / ".claude" / "CLAUDE.md").read_text())
        self.assertEqual(list(self.root.iterdir()), [], "Require the original folder identity on a detached reflect command.")

    def test_move_during_first_reflection_cannot_redirect_the_write(self):
        def model(system, prompt, cache, tag, *args, **kw):
            if tag.startswith("reflect:"):
                self.root.rename(self.home / "moved")
                self.root.mkdir()
                return '{"actions":[]}'
            return '{"project":{},"general":{}}'

        os.environ["CLAUDE_CONFIG_DIR"] = str(self.home / ".claude")
        with patch.object(intent.llm, "call", model):
            result = reflect.run(self.state, "spruce", folder=str(self.root))
        self.assertIn("intent", result)
        self.assertTrue((self.home / "moved").is_dir())
        self.assertEqual(list(self.root.iterdir()), [], "Capture the folder identity before waiting for the model.")

    def test_replacement_cannot_receive_a_temporary_note_or_lose_its_own_file(self):
        os.environ["GHOST_INTENT_AGENTS"] = "cursor"
        (self.home / ".cursor").mkdir()
        sub = Path(".cursor/rules")
        (self.root / sub).mkdir(parents=True)
        moved = self.home / "moved"
        real_open, real_replace = os.open, os.replace
        observed = []

        def open_at_swap(path, flags, *args, **kw):
            if flags & os.O_CREAT and os.path.basename(path).startswith(".ghost-intel.mdc."):
                self.root.rename(moved)
                (self.root / sub).mkdir(parents=True)
            return real_open(path, flags, *args, **kw)

        def interrupt(src, dst, **kw):
            if os.path.basename(dst) == "ghost-intel.mdc":
                new_file = self.root / sub / os.path.basename(src)
                temp = moved / sub / os.path.basename(src)
                observed.append((new_file.exists(), temp.read_bytes() if temp.exists() else b""))
                if not new_file.exists():
                    new_file.write_bytes(b"Maple team instructions\n")
                raise OSError("Interrupted save")
            return real_replace(src, dst, **kw)

        with patch.object(os, "open", open_at_swap), patch.object(os, "replace", interrupt):
            out = self.write(self.root, NOTE)
        self.assertEqual(len(observed), 1, "Interrupt the actual project rename to inspect the temporary note.")
        self.assertFalse(observed[0][0], "Create the temporary file through the verified directory.")
        self.assertIn(NOTE.encode(), observed[0][1], "Write the note inside the held folder.")
        self.assertEqual([f.read_bytes() for f in (self.root / sub).iterdir()], [b"Maple team instructions\n"],
                         "Clean up through the held directory so a same-named file in the replacement survives.")
        self.assertEqual(list((moved / sub).iterdir()), [], "Remove the interrupted temporary file from its original directory.")
        self.assertEqual(out["project"][0]["status"], "refused")
