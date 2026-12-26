import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class StaticCheckEntrypoints(unittest.TestCase):
    def test_both_check_paths_reject_independent_lint_and_type_errors(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            tree = base / 'project with spaces'
            shutil.copytree(ROOT, tree, ignore=shutil.ignore_patterns('.git', '.venv', '__pycache__', '.cache', '.build', '.mypy_cache', '.ruff_cache'))
            tools = base / 'tools'
            tools.mkdir()
            home = base / 'home'
            home.mkdir()
            for name in ('claude', 'swiftc'):
                executable = tools / name
                executable.write_text('#!/bin/sh\nexit 0\n')
                executable.chmod(0o755)
            for name in ('window/build.sh', 'window/test.sh', 'tests/hooks_test.sh', 'scripts/ghost-proof'):
                (tree / name).write_text('#!/bin/sh\nexit 0\n')
            (tree / 'bench/selftest.py').write_text('pass\n')
            runner = tree / 'scripts/run_tests.py'
            runner.write_text('''import os
from pathlib import Path
import sys

if '--quick-list' in sys.argv:
    if os.environ.get('HARNESS_CHANGED_FILES'):
        Path(sys.argv[sys.argv.index('--quick-list') + 1]).write_text('tests.test_quick\\n')
elif '--slowest-to' in sys.argv:
    Path(sys.argv[sys.argv.index('--slowest-to') + 1]).write_text('')
''')
            env = {k: v for k, v in os.environ.items() if not k.startswith(('GHOST_', 'CLAUDE_', 'GIT_', 'PYTHON'))}
            env.update(HOME=str(home), TMPDIR=str(base), PATH=os.pathsep.join((str(tools), str(ROOT / '.venv/bin'), os.environ['PATH'])), GHOST_CHECK_LOCK='0', GHOST_FEEDBACK='0', GHOST_STATE=str(base / 'ghost_state'), PYTHONDONTWRITEBYTECODE='1', PIP_NO_INDEX='1', UV_OFFLINE='1', npm_config_offline='true', GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')
            target = tree / 'ghost/blind.py'
            original = target.read_text()
            good = '\n\ndef checked_choice_count(options: list) -> int:\n    return len(options)\n'
            cases = {
                'undefined name': ('\n\ndef checked_choice_count(options):\n    return len(ghost_missing_choice_options)\n', r'(?i)ghost_missing_choice_options|undefined.name|F821|not defined|unresolved.reference'),
                'wrong return type': ('\n\ndef checked_choice_count(options: list) -> int:\n    return "three"\n', r'(?i)return|incompatible|assignable|expected.*int|str.*int|int.*str'),
            }
            for script, changed in (('check.sh', 'ghost/blind.py'), ('check-quick.sh', 'ghost/blind.py'), ('check-quick.sh', '')):
                env['HARNESS_CHANGED_FILES'] = changed

                def run_check():
                    return subprocess.run(['bash', str(tree / 'scripts' / script)], cwd=base, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60)

                with self.subTest(script=script, changed=changed, example='clean'):
                    target.write_text(original + good)
                    clean = run_check()
                    self.assertEqual(clean.returncode, 0, clean.stdout)
                for label, (source, diagnostic) in cases.items():
                    with self.subTest(script=script, changed=changed, example=label):
                        target.write_text(original + source)
                        result = run_check()
                        self.assertNotEqual(result.returncode, 0, f'{script} accepted {label} in ghost/blind.py\n{result.stdout}')
                        self.assertIn('blind.py', result.stdout, result.stdout)
                        self.assertRegex(result.stdout, diagnostic)
                        self.assertNotIn('ALL CHECKS PASSED', result.stdout)
