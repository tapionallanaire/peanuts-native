#!/usr/bin/env python3
"""The DM_* (and DMSH_VK_*) environment switches the code reads, as one table: docs/env_switches.tsv (name, class, epoch, old_default, meaning; kept by hand, docs/development.md says what
the classes and gate epochs are).
  env_switches.py                     write the table: a new switch gets a row with a guessed class and no meaning, a switch nothing reads any more loses its row
  env_switches.py --check             exit 1 when the table does not list exactly the switches the sources read, or a row has no meaning, an unknown class, or a malformed gate epoch/old_default
  env_switches.py --current-epoch     print the highest gate epoch in docs/env_switches.tsv (0 when no row has an epoch yet)
  env_switches.py --gates-header <h>  generate env_gates_gen.h from docs/env_switches.tsv (written only when changed)
Either prints the names the docs quote that nothing reads (a removed switch a doc may still describe as working).
Switches read by vendored third-party code (dm/third_party is not scanned) are listed in dm/tools/env_switches_vendored.tsv (name, module directory under dm/third_party). Such a
switch counts as read by the module. When the module's directory is present its sources are scanned too, and a listed switch the module does not read loses its row like any other;
while the module is not vendored yet the list is trusted."""
from pathlib import Path
import re
import subprocess
import sys

REPO = Path(__file__).resolve().parents[2]
TABLE = REPO / 'docs/env_switches.tsv'
VENDORED = REPO / 'dm/tools/env_switches_vendored.tsv'   # name<TAB>module: switches read by dm/third_party/<module>
HEAD = 'name\tclass\tepoch\told_default\tmeaning\n'
CLASSES = ('player', 'path', 'switch', 'diagnostic', 'test')
CODE = ('.c', '.m', '.h', '.inc', '.swift', '.py', '.sh', '.S', '.cpp')   # PEANUTS: .cpp, the companion runtime's sources (dm/peanuts/rt: DM_RT_VALUES)
NAME = r'(?:DM|DMSH_VK)_[A-Z0-9_]*[A-Z0-9]'   # the host's and tools' DM_* switches, and the Android shader build's DMSH_VK_* (vk_android_build.py)
READ = r'(?:(?:getenv|dm_env)\(|environ(?:\.get\(|\[))\s*["\'](' + NAME + r')["\']'   # a literal name in getenv(…), dm_env(…), os.environ.get(…) or os.environ[…]


def tracked():
    # android/app/src/main/cpp: the launcher's JNI shim (nxlaunch.c), which reads the game process's own switches (DM_TEST_CRASH)
    out = subprocess.run(['git', 'ls-files', 'dm', 'scripts', 'docs', 'README.md', 'android/app/src/main/cpp'], cwd=REPO, capture_output=True, text=True, check=True).stdout.split('\n')
    return [p for p in out if p and 'third_party' not in p.split('/')]


def scan():
    """({switch: files that read it}, {name quoted in the docs: docs})"""
    reads, docs, macros, direct = {}, {}, set(), set()
    for p in tracked():
        path = REPO / p
        if not path.is_file(): continue
        text = path.read_text(errors='replace')
        if p.endswith('.md'):
            for n in set(re.findall(r'`(' + NAME + r')', text)): docs.setdefault(n, set()).add(p)
            continue
        if p.endswith('CMakeLists.txt'):   # PEANUTS: a build's compile definitions (DM_NSP_DIRECT) are macros, not switches
            for l in re.findall(r'(?i)^.*compile_definitions.*$', text, re.M): macros |= set(re.findall(NAME, l))
            continue
        if not p.endswith(CODE) and not p.startswith('scripts/'): continue
        # names the code defines as preprocessor macros (the generated profile header's DM_GAME_*, host constants) are not switches, unless something also reads
        # them from the environment (DM_GAME_ENV, which overrides the profile's macro of that name)
        macros |= set(re.findall(r'#\s*define\s+(' + NAME + r')', text))
        if '/tests/' in p:   # a test's own switches only; the names in its fixtures are data
            found = re.findall(READ, text)
        elif p.endswith('.sh'): found = re.findall(r'\$\{?(' + NAME + r')\b', text) + re.findall(r'["\'](' + NAME + r')["\']', text)
        else: found = re.findall(r'["\'](' + NAME + r')=?["\']', text)   # any quoted name: helpers such as envdir("DM_TEMP", …) read it for their caller
        # a numbered family, its name made with a printf format ("DM_ROMFS_PROGRAM_%d": one switch per program index), is the one switch <NAME>_<n>
        found += [n + '_<n>' for n in re.findall(r'["\'](' + NAME + r')_%[du]["\']', text)]
        direct |= set(re.findall(READ, text))
        for n in set(found): reads.setdefault(n, set()).add(p)
    for n in macros - direct: reads.pop(n, None); docs.pop(n, None)
    return reads, docs


