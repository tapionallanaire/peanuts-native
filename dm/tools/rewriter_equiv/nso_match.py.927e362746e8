"""Conservative function matching for opt-in patches across game updates.

Fingerprints cover an entire unwind function, its internal branches, constants and
registers, and the bodies (or imported names) of its direct callees. Only relocation
addresses are normalized. This is code identity evidence, not proof that an updated
game still needs a workaround; enrolling a patch requires checking that assumption.
A rule covers one function ({name, size, fingerprints, cuts}) or several that must change
together ({name, functions: [{size, fingerprints, cuts}, ...]}): a multi-function rule
applies only when every one of its functions matches, never in part.
No fuzzy matching, raw byte scanning or guessed function boundaries.
"""
import hashlib
import json
import struct

from nso_code import fde_ranges


class MatchError(ValueError):
    pass


def _signed(n, bits):
    return n - (1 << bits) if n & (1 << (bits - 1)) else n


def _relative(w):
    """(immediate-bit mask, signed byte displacement) for direct branches."""
    if w & 0x7c000000 == 0x14000000: return 0x03ffffff, _signed(w & 0x3ffffff, 26) * 4
    if w & 0xff000010 == 0x54000000 or w & 0x7e000000 == 0x34000000:
        return 0x00ffffe0, _signed((w >> 5) & 0x7ffff, 19) * 4
    if w & 0x7e000000 == 0x36000000: return 0x0007ffe0, _signed((w >> 5) & 0x3fff, 14) * 4
    return None


def _pc_relative(w):
    return _relative(w) or w & 0x1f000000 == 0x10000000 or w & 0x3b000000 == 0x18000000


