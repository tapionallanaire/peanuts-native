"""End-to-end tests for per-game baselines, env_switches.tsv epoch columns, generated env_gates_gen.h, and C gate lookup."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / 'dm/tools'))
import env_switches as ES   # noqa: E402

GAME_PY = REPO / 'dm/games/game.py'
GEN_RT = REPO / 'dm/peanuts/profile/gen_runtime_profile.py'
CC = shutil.which('cc') or shutil.which('clang') or shutil.which('gcc')

BASE_TSV = (
    'title_id\t0100000000F0F000\n'
    'name\tGate Test\n'
    'program_id\t0100000000F0F000\n'
    'modules\tmain\n'
    'romfs_marker\tromfs.img\n'
    'mem_reserve\t0x100000\n'
    'mem_alias\t0x100000\n'
    'mem_stack\t0x100000\n'
    'app_pool\t0x100000\n'
)


class BaselinesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_env_switches_epoch_validation_and_codegen(self):
        tsv = self.tmp / 'env_switches.tsv'
        tsv.write_text(
            'name\tclass\tepoch\told_default\tmeaning\n'
            'DM_VK_IMG_DECL\tswitch\t42\t0\tdeclared image formats\n'
            'DM_VK_PLAIN\tswitch\t\t\tordinary switch\n'
            'DM_AUDREN_WAIT\tswitch\t15\t0\taudio renderer wait\n',
            encoding='utf-8',
        )
        self.assertEqual(ES.current_epoch(tsv), 42)
        self.assertEqual(ES.gates(tsv), [('DM_AUDREN_WAIT', 15, '0'), ('DM_VK_IMG_DECL', 42, '0')])
        hdr = ES.gates_header(tsv)
        self.assertIn('#define DM_ENV_CURRENT_EPOCH 42u', hdr)
        self.assertIn('DM_ENV_GATE_COUNT = 2', hdr)
        self.assertIn('{"DM_VK_IMG_DECL", 42u, "0"}', hdr)

        # Validation helpers
        self.assertTrue(ES._valid_gate('', ''))
        self.assertTrue(ES._valid_gate('1', '0'))
        self.assertFalse(ES._valid_gate('0', '0'))
        self.assertFalse(ES._valid_gate('42', ''))
        self.assertFalse(ES._valid_gate('', '0'))
        self.assertFalse(ES._valid_gate('-1', '0'))
        self.assertFalse(ES._valid_gate('abc', '0'))

    def test_game_py_baseline_validation(self):
        def gen(extra):
            pdir = self.tmp / 'prof' / '0100000000F0F000'
            pdir.mkdir(parents=True, exist_ok=True)
            (pdir / 'game.tsv').write_text(BASE_TSV + extra, encoding='utf-8')
            out_h = self.tmp / 'game_profile.h'
            r = subprocess.run([sys.executable, str(GAME_PY), 'header', str(pdir), str(out_h)],
                               capture_output=True, text=True)
            return r.returncode, (r.stderr + r.stdout).strip(), out_h.read_text(encoding='utf-8') if r.returncode == 0 else ''

        rc, _, h = gen('')
        self.assertEqual(rc, 0)
        self.assertIn('#define DM_GAME_BASELINE 0', h)

        rc, _, h = gen('baseline\t41\n')
        self.assertEqual(rc, 0)
        self.assertIn('#define DM_GAME_BASELINE 41', h)

        for bad in ('baseline\t-1\n', 'baseline\tabc\n', 'baseline\t0x10\n', 'baseline\t1\nbaseline\t2\n'):
            rc, err, _ = gen(bad)
            self.assertNotEqual(rc, 0, bad)
            self.assertIn('baseline', err)

    def test_gen_runtime_profile_check_all(self):
        r = subprocess.run([sys.executable, str(GEN_RT), 'check-all'], cwd=REPO, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('all macros known', r.stdout)

    @unittest.skipUnless(CC, 'needs a C compiler')
    def test_c_gate_unit_and_generated_header(self):
        # 1. Compile and run dm/host/tests/t_gate.c
        exe1 = self.tmp / ('t_gate.exe' if os.name == 'nt' else 't_gate')
        subprocess.run([CC, '-Wall', '-Werror', str(REPO / 'dm/host/tests/t_gate.c'), '-o', str(exe1)], check=True)
        r1 = subprocess.run([str(exe1)], capture_output=True, text=True, check=True)
        self.assertIn('t_gate: ok', r1.stdout)

        # 2. Generate env_gates_gen.h + game_profile.h (baseline 41 vs 42) and run end-to-end
        tsv = self.tmp / 'env_switches.tsv'
        tsv.write_text(
            'name\tclass\tepoch\told_default\tmeaning\n'
            'DM_VK_IMG_DECL\tswitch\t42\t0\tdeclared image formats\n',
            encoding='utf-8',
        )
        inc = self.tmp / 'inc'
        inc.mkdir()
        subprocess.run([sys.executable, str(REPO / 'dm/tools/env_switches.py'), '--gates-header',
                        str(inc / 'env_gates_gen.h'), str(tsv)], check=True)

        driver = self.tmp / 'driver.c'
        driver.write_text(
            '#include <stdio.h>\n'
            '#include <string.h>\n'
            '#include "game_profile.h"\n'
            '#include "dm_gate.h"\n'
            'int main(void) {\n'
            '    int reason = 0;\n'
            '    const dm_env_gate_t *g = dm_gate_lookup("DM_VK_IMG_DECL", &reason);\n'
            '    if (!g) { puts("ADOPTED"); return 0; }\n'
            '    char b[256]; dm_gate_line(b, sizeof b, g, dm_gate_profile_baseline(), reason);\n'
            '    puts(b);\n'
            '    return 0;\n'
            '}\n',
            encoding='utf-8',
        )

        for extra, expect in (
            ('', '[gate] DM_VK_IMG_DECL=0 because baseline 0 < epoch 42'),
            ('baseline\t41\n', '[gate] DM_VK_IMG_DECL=0 because baseline 41 < epoch 42'),
            ('baseline\t42\n', 'ADOPTED'),
        ):
            pdir = self.tmp / 'p_run' / '0100000000F0F000'
            pdir.mkdir(parents=True, exist_ok=True)
            (pdir / 'game.tsv').write_text(BASE_TSV + extra, encoding='utf-8')
            subprocess.run([sys.executable, str(GAME_PY), 'header', str(pdir), str(inc / 'game_profile.h')], check=True)
            exe = self.tmp / ('driver.exe' if os.name == 'nt' else 'driver')
            subprocess.run([CC, '-Wall', '-Werror', f'-I{inc}', f'-I{REPO / "dm/host"}', str(driver), '-o', str(exe)], check=True)
            out = subprocess.run([str(exe)], capture_output=True, text=True, check=True).stdout.strip()
            self.assertEqual(out, expect)


if __name__ == '__main__':
    unittest.main()
