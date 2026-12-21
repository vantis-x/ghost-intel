import hashlib
import json
import os
import unittest
from pathlib import Path
from unittest import mock
from tests.support import HermeticCase
from ghost.proof import Spend


class ProofCache(HermeticCase):
    def test_judge_cache_recomputes_old_predictions_once_per_call_shape(self):
        cache = Path(self.tmp) / 'judge'
        cache.mkdir()
        legacy = '-'.join(('claude', 'sonnet', '5', '5'))
        for kind in ('picture', 'text'):
            key = hashlib.sha256(f'{legacy}\npredict:p\nsys\nask\n{kind}'.encode()).hexdigest()[:32]
            (cache / (key + '.json')).write_text(json.dumps({'out': 'stale', 'tag': 'predict:p'}), encoding='utf-8')
        spend = Spend(str(cache))
        inner = mock.Mock(side_effect=['fresh text', 'fresh picture'])
        call = spend.wrap(inner)
        answers = [call('sys', 'ask', self.tmp, 'predict:p', r'\S', image_dir=images) for images in (None, None, os.path.join(self.tmp, 'pictures'), os.path.join(self.tmp, 'pictures'))]
        self.assertEqual(answers, ['fresh text', 'fresh text', 'fresh picture', 'fresh picture'])
        self.assertEqual((spend.asked, spend.paid, inner.call_count), (4, 2, 2))
        self.assertEqual(len(list(cache.glob('*.json'))), 4)


if __name__ == '__main__':
    unittest.main()