class Image:
    def __init__(self, image, text_end):
        from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM
        self.image, self.text_end = image, text_end
        self.md = Cs(CS_ARCH_ARM64, CS_MODE_ARM); self.md.detail = True
        self.bodies, self.fingerprints = {}, {}
        try:
            ranges = fde_ranges(image)
        except (AssertionError, ValueError, IndexError, struct.error) as e:
            raise MatchError(f'cannot read function boundaries: {e}') from e
        self.functions = {}
        for start, end in ranges:
            if not 0 <= start < end <= min(text_end, len(image)) or start % 4 or end % 4: continue
            if start in self.functions and self.functions[start] != end:
                raise MatchError(f'conflicting function boundaries at {start:#x}')
            self.functions[start] = end
        self.imports = None

    def _body(self, start):
        if start in self.bodies: return self.bodies[start]
        end = self.functions[start]
        code = self.image[start:end]
        ins = list(self.md.disasm(code, start))
        if len(ins) * 4 != len(code): raise MatchError(f'undecodable function at {start:#x}')
        words = list(struct.unpack('<' + 'I' * len(ins), code))
        normalized, branches = words.copy(), []
        for i, (w, op) in enumerate(zip(words, ins)):
            branch = _relative(w)
            if branch:
                mask, delta = branch; target = op.address + delta
                if not start <= target < end:
                    normalized[i] &= ~mask
                    branches.append((i * 4, target))
            elif w & 0x1f000000 == 0x10000000:  # ADR / ADRP
                delta = _signed(((w >> 29) & 3) | ((w >> 5) & 0x7ffff) << 2, 21)
                if w & 0x80000000 or not start <= op.address + delta < end:
                    normalized[i] &= 0x9f00001f
            elif w & 0x3b000000 == 0x18000000:  # literal load
                target = op.address + _signed((w >> 5) & 0x7ffff, 19) * 4
                if not start <= target < end: normalized[i] &= 0xff00001f
            if w & 0x9f000000 != 0x90000000: continue
            rd = w & 31
            for j in range(i + 1, min(i + 9, len(words))):
                u = words[j]
                # The low part of an ADRP address, not an ordinary member offset.
                if ((u & 0xffc00000 == 0x91000000 or u & 0x3b000000 == 0x39000000)
                        and (u >> 5) & 31 == rd):
                    normalized[j] &= ~0x3ffc00
                    break
                if _relative(u) or ins[j].mnemonic in ('br', 'blr', 'ret'): break
                _, writes = ins[j].regs_access()
                if any(ins[j].reg_name(r) in (f'x{rd}', f'w{rd}', {29: 'fp', 30: 'lr'}.get(rd, '')) for r in writes): break
        digest = hashlib.sha256(struct.pack('<' + 'I' * len(normalized), *normalized)).hexdigest()
        self.bodies[start] = digest, branches
        return digest, branches

    def _import_slots(self):
        """GOT slot -> symbol name from DT_JMPREL; unknown formats cannot match."""
        if self.imports is not None: return self.imports
        self.imports = {}
        img = self.image
        try:
            mod = struct.unpack_from('<I', img, 4)[0]
            dyn = mod + struct.unpack_from('<i', img, mod + 4)[0]
            tags = {}
            for pos in range(dyn, min(len(img) - 15, dyn + 4096 * 16), 16):
                tag, value = struct.unpack_from('<qQ', img, pos)
                if tag == 0: break
                tags[tag] = value
            if tags.get(20) != 7: return self.imports  # DT_PLTREL must be DT_RELA
            for pos in range(tags[23], tags[23] + tags[2], 24):
                slot, info, _ = struct.unpack_from('<QQq', img, pos)
                if info & 0xffffffff != 1026: continue  # R_AARCH64_JUMP_SLOT
                name = struct.unpack_from('<I', img, tags[6] + (info >> 32) * 24)[0] + tags[5]
                self.imports[slot] = bytes(img[name:img.index(0, name)]).decode('utf-8')
        except (KeyError, ValueError, IndexError, struct.error):
            self.imports = {}
        return self.imports

    def _callee(self, target):
        # AArch64 PLT: adrp x16, page; ldr x17,[x16,#lo]; add x16,x16,#lo; br x17.
        if 0 <= target <= min(self.text_end, len(self.image)) - 16:
            a, b, c, d = struct.unpack_from('<4I', self.image, target)
            if (a & 0x9f00001f == 0x90000010 and b & 0xffc003ff == 0xf9400211
                    and c & 0xffc003ff == 0x91000210 and d == 0xd61f0220):
                page = (target & ~0xfff) + (_signed(((a >> 29) & 3) | ((a >> 5) & 0x7ffff) << 2, 21) << 12)
                lo = ((b >> 10) & 0xfff) * 8
                if (c >> 10) & 0xfff == lo:
                    name = self._import_slots().get(page + lo)
                    if name: return ('import', name)
            # The SDK's system call wrappers are assembly without unwind entries; `svc #n; ret` is identified by its call number
            if a & 0xffe0001f == 0xd4000001 and b == 0xd65f03c0 and target not in self.functions: return ('svc', (a >> 5) & 0xffff)
        if target not in self.functions: raise MatchError(f'callee has no verified boundary or import at {target:#x}')
        return ('function', self.functions[target] - target, self._body(target)[0])

    def fingerprint(self, start):
        if start not in self.fingerprints:
            body, branches = self._body(start)
            refs = [(off, self._callee(target)) for off, target in branches]
            self.fingerprints[start] = hashlib.sha256(json.dumps([body, refs], separators=(',', ':')).encode()).hexdigest()
        return self.fingerprints[start]

    def recipe(self, offset, old, new, name):
        """Prepare a rule from a reviewed cut; the caller must validate another build."""
        starts = [s for s, e in self.functions.items() if s <= offset and offset + len(bytes.fromhex(old)) <= e]
        if len(starts) != 1: raise MatchError('cut must belong to exactly one complete unwind function')
        start, = starts
        rule = dict(name=name, size=self.functions[start] - start, fingerprints=[self.fingerprint(start)],
                    cuts=[(offset - start, old, new, name)])
        validate(rule)
        if self.image[offset:offset + len(bytes.fromhex(old))] != bytes.fromhex(old): raise MatchError('original bytes do not match')
        self.match(rule)  # an authoring tool must reject an ambiguous reference too
        return rule

    def patch_recipe(self, cuts, name) -> dict:
        """One rule from several reviewed cuts that must apply together (a constant spread over several functions); the caller must validate another build"""
        functions = {}
        for offset, old, new, reason in cuts:
            starts = [s for s, e in self.functions.items() if s <= offset and offset + len(bytes.fromhex(old)) <= e]
            if len(starts) != 1: raise MatchError(f'cut at {offset:#x} must belong to exactly one complete unwind function')
            if self.image[offset:offset + len(bytes.fromhex(old))] != bytes.fromhex(old): raise MatchError(f'original bytes do not match at {offset:#x}')
            functions.setdefault(starts[0], []).append((offset - starts[0], old, new, reason))
        fns = [dict(size=self.functions[s] - s, fingerprints=[self.fingerprint(s)], cuts=c) for s, c in sorted(functions.items())]
        rule = dict(name=name, **fns[0]) if len(fns) == 1 else dict(name=name, functions=fns)
        validate(rule)
        self.match_patch(rule)
        return rule

    def match(self, rule):
        validate(rule)
        matches = []
        for start, end in self.functions.items():
            if end - start != rule['size']: continue
            try: digest = self.fingerprint(start)
            except MatchError: continue
            if digest in rule['fingerprints']: matches.append(start)
        if len(matches) != 1: raise MatchError(f'{len(matches)} matching functions (need exactly one)')
        start, = matches
        cuts = []
        for delta, old, new, reason in rule['cuts']:
            off = start + delta
            if self.image[off:off + len(bytes.fromhex(old))] != bytes.fromhex(old): raise MatchError(f'original bytes differ at {off:#x}')
            cuts.append((off, old, new, reason + ' [function match]'))
        return cuts

    def match_patch(self, rule):
        """The cuts of a rule of one or several functions: every function must match exactly once, at distinct places, or there are none.
        A miss names every function that did not match (the ones a port to the build must review)"""
        validate(rule)
        if 'functions' not in rule: return self.match(rule)
        cuts, starts, misses, n = [], set(), [], len(rule['functions'])
        for i, fn in enumerate(rule['functions'], 1):
            try: got = self.match(dict(fn, name=rule['name']))
            except MatchError as e:
                misses.append(f'function {i} of {n} ({fn["size"]} bytes): {e}'); continue
            start = got[0][0] - fn['cuts'][0][0]
            if start in starts: misses.append(f'function {i} of {n} matched a function another one did')
            starts.add(start); cuts += got
        if misses: raise MatchError('; '.join(misses) + (f'; the other {n - len(misses)} matched' if len(misses) < n else ''))
        return cuts


