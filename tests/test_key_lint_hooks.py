from pathlib import Path
from tests.support import HermeticCase


class HookKeyLint(HermeticCase):
    def test_lint_catches_fresh_shell_key_cleaners_in_hooks(self):
        from scripts import static_check
        root = Path(self.tmp, 'fixture')
        (root / 'ghost').mkdir(parents=True)
        folder = root / 'hooks'
        folder.mkdir()
        (folder / 'new-session.sh').write_text("#!/bin/bash\nsafe=$(printf '%s' \"$project\" | tr '[:upper:]' '[:lower:]' | tr -cd 'a-z0-9_-')\n")
        (folder / 'new-build.sh').write_text("#!/bin/bash\nkey=$(printf '%s' \"$build\" | sed -E 's/[^a-z0-9_-]+/-/g')\n")
        (folder / 'plain.sh').write_text("#!/bin/bash\nprintf '%s' \"$message\" | tr '[:upper:]' '[:lower:]'\n")
        findings = static_check.findings(str(root), static_check.LINT)
        flagged = {f.file for f in findings}
        self.assertNotIn('hooks/plain.sh', flagged, findings)
        self.assertIn('hooks/new-session.sh', flagged, findings)
        self.assertIn('hooks/new-build.sh', flagged, findings)
