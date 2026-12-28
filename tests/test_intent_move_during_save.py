import os
import unittest
from unittest.mock import Mock, patch
from ghost import intent
from tests.support import writer_locks


class Writer(unittest.TestCase):
    def test_move_after_validation(self):
        state = Mock()
        state.path.return_value = "intent.lock"
        state.read_json.return_value = {}
        project = "spruce"
        where = intent.here("tests")
        old = where["dir"]
        other = os.stat(".")
        real_stat = os.stat
        moved = False
        writes = []

        def save(key, data):
            nonlocal moved
            if key == "intent/general.json":
                moved = True

        def stat(path, *args, **kw):
            if moved and path == old:
                return other
            return real_stat(path, *args, **kw)

        def put(folder, *args, **kw):
            if folder == old and os.path.samestat(os.stat(folder), other):
                writes.append("replacement")
            return {"status": "written"}

        state.write_json.side_effect = save
        fid = "f20261218000001-abc001"
        rows = {
            "forks.jsonl": [dict(event="fork", fork_id=fid, project=project, question="Style?", options=["A", "B"], card="taste")],
            "record.jsonl": [dict(pick_id=fid, project=project, chosen=1, n=2, note="Private")],
        }
        state.read_jsonl.side_effect = lambda name, *a, **kw: rows.get(name, [])
        model = '{"project":{"lines":[]},"general":{"lines":[]}}'
        with patch.dict(os.environ, GHOST_INTENT_FILES="1", GHOST_INTENT_AGENTS="claude"), \
             patch.object(intent, "stated_goals", return_value={}), \
             patch.object(intent.llm, "call", return_value=model), \
             patch.object(intent.adapters, "put", put), patch.object(os, "stat", stat), \
             writer_locks(state):
            out = intent.write(state, project, folder=where, home=os.getcwd())
        self.assertTrue(moved, out)
        self.assertEqual(writes, [], "Keep project writes bound to the checked directory through the last agent file.")


if __name__ == "__main__":
    unittest.main()