def validate(rule):
    """Reject malformed rules and replacements whose meaning depends on an address."""
    if 'functions' in rule:
        if set(rule) != {'name', 'functions'}: raise ValueError('a patch of several functions needs only name and functions')
        if not isinstance(rule['functions'], (list, tuple)) or len(rule['functions']) < 2: raise ValueError('a patch of several functions needs at least two')
        for fn in rule['functions']:
            if 'name' in fn or 'functions' in fn: raise ValueError('a function of a patch has size, fingerprints and cuts only')
            validate(dict(fn, name=rule['name']))
        return
    if set(rule) != {'name', 'size', 'fingerprints', 'cuts'}: raise ValueError('function patch needs name, size, fingerprints and cuts')
    if not rule['name'] or not isinstance(rule['size'], int) or rule['size'] <= 0 or rule['size'] % 4: raise ValueError('invalid function size/name')
    if not isinstance(rule['fingerprints'], (list, tuple)) or not rule['fingerprints']: raise ValueError('missing function fingerprints')
    for digest in rule['fingerprints']:
        if len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest): raise ValueError('invalid function fingerprint')
    if not rule['cuts']: raise ValueError('function patch has no cuts')
    used = set()
    for delta, old, new, reason in rule['cuts']:
        ob, nb = bytes.fromhex(old), bytes.fromhex(new)
        if (not reason or len(ob) != len(nb) or not ob or len(ob) % 4 or delta % 4
                or not 0 <= delta <= rule['size'] - len(ob)): raise ValueError('invalid function-relative cut')
        span = set(range(delta, delta + len(ob)))
        if used & span: raise ValueError('overlapping cuts')
        used |= span
        if any(_pc_relative(w) for w, in struct.iter_unpack('<I', nb)): raise ValueError('replacement must not contain PC-relative instructions')


