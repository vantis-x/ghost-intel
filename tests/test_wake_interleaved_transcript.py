"""Only results belonging to card-creating calls count, even in a large noisy transcript."""
import json
from pathlib import Path

from tests.support import HermeticCase


class InterleavedTranscript(HermeticCase):
    def test_unrelated_status_output_cannot_add_ids_between_valid_away_answers(self):
        from ghost import wake

        def call(key, command):
            return {'type': 'tool_use', 'name': 'Bash', 'id': key, 'input': {'command': command}}

        def result(key, content):
            return {'type': 'tool_result', 'tool_use_id': key, 'content': content}

        def away(fid):
            return json.dumps({'action': 'away', 'later': fid, 'fork_id': fid,
                               'why': 'ghost-fork later --fork-id ' + fid})

        ask = 'ghost-fork ask --project Maple --question Heading --options a.html b.html'
        logged = away('f20261227-foreign')
        first = away('f20261227-first')
        last = away('f20261227-last')
        noise = 'ordinary output ' * 8192
        invalid = [None, '', False, 7, [], {}, 'x' * 81]
        malformed = '\n'.join(json.dumps({'action': 'away', 'later': value}) for value in invalid)
        blocks = [call('a', ask), call('status', 'ghost-fork later --project Maple && cat history.log'),
                  result('a', first), call('b', 'env LANG=C ' + ask),
                  result('status', [{'type': 'text', 'text': noise + '\n' + logged},
                                    {'type': 'text', 'text': logged}, {'type': 'text', 'text': None}]),
                  result('b', [{'type': 'text', 'text': ''}, {'type': 'text', 'text': malformed},
                               {'type': 'text', 'text': last + '\n' + last}])]
        path = Path(self.tmp, 'interleaved.jsonl')
        with path.open('w', encoding='utf-8') as stream:
            for block in blocks:
                role = 'assistant' if block['type'] == 'tool_use' else 'user'
                stream.write(json.dumps({'type': role, 'message': {'role': role, 'content': [block]}}) + '\n')
        self.assertEqual(wake.away_fork_ids(str(path)), ['f20261227-first', 'f20261227-last'])
