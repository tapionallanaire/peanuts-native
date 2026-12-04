"""End-to-end tests for per-game baselines, hold keys, env_switches.tsv epoch columns, generated env_gates_gen.h, runtime profiles, and dm_env."""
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

    def _gen_profile_header(self, extra):
        pdir = self.tmp / 'prof' / '0100000000F0F000'
        pdir.mkdir(parents=True, exist_ok=True)
        (pdir / 'game.tsv').write_text(BASE_TSV + extra, encoding='utf-8')
        out_h = self.tmp / 'game_profile.h'
        r = subprocess.run([sys.executable, str(GAME_PY), 'header', str(pdir), str(out_h)],
                           capture_output=True, text=True)
        return r.returncode, (r.stderr + r.stdout).strip(), out_h.read_text(encoding='utf-8') if r.returncode == 0 else ''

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

        self.assertTrue(ES._valid_gate('', ''))
        self.assertTrue(ES._valid_gate('1', '0'))
        self.assertFalse(ES._valid_gate('0', '0'))
        self.assertFalse(ES._valid_gate('42', ''))
        self.assertFalse(ES._valid_gate('', '0'))
        self.assertFalse(ES._valid_gate('-1', '0'))
        self.assertFalse(ES._valid_gate('abc', '0'))

    def test_game_py_baseline_and_hold_validation(self):
        rc, _, h = self._gen_profile_header('')
        self.assertEqual(rc, 0)
        self.assertIn('#define DM_GAME_BASELINE 0', h)
        self.assertIn('#define DM_GAME_NHOLDS 0', h)

        rc, _, h = self._gen_profile_header('baseline\t41\nhold\tDM_VK_IMG_DECL\nhold\tDM_AUDREN_WAIT\n')
        self.assertEqual(rc, 0)
        self.assertIn('#define DM_GAME_BASELINE 41', h)
        self.assertIn('#define DM_GAME_NHOLDS 2', h)
        self.assertIn('#define DM_GAME_HOLDS {"DM_VK_IMG_DECL", "DM_AUDREN_WAIT"}', h)

        for bad in ('baseline\t-1\n', 'baseline\tabc\n', 'baseline\t0x10\n', 'baseline\t1\nbaseline\t2\n'):
            rc, err, _ = self._gen_profile_header(bad)
            self.assertNotEqual(rc, 0, bad)
            self.assertIn('baseline', err)

        for bad in (
            'hold\tbad_name\n',
            'hold\tDM_VK_A\textra\n',
            'hold\tDM_VK_A\nhold\tDM_VK_A\n',
            ''.join(f'hold\tDM_VK_K{i}\n' for i in range(33)),
        ):
            rc, err, _ = self._gen_profile_header(bad)
            self.assertNotEqual(rc, 0, bad)
            self.assertIn('hold', err)

    def test_gen_runtime_profile_check_all(self):
        r = subprocess.run([sys.executable, str(GEN_RT), 'check-all'], cwd=REPO, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn('all macros known', r.stdout)

    @unittest.skipUnless(CC, 'needs a C compiler')
    def test_c_gate_unit_generated_header_hold_and_dm_env(self):
        # 1. Compile and run dm/host/tests/t_gate.c
        exe1 = self.tmp / ('t_gate.exe' if os.name == 'nt' else 't_gate')
        subprocess.run([CC, '-Wall', '-Werror', str(REPO / 'dm/host/tests/t_gate.c'), '-o', str(exe1)], check=True)
        r1 = subprocess.run([str(exe1)], capture_output=True, text=True, check=True)
        self.assertIn('t_gate: ok', r1.stdout)

        # 2. Generate env_gates_gen.h + game_profile.h (baseline 0, 41, 42, 42+hold) + host dm_env() override check
        tsv = self.tmp / 'env_switches.tsv'
        tsv.write_text(
            'name\tclass\tepoch\told_default\tmeaning\n'
            'DM_VK_IMG_DECL\tswitch\t42\t0\tdeclared image formats\n'
            'DM_AUDREN_WAIT\tswitch\t15\t0\taudio renderer wait\n',
            encoding='utf-8',
        )
        inc = self.tmp / 'inc'
        inc.mkdir()
        subprocess.run([sys.executable, str(REPO / 'dm/tools/env_switches.py'), '--gates-header',
                        str(inc / 'env_gates_gen.h'), str(tsv)], check=True)

        driver = self.tmp / 'driver.c'
        driver.write_text(
            '#include <stdio.h>\n'
            '#include <stdlib.h>\n'
            '#include <string.h>\n'
            '#include "game_profile.h"\n'
            '#include "dm_gate.h"\n'
            'static const char *host_env(const char *k) { const char *v = getenv(k); return v ? v : dm_gate_str(k); }\n'
            'int main(void) {\n'
            '    int r1 = 0, r2 = 0;\n'
            '    const dm_env_gate_t *g1 = dm_gate_lookup("DM_VK_IMG_DECL", &r1);\n'
            '    const dm_env_gate_t *g2 = dm_gate_lookup("DM_AUDREN_WAIT", &r2);\n'
            '    char b1[256] = "ADOPTED", b2[256] = "ADOPTED";\n'
            '    if (g1) dm_gate_line(b1, sizeof b1, g1, dm_gate_profile_baseline(), r1);\n'
            '    if (g2) dm_gate_line(b2, sizeof b2, g2, dm_gate_profile_baseline(), r2);\n'
            '    const char *ev = host_env("DM_AUDREN_WAIT");\n'
            '    printf("%s | %s | host=%s\\n", b1, b2, ev ? ev : "NULL");\n'
            '    return 0;\n'
            '}\n',
            encoding='utf-8',
        )

        cases = [
            ('', {}, '[gate] DM_VK_IMG_DECL=0 because baseline 0 < epoch 42 | [gate] DM_AUDREN_WAIT=0 because baseline 0 < epoch 15 | host=0'),
            ('baseline\t41\n', {}, '[gate] DM_VK_IMG_DECL=0 because baseline 41 < epoch 42 | ADOPTED | host=NULL'),
            ('baseline\t42\n', {}, 'ADOPTED | ADOPTED | host=NULL'),
            ('baseline\t42\nhold\tDM_VK_IMG_DECL\nhold\tDM_AUDREN_WAIT\n', {},
             '[gate] DM_VK_IMG_DECL=0 because profile holds it (epoch 42) | [gate] DM_AUDREN_WAIT=0 because profile holds it (epoch 15) | host=0'),
            ('baseline\t42\nhold\tDM_AUDREN_WAIT\n', {'DM_AUDREN_WAIT': '1'},
             'ADOPTED | [gate] DM_AUDREN_WAIT=0 because profile holds it (epoch 15) | host=1'),
        ]
        for extra, env_add, expect in cases:
            pdir = self.tmp / 'p_run' / '0100000000F0F000'
            pdir.mkdir(parents=True, exist_ok=True)
            (pdir / 'game.tsv').write_text(BASE_TSV + extra, encoding='utf-8')
            subprocess.run([sys.executable, str(GAME_PY), 'header', str(pdir), str(inc / 'game_profile.h')], check=True)
            exe = self.tmp / ('driver.exe' if os.name == 'nt' else 'driver')
            subprocess.run([CC, '-Wall', '-Werror', f'-I{inc}', f'-I{REPO / "dm/host"}', str(driver), '-o', str(exe)], check=True)
            env = {k: v for k, v in os.environ.items() if k not in ('DM_VK_IMG_DECL', 'DM_AUDREN_WAIT')}
            env.update(env_add)
            out = subprocess.run([str(exe)], env=env, capture_output=True, text=True, check=True).stdout.strip()
            self.assertEqual(out, expect)

        # 3. Verify generic runtime profile (profile.bin) round-trips baseline and hold identically to compile-time header
        pdir = self.tmp / 'p_rt' / '0100000000F0F000'
        pdir.mkdir(parents=True, exist_ok=True)
        (pdir / 'game.tsv').write_text(BASE_TSV + 'baseline\t42\nhold\tDM_VK_IMG_DECL\n', encoding='utf-8')
        pbin = self.tmp / 'p.profile.bin'
        stamp_h = inc / 'schema_stamp.h'
        subprocess.run([sys.executable, str(GEN_RT), 'schema-stamp', str(stamp_h)], cwd=REPO, check=True)
        subprocess.run([sys.executable, str(GEN_RT), 'profile', str(pdir), str(pbin)], cwd=REPO, check=True)

        rt_driver = self.tmp / 'rt_driver.c'
        rt_driver.write_text(
            '#include <stdio.h>\n'
            '#include "game_profile_generic.h"\n'
            '#include "dm_gate.h"\n'
            'int main(int argc, char **argv) {\n'
            '    const char *err = profile_rt_load(argv[1]);\n'
            '    if (err) { fprintf(stderr, "%s\\n", err); return 2; }\n'
            '    int r = 0;\n'
            '    const dm_env_gate_t *g = dm_gate_lookup("DM_VK_IMG_DECL", &r);\n'
            '    char b[256] = "NONE";\n'
            '    if (g) dm_gate_line(b, sizeof b, g, dm_gate_profile_baseline(), r);\n'
            '    printf("bl=%u nh=%u %s\\n", (unsigned)DM_GAME_BASELINE, (unsigned)DM_GAME_NHOLDS, b);\n'
            '    return 0;\n'
            '}\n',
            encoding='utf-8',
        )
        rt_exe = self.tmp / ('rt_driver.exe' if os.name == 'nt' else 'rt_driver')
        subprocess.run([
            CC, '-Wall', '-Werror', f'-I{inc}', f'-I{REPO / "dm/peanuts/profile"}', f'-I{REPO / "dm/host"}',
            str(rt_driver), str(REPO / 'dm/peanuts/profile/profile_rt.c'), '-o', str(rt_exe),
        ], check=True)
        out = subprocess.run([str(rt_exe), str(pbin)], capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(out, 'bl=42 nh=1 [gate] DM_VK_IMG_DECL=0 because profile holds it (epoch 42)')


if __name__ == '__main__':
    unittest.main()