def resolve(image, text_end, rules, report=print, outcomes=None, red=True):
    """Return verified cuts without mutating the image; refuse missing/ambiguous rules. outcomes, a list, gets (patch name, cut offsets or None, why) for each patch.
    red=False logs a patch that does not apply as a plain line (SDK-wide patches, which a module may not need)"""
    if not rules: return []
    groups = {}
    # Rules with the same name are one patch's reviewed implementations (code another build changed, with its own size or cut offsets): exactly one of them must match
    for rule in rules: groups.setdefault(rule['name'], []).append(rule)
    def missed(name, why):
        report(f'{"[RED] " if red else ""}function patch {name!r} skipped: {why}')
        if outcomes is not None: outcomes.append((name, None, why))
    try: module = Image(image, text_end)
    except MatchError as e:
        for name in groups: missed(name, str(e))
        return []
    cuts = []
    for name, alternatives in groups.items():
        found, misses = [], []
        for i, rule in enumerate(alternatives, 1):
            try: found.append((i, module.match_patch(rule)))
            except MatchError as e: misses.append(str(e))
        if len(found) != 1:
            missed(name, f'{len(found)} implementations match (need exactly one)' if found else '; '.join(misses))
            continue
        (i, got), = found
        cuts.extend(got)
        report(f'function patch {name!r}: matched at {", ".join(f"{c[0]:#x}" for c in got)}' + (f' (implementation {i} of {len(alternatives)})' if len(alternatives) > 1 else ''))
        if outcomes is not None: outcomes.append((name, [c[0] for c in got], f'implementation {i} of {len(alternatives)}'))
    occupied = set()
    for off, old, _, _ in cuts:
        span = set(range(off, off + len(bytes.fromhex(old))))
        if span & occupied: raise MatchError('function patches overlap')
        occupied |= span
    return cuts


# ---- A game's patch tables as data: dm/games/<id>/patches.tsv (dm/games/README.md "patches.tsv"), read by patch_nso.py load_patches beside the profile's patches.py,
# which keeps only code (FRAME_STEP). The rows give exactly the tables a patches.py would define (CUTS, OBS, CAPABILITIES, VARIANT_CUTS, MATCH_CUTS, BINDING), with
# the same types; anything else is refused, never guessed: an unknown row, a wrong cell count, a build ID the profile's game.tsv (in the same folder) does not
# list for a module other than sdk, a malformed hex or offset, a repeated row
PATCH_TABLE = 'patches.tsv'
PATCH_TABLE_FORMAT = '1'
TABLE_KINDS = ('CUTS', 'OBS', 'CAPABILITIES', 'VARIANT_CUTS', 'MATCH_CUTS', 'BINDING')
BINDING_KEYS = ('what', 'now', 'goal', 'purpose', 'why', 'blocked', 'kept', 'checked')


class TableError(ValueError):
    pass


def profile_builds(game_tsv):
    """{build ID: module name} of a game.tsv's build rows (build <version> <display> <module>=<build ID>...) and nro_build rows (nro_build <version> <NRO>=<build ID>...)"""
    out = {}
    for line in game_tsv.splitlines():
        if not line.strip() or line.lstrip().startswith('#'): continue
        c = [x.strip() for x in line.split('\t')]
        mods = c[3:] if c[0] == 'build' else c[2:] if c[0] == 'nro_build' else []
        for m in mods:
            if '=' in m:
                name, bid = m.split('=', 1); out.setdefault(bid, name)
    return out


