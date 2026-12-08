"""Dynamic texture handles (dm/games/README.md, tex_dyn_slots; docs/reference/shaders.md, Texture slots picked at run time): the Android replay loads a shader with
Ryujinx's fallback arrays of buffer-texture handles only when its module proves every handle reaching them comes from c2's tables (dm/gfx/vk_android/vka_dynsrc.h,
vka_shader.c dyn_refusal), for every game. It was the profile key tex_dyn_slots first (OCTOPATH TRAVELER 0, FINAL FANTASY RESONANCE and its Asian release,
CAPTAIN TSUBASA 2: WORLD FIGHTERS, Minecraft Dungeons II, FANTASY LIFE i); no profile sets it now. The key stays readable for the Metal host (nvn_mtl.m) and
profile.bin keeps its field (dropping it would change every game's profile.bin).

Checked here: game.py's values and macro, the macro for every real profile, that the Vulkan replay reads no profile value for it, and the proof's own test
(dm/host/tests t_android_dynsrc) built and run."""
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
GAME = ROOT / 'dm/games/game.py'
VKA = ROOT / 'dm/gfx/vk_android'
ID = '0100000000F0F000'
TSV = ('title_id\t' + ID + '\nname\tTest\nprogram_id\t' + ID + '\nmodules\tmain\nromfs_marker\tromfs.img\n'
       'mem_reserve\t0x100000\nmem_alias\t0x100000\nmem_stack\t0x100000\napp_pool\t0x100000\n')


def header(rows=None, title=ID):
    """(exit code, output, the DM_GAME_TEX_DYN_SLOTS lines) of game.py header: a synthetic profile with these rows, or a real one (rows None)"""
    with tempfile.TemporaryDirectory() as d:
        env = dict(os.environ)
        if rows is not None:
            Path(d, title).mkdir()
            (Path(d, title) / 'game.tsv').write_text(TSV + rows)
            env['DM_GAMES_DIR'] = d
        out = Path(d, 'game.h')
        r = subprocess.run([sys.executable, str(GAME), 'header', title, str(out)], env=env, capture_output=True, text=True)
        lines = [ln for ln in out.read_text().splitlines() if 'DM_GAME_TEX_DYN_SLOTS' in ln] if out.exists() else []
    return r.returncode, (r.stderr + r.stdout).strip(), lines


class GameKey(unittest.TestCase):
    def test_values(self):   # still readable, for the Metal host
        self.assertEqual(header('')[::2], (0, ['#define DM_GAME_TEX_DYN_SLOTS 0']))
        self.assertEqual(header('tex_dyn_slots\ton\n')[::2], (0, ['#define DM_GAME_TEX_DYN_SLOTS 1']))
        self.assertNotEqual(header('tex_dyn_slots\tyes\n')[0], 0)

    def test_real_profiles(self):   # no profile sets the key: 0 for every game
        titles = sorted(p.name for p in (ROOT / 'dm/games').iterdir() if re.fullmatch(r'[0-9A-F]{16}', p.name) and (p / 'game.tsv').exists())
        self.assertGreater(len(titles), 100)
        for t in titles:
            self.assertNotIn('\ntex_dyn_slots\t', '\n' + (ROOT / 'dm/games' / t / 'game.tsv').read_text(encoding='utf-8'), t)
        for t in ('01005270232F2000', '0100606026F12000', '01007EF00011E000'):   # two former users and a game that never set it
            rc, out, lines = header(None, t)
            self.assertEqual(rc, 0, f'{t}: {out}')
            self.assertEqual(lines, ['#define DM_GAME_TEX_DYN_SLOTS 0'], t)


class Replay(unittest.TestCase):
    def test_no_profile_value(self):   # the Vulkan replay decides per shader: no file of it reads the key
        for p in sorted(VKA.glob('*.[ch]')):
            self.assertNotIn('DM_GAME_TEX_DYN_SLOTS', p.read_text(encoding='utf-8', errors='replace'), p.name)
        self.assertIn('vkds_prove(', (VKA / 'vka_shader.c').read_text(encoding='utf-8'))

    @unittest.skipUnless(shutil.which('cc'), 'needs a C compiler')
    def test_proof(self):   # the proof's unit test (dm/host/tests t_android_dynsrc)
        with tempfile.TemporaryDirectory() as d:
            b = Path(d, 't')
            subprocess.run(['cc', '-std=gnu11', '-O1', '-Wall', '-Werror', '-Wno-unused-function', '-I', str(ROOT / 'dm/host'), '-o', str(b),
                            str(ROOT / 'dm/host/tests/t_android_dynsrc.c')], check=True)
            r = subprocess.run([str(b)], capture_output=True, text=True, env={k: v for k, v in os.environ.items() if k != 'DM_VK_SPV_DIR'})
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn('all passed', r.stdout)


if __name__ == '__main__':
    unittest.main()
