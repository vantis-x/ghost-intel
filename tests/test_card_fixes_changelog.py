import itertools
import re
import unittest
from pathlib import Path


class TestCardFixesChangelog(unittest.TestCase):
    def test_three_separate_changelog_bullets_describe_the_card_behaviors(self):
        log = (Path(__file__).resolve().parents[1] / 'CHANGELOG.md').read_text(encoding='utf-8')
        bullets = [line[2:].strip().lower() for line in log.splitlines() if line.startswith('- ')]
        topics = {
            'earlier picture': (r'\b(before|earlier|previous|prior|slider|comparison)\b',
                                r'\b(pictures?|screenshots?|images?|snapshots?|slider|comparison|after)\b'),
            'open key': (r'\b(hotkey|shortcut|keyboard|key|press(?:ing)?|o)\b',
                         r'\bopen(?:s|ed|ing)?\b', r'\b(site|page|browser|result|website|link)\b'),
            'card placement': (r'\b(card|strip|panel|picker)\b', r'\b(site|page|browser|website)\b',
                               r'\b(cover\w*|overlap\w*|aside|clear|away|beside|move\w*|position\w*|place\w*|obscur\w*|block\w*|way|visible)\b'),
        }
        matches = []
        for topic, patterns in topics.items():
            found = [i for i, bullet in enumerate(bullets) if all(re.search(pattern, bullet) for pattern in patterns)]
            self.assertTrue(found, 'Add a changelog bullet about ' + topic)
            matches.append(found)
        self.assertTrue(any(len(set(indices)) == 3 for indices in itertools.product(*matches)),
                        'Each of the three card behaviors needs its own changelog bullet')
