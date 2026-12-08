"""peanuts/scripts/check_game_ids.py and game_levels.py on this tree: the scanner's rules, and every game gets exactly one level (peanuts/docs/ARCHITECTURE.md)."""
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / 'peanuts/scripts'))
import check_game_ids  # noqa: E402


class GameIds(unittest.TestCase):
    def test_tree_scan_runs(self):
        # the tree-wide --new check is a non-blocking CI step for one release (ARCHITECTURE.md, "Guardrails"); here only that it runs
        r = subprocess.run([sys.executable, str(REPO / 'peanuts/scripts/check_game_ids.py'), '--new'], cwd=REPO, capture_output=True, text=True)
        self.assertIn(r.returncode, (0, 1), r.stderr)

    def test_comment_and_system_ids_are_not_findings(self):
        lines = [(1, '# 0100ABCD00010000 a comment'), (2, 'x = "0100000000000802"'), (3, 'y = "0100ABCD00010000"'),
                 (4, 'z = 1  # 0100ABCD00030000 trailing comment'), (5, 'w = "01000000000000AB0"')]
        got = [(n, i) for _, n, i, _, _ in check_game_ids.ids_in('dm/tools/x.py', lines, {})]
        self.assertEqual(got, [(3, '0100ABCD00010000')])

    def test_tokenizer_cases(self):
        def hits(path, *lines): return [n for _, n, _, _, _ in check_game_ids.ids_in(path, list(enumerate(lines, 1)), {})]
        self.assertEqual(hits('x.c', '#define X 0x0100ABCD00010000ULL'), [1])   # a preprocessor line is code
        self.assertEqual(hits('x.c', '*p = 0x0100ABCD00010000;'), [1])
        self.assertEqual(hits('x.c', 'f("//"); g("0100ABCD00010000");'), [1])   # // inside a string is not a comment
        self.assertEqual(hits('x.c', 'int x; /* 0100ABCD00010000 */'), [])
        self.assertEqual(hits('x.c', '/* start', ' 0100ABCD00010000', 'end */ a("0100ABCD00020000");'), [3])
        self.assertEqual(hits('x.py', 'x = "a # b 0100ABCD00010000"'), [1])
        self.assertEqual(hits('x.py', '"""doc', '0100ABCD00010000', '"""', 'z = "0100ABCD00030000"'), [4])
        self.assertEqual(hits('CMakeLists.txt', '# 0100ABCD00010000'), [])
        self.assertEqual(hits('x.py', 'b = "0123456789abcdef"'), [])   # a hash that is no profile's build
        self.assertEqual([i for _, _, i, _, _ in check_game_ids.ids_in('x.py', [(1, 'b = "0123456789abcdef"')],
                                                                         {'0123456789abcdef0123456789abcdef': '0100ABCD00010000'})], ['0123456789abcdef'])

    def test_allowlist_loads(self):
        keep = check_game_ids.load_allowlist(REPO)
        self.assertTrue(keep)
        self.assertTrue(all(len(k) == 2 for k in keep))

    def test_shared_paths(self):
        self.assertTrue(check_game_ids.is_shared('dm/host/hle_fs.c'))
        self.assertTrue(check_game_ids.is_shared('android/app/src/main/java/dev/peanuts/X.java'))
        for p in ('dm/host/tests/t_x.c', 'dm/tools/docs_patches.py', 'dm/games/0100ABCD00010000/patches.py', 'dm/third_party/zstd/zstd.c', 'dm/gfx/nvn/nvn_mtl.m',
                  'docs/reference/rendering.md', 'peanuts/tests/test_x.py'):
            self.assertFalse(check_game_ids.is_shared(p), p)


