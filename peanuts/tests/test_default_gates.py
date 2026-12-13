"""peanuts/scripts/default_gates.py: what opens a finding and what settles it, on a made-up repository (no game data)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/default_gates.py'
sys.path.insert(0, str(SCRIPT.parent))
import default_gates  # noqa: E402

NOREPLY = '1+tester@users.noreply.github.com'
HEAD = 'name\tclass\tmeaning\tepoch\told_default\tretire_by\n'
OUT, UNRELEASED = '0100000000010000', '0100000000000001'
DRAW = 'dm/gfx/vk_android/vka_draw.c'
PROFILE = 'name\tA Game\ntex_up\ton\noption\tDM_VK_OPT\tLabel\nrecommend\tany\toption.DM_VK_OPT=on\nfps_limit\t30\n'
LEDGER = "SWITCH_BINDING = [\n    ('tex_up', '', {'what': 'x', 'goal': 'host'}),\n    ('fps_limit', '', {'what': 'y', 'goal': 'game'}),\n]\n"


def review(login, body, state='APPROVED'):
    return {'user': {'login': login}, 'state': state, 'body': body}


@unittest.skipUnless(shutil.which('git'), 'needs git')
class DefaultGates(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.repo, ignore_errors=True)
        self.git('init', '-q', '-b', 'base')
        self.write('peanuts/release-titles.txt', OUT + '\n')
        self.write(default_gates.LEDGER, LEDGER)
        self.table('DM_VK_A\tswitch\tdoes a (default 0)\n')
        self.write(DRAW, 'int a = VKA_ENV("DM_VK_A", 0);\n')
        for t in (OUT, UNRELEASED): self.write(f'dm/games/{t}/game.tsv', PROFILE)
        self.commit()
        self.git('checkout', '-q', '-b', 'pr')

    def git(self, *a):
        env = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_COMMITTER_NAME='t', GIT_AUTHOR_EMAIL=NOREPLY, GIT_COMMITTER_EMAIL=NOREPLY)
        subprocess.run(['git', *a], cwd=self.repo, check=True, capture_output=True, env=env)

    def write(self, rel, text):
        p = self.repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8', newline='\n')

    def table(self, rows):
        self.write(default_gates.TABLE, HEAD + rows)

    def commit(self):
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'x')

    def check(self, *reviews, author='someone'):
        self.commit()
        a = []
        if reviews:
            f = self.repo / '.git/reviews.json'
            f.write_text(json.dumps(reviews), encoding='utf-8')
            a = ['--author', author, '--reviews', str(f)]
        r = subprocess.run([sys.executable, str(SCRIPT), '--base', 'base', *a], cwd=self.repo, capture_output=True, text=True, encoding='utf-8')
        self.assertIn(r.returncode, (0, 1), r.stderr)
        return r.returncode, r.stdout

    def flip(self, row='DM_VK_A\tswitch\tdoes a (default 1)\n'):
        self.write(DRAW, 'int a = VKA_ENV("DM_VK_A", 1);\n')
        self.table(row)

    def test_default_moves(self):
        self.flip()
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn('DM_VK_A: 0 becomes 1 for every game', out)

    def test_default_moves_though_the_table_says_nothing(self):
        self.write(DRAW, 'int a = VKA_ENV("DM_VK_A", 1);\n')
        self.assertEqual(self.check()[0], 1)

    def test_default_gate_settles_it(self):
        self.flip('DM_VK_A\tswitch\tdoes a (default 1)\t1\t0\t2027-01-01\n')
        self.assertEqual(self.check(), (0, self.check_note()))

    def check_note(self):
        return ('note: shared runtime code changes. This check sees defaults and rows only: say in the pull request whether any game behaves differently.\n'
                'default gates: nothing open\n')

    def test_default_gate_that_goes_away(self):
        self.git('checkout', '-q', 'base')
        self.flip('DM_VK_A\tswitch\tdoes a (default 1)\t1\t0\t2027-01-01\n')
        self.commit()
        self.git('checkout', '-q', '-B', 'pr')
        for row in ('DM_VK_A\tswitch\tdoes a (default 1)\n', ''):   # the epoch taken out, and the whole row
            self.table(row + f'DM_VK_Z\tpath\t{len(row)}\n')
            self.assertIn('its default gate (epoch 1) goes away', self.check()[1])

    def test_new_switch(self):
        for default, code in (('0', 0), ('0.0', 0), ('DM_GAME_B', 0), ('1', 1), ('V.qcom_old', 1)):
            self.write(DRAW, f'int a = VKA_ENV("DM_VK_A", 0), b = VKA_ENV("DM_VK_B", {default});\n')
            self.assertEqual(self.check()[0], code, default)

    def test_log_switch_and_reworded_row_are_no_finding(self):
        self.write(DRAW, 'int a = VKA_ENV("DM_VK_A", 0), b = VKA_ENV("DM_VK_LOG", 1);\n')
        self.table('DM_VK_A\tswitch\tdoes a, in other words (default 0)\nDM_VK_LOG\tdiagnostic\tlogs (default 1)\n')
        self.assertEqual(self.check()[0], 0)

    def test_new_switch_only_the_table_tells_of(self):
        a = 'DM_VK_A\tswitch\tdoes a (default 0)\n'
        for default, code in (('0', 0), ('1', 1)):
            self.table(a + f'DM_HOST_B\tswitch\tread by the host (default {default})\n')
            self.assertEqual(self.check()[0], code, default)

    def test_class_of_a_switch(self):
        self.flip('DM_VK_A\tdiagnostic\tdoes a (default 1)\n')   # relabelled as a log while its default moves
        self.assertIn('DM_VK_A: 0 becomes 1', self.check()[1])
        self.git('checkout', '-q', 'base')
        self.table('DM_VK_A\tswitch\tdoes a (default 0)\nDM_HOST_B\tdiagnostic\tlogs (default 1)\n')
        self.commit()
        self.git('checkout', '-q', '-B', 'pr')
        self.table('DM_VK_A\tswitch\tdoes a (default 0)\nDM_HOST_B\tswitch\tlogs (default 1)\n')   # a corrected class moves no default
        self.assertEqual(self.check()[0], 0)

    def test_calls_over_lines_and_comments(self):
        for code, text in ((1, 'int a = VKA_ENV("DM_VK_A",\n    1);\n'), (1, 'int a = VKA_ENV("DM_VK_A", /* was 0 */ 1);\n'),
                           (0, 'int a = VKA_ENV("DM_VK_A",\n    0 /* not 1 */);   // VKA_ENV("DM_VK_A", 1)\n/* VKA_ENV("DM_VK_A", 1) */\n'),
                           (1, 'const char *p = "dm/*";\nint a = VKA_ENV("DM_VK_A", 1); /* x */\n')):
            self.write(DRAW, text)
            self.assertEqual(self.check()[0], code, text)

    def test_release_game_loses_repair_rows(self):
        self.write(f'dm/games/{OUT}/game.tsv', 'name\tA Game\nfps_limit\t30\n')
        out = self.check()[1]
        for want in ('row: tex_up on', 'row: option DM_VK_OPT', 'row: recommend DM_VK_OPT=on'): self.assertIn(want, out)

    def test_release_game_loses_a_recommended_setting(self):
        rec = 'recommend\tany\tpso_async=off option.DM_VK_OPT=on\nrecommend\tdriver.id=8\tdriver=18\n'
        self.git('checkout', '-q', 'base')
        self.write(f'dm/games/{OUT}/game.tsv', 'name\tA Game\n' + rec)
        self.commit()
        self.git('checkout', '-q', '-B', 'pr')
        for new, want in ((rec.replace('pso_async=off ', ''), 'recommend pso_async=off'), (rec.replace('=off', '=on'), 'recommend pso_async=off'),
                          (rec.replace('driver=18', 'driver=8'), 'recommend driver=18'), (rec.replace('option.DM_VK_OPT=on', ''), 'recommend DM_VK_OPT=on')):
            self.write(f'dm/games/{OUT}/game.tsv', 'name\tA Game\n' + new)
            code, out = self.check()
            self.assertEqual((code, out.count('OPEN')), (1, 1), out)
            self.assertIn(want, out)
        self.assertEqual(self.check_again([review('igawa6', 'Verdict: shared DM_VK_OPT. Reason: x')]), 0)   # a verdict names the setting without its value

    def test_rows_that_are_no_loss(self):
        self.write(f'dm/games/{OUT}/game.tsv', PROFILE.replace('Label', 'A better label').replace('fps_limit\t30\n', ''))   # a reworded option; a key that repairs nothing
        self.write(f'dm/games/{UNRELEASED}/game.tsv', 'name\tA Game\n')   # not a release game
        self.assertEqual(self.check()[0], 0)

    def test_verdicts(self):
        ok = 'Looked at the logs.\nVerdict: shared `DM_VK_A`. Reason: the console does it'
        self.flip()
        for code, reviews in (
                (0, [review('igawa6', ok)]),
                (0, [review('igawa6', ok), review('igawa6', 'thanks', 'COMMENTED')]),
                (1, [review('stranger', ok)]),                                                 # not a reviewer
                (1, [review('Author', ok)]),                                                   # the author
                (1, [review('igawa6', ok, 'COMMENTED')]),                                      # no approval
                (1, [review('igawa6', ok), review('igawa6', 'wait', 'CHANGES_REQUESTED')]),     # taken back
                (1, [review('igawa6', 'Verdict: shared DM_VK_OTHER. Reason: x')]),             # another item
                (1, [review('igawa6', 'Looks good')]),
                (1, [review('igawa6', 'Verdict: temporary DM_VK_A. Reason: x. Exit: y')]),
                (1, [review('igawa6', ok), review('davdxpx', 'Verdict: title DM_VK_A. Reason: x')])):   # two that differ: the game stays where it is
            self.git('commit', '-q', '--allow-empty', '-m', 'x')
            self.assertEqual(self.check_again(reviews), code, reviews)

    def check_again(self, reviews):
        self.write(DRAW, (self.repo / DRAW).read_text(encoding='utf-8') + '// again\n')   # check() commits: give it something
        return self.check(*reviews, author='author')[0]

    def test_a_verdict_names_several_items(self):
        self.assertEqual(default_gates.verdicts([review('davdxpx', 'Verdict: shared tex_flush_upload, tex_dirty_upload. Reason: ran all seven')], 'x'),
                         {'tex_flush_upload': ('shared', 'davdxpx'), 'tex_dirty_upload': ('shared', 'davdxpx')})

    def test_this_repository_s_ledger_is_readable(self):
        r = subprocess.run([sys.executable, '-c', 'import sys; sys.path.insert(0, "peanuts/scripts"); import default_gates as d; print(*d.repair_keys("HEAD"))'],
                           cwd=SCRIPT.parents[2], capture_output=True, text=True, encoding='utf-8')
        self.assertIn('tex_flush_upload', r.stdout.split(), r.stderr)


if __name__ == '__main__':
    unittest.main()
