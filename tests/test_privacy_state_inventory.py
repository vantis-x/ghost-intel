import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def state_names(path):
    tree = ast.parse(path.read_text(encoding='utf-8'))
    constants = {}
    for stmt in tree.body:
        if not isinstance(stmt, ast.Assign):
            continue
        target, value = stmt.targets[0], stmt.value
        pairs = [(target, value)]
        if isinstance(target, ast.Tuple) and isinstance(value, ast.Tuple):
            pairs = zip(target.elts, value.elts)
        for key, val in pairs:
            if isinstance(key, ast.Name) and isinstance(val, ast.Constant) and isinstance(val.value, str):
                constants[key.id] = val.value
                if key.id.isupper() and val.value.endswith(('.json', '.jsonl', '.lock')):
                    yield val.value.split('/')[0]

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        method = getattr(node.func, 'attr', '')
        arg = node.args[0]
        if method == 'join' and len(node.args) > 1 and ast.unparse(arg) in {'root', 'self.root', 'state.root'}:
            arg = node.args[1]
        elif isinstance(node.func, ast.Name) and node.func.id == 'Memory' and len(node.args) > 1:
            arg = node.args[1]
        elif method not in {'path', 'write_json', 'append_jsonl'}:
            continue
        name = constants.get(arg.id) if isinstance(arg, ast.Name) else getattr(arg, 'value', None)
        if isinstance(name, str) and name:
            yield name.split('/')[0]


class StateInventory(unittest.TestCase):
    def test_every_state_name_has_a_table_entry(self):
        names = {name for path in (ROOT / 'ghost').glob('*.py') for name in state_names(path)}
        for hook in (ROOT / 'hooks').glob('*.sh'):
            names.update(re.findall(r'\$st/([.\w-]+)', hook.read_text(encoding='utf-8')))
        doc = (ROOT / 'docs/privacy.md').read_text(encoding='utf-8')
        section = doc.partition('## What is stored, and where')[2].split('\n## ', 1)[0]
        listed = {p.split('/')[0] for line in section.splitlines() if line.lstrip().startswith('|')
                  for p in re.findall(r'`([^`]+)`', line)}
        self.assertTrue(names, 'No writer paths found')
        missing = sorted(names - listed)
        self.assertFalse(missing, f'State names absent from the privacy table: {missing}')


if __name__ == '__main__':
    unittest.main()
