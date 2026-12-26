from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]


class AgentGuideScope(unittest.TestCase):
    def test_guide_preserves_project_knowledge_without_copying_mechanical_rules(self):
        path = ROOT / 'CLAUDE.md'
        self.assertTrue(path.is_file(), 'The project needs a root agent guide')
        visible = re.sub(r'<!--.*?-->', '', path.read_text(encoding='utf-8'), flags=re.S)
        self.assertRegex(visible, r'(?i)(?:ghost_state|GHOST_[A-Z_]+|\.vantis/|ghost-proof|proof/bar\.json|model calls?|real (?:models?|builds?)|robot-picker|agent-protocol\.md|\.claude-plugin/|launchd/|headless|frozen (?:data|tree)|state (?:folder|directory)|learning (?:files?|proof)|practice (?:folder|directory))', 'Include useful Ghost Intel behavior that an agent cannot infer from the directory names alone')
        mechanical = re.compile(r'(?i)\b(?:avoid|never|always|do not|don\x27t|must not|must|no|remove|forbid(?:den)?)\s+(?:use\s+|leave\s+|have\s+|add\s+|write\s+|allow\s+)?(?:unused (?:imports?|variables?)|undefined (?:names?|variables?)|bare except(?: clauses?)?|duplicate (?:keys?|imports?|arguments?)|unreachable code|mutable default arguments?|wildcard imports?|star imports?|shadow(?:ing)? builtins?|invalid escape sequences?|incompatible (?:return |argument )?types?)\b')
        self.assertIsNone(mechanical.search(visible), 'Keep machine-enforced lint and type rules in the checks, outside the agent guide')
        rule_codes = re.findall(r'(?<![A-Za-z0-9])(?:[FEW]\d{3}|[A-Z]{2,5}\d{3}|report[A-Z][A-Za-z]+)(?![A-Za-z0-9])', visible)
        self.assertLess(len(set(rule_codes)), 2, 'The agent guide should not inventory individual checker rules')
