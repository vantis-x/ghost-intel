import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class MissingStaticTool(unittest.TestCase):
    def test_unavailable_external_tools_cannot_turn_a_bad_change_green(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            tree = base / 'offline checkout'
            shutil.copytree(ROOT, tree, ignore=shutil.ignore_patterns('.git', '.venv', '.cache', '.build', '__pycache__', '.ruff_cache', '.mypy_cache'))
            tools = base / 'bin'
            tools.mkdir()
            home = base / 'home'
            home.mkdir()
            for name in ('bash', 'sh', 'dirname', 'basename', 'pwd', 'cat', 'mktemp', 'chmod', 'rm', 'tail', 'sed', 'grep', 'awk', 'find', 'sort', 'cut', 'tr', 'tee', 'head', 'wc', 'id', 'uname', 'env', 'mkdir', 'touch', 'git', 'xargs', 'printf', 'date', 'readlink', 'realpath'):
                command = shutil.which(name)
                if command:
                    (tools / name).symlink_to(command)
            for name in ('python', 'python3'):
                (tools / name).symlink_to(sys.executable)
            for name in ('pip', 'pip3', 'pipx', 'brew', 'npm', 'npx', 'uv'):
                executable = tools / name
                executable.write_text('#!/bin/sh\nprintf "%s\\n" "$0 $*" >> "$INSTALL_ATTEMPTS"\nexit 127\n')
                executable.chmod(0o755)
            for name in ('window/build.sh', 'window/test.sh', 'tests/hooks_test.sh', 'scripts/ghost-proof'):
                (tree / name).write_text('#!/bin/sh\nexit 0\n')
            (tree / 'bench/selftest.py').write_text('pass\n')
            (tree / 'scripts/run_tests.py').write_text('''from pathlib import Path
import sys
if '--quick-list' in sys.argv:
    Path(sys.argv[sys.argv.index('--quick-list') + 1]).write_text('tests.test_quick\\n')
if '--slowest-to' in sys.argv:
    Path(sys.argv[sys.argv.index('--slowest-to') + 1]).write_text('')
''')
            attempts = base / 'installation-attempts'
            env = dict(HOME=str(home), TMPDIR=str(base), PATH=str(tools), INSTALL_ATTEMPTS=str(attempts), GHOST_CHECK_LOCK='0', GHOST_FEEDBACK='0', GHOST_STATE=str(base / 'ghost_state'), HARNESS_CHANGED_FILES='ghost/blind.py', PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1', PIP_NO_INDEX='1', UV_OFFLINE='1', npm_config_offline='true', GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')
            target = tree / 'ghost/blind.py'
            target.write_text(target.read_text() + '\n\ndef offline_pick(options):\n    return options[missing_offline_index]\n')
            result = subprocess.run(['/bin/bash', str(tree / 'scripts/check-quick.sh')], cwd=tree, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=45)
            self.assertNotEqual(result.returncode, 0, 'Missing development tools must not silently disable the checks\n' + result.stdout)
            self.assertNotIn('ALL CHECKS PASSED', result.stdout)
            self.assertRegex(result.stdout, r'(?i)missing_offline_index|blind\.py|ruff|mypy|pyright|pyflakes|flake8|pylint|pytype|\bty\b|lint|type[- ]?check|static analysis|dev(?:elopment)?[- ](?:tools|dependencies|requirements)', 'Report the actual source defect or the missing development requirement')
            if attempts.exists():
                self.assertNotRegex(attempts.read_text(), r'(?im)\b(?:install|add|sync|download)\b', 'A check must not install development packages by itself')