def read_patch_table(path, builds=None, modules=None):
    """The tables of a patches.tsv: {kind: table} for each kind it has rows of, as a patches.py defines them. builds: {build ID: module} the rows may name (default:
    profile_builds of game.tsv beside the file); modules: the module names MATCH_CUTS may name (default: game.tsv's modules row). Raises TableError"""
    import os, re
    here = os.path.dirname(os.path.abspath(path))
    if builds is None or modules is None:
        gt = os.path.join(here, 'game.tsv')
        if not os.path.isfile(gt): raise TableError(f'{path}: no game.tsv beside it (its rows name the builds of that profile)')
        with open(gt, encoding='utf-8') as f: text = f.read()
        if builds is None: builds = profile_builds(text)
        if modules is None:
            rows = [[x.strip() for x in l.split('\t')] for l in text.splitlines() if l.strip() and not l.lstrip().startswith('#')]
            modules = next((r[1].split() for r in rows if r[0] == 'modules' and len(r) > 1), [])
    with open(path, 'rb') as f: raw = f.read()
    try: text = raw.decode('utf-8')
    except UnicodeDecodeError as e: raise TableError(f'{path}: not UTF-8 ({e})') from e
    hexw = re.compile(r'[0-9a-f]+')
    tables, seen, rule, fn = {}, set(), None, None

    def bad(n, why): raise TableError(f'{path}:{n}: {why}')
    def off(n, s, what='offset'):
        if not re.fullmatch(r'0x[0-9a-f]+', s) or f'{int(s, 16):#x}' != s: bad(n, f'{what} {s!r}: 0x and lower-case hex digits, no leading zeros')
        return int(s, 16)
    def words(n, s, what):
        if not hexw.fullmatch(s) or len(s) % 8: bad(n, f'{what} {s!r}: lower-case hex, whole 4-byte words')
        return s
    def reason(n, s):
        if not s.strip(): bad(n, 'no reason')
        return s
    def build(n, s):
        if not re.fullmatch(r'[0-9a-f]{32}', s): bad(n, f'build ID {s!r}: 32 lower-case hex digits (the first 16 bytes of the module\'s)')
        if s not in builds: bad(n, f'build {s} is no build or nro_build of this profile\'s game.tsv')
        if builds[s] == 'sdk': bad(n, f'build {s} is an sdk build: its patches go in dm/tools/sdk_patches.py, for every game')
        return s
    def once(n, key):
        if key in seen: bad(n, f'{key[0]} row repeated: {key[1:]}')
        seen.add(key)
    def cut(n, c):
        o, ob, nb = off(n, c[0]), words(n, c[1], 'original'), words(n, c[2], 'replacement')
        if len(ob) != len(nb): bad(n, 'original and replacement differ in length')
        return (o, ob, nb, reason(n, c[3]))
    def close_rule(n):
        if rule is None: return
        try: validate(rule[1])
        except ValueError as e: bad(n, f'MATCH_CUTS {rule[1]["name"]!r}: {e}')

    lines = text.split('\n')
    if lines and lines[-1] == '': lines.pop()
    fmt = False
    for n, line in enumerate(lines, 1):
        if '\r' in line: bad(n, 'a carriage return (LF line ends only)')
        if not line.strip() or line.startswith('#'): continue
        k, *c = line.split('\t')
        if not fmt:
            if [k] + c != ['format', PATCH_TABLE_FORMAT]: bad(n, f'the first row must be format<TAB>{PATCH_TABLE_FORMAT}')
            fmt = True; continue
        want = {'cut': 5, 'obs': 5, 'capability': 2, 'variant_cut': 6, 'match': (2, 4), 'match_function': 2, 'match_cut': 4}
        if k == 'binding':
            if not c: bad(n, 'binding without fields')
            e = {}
            for x in c:
                if '=' not in x: bad(n, f'binding field {x!r}: <key>=<text>')
                key, v = x.split('=', 1)
                if key not in BINDING_KEYS: bad(n, f'binding key {key!r}: one of {", ".join(BINDING_KEYS)}')
                if key in e: bad(n, f'binding key {key} twice')
                if not v.strip(): bad(n, f'binding {key} is empty')
                e[key] = v
            tables.setdefault('BINDING', []).append(e); continue
        if k not in want: bad(n, f'unknown row {k!r}')
        if len(c) not in (want[k] if isinstance(want[k], tuple) else (want[k],)): bad(n, f'{k}: {want[k]} cells after the row name, not {len(c)}')
        if k == 'cut':
            b = build(n, c[0]); e = cut(n, c[1:]); once(n, ('cut', b, e[0]))
            tables.setdefault('CUTS', {}).setdefault(b, []).append(e)
        elif k == 'obs':
            b = build(n, c[0]); o = off(n, c[1]); once(n, ('obs', b, o))
            gate = off(n, c[2], 'gate number')
            if not re.fullmatch(r'[0-9a-f]{8}', c[3]): bad(n, f'original instruction {c[3]!r}: one word, 8 lower-case hex digits')
            tables.setdefault('OBS', {}).setdefault(b, []).append((o, gate, c[3], reason(n, c[4])))
        elif k == 'capability':
            b = build(n, c[0])
            if not re.fullmatch(r'[A-Z][A-Z0-9_]*', c[1]): bad(n, f'capability {c[1]!r}: upper case, digits, _')
            once(n, ('capability', b, c[1]))
            caps = tables.setdefault('CAPABILITIES', {}); caps[b] = caps.get(b, ()) + (c[1],)
        elif k == 'variant_cut':
            if not re.fullmatch(r'[0-9A-Za-z_]+', c[0]): bad(n, f'variant {c[0]!r}: letters, digits, _')
            b = build(n, c[1]); e = cut(n, c[2:]); once(n, ('variant_cut', c[0], b, e[0]))
            tables.setdefault('VARIANT_CUTS', {}).setdefault(c[0], {}).setdefault(b, []).append(e)
        elif k == 'match':
            close_rule(n)
            if c[0] not in modules: bad(n, f'MATCH_CUTS of module {c[0]!r}, which game.tsv\'s modules row does not list')
            if c[0] == 'sdk': bad(n, 'SDK fixes belong in dm/tools/sdk_patches.py, for every game')
            if not c[1].strip(): bad(n, 'a rule without a name')
            if len(c) == 2: r = {'name': c[1], 'functions': []}; fn = None
            else:
                if not re.fullmatch(r'[1-9][0-9]*', c[2]): bad(n, f'function size {c[2]!r}: a decimal byte count')
                r = {'name': c[1], 'size': int(c[2]), 'fingerprints': c[3].split(','), 'cuts': []}; fn = r
            rule = (c[0], r); tables.setdefault('MATCH_CUTS', {}).setdefault(c[0], []).append(r)
        elif k == 'match_function':
            if rule is None or 'functions' not in rule[1]: bad(n, 'match_function outside a match row of several functions')
            if not re.fullmatch(r'[1-9][0-9]*', c[0]): bad(n, f'function size {c[0]!r}: a decimal byte count')
            fn = {'size': int(c[0]), 'fingerprints': c[1].split(','), 'cuts': []}; rule[1]['functions'].append(fn)
        elif k == 'match_cut':
            if fn is None: bad(n, 'match_cut outside a function (a match row with a size, or a match_function row)')
            fn['cuts'].append(cut(n, c))
    if not fmt: raise TableError(f'{path}: no rows (a file without tables is left out)')
    close_rule(len(lines))
    return tables


