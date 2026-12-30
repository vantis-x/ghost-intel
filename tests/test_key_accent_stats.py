import unicodedata
from tests.support import Base


class AccentStats(Base):
    def test_pick_counts_follow_folder_identity_across_spellings(self):
        from ghost import fork
        nfc = 'Résumé Studio'
        nfd = unicodedata.normalize('NFD', nfc)
        for i, name in enumerate((nfc, nfd, 'Resume Studio')):
            self.state.append_jsonl(fork.FORKS, {'event': 'fork', 'fork_id': 'pick%d' % i, 'project': name, 'action': 'asked'})
        for name in (nfc, nfd):
            result = fork.stats(name, self.state)
            self.assertEqual((result['forks'], result['asked']), (2, 2))
        self.assertEqual(fork.stats('Resume Studio', self.state)['forks'], 1)
