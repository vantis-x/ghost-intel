import unittest
from unittest.mock import MagicMock, patch
from ghost import intent

class Goals(unittest.TestCase):
    def test_alias(self):
        st = MagicMock(root=None)
        st.path.side_effect = lambda *args: "/".join(args)
        st.read_jsonl.return_value = [{"pick_id":"f1-123456", "project":"Pine Hill"}]
        goal = "Show the work before asking for contact details."
        st.read_json.side_effect = {"builds/home.json":{"project":"Pine Hill","build":"home","plan":{"goal":goal,"made":1,"goal_at":1}}}.get
        with patch("os.path.isdir", return_value=True), patch("os.listdir", return_value=["home.json"]), patch.object(intent,"_prompt",side_effect=RuntimeError("stop")) as prompt:
            try:
                intent._write(st, "pinehill", None, None, None, None)
            except RuntimeError:
                pass
        self.assertIn(goal, prompt.call_args.args[-1], "Find goals by normalized project")