def load_patch_file(path):
    """The tables of one patch file, patches.tsv (read_patch_table) or a patches.py (run as patch_nso.py runs it, from dm/tools): {table name: value} for each it has"""
    import importlib.util, os, sys
    if os.path.basename(path) == PATCH_TABLE: return read_patch_table(path)
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path: sys.path.insert(0, here)   # a patch file imports the rewriter's helpers (nso_asm)
    _LOADS.append(path)
    spec = importlib.util.spec_from_file_location(f'patches_file_{len(_LOADS)}', path); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return {k: getattr(m, k) for k in PATCH_KINDS if hasattr(m, k)}


_LOADS = []
PATCH_KINDS = ('CUTS', 'OBS', 'FRAME_STEP', 'CAPABILITIES', 'VARIANT_CUTS', 'MATCH_CUTS', 'BINDING')   # what a patches.py may define (FRAME_STEP only there: code)


def registered_cuts(build_id):
    """The CUTS the patch files register for a build ID (dm/tools/sdk_patches.py, dm/games/*/patches.tsv and patches.py), or None"""
    import glob, os
    here = os.path.dirname(os.path.abspath(__file__))
    for path in [os.path.join(here, 'sdk_patches.py')] + sorted(glob.glob(os.path.join(here, '../games/*/patches.tsv')) + glob.glob(os.path.join(here, '../games/*/patches.py'))):
        cuts = load_patch_file(path).get('CUTS', {})
        if build_id in cuts: return cuts[build_id]
    return None


if __name__ == '__main__':
    import argparse, os
    from nso_syms import load
    ap = argparse.ArgumentParser(description='Prepare an opt-in function patch from a reviewed NSO cut, or from all of a registered build\'s cuts as one patch (--registered); '
                                 'verify its match on another build before registering it.')
    ap.add_argument('nso'); ap.add_argument('cut', nargs='*', metavar='offset old new name', help='one reviewed cut')
    ap.add_argument('--registered', metavar='NAME', help='every cut the patch files register for this NSO\'s build ID, as one patch NAME that applies whole or not at all')
    args = ap.parse_args()
    with open(args.nso, 'rb') as f: header = f.read(0x50)
    module = Image(load(args.nso), struct.unpack_from('<I', header, 0x18)[0])
    if args.registered:
        if args.cut: ap.error('--registered takes no cut')
        bid = header[0x40:0x50].hex()
        cuts = registered_cuts(bid)
        if not cuts: ap.error(f'no CUTS registered for build {bid}')
        where = f'{os.path.basename(args.nso)} {bid[:8]}'
        rule = module.patch_recipe([(off, old, new, f'{why} (as {where} +{off:#x})') for off, old, new, why in cuts], args.registered)
    else:
        if len(args.cut) != 4: ap.error('give offset, old, new and name, or --registered NAME')
        rule = module.recipe(int(args.cut[0], 0), args.cut[1], args.cut[2], args.cut[3])
    print(json.dumps(rule, indent=2))
