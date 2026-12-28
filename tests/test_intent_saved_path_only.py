import os
import unittest
from unittest.mock import MagicMock, patch
from ghost import fork, intent, learn, reflect
from tests.support import writer_locks


class SavedFolder(unittest.TestCase):
    def test_pending_pick_with_only_a_path(self):
        state = MagicMock()
        old = os.path.abspath("tests")
        project = "spruce"
        fid = "f20261218000001-abc001"
        rows = {
            "forks.jsonl": [dict(event="fork", fork_id=fid, project=project, question="Style?", options=["A", "B"], card="taste")],
            "record.jsonl": [dict(pick_id=fid, project=project, chosen=1, n=2, note="Private")],
        }
        state.read_jsonl.side_effect = lambda name, *a, **kw: rows.get(name, [])
        pick = dict(moment={}, prediction={}, click={}, project=project, shown=[1], where=old)
        state.read_json.side_effect = lambda key, default=None: pick if key == "pending/" + fid + ".json" else default
        state.path.return_value = os.path.join(os.getcwd(), "tests", "nonexistent-fixture", "intent.lock")
        model = '{"project":{"lines":[]},"general":{"lines":[]}}'
        with patch.dict(os.environ, GHOST_INTENT_FILES="1", GHOST_INTENT_AGENTS="claude", CLAUDE_CONFIG_DIR=os.getcwd()), \
             patch.object(fork, "_patch_fork_row"), patch.object(learn, "_learn", return_value={}), patch.object(learn, "learn_notes", return_value={}), \
             patch.object(reflect, "weight_since", return_value=12), \
             patch.object(reflect, "_run", return_value={"done": [], "cards": 12}), \
             patch.object(intent, "stated_goals", return_value={}), \
             patch.object(intent.llm, "call", return_value=model), patch.object(intent.adapters, "put", return_value={"status":"written"}) as put, \
             writer_locks(state):
            fork.run_pending(state, fid)
        targets = [c.args[0] for c in put.call_args_list]
        self.assertIn(os.getcwd(), targets, "Continue the general update when a saved folder is unverifiable.")
        self.assertFalse(old in targets, "Require the original device and inode on retries. Never recapture them from a saved path.")


if __name__ == "__main__":
    unittest.main()
