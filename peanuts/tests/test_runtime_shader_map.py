"""Runtime shader detection reads the APK tools archive without loading PackNative/CPython."""
import shutil
import struct
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / 'android/app/src/main/java/dev/peanuts/build/RuntimeShaderMap.java'


@unittest.skipUnless(shutil.which('javac') and shutil.which('java'), 'no JDK')
class RuntimeShaderMap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix='runtime_shader_map_')
        cls.root = Path(cls.tmp.name)
        runner = cls.root / 'RuntimeShaderMapTest.java'
        runner.write_text('''package dev.peanuts.build;
import java.io.*;
public final class RuntimeShaderMapTest {
    public static void main(String[] args) throws Exception {
        try {
            if (args.length == 6 && args[0].equals("still-missing")) System.out.println(RuntimeShaderMap.stillMissing(Integer.parseInt(args[1]), Integer.parseInt(args[2]), Integer.parseInt(args[3]), Integer.parseInt(args[4]), Integer.parseInt(args[5])));   // PEANUTS
            else if (args.length == 2 && args[1].equals("all-runtime")) System.out.println(RuntimeShaderMap.allRuntime(new File(args[0])));   // PEANUTS
            else if (args.length > 2 && args[2].equals("capture-keys")) System.out.println("[" + RuntimeShaderMap.captureKeys(new FileInputStream(args[0]), args[1]) + "]");
            else if (args.length > 3 && args[3].equals("runtime-files")) System.out.println(RuntimeShaderMap.missingRuntime(new File(args[0]), new File(args[2])));
            else if (args.length > 3 && args[3].equals("bootstrap")) {
                RuntimeShaderMap.requireCaptureBootstrap(new FileInputStream(args[0]), args[1], 327680, new File(args[2]));
                System.out.println("capture only");
            }
            else if (args.length > 3 && args[3].startsWith("coverage=")) {
                RuntimeShaderMap.Coverage c = RuntimeShaderMap.coverage(new FileInputStream(args[0]), args[1], Long.parseLong(args[3].substring(9)), new File(args[2]));
                System.out.println(c.text());
            }
            else if (args.length > 4) System.out.println(RuntimeShaderMap.matchesBuild(new FileInputStream(args[0]), args[1], args[3].substring(7), java.util.Arrays.asList(args[4].split(","))));
            else if (args.length > 3) System.out.println(RuntimeShaderMap.missingStatic(new FileInputStream(args[0]), args[1], new File(args[2]), args[3].substring(7)));
            else if (args.length > 2) System.out.println(RuntimeShaderMap.missing(new FileInputStream(args[0]), args[1], new File(args[2])));
            else System.out.println(RuntimeShaderMap.compilesAtRunTime(new FileInputStream(args[0]), args[1]));
        } catch (IOException e) {
            System.out.println("error: " + e.getMessage());
        }
    }
}
''')
        subprocess.run(['javac', '-d', str(cls.root), str(SRC), str(runner)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def detect(self, entries, title, library=None, static=False, builds=None, coverage_version=None, bootstrap=False, pack_version=''):
        archive = self.root / 'tools.zip'
        with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as z:
            for name, text in entries.items():
                z.writestr(name, text)
        args = ['java', '-cp', str(self.root), 'dev.peanuts.build.RuntimeShaderMapTest', str(archive), title]
        if library is not None:
            args.append(str(library))
        if bootstrap:
            args.append("bootstrap")
        if static:
            args.append(f"static={pack_version}")
        if coverage_version is not None:
            args.append(f"coverage={coverage_version}")
        if builds is not None:
            args.append(builds)
        r = subprocess.run(args,
                           check=True, capture_output=True, text=True)
        return r.stdout.strip()

    def capture_keys(self, entries, title):
        archive = self.root / 'tools-keys.zip'
        with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as z:
            for name, text in entries.items():
                z.writestr(name, text)
        r = subprocess.run(['java', '-cp', str(self.root), 'dev.peanuts.build.RuntimeShaderMapTest', str(archive), title, 'capture-keys'],
                           check=True, capture_output=True, text=True)
        return r.stdout.strip()

    def still_missing(self, need, before, have, left, runtime_left):   # PEANUTS
        r = subprocess.run(['java', '-cp', str(self.root), 'dev.peanuts.build.RuntimeShaderMapTest', 'still-missing', *map(str, (need, before, have, left, runtime_left))],
                           check=True, capture_output=True, text=True)
        return int(r.stdout.strip())

    def test_still_missing_after_the_capture(self):   # PEANUTS: issue #1764
        """BuildService.stepRuntimeShaders after the capture start: the count to stop the build for, 0 to keep the pack"""
        self.assertEqual(self.still_missing(31, 0, 31, 0, 0), 0, 'every shader captured')
        self.assertEqual(self.still_missing(31, 0, 28, 3, 3), 0, 'ASTLIBRA Revision: 28 of 31 in the 150 s, its presses do not lead to the other 3')
        self.assertEqual(self.still_missing(3, 28, 28, 3, 3), 0, 'its Retry: the folder holds the 28, so no game is started')
        self.assertEqual(self.still_missing(9, 0, 1, 8, 8), 8, 'a start cut short (Fire Emblem: Three Houses has nine at boot): a Retry starts the game again')
        self.assertEqual(self.still_missing(31, 0, 5, 31, 31), 31, 'captures the second run did not take')
        self.assertEqual(self.still_missing(135, 0, 9, 100, 0), 0, 'shaders not made at run time after a capture that made a difference: kept, as before')
        self.assertEqual(self.still_missing(135, 135, 135, 135, 0), 0, 'or with the files of an earlier build, as before')
        self.assertEqual(self.still_missing(135, 0, 9, 135, 0), 135, 'and stopped when it made none, as before')

    def test_capture_keys(self):
        t = '0100F9F00C696000'
        shipped = {f'dm/games/{t}/game.tsv': (REPO / f'dm/games/{t}/game.tsv').read_text()}
        self.assertEqual(self.capture_keys(shipped, t), '[8:A*45/3]')   # issue #111: the empty save's Language Select screen
        fe3h = '010055D009F78000'
        self.assertEqual(self.capture_keys({f'dm/games/{fe3h}/game.tsv': (REPO / f'dm/games/{fe3h}/game.tsv').read_text()}, fe3h), '[]')
        self.assertEqual(self.capture_keys({}, t), '[]')   # an APK without the profile: no input, as before
        self.assertEqual(self.capture_keys({f'dm/games/{t}/game.tsv': 'capture_keys\t8:A\nDM_AUDIO=1\n'}, t), '[8:A]')
        self.assertEqual(self.capture_keys({f'dm/games/{t}/game.tsv': 'capture_keys\t\n'}, t), '[]')   # an empty row: none
        for bad in ('8:A B', '8:A=1', '8:A;rm'):
            self.assertEqual(self.capture_keys({f'dm/games/{t}/game.tsv': f'capture_keys\t{bad}\n'}, t), 'error: The app\'s list for this game is damaged. Install the app again, then tap Retry.\nInvalid capture_keys in dm/games/' + t + '/game.tsv', bad)

    def test_shipped_profiles(self):
        titles = {'010055D009F78000': 'true', '01008CF01BAAC000': 'false', '0100152000022000': 'false'}
        entries = {f'dm/games/{title}/shader_map.tsv': (REPO / f'dm/games/{title}/shader_map.tsv').read_text()
                   for title in titles}
        for title, expected in titles.items():
            with self.subTest(title=title):
                self.assertEqual(self.detect(entries, title), expected)

    def test_only_target_profile_and_source_column_count(self):
        entries = {'dm/games/other/shader_map.tsv': 'vs_runtime.bin\t0\tvertex\t1234\t/glslc_capture/one.glslc\n',
                   'dm/games/target/shader_map.tsv': '# /glslc_capture/ignored.glslc\nvs_runtime.bin\t0\tvertex\t1234\tmain\n'}
        self.assertEqual(self.detect(entries, 'target'), 'false')

    def test_missing_profile_is_an_error(self):
        self.assertTrue(self.detect({'README': 'no profiles'}, 'target').startswith('error: '))

    def library(self, title, keys):
        header = bytearray(128)
        struct.pack_into('<II', header, 0, 0x4B56534D, 1)
        header[40:56] = title.encode('ascii')
        keys = sorted(keys, key=lambda item: int(item[0], 16))
        count = len(keys)
        bind_off = 128 + 64 * count
        mod_off = bind_off
        module_count = sum(modules for _, modules in keys)
        blob_off = (mod_off + 16 * module_count + 15) // 16 * 16
        struct.pack_into('<IIIIIIQQ', header, 72, count, 128, 0, bind_off, module_count, mod_off, blob_off, 20 * module_count)
        rows, mods, blob = bytearray(), bytearray(), bytearray()
        for key, modules in keys:
            entry = bytearray(64)
            struct.pack_into('<Q', entry, 0, int(key, 16))
            entry[17] = modules
            struct.pack_into('<I', entry, 20, len(mods) // 16)
            rows += entry
            for variant in range(modules):
                mods += struct.pack('<IIIBBH', len(blob), 20, 20, variant, 0, 0)
                blob += struct.pack('<IIIII', 0x07230203, 0x00010000, 0, 1, 0)
        p = self.root / 'dmsh_vk.lib'
        data = header + rows + mods
        p.write_bytes(data + bytes(blob_off - len(data)) + blob)
        return p

    def test_adopted_three_houses_library_missing_runtime_shaders(self):
        title = '010055D009F78000'
        profile = (REPO / f'dm/games/{title}/shader_map.tsv').read_text()
        rows = [line.split('\t') for line in profile.splitlines() if not line.startswith('#')]
        runtime = {r[3] for r in rows if len(r) >= 5 and r[4].startswith('/glslc_capture/')}
        self.assertEqual(len(runtime), 9)
        static = {r[3] for r in rows if len(r) >= 5 and r[0].endswith('.bin') and r[3] not in runtime}
        entries = {f'dm/games/{title}/shader_map.tsv': profile}
        # No job.json is needed: the incomplete library itself is sufficient evidence.
        lib = self.library(title, [(key, 1) for key in sorted(static)])
        self.assertEqual(self.detect(entries, title, lib), '9')
        entries[f'dm/games/{title}/game.tsv'] = (REPO / f'dm/games/{title}/game.tsv').read_text()
        self.assertEqual(self.detect(entries, title, lib, bootstrap=True), 'capture only')
        self.assertIn('9 required IDs missing', self.detect(entries, title, lib, coverage_version=327680))
        swapped = (static - {min(static)}) | {min(runtime)}
        self.assertTrue(self.detect(entries, title, self.library(title, [(k, 1) for k in swapped]), bootstrap=True).startswith('error:'))
        lib = self.library(title, [(key, 1) for key in sorted(static | runtime)])
        self.assertEqual(self.detect(entries, title, lib), '0')
        self.assertEqual(self.detect(entries, title, lib, coverage_version=327680), '1372/1372 native shaders (complete)')

    def test_entry_without_modules_is_still_missing(self):
        title = '0100000000000001'
        entries = {f'dm/games/{title}/shader_map.tsv': 'vs_runtime.bin\t0\tvertex\tffffffffffffffff\t/glslc_capture/a.glslc\n'}
        lib = self.library(title, [('ffffffffffffffff', 0)])
        self.assertEqual(self.detect(entries, title, lib), '1')
        lib = self.library(title, [('ffffffffffffffff', 1)])
        self.assertEqual(self.detect(entries, title, lib), '0')

    def profile(self, title='0100000000000001'):
        return {
            f'dm/games/{title}/game.tsv': 'build\tv0\t1.0.0\tmain=' + 'a' * 32 + '\nshader_versions\tv0 v1\n',
            f'dm/games/{title}/shader_map.tsv':
                'vs_base.bin\t0\tvertex\t0000000000000001\t/base/file\n'
                'vs_later.bin\t1\tvertex\t0000000000000002\t/v1/file\n'
                'vs_optional.bin\t2\tvertex\t0000000000000003\t/optional/file\n',
            f'dm/games/{title}/shader_optional.tsv': '0000000000000003\toptional in registered builds\n',
        }

    def test_embedded_applies_version_and_declared_optional_membership(self):
        title = '0100000000000001'
        entries = self.profile(title)
        lib = self.library(title, [('1', 1)])
        self.assertEqual(self.detect(entries, title, lib, coverage_version=0), '1/1 native shaders (complete)')
        # Neither a selected set nor a capture source excuses a required current-version shader.
        entries[f'dm/games/{title}/shader_seen.tsv'] = '0000000000000002\n'
        entries[f'dm/games/{title}/shader_map.tsv'] += 'vs_capture.bin\t3\tvertex\t0000000000000004\t/glslc_capture/boot.glslc\n'
        self.assertIn('required IDs missing: [0000000000000004]', self.detect(entries, title, lib, coverage_version=0))
        self.assertTrue(self.detect(entries, title, lib, coverage_version=2).startswith('error: '))
        self.assertTrue(self.detect({'README': 'no profile'}, title, lib, coverage_version=0).startswith('error: '))

    def test_embedded_shared_key_is_not_exclusive_to_another_version(self):
        title = '0100000000000001'
        entries = self.profile(title)
        entries[f'dm/games/{title}/shader_map.tsv'] += 'vs_shared.bin\t3\tvertex\t0000000000000002\t/base/shared\n'
        lib = self.library(title, [('1', 1)])
        self.assertIn('0000000000000002', self.detect(entries, title, lib, coverage_version=0))

    def test_sky_embedded_coverage_requires_overlapping_keys(self):
        title = '01002C9022770000'
        root = f'dm/games/{title}/'
        entries = {root + name: (REPO / root / name).read_text() for name in ('game.tsv', 'shader_map.tsv')}
        rows = [c for c in (line.split('\t') for line in entries[root + 'shader_map.tsv'].splitlines())
                if len(c) >= 5 and c[0].endswith('.bin')]
        absent_107 = {'d73bbf5447ad0a87', '2e782502668d7cea', 'e263c58c8ed74c8a', '174db9aa7660c808',
                      'f2f1ad1cd2632736', '97af144af2725b76', '49debe757bdabeff', '1903d5554aad3454', '453d5d926b12938b'}
        keys_107 = {c[3] for c in rows} - absent_107
        lib = self.library(title, [(key, 1) for key in keys_107])
        self.assertEqual(self.detect(entries, title, lib, coverage_version=393216), '6602/6602 native shaders (complete)')
        ids_107 = 'main=8963a531fa7f27a52323081ace0f2f6e,subsdk0=fc537f0b21c880e89d6f247d22a150ca,sdk=148394139d9d26ca8afd5c9ba5d30601'
        self.assertEqual(self.detect(entries, title, lib, static=True, pack_version=393216, builds=ids_107), 'true')
        self.assertEqual(self.detect(entries, title, lib, static=True, pack_version=458752, builds=ids_107), 'false')
        self.assertEqual(self.detect(entries, title, lib, static=True, pack_version=393216), '0')
        for key in ('69e046bcfd7a826b', 'ba4980cf236273e4'):
            lib = self.library(title, [(k, 1) for k in keys_107 - {key}])
            self.assertIn(f'required IDs missing: [{key}]', self.detect(entries, title, lib, coverage_version=393216))
            self.assertEqual(self.detect(entries, title, lib, static=True, pack_version=393216), '1')
        lib = self.library(title, [(c[3], 1) for c in rows if not c[4].startswith('/v196608/')])
        self.assertEqual(self.detect(entries, title, lib, static=True), '0')

    def test_embedded_rejects_zero_modules_and_truncated_blob_or_module_ranges(self):
        title = '0100000000000001'
        entries = self.profile(title)
        lib = self.library(title, [('1', 0)])
        self.assertIn('zero-module', self.detect(entries, title, lib, coverage_version=0))
        lib = self.library(title, [('1', 1)])
        lib.write_bytes(lib.read_bytes()[:-1])
        self.assertTrue(self.detect(entries, title, lib, coverage_version=0).startswith('error: '))
        lib = self.library(title, [('1', 1)])
        damaged = bytearray(lib.read_bytes())
        struct.pack_into('<I', damaged, 128 + 64, 0xffffffff)
        lib.write_bytes(damaged)
        self.assertIn('truncated shader module', self.detect(entries, title, lib, coverage_version=0))
        lib = self.library(title, [('1', 1)])
        damaged = bytearray(lib.read_bytes())
        damaged[-20:] = bytes(20)
        lib.write_bytes(damaged)
        self.assertIn('Invalid shader module payload', self.detect(entries, title, lib, coverage_version=0))

    def test_hogwarts_only_reviewed_pair_and_contract_may_be_omitted(self):
        title = '0100F7E00C70E000'
        root = f'dm/games/{title}/'
        entries = {root + name: (REPO / root / name).read_text()
                   for name in ('game.tsv', 'shader_map.tsv', 'vk_delta.tsv')}
        keys = {c[3] for c in (line.split('\t') for line in entries[root + 'shader_map.tsv'].splitlines())
                if len(c) >= 5 and c[0].endswith('.bin')}
        self.assertEqual(len(keys), 65047)
        approved = {'6d69c07dd8606f7e', 'd30cc1c32b57b33f'}
        lib = self.library(title, [(key, 1) for key in keys - approved])
        result = self.detect(entries, title, lib, coverage_version=327680)
        self.assertEqual(result, '65045/65047 native shaders with 2 known exceptions: 6d69c07dd8606f7e, d30cc1c32b57b33f')
        third = min(keys - approved)
        lib = self.library(title, [(key, 1) for key in keys - approved - {third}])
        self.assertTrue(self.detect(entries, title, lib, coverage_version=327680).startswith('error: '))
        self.assertTrue(self.detect(entries, title, lib, coverage_version=0).startswith('error: '))
        lib = self.library(title, [(key, 0 if key == '6d69c07dd8606f7e' else 1) for key in keys])
        self.assertIn('zero-module', self.detect(entries, title, lib, coverage_version=327680))
        lib = self.library(title, [(key, 1) for key in keys])
        self.assertEqual(self.detect(entries, title, lib, coverage_version=327680), '65047/65047 native shaders (complete)')
        entries[root + 'vk_delta.tsv'] = entries[root + 'vk_delta.tsv'].replace('6d69c07dd8606f7e\t-', '6d69c07dd8606f7e\t' + '0' * 16)
        self.assertIn('exception contract changed', self.detect(entries, title, lib, coverage_version=327680))

    def test_invalid_library_does_not_report_complete(self):
        title = '0100000000000001'
        entries = {f'dm/games/{title}/shader_map.tsv': 'vs_runtime.bin\t0\tvertex\t1234\t/glslc_capture/a.glslc\n'}
        lib = self.library('0100000000000002', [('1234', 1)])
        self.assertTrue(self.detect(entries, title, lib).startswith('error: '))
        lib = self.library(title, [('1234', 1)])
        lib.write_bytes(lib.read_bytes()[:128 + 63])
        self.assertTrue(self.detect(entries, title, lib).startswith('error: '))

    def test_profile_without_captures_does_not_need_library(self):
        title = '0100000000000001'
        entries = {f'dm/games/{title}/shader_map.tsv': 'vs.bin\t0\tvertex\t1234\tmain\n'}
        self.assertEqual(self.detect(entries, title, self.root / 'nonexistent.lib'), '0')


    def test_kirby_library_without_particle_group_needs_rebuild(self):
        title = '01006B601380E000'
        profile = (REPO / f'dm/games/{title}/shader_map.tsv').read_text()
        rows = [x.split('\t') for x in profile.splitlines() if x and not x.startswith('#')]
        all_keys = {r[3] for r in rows if len(r) >= 5 and r[0].endswith('.bin')}
        particle = {r[3] for r in rows if len(r) >= 5 and '/ptcl/' in r[4]}
        self.assertEqual(len(all_keys), 47099)
        self.assertEqual(len(particle), 9693)
        entries = {f'dm/games/{title}/shader_map.tsv': profile}
        lib = self.library(title, [(k, 1) for k in sorted(all_keys - particle)])
        self.assertEqual(self.detect(entries, title, lib, static=True), '9693')
        lib = self.library(title, [(k, 1) for k in sorted(all_keys)])
        self.assertEqual(self.detect(entries, title, lib, static=True), '0')

    def test_static_repair_leaves_runtime_keys_to_capture(self):
        title = '0100000000000001'
        entries = {f'dm/games/{title}/shader_map.tsv':
                   'vs_file.bin\t0\tvertex\t1\t/base/file\nvs_runtime.bin\t1\tvertex\t2\t/glslc_capture/boot.glslc\n'}
        lib = self.library(title, [('1', 1)])
        self.assertEqual(self.detect(entries, title, lib, static=True), '0')
        self.assertEqual(self.detect(entries, title, lib), '1')

    def test_static_repair_respects_optional_and_selected_profiles(self):
        title = '0100000000000001'
        entries = {f'dm/games/{title}/shader_map.tsv':
                   'vs_file.bin\t0\tvertex\t1\t/base/file\nvs_file.bin\t1\tvertex\t2\t/update/file\n',
                   f'dm/games/{title}/shader_optional.tsv': '# optional in a registered build\n2\tolder update\n'}
        lib = self.library(title, [('1', 1)])
        self.assertEqual(self.detect(entries, title, lib, static=True), '0')
        lib = self.library(title, [('1', 0)])
        self.assertEqual(self.detect(entries, title, lib, static=True), '1')
        entries[f'dm/games/{title}/shader_seen.tsv'] = '0000000000000001\n'
        self.assertEqual(self.detect(entries, title, lib, static=True), '0')

    def runtime_files(self, profile, found):
        want, have = self.root / 'want.tsv', self.root / 'have.tsv'
        want.write_text(profile)
        have.write_text(found)
        return subprocess.check_output(['java', '-cp', str(self.root), 'dev.peanuts.build.RuntimeShaderMapTest', str(want), 'unused', str(have), 'runtime-files'], text=True).strip()

    def test_first_build_accepts_only_runtime_generated_deficit(self):
        title = '010055D009F78000'
        profile = (REPO / f'dm/games/{title}/shader_map.tsv').read_text()
        static = '\n'.join(line for line in profile.splitlines() if '/glslc_capture/' not in line)
        result = self.runtime_files(profile, static)
        self.assertEqual(len(result.strip('[]').split(', ')), 9)
        self.assertNotEqual(result, 'null')
        self.assertEqual(self.runtime_files(profile, profile), 'null')
        incomplete = '\n'.join(line for line in static.splitlines() if not line.startswith('vs_data.bin\t0\t'))
        self.assertEqual(self.runtime_files(profile, incomplete), 'null')
        extra = static + '\nvs_other.bin\t0\tvertex\t123456789abcdef0\t/other/file\n'
        self.assertEqual(self.runtime_files(profile, extra), 'null')

    def test_static_repair_map_build_matches_module_ids(self):
        title = '01006B601380E000'
        profile = (REPO / f'dm/games/{title}/game.tsv').read_text()
        entries = {f'dm/games/{title}/game.tsv': profile}
        values = next(line.split('\t')[3:] for line in profile.splitlines() if line.startswith('build\t'))
        lib = self.root / 'unused.lib'
        self.assertEqual(self.detect(entries, title, lib, static=True, builds=','.join(values)), 'true')
        self.assertEqual(self.detect(entries, title, lib, static=True, builds=','.join(values[:-1])), 'false')
        changed = values.copy()
        changed[0] = 'main=' + '1' * 32
        self.assertEqual(self.detect(entries, title, lib, static=True, builds=','.join(changed)), 'false')
        self.assertEqual(self.detect({'README': 'no profile'}, title, lib, static=True, builds=','.join(values)), 'false')

    def test_static_repair_leaves_out_other_versions_rows(self):
        title = '0100000000000001'
        game = 'build\tv100\t1.0.0\tmain=' + 'a' * 32 + '\nbuild\tv200\t2.0.0\tmain=' + 'b' * 32 + '\npackage\tv200\n'
        entries = {f'dm/games/{title}/shader_map.tsv':
                   'vs_file.bin\t0\tvertex\t1\t/base/file\n'
                   'vs_file.bin\t1\tvertex\t2\t/v100/old/file\n'      # only 1.0.0 has it
                   'vs_main.bin\t0\tvertex\t3\tmain@v100\n'            # only 1.0.0's main
                   'vs_main.bin\t1\tvertex\t4\tmain@v1000\n'           # v1000 is not v100
                   'vs_file.bin\t2\tvertex\t5\t/v200/new/file\n',      # the package version's own
                   f'dm/games/{title}/game.tsv': game + 'shader_versions\tv100 v200\n'}
        lib = self.library(title, [('1', 1), ('4', 1), ('5', 1)])
        self.assertEqual(self.detect(entries, title, lib, static=True), '0')
        self.assertEqual(self.detect(entries, title, self.library(title, [('1', 1), ('4', 1)]), static=True), '1')   # its own rows still count
        self.assertEqual(self.detect(entries, title, self.library(title, [('1', 1), ('5', 1)]), static=True), '1')   # @v1000 is no tag of v100
        lib = self.library(title, [('1', 1), ('4', 1), ('5', 1)])   # one file: each library() call writes it again
        entries[f'dm/games/{title}/game.tsv'] = game   # no shader_versions: every row counts, as before
        self.assertEqual(self.detect(entries, title, lib, static=True), '2')
        entries[f'dm/games/{title}/game.tsv'] = game.replace('package\tv200', 'package\tv300') + 'shader_versions\tv100 v200\n'
        self.assertEqual(self.detect(entries, title, lib, static=True), '2')   # a package version the tables were not made from: as before

    def test_shipped_multi_version_profiles_built_from_their_package_version(self):
        # #658 and #1819: the card asked to build after every build, for the 1,185 and 451 rows of the other version the packer leaves out
        for title, other in (('01007EF00011E000', 1185), ('010035F022078000', 451)):
            with self.subTest(title=title):
                d = REPO / 'dm/games' / title
                entries = {f'dm/games/{title}/{f}': (d / f).read_text(encoding='utf-8') for f in ('shader_map.tsv', 'game.tsv')}
                game = entries[f'dm/games/{title}/game.tsv']
                pkg = next(l.split('\t')[1].strip() for l in game.splitlines() if l.startswith('package\t'))
                others = [v for l in game.splitlines() if l.startswith('shader_versions\t') for v in l.split('\t')[1].split() if v != pkg]
                rows = [l.split('\t') for l in entries[f'dm/games/{title}/shader_map.tsv'].splitlines() if l and not l.startswith('#')]
                rows = [r for r in rows if len(r) >= 5 and r[0].endswith('.bin') and not r[4].startswith('/glslc_capture/')]
                theirs = {r[3] for r in rows if any(r[4].startswith(f'/{v}/') or f'@{v}' in r[4] for v in others)}
                self.assertEqual(len(theirs), other)
                built = sorted({r[3] for r in rows} - theirs)   # what the packer builds for a dump of the package version
                self.assertEqual(self.detect(entries, title, self.library(title, [(k, 1) for k in built]), static=True), '0')
                self.assertEqual(self.detect(entries, title, self.library(title, [(k, 1) for k in built[1:]]), static=True), '1')

    def test_static_repair_does_not_reject_a_generated_profile(self):
        title = '0100000000000001'
        lib = self.library(title, [('1', 1)])
        self.assertEqual(self.detect({'README': 'no shipped map'}, title, lib, static=True), '0')

    # PEANUTS begin: a profile whose every shader is a run-time capture (The Binding of Isaac: Afterbirth+): the on-device first pass may split none (PackService)
    def all_runtime(self, text):
        f = self.root / 'all_runtime_map.tsv'
        f.write_text(text)
        return subprocess.check_output(['java', '-cp', str(self.root), 'dev.peanuts.build.RuntimeShaderMapTest', str(f), 'all-runtime'], text=True).strip()

    def test_all_runtime_profiles(self):
        # a map whose every row is a run-time capture, as The Binding of Isaac: Afterbirth+'s (43 GLSLC outputs at boot)
        isaac = 'package\tindex\tstage\tdm_ctl_sha16\tsource\n' + ''.join(
            f'{st}_other.bin\t{i}\t{name}\t{i:016x}\t/glslc_capture/{i:016x}.glslc#GLSLC@0x0\n'
            for i, (st, name) in enumerate([('vs', 'vertex'), ('ps', 'pixel')] * 3))
        self.assertEqual(self.all_runtime(isaac), 'true')
        fe3h = (REPO / 'dm/games/010055D009F78000/shader_map.tsv').read_text()
        self.assertEqual(self.all_runtime(fe3h), 'false')   # 9 run-time shaders beside file-based ones: its path does not change
        self.assertEqual(self.all_runtime('# comment only\n'), 'false')   # an empty map is not all run-time (a no-NVN game, or a failed split)
        self.assertEqual(self.all_runtime(isaac + 'vs_data.bin\t0\tvertex\t123456789abcdef0\t/data/file\n'), 'false')
        # every shipped profile but the all-run-time ones keeps the old checks
        flagged = sorted(p.parent.name for p in (REPO / 'dm/games').glob('*/shader_map.tsv') if self.all_runtime(p.read_text()) == 'true')
        self.assertLessEqual(set(flagged), {'010021C000B6A000', '0100CAC01C2E4000', '0100F8D01A06E000'})   # The Binding of Isaac: Afterbirth+ once its profile is in, Power Rangers: Rita's Rewind (#1209) and ASTLIBRA Revision (#896): every shader a run-time capture
    # PEANUTS end

if __name__ == '__main__':
    unittest.main()