def vendored():
    """{switch: module} from VENDORED; the module's own sources are checked when its directory exists"""
    out = {}
    if VENDORED.exists():
        for l in VENDORED.read_text().split('\n'):
            f = l.split('\t')
            if len(f) == 2 and f[0].startswith(('DM_', 'DMSH_VK_')): out[f[0]] = f[1]
    return out


def vendored_reads(reads):
    """add the listed switches to reads, as read by their module (checked against its sources when present)"""
    for n, mod in vendored().items():
        d = REPO / 'dm/third_party' / mod
        if d.is_dir():
            found = set()
            for f in d.rglob('*'):
                if f.is_file() and f.suffix in CODE: found |= set(re.findall(READ, f.read_text(errors='replace')))
            if n not in found: continue
        reads.setdefault(n, set()).add('dm/third_party/' + mod)


def _split_row(line):
    """Parse one 5-col (name, class, epoch, old_default, meaning) or legacy 3-col row -> tuple or None."""
    f = line.split('\t')
    if len(f) == 5:
        return f[0], f[1], f[2], f[3], f[4]
    if len(f) == 3:
        return f[0], f[1], '', '', f[2]
    return None


def _valid_gate(epoch, old_default):
    """Either both empty, or epoch is a positive integer (>= 1) and old_default is non-empty."""
    ep, od = epoch.strip(), old_default.strip()
    if not ep and not od:
        return True
    return ep.isdigit() and int(ep) >= 1 and bool(od)


# PEANUTS begin: the fork's switches with a prefix of their own (NX_DEBUG, NXIMPORT_THREADS, PN_BUILD_ID)
def fork_rows():
    """The table's rows whose name has another prefix than NAME's, as they stand, for the table's end: each is kept while a tracked source still reads its name
    with getenv (a row for a switch nothing reads any more loses its place, like any other)"""
    if not TABLE.exists(): return []
    have = []
    for l in TABLE.read_text(encoding='utf-8').split('\n')[1:]:
        parsed = _split_row(l)
        if parsed and re.fullmatch(r'[A-Z][A-Z0-9_]*', parsed[0]) and not parsed[0].startswith(('DM_', 'DMSH_VK_')):
            have.append(parsed)
    if not have: return []
    read = set()
    for p in tracked():
        if p.endswith(CODE) and (REPO / p).is_file(): read |= set(re.findall(r'(?:getenv|dm_env|env_int)\(\s*"([A-Z][A-Z0-9_]*)"', (REPO / p).read_text(errors='replace')))   # env_int: peanuts_gpufloor.c's getenv wrapper (#457)
    return [r for r in have if r[0] in read]
# PEANUTS end


def guess(name, files, player):   # a new row's class, for whoever writes its meaning to correct
    if name in player: return 'player'
    if all('/tests/' in f for f in files): return 'test'
    if re.search(r'_(DIR|PATH|FILE|ROOT)$', name): return 'path'
    return 'diagnostic'


def gates(table=TABLE):
    """[(name, epoch, old_default)] sorted by (epoch, name) for every gated row in docs/env_switches.tsv."""
    out = []
    if not Path(table).exists():
        return out
    for l in Path(table).read_text(encoding='utf-8').split('\n')[1:]:
        parsed = _split_row(l)
        if not parsed or not parsed[0]:
            continue
        name, _, ep, od, _ = parsed
        ep, od = ep.strip(), od.strip()
        if ep.isdigit() and int(ep) >= 1 and od:
            out.append((name, int(ep), od))
    out.sort(key=lambda r: (r[1], r[0]))
    return out


def current_epoch(table=TABLE):
    """Highest gate epoch in docs/env_switches.tsv, or 0 when no gate has an epoch yet."""
    gs = gates(table)
    return max((ep for _, ep, _ in gs), default=0)


def _c_quote(s):
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'