class GameLevels(unittest.TestCase):
    def test_every_row_classified(self):
        # P2 (ARCHITECTURE.md): every DM_ option row and every profile code BINDING entry is choice/enhance, compat (a patch) or repair in docs_patches.py's ledgers, with the core
        # work that retires a repair; the repair count is only reported (target 0, not enforced yet), the compat count apart from it
        import game_levels
        rows, unclassified = game_levels.levels(REPO)
        self.assertEqual(unclassified, [], '\n'.join(unclassified))
        print(f"\nrepair rows: {sum(r['repair_rows'] for r in rows)} profile code, {sum(r['option_repairs'] for r in rows)} option rows (target 0); "
              f"compat rows: {sum(r['compat_rows'] for r in rows)}", file=sys.stderr)

    def test_ledger_reads_patch_tables(self):
        # the BINDING entries of patches.py (read without running it) and of patches.tsv's binding rows are ledgered alike
        import tempfile
        sys.path.insert(0, str(REPO / 'dm/tools'))
        import docs_patches
        with tempfile.TemporaryDirectory() as d:
            Path(d, 'patches.py').write_text("BINDING = [{'what': 'a', 'purpose': 'race'}]\nCUTS = {}\n")
            Path(d, 'patches.tsv').write_text("format\t1\nbinding\twhat=b\tnow=build\tgoal=game\tpurpose=frame rate\twhy=c\n")
            Path(d, 'game.tsv').write_text("option\tDM_X\tLabel\tText.\trestart\noption\tNOT_DM\tL\tT.\nrecommend\tany\tpso_async=off\tupscaler=fsr1\n")
            self.assertEqual(docs_patches.binding_whats(d), ['a', 'b'])
            self.assertEqual(docs_patches.profile_option_rows(d), ['DM_X', 'pso_async=off'])
            g = Path(d, 'dm/games/0100ABCD00010000'); g.mkdir(parents=True)
            for f in ('patches.py', 'game.tsv'): Path(d, f).rename(g / f)
            errs = docs_patches.ledger_errors(d)   # an unlisted row fails; so does every entry whose row is not in this tree
            self.assertIn("dm/games/0100ABCD00010000: option row 'DM_X' has no docs_patches.py OPTION_LEDGER entry (choice or repair)", errs)
            self.assertIn("dm/games/0100ABCD00010000: BINDING entry 'a' has no docs_patches.py PATCH_LEDGER entry (enhance, compat or repair)", errs)
            self.assertTrue(any('PATCH_LEDGER: dm/games/0100ACD0163D0000 has no BINDING entry' in e for e in errs))

    def test_ledger_class_rules(self):
        # compat (a patch of the game's own defect) needs its why and has no retire; a repair needs its retire; compat is a patch class only, not an option row's
        import tempfile
        from unittest import mock
        sys.path.insert(0, str(REPO / 'dm/tools'))
        import docs_patches
        tid = '0100ABCD00010000'
        with tempfile.TemporaryDirectory() as d:
            g = Path(d, 'dm/games', tid); g.mkdir(parents=True)
            Path(g, 'game.tsv').write_text("option\tDM_X\tLabel\tText.\trestart\n")
            Path(g, 'patches.tsv').write_text("format\t1\nbinding\twhat=a\tnow=build\tgoal=game\tpurpose=race\twhy=c\n")
            def errs(patch, option={'class': 'choice', 'what': 'w', 'why': 'y'}):
                with mock.patch.object(docs_patches, 'PATCH_LEDGER', [(tid, 'a', patch)]), mock.patch.object(docs_patches, 'OPTION_LEDGER', [(tid, 'DM_X', option)]):
                    return [e for e in docs_patches.ledger_errors(d) if tid in e]
            self.assertEqual(errs({'class': 'compat', 'why': 'the game reads a handle it never checks'}), [])
            self.assertEqual(errs({'class': 'repair', 'why': 'y', 'retire': 'host: the work'}), [])
            self.assertEqual(errs({'class': 'enhance', 'why': '60 fps'}), [])
            self.assertTrue(any('compat' in e and 'no retire' in e for e in errs({'class': 'compat', 'why': 'y', 'retire': 'host: the work'})))
            self.assertTrue(any('not {class (enhance, compat or repair)' in e for e in errs({'class': 'compat'})))
            self.assertTrue(any('not {class' in e for e in errs({'class': 'compat', 'why': ''})))
            self.assertTrue(any('not {class' in e for e in errs({'class': 'repair', 'why': 'y'})))
            self.assertTrue(any('OPTION_LEDGER' in e and 'not {class (choice or repair)' in e for e in errs({'class': 'enhance', 'why': 'y'}, {'class': 'compat', 'what': 'w', 'why': 'y'})))

    def test_ledger_compat_rows(self):
        # the owner's 2026-12-07 reclassification: the three race rows shown to be the game's own bugs are compat; Digimon's stays a repair with its deciding check
        sys.path.insert(0, str(REPO / 'dm/tools'))
        import docs_patches
        cls = {t: e['class'] for t, _, e in docs_patches.PATCH_LEDGER}
        for tid in ('010038B015560000', '01006BB00C6F0000', '01008DB008C2C000'): self.assertEqual(cls[tid], 'compat', tid)
        self.assertEqual(cls['010062E01FE0C000'], 'repair')
        digimon = next(e for t, _, e in docs_patches.PATCH_LEDGER if t == '010062E01FE0C000')
        self.assertIn('DM_CORE_LOCK', digimon['retire'])
        self.assertFalse(any("every game's default" in e.get('retire', '') for _, _, e in docs_patches.PATCH_LEDGER))

    def test_player_setting_defaults_are_not_core_gaps(self):
        # present_snap and pso_mtl4 only set the default of an Apple launcher setting (dm/games/settings.tsv), a trade-off per game: not core gaps.
        # enc_thread and vconv_range stay core gaps: a default every game should get, waiting for a Mac check
        import game_levels
        gaps = game_levels.core_gap_keys()
        for k in ('present_snap', 'pso_mtl4'): self.assertNotIn(k, gaps)
        for k in ('enc_thread', 'vconv_range', 'core_preempt', 'tbuf_copy', 'render_cond'): self.assertIn(k, gaps)
        settings = (REPO / 'dm/games/settings.tsv').read_text(encoding='utf-8')
        for k in ('DM_GAME_PRESENT_SNAP', 'DM_GAME_PSO_MTL4'): self.assertIn(k, settings)   # still the default of a player setting

    def test_tsb_rows_name_the_landed_rule(self):
        sys.path.insert(0, str(REPO / 'dm/tools'))
        import docs_patches
        for tid in ('01003D200BAA2000', '0100CE4010AAC000'):
            e = next(e for t, w, e in docs_patches.PATCH_LEDGER if t == tid and w == 'ThreadedStreamBuffer load-acquires')
            self.assertEqual(e['class'], 'repair')
            self.assertIn('rule unity_tsb', e['retire']); self.assertIn('ListedSites', e['retire'])


    def test_every_profile_has_one_level(self):
        import game_levels
        rows, _ = game_levels.levels(REPO)
        self.assertEqual(len(rows), len(list((REPO / 'dm/games').glob('*/game.tsv'))))
        for r in rows:
            self.assertIn(r['level'], (0, 1, 2, 3))
            if r['named_in']: self.assertEqual(r['level'], 3, r)
            elif r['patches']: self.assertEqual(r['level'], 2, r)
            elif r['core_gap'] or r['options']: self.assertEqual(r['level'], 1, r)


if __name__ == '__main__':
    unittest.main()
