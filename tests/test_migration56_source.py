import os
import re
import unittest
from pathlib import Path


class MigrationSource(unittest.TestCase):
    def test_no_obsolete_model_ids_in_active_source_tests_or_instructions(self):
        root = Path(__file__).resolve().parents[1]
        model = re.compile(r'(?<![\w-])claude-(opus|sonnet)-(\d+)(?:-(\d+))?(?:-\d{8})?(?![\w-])', re.I)
        errors = []
        for folder in ('ghost', 'tests', 'scripts', 'bin', 'hooks', 'bench', 'skills', 'window', 'docs', 'launchd', '.claude-plugin', '.github'):
            for directory, dirs, files in os.walk(root / folder):
                dirs[:] = [d for d in dirs if d not in {'.git', '__pycache__', '.build', '.venv', 'node_modules', 'worktrees', 'copies'} and 'bakeoff' not in d.lower() and not d.startswith('.env')]
                for name in files:
                    path = Path(directory) / name
                    if path.is_symlink() or name.startswith('.env') or 'bakeoff' in name.lower():
                        continue
                    if path.suffix not in {'', '.py', '.js', '.mjs', '.ts', '.tsx', '.swift', '.sh', '.json', '.toml', '.yaml', '.yml', '.plist', '.md', '.txt'}:
                        continue
                    if 'migration' in name.lower() and path.suffix in {'.md', '.txt'}:
                        continue
                    try:
                        lines = path.read_text(encoding='utf-8').splitlines()
                    except UnicodeDecodeError:
                        continue
                    for number, line in enumerate(lines, 1):
                        for match in model.finditer(line):
                            major, minor = int(match[2]), match[3] or '0'
                            version = (major, 0 if len(minor) == 8 else int(minor))
                            if version < (5, 6):
                                errors.append(f'{path.relative_to(root)}:{number} {match[0]}')
        self.assertEqual(errors, [], 'Obsolete Claude model references:\n' + '\n'.join(errors))


if __name__ == '__main__':
    unittest.main()
