"""Tests for peanuts/scripts/pr_impact.py and its integration in pr_ready.py."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
IMPACT = REPO / 'peanuts/scripts/pr_impact.py'
PR_READY = REPO / 'peanuts/scripts/pr_ready.py'
NOREPLY = '1+tester@users.noreply.github.com'


@unittest.skipUnless(shutil.which('git'), 'needs git')
class PrImpactTest(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.repo, ignore_errors=True)
        self.git('init', '-q', '-b', 'main')
        self.write('peanuts/release-titles.txt', '0100000000010000\n010074F013262000\n')
        self.write('docs/env_switches.tsv',
                   'name\tclass\tepoch\told_default\tmeaning\n'
                   'DM_VK_IMG_DECL\tswitch\t\t\tdeclared image formats\n'
                   'DM_VK_OLD_GATE\tswitch\t1\t0\told gate\n')
        self.write('dm/games/0100000000010000/game.tsv', 'name\tSuper Mario Odyssey\nbaseline\t1\n')
        self.write('dm/games/0100000000010000/README.md', '# SMO\n')
        self.write('dm/games/0100000000010000/smoke.tsv', '# smoke route\n')
        self.write('dm/games/010074F013262000/game.tsv', 'name\tXenoblade 3\nbaseline\t1\n')
        self.write('dm/games/010074F013262000/README.md', '# XC3\n')
        self.write('dm/games/0100ACD0163D0000/game.tsv', 'name\tBatman\nbaseline\t2\nhold\tDM_VK_IMG_DECL\n')
        self.write('dm/games/0100ACD0163D0000/README.md', '# Batman\n')
        self.write('dm/gfx/vk_android/vka_draw.c', 'int x;\n')
        self.write('dm/gfx/tools/vk_android_spv.py', 'x = 1\n')
        self.commit('base')
        self.git('branch', 'base')
        self.git('checkout', '-q', '-b', 'pr')

    def git(self, *a):
        env = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_COMMITTER_NAME='t', GIT_AUTHOR_EMAIL=NOREPLY, GIT_COMMITTER_EMAIL=NOREPLY)
        return subprocess.run(['git', *a], cwd=self.repo, check=True, capture_output=True, text=True, env=env).stdout.strip()

    def write(self, rel, text):
        p = self.repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8', newline='\n')

    def commit(self, msg):
        self.git('add', '-A')
        self.git('commit', '-q', '-m', msg)

    def test_gate_flip_and_digest_report(self):
        self.write('docs/env_switches.tsv',
                   'name\tclass\tepoch\told_default\tmeaning\n'
                   'DM_VK_IMG_DECL\tswitch\t2\t0\tdeclared image formats\n'
                   'DM_VK_OLD_GATE\tswitch\t1\t0\told gate\n')
        self.write('dm/gfx/tools/vk_android_spv.py', 'x = 2\n')
        self.commit('flip DM_VK_IMG_DECL at epoch 2 and update translator')

        dig_file = self.repo.parent / f'digests_{os.getpid()}.json'
        self.addCleanup(lambda: dig_file.unlink(missing_ok=True))
        dig_file.write_text(json.dumps({
            'games': {
                '0100000000010000': {'changed': 12, 'added': 0, 'removed': 0, 'unchanged': 100, 'total': 112},
                '010074F013262000': {'changed': 0, 'added': 0, 'removed': 0, 'unchanged': 50, 'total': 50},
            }
        }), encoding='utf-8')

        r = subprocess.run([sys.executable, str(IMPACT), '--base', 'base', '--digests', str(dig_file), '--json'],
                           cwd=self.repo, capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(len(data['flipped_gates']), 1)
        self.assertEqual(data['flipped_gates'][0]['name'], 'DM_VK_IMG_DECL')
        self.assertEqual(data['digests_count'], 2)
        self.assertEqual(data['digests_changed_games'], 1)

        by_tid = {row['tid']: row for row in data['game_rows']}
        self.assertEqual(by_tid['0100000000010000']['shaders_changed'], 12)
        self.assertEqual(by_tid['0100000000010000']['decision'], 'run smoke, then adopt')
        self.assertEqual(by_tid['010074F013262000']['decision'], 'held (baseline 1 < epoch 2)')
        self.assertEqual(by_tid['0100ACD0163D0000']['decision'], 'held (hold DM_VK_IMG_DECL)')

        # Gate matrix: DM_VK_OLD_GATE has epoch 1, all profiles have baseline >= 1 and none hold it -> ready to retire
        gm = data['gate_matrix']
        self.assertEqual(gm['retire'], ['DM_VK_OLD_GATE'])
        by_gate = {g['name']: g for g in gm['gates']}
        self.assertEqual(by_gate['DM_VK_IMG_DECL']['below'], 2)
        self.assertEqual(by_gate['DM_VK_IMG_DECL']['held'], 1)
        self.assertEqual(by_gate['DM_VK_IMG_DECL']['adopted'], 0)

        # pr_ready.py integrates it as non-blocking
        rr = subprocess.run([sys.executable, str(PR_READY), '--base', 'base', '--digests', str(dig_file)],
                            cwd=self.repo, capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(rr.returncode, 0, rr.stdout + rr.stderr)
        self.assertIn('default flips: 1 gate(s): DM_VK_IMG_DECL (epoch 2, old_default=0)', rr.stdout)
        self.assertIn('translator digest: 1/2 local game(s) changed', rr.stdout)
        self.assertIn('retirement list: DM_VK_OLD_GATE', rr.stdout)

    def test_gates_cli_and_stale_holds(self):
        self.write('dm/games/010074F013262000/game.tsv', 'name\tXenoblade 3\nbaseline\t1\nhold\tDM_VK_RETIRED\n')
        self.commit('stale hold')
        r = subprocess.run([sys.executable, str(PR_READY), '--gates'], cwd=self.repo, capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('ready to retire: DM_VK_OLD_GATE', r.stdout)
        self.assertIn('DM_VK_RETIRED - not an active gate', r.stdout)


if __name__ == '__main__':
    unittest.main()