def gates_header(table=TABLE):
    """Generate env_gates_gen.h from docs/env_switches.tsv for dm/host/dm_gate.h."""
    gs = gates(table)
    ep = max((e for _, e, _ in gs), default=0)
    lines = [
        '// Generated by dm/tools/env_switches.py --gates-header from docs/env_switches.tsv; do not edit',
        '#pragma once',
        '#define DM_ENV_GATES_DEFINED 1',
        f'#define DM_ENV_CURRENT_EPOCH {ep}u',
        f'enum {{ DM_ENV_GATE_COUNT = {len(gs)} }};',
        f'static const dm_env_gate_t dm_env_gates[{max(len(gs), 1)}] = {{',
    ]
    if gs:
        for name, epoch, old_default in gs:
            lines.append(f'    {{{_c_quote(name)}, {epoch}u, {_c_quote(old_default)}}},')
    else:
        lines.append('    {NULL, 0u, NULL}')
    lines.append('};')
    return '\n'.join(lines) + '\n'


def write_if_changed(out, text):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if not (out.exists() and out.read_text(encoding='utf-8') == text):
        tmp = out.with_name(out.name + '.tmp')
        tmp.write_text(text, encoding='utf-8', newline='\n')
        tmp.replace(out)


def rows():
    """(table text, rows without a meaning or with an unknown class or malformed gate, names the docs quote that nothing reads)"""
    reads, docs = scan()
    vendored_reads(reads)
    player = {l.split('\t')[0] for l in (REPO / 'dm/games/settings.tsv').read_text(encoding='utf-8').split('\n') if l.startswith('DM_')}
    kept = {}
    if TABLE.exists():
        for l in TABLE.read_text(encoding='utf-8').split('\n')[1:]:
            parsed = _split_row(l)
            if parsed and parsed[0].startswith(('DM_', 'DMSH_VK_')):
                kept[parsed[0]] = parsed[1:]
    out, bad = [], []
    for n in sorted(reads):
        cls, ep, od, meaning = kept.get(n, (guess(n, reads[n], player), '', '', ''))
        if cls not in CLASSES or not meaning.strip() or not _valid_gate(ep, od):
            bad.append(n)
        out.append(f'{n}\t{cls}\t{ep}\t{od}\t{meaning}\n')
    for name, cls, ep, od, meaning in fork_rows():   # PEANUTS: after the DM_* rows, as written
        if cls not in CLASSES or not meaning.strip() or not _valid_gate(ep, od):
            bad.append(name)   # PEANUTS
        out.append(f'{name}\t{cls}\t{ep}\t{od}\t{meaning}\n')   # PEANUTS
    families = [n[:-len('_<n>')] for n in reads if n.endswith('_<n>')]   # the docs name a family as `<NAME>_<n>` (quoted up to <NAME>) or by a member (`<NAME>_0`)
    unread = sorted(n for n in docs if n not in reads and not n.endswith('_') and not any(n == f or re.fullmatch(re.escape(f) + r'_\d+', n) for f in families))
    return HEAD + ''.join(out), bad, unread


if __name__ == '__main__':
    if sys.argv[1:] == ['--current-epoch']:
        print(current_epoch())
        sys.exit(0)
    if len(sys.argv) == 3 and sys.argv[1] == '--gates-header':
        write_if_changed(sys.argv[2], gates_header())
        sys.exit(0)
    if len(sys.argv) == 4 and sys.argv[1] == '--gates-header':
        write_if_changed(sys.argv[2], gates_header(Path(sys.argv[3])))
        sys.exit(0)
    text, bad, unread = rows()
    if unread: print('quoted in the docs but read nowhere (check that each mention says it was removed): ' + ' '.join(unread))
    if sys.argv[1:] == ['--check']:
        problems = []
        if not TABLE.exists() or TABLE.read_text(encoding='utf-8') != text: problems.append('docs/env_switches.tsv does not list the switches the code reads: run dm/tools/env_switches.py, then write the new rows\' meanings')
        if bad: problems.append('switches without a meaning, a valid class (one of ' + ', '.join(CLASSES) + '), or a valid epoch/old_default pair: ' + ' '.join(bad))
        print('\n'.join(problems))
        sys.exit(1 if problems else 0)
    TABLE.write_text(text, encoding='utf-8', newline='\n')
    print(f'{TABLE.relative_to(REPO)}: {text.count(chr(10)) - 1} switches, {len(bad)} without a meaning')
