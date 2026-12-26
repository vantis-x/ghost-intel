import ast
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]


class DevelopmentRequirements(unittest.TestCase):
    def test_static_tools_are_explained_to_developers_and_absent_from_runtime(self):
        pages = [ROOT / name for name in ('CONTRIBUTING.md', 'README.md', 'CLAUDE.md')]
        pages.extend((ROOT / 'docs').rglob('*.md'))
        documentation = '\n'.join(p.read_text(encoding='utf-8') for p in pages if p.is_file())
        self.assertRegex(documentation, r'(?i)\b(?:lint(?:er|ing)?|ruff|flake8|pylint|pyflakes|static analysis)\b', 'Explain the lint check and its development prerequisites')
        self.assertRegex(documentation, r'(?i)\b(?:type[- ]?check(?:er|ing|s)?|mypy|pyright|basedpyright|pytype|ty check)\b', 'Explain the type check and its development prerequisites')
        metadata = (ROOT / 'pyproject.toml').read_text()
        project = re.search(r'(?ms)^\[project\]\s*$(.*?)(?=^\[|\Z)', metadata)
        self.assertIsNotNone(project)
        self.assertRegex(project.group(1), r'(?m)^dependencies\s*=\s*\[\s*\]\s*(?:#.*)?$', 'Development tools must not become product dependencies')
        runtime = [line.split('#', 1)[0].strip() for line in (ROOT / 'requirements.txt').read_text().splitlines()]
        self.assertFalse([line for line in runtime if line], 'The normal installation must still require no packages')
        tool_names = {'ruff', 'mypy', 'pyright', 'basedpyright', 'pytype', 'pyflakes', 'flake8', 'pylint', 'ty', 'pyre'}
        for source in (ROOT / 'ghost').rglob('*.py'):
            for node in ast.walk(ast.parse(source.read_bytes(), filename=str(source))):
                names = []
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
                    names = [node.module]
                for name in names:
                    self.assertNotIn(name.split('.')[0], tool_names, f'{source.name} imports a development-only tool')
        setup = '\n'.join(line for line in (ROOT / 'scripts/setup.sh').read_text().splitlines() if not line.lstrip().startswith('#'))
        self.assertNotRegex(setup, r'(?im)\b(?:pip3?|uv|brew|npm|pipx)\b[^\n]*\binstall\b[^\n]*(?:\b(?:ruff|mypy|pyright|basedpyright|ty|flake8|pylint|pyflakes|pytype)\b|requirements[-_.]dev)', 'The normal setup must not install the development toolchain')
        for manifest in ROOT.rglob('*requirements*.txt'):
            if any(part in {'.git', '.venv', '.cache'} for part in manifest.parts):
                continue
            for line in manifest.read_text().splitlines():
                requirement = line.split('#', 1)[0].strip()
                match = re.match(r'([A-Za-z0-9_-]+)', requirement)
                if match and match.group(1).lower() in tool_names:
                    self.assertRegex(requirement, r'^[\w-]+(?:\[[^]]+\])?\s*==\s*\d+(?:\.\d+)+(?:[\w.+-]*)?(?:\s*;.*)?$', f'Pin the development tool version in {manifest.name}')
