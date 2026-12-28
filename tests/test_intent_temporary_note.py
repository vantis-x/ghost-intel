import os
import unittest
from unittest.mock import MagicMock, patch
from ghost import adapters


class TemporaryNote(unittest.TestCase):
    def test_replacement_never_receives_private_bytes(self):
        root = os.path.abspath("tests")
        original, replacement = os.stat(root), os.stat(".")
        current = original
        temp = MagicMock()
        exposed = []

        def create(*args, **kwargs):
            nonlocal current
            current = replacement
            return 78, os.path.join(kwargs["dir"], ".CLAUDE.md.swap.tmp")

        def write(data):
            if current is replacement:
                exposed.append(data)
            return len(data)

        temp.__enter__.return_value.write.side_effect = write
        with patch.object(os, "stat", return_value=original) as stat, \
             patch.object(os, "fstat", return_value=original), \
             patch.object(adapters.tempfile, "mkstemp", create), \
             patch.object(os, "fdopen", return_value=temp), \
             patch.object(os, "fsync"), patch.object(os, "fchmod"), \
             patch.object(os, "replace", side_effect=FileNotFoundError), patch.object(os, "remove"):
            stat.side_effect = lambda *a, **kw: current
            adapters._held(77, root)
            try:
                adapters._write(os.path.join(root, "CLAUDE.md"), b"Private launch note", 77, root)
            except (OSError, adapters.Refused):
                pass
        self.assertEqual(exposed, [], "Create the temporary file through the held directory before writing any note.")


if __name__ == "__main__":
    unittest.main()