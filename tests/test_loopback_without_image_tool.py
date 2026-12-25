import struct
import zlib
from pathlib import Path
from unittest import mock

from ghost import fork
from tests.test_cards import CardBase, Capture
from tests.test_lane_22b import solid


class TestMissingImageTool(CardBase):
    def test_png_metadata_alone_never_creates_a_comparison_when_sips_is_missing(self):
        original = Path(solid(str(Path(self.tmp) / 'original.png'), (45, 110, 195)))
        result = Path(self.tmp) / 'result.png'
        data = original.read_bytes()
        payload = b'Comment\x00Saved again'
        chunk = b'tEXt' + payload
        metadata = struct.pack('>I', len(payload)) + chunk + struct.pack('>I', zlib.crc32(chunk) & 0xffffffff)
        result.write_bytes(data[:-12] + metadata + data[-12:])
        self.assertNotEqual(original.read_bytes(), result.read_bytes())
        real_run = fork.subprocess.run

        def without_sips(command, *args, **kwargs):
            if isinstance(command, (list, tuple)) and Path(command[0]).name == 'sips':
                raise FileNotFoundError('sips is unavailable')
            return real_run(command, *args, **kwargs)

        window = Capture({'chosen': 1, 'ms_to_pick': 500, 'signals': {}})
        with mock.patch.object(fork.subprocess, 'run', side_effect=without_sips):
            fork.loopback('shop', 'Check the result', self.state, str(result), before=str(original), runner=window)
        details = window.moments[-1]['card']['details']
        self.assertTrue(details.get('after'))
        self.assertFalse(details.get('before'), 'Identical pixels with different PNG metadata must not produce a slider')
        self.assertRegex(details.get('before_note', '').lower(), r'same|unchanged|no visible change')
