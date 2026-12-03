"""Tests for peanuts/scripts/shader_digest.py (no game dumps required)."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / 'peanuts/scripts/shader_digest.py'


class ShaderDigestTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, encoding='utf-8')

    def test_digest_and_compare_spv_dirs_with_stages(self):
        base_spv = self.tmp / 'base_spv'
        head_spv = self.tmp / 'head_spv'
        base_spv.mkdir(); head_spv.mkdir()
        (base_spv / '0000000000000001.spv').write_bytes(b'\x03\x02\x23\x07AAAA')
        (base_spv / '0000000000000002.spv').write_bytes(b'\x03\x02\x23\x07BBBB')
        (base_spv / '0000000000000003.spv').write_bytes(b'\x03\x02\x23\x07CCCC')

        (head_spv / '0000000000000001.spv').write_bytes(b'\x03\x02\x23\x07AAAA')   # unchanged
        (head_spv / '0000000000000002.spv').write_bytes(b'\x03\x02\x23\x07XXXX')   # changed
        (head_spv / '0000000000000004.spv').write_bytes(b'\x03\x02\x23\x07DDDD')   # added (0003 removed)

        smap = self.tmp / 'shader_map.tsv'
        smap.write_text(
            '# kind: evidence\n'
            'package\tindex\tstage\tdm_ctl_sha16\tsource\n'
            'main\t0\tvs\t0000000000000001\ta\n'
            'main\t1\tfs\t0000000000000002\tb\n'
            'main\t2\tcs\t0000000000000003\tc\n',
            encoding='utf-8',
        )

        d_base = self.tmp / 'base.tsv'
        d_head = self.tmp / 'head.tsv'
        r1 = self.run_cli('digest', str(base_spv), '--game', '0100000000010000', '--ref', 'base123', '--out', str(d_base))
        r2 = self.run_cli('digest', str(head_spv), '--game', '0100000000010000', '--ref', 'head456', '--out', str(d_head))
        self.assertEqual(r1.returncode, 0, r1.stderr)
        self.assertEqual(r2.returncode, 0, r2.stderr)
        self.assertIn('# format: peanuts-shader-digest-v1', d_base.read_text(encoding='utf-8'))

        rc = self.run_cli('compare', str(d_base), str(d_head), '--shader-map', str(smap), '--json')
        self.assertEqual(rc.returncode, 0, rc.stderr)
        data = json.loads(rc.stdout)
        g = data['games']['0100000000010000']
        self.assertEqual(g['changed'], 1)
        self.assertEqual(g['added'], 1)
        self.assertEqual(g['removed'], 1)
        self.assertEqual(g['unchanged'], 1)
        self.assertEqual(g['total'], 4)
        self.assertEqual(g['by_stage'], {'fs': 1})

    def test_compare_multi_game_digest_dirs(self):
        bdir = self.tmp / 'dig_base'
        hdir = self.tmp / 'dig_head'
        bdir.mkdir(); hdir.mkdir()
        (bdir / '0100000000010000.tsv').write_text('# format: peanuts-shader-digest-v1\n0000000000000001\t1111111111111111\n', encoding='utf-8')
        (hdir / '0100000000010000.tsv').write_text('# format: peanuts-shader-digest-v1\n0000000000000001\t2222222222222222\n', encoding='utf-8')
        (bdir / '010074F013262000.tsv').write_text('# format: peanuts-shader-digest-v1\n000000000000000a\taaaaaaaaaaaaaaaa\n', encoding='utf-8')
        (hdir / '010074F013262000.tsv').write_text('# format: peanuts-shader-digest-v1\n000000000000000a\taaaaaaaaaaaaaaaa\n', encoding='utf-8')

        rc = self.run_cli('compare', str(bdir), str(hdir), '--json')
        self.assertEqual(rc.returncode, 0, rc.stderr)
        data = json.loads(rc.stdout)
        self.assertEqual(data['games']['0100000000010000']['changed'], 1)
        self.assertEqual(data['games']['010074F013262000']['changed'], 0)

        rt = self.run_cli('compare', str(bdir), str(hdir))
        self.assertEqual(rt.returncode, 0, rt.stderr)
        self.assertIn('summary: 1/2 games changed, 1 shaders changed', rt.stdout)

    def test_vk_delta_manifest_supported(self):
        m1 = self.tmp / 'vk_delta_a.tsv'
        m2 = self.tmp / 'vk_delta_b.tsv'
        m1.write_text('# manifest\nversion\tabcdef012345\ngame\t0100ACD0163D0000\n0123456789abcdef\t1111111111111111\n', encoding='utf-8')
        m2.write_text('# manifest\nversion\tabcdef012346\ngame\t0100ACD0163D0000\n0123456789abcdef\t1111111111111111\n', encoding='utf-8')
        rc = self.run_cli('compare', str(m1), str(m2), '--json')
        self.assertEqual(rc.returncode, 0, rc.stderr)
        data = json.loads(rc.stdout)
        self.assertEqual(data['games']['0100ACD0163D0000']['changed'], 0)
        self.assertEqual(data['games']['0100ACD0163D0000']['unchanged'], 1)


if __name__ == '__main__':
    unittest.main()
