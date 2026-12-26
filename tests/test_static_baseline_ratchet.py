import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class StaticBaselineRatchet(unittest.TestCase):
    def test_new_findings_never_become_accepted_by_rechecking_or_moving_them(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            tree = base / 'checkout'
            shutil.copytree(ROOT, tree, ignore=shutil.ignore_patterns('.git', '.venv', '__pycache__', '.cache', '.build', '.mypy_cache', '.ruff_cache'))
            home = base / 'home'
            home.mkdir()
            tools = base / 'tools'
            tools.mkdir()
            for tool in ('claude', 'swiftc'):
                path = tools / tool
                path.write_text('#!/bin/sh\nexit 0\n')
                path.chmod(0o755)
            for path in ('window/build.sh', 'window/test.sh', 'scripts/ghost-proof', 'tests/hooks_test.sh'):
                (tree / path).write_text('#!/bin/sh\nexit 0\n')
            (tree / 'bench/selftest.py').write_text('pass\n')
            (tree / 'scripts/run_tests.py').write_text('''from pathlib import Path
import sys
if '--quick-list' in sys.argv:
    Path(sys.argv[sys.argv.index('--quick-list') + 1]).write_text('tests.test_quick\\n')
if '--slowest-to' in sys.argv:
    Path(sys.argv[sys.argv.index('--slowest-to') + 1]).write_text('')
''')
            env = {k: v for k, v in os.environ.items() if not k.startswith(('GIT_', 'GHOST_', 'PYTHON', 'CLAUDE_'))}
            env.update(HOME=str(home), TMPDIR=str(base), PATH=os.pathsep.join((str(tools), str(ROOT / '.venv/bin'), os.environ['PATH'])), PYTHONDONTWRITEBYTECODE='1', GHOST_CHECK_LOCK='0', GHOST_FEEDBACK='0', GHOST_STATE=str(base / 'ghost_state'), PIP_NO_INDEX='1', UV_OFFLINE='1', npm_config_offline='true', GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')

            def git(*args):
                return subprocess.run(['git', *args], cwd=tree, env=env, check=True, capture_output=True, text=True, timeout=30).stdout

            git('init', '-q')
            git('add', '.')
            git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-qm', 'Clean local fixture')
            git('update-ref', 'refs/remotes/origin/main', 'HEAD')
            target = tree / 'ghost/blind.py'
            original = target.read_text()
            env['HARNESS_CHANGED_FILES'] = 'ghost/blind.py\nghost/blind.py\n'

            def check():
                return subprocess.run(['bash', str(tree / 'scripts/check-quick.sh')], cwd=tree, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60)

            clean = check()
            self.assertEqual(clean.returncode, 0, clean.stdout)
            self.assertEqual(git('diff', '--name-only', 'HEAD').strip(), '', 'A clean check must not rewrite tracked files')
            bad = '\n\ndef pick_for_review(options):\n    return options[missing_choice_index]\n'
            target.write_text(original + bad)
            for attempt in range(2):
                with self.subTest(attempt=attempt):
                    result = check()
                    self.assertNotEqual(result.returncode, 0, 'A new finding was accepted on check %d\n%s' % (attempt + 1, result.stdout))
                    self.assertIn('blind.py', result.stdout, result.stdout)
                    self.assertRegex(result.stdout, r'(?i)missing_choice_index|undefined.name|F821|not defined|unresolved.reference')
                    self.assertEqual(git('diff', '--name-only', 'HEAD').splitlines(), ['ghost/blind.py'], 'Checking must not expand or rewrite the baseline')
                    self.assertEqual(target.read_text(), original + bad, 'Checks must report defects without silently editing the source')
            target.write_text(original + '\n# A second, unrelated edit.\n' + bad.replace('missing_choice_index', 'another_missing_index'))
            moved = check()
            self.assertNotEqual(moved.returncode, 0, 'An earlier failure must not create a blanket allowance for a file or rule')
            self.assertIn('blind.py', moved.stdout, moved.stdout)
            target.write_text(original)
            repaired = check()
            self.assertEqual(repaired.returncode, 0, repaired.stdout)
            self.assertEqual(git('diff', '--name-only', 'HEAD').strip(), '')
