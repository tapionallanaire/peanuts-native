#!/usr/bin/env python3
"""Local translator shader digest and diff tool (P0 of per-game baselines).

Measures whether a shared translator or shader-chain change alters any game's
translated SPIR-V output by comparing per-shader entry hashes between a base
revision and a head revision.

Digests stay on the local machine that holds the game dumps (never committed to
the repository); only counts go into PR impact reports.

Subcommands:
  digest <source> [--game <tid>] [--ref <rev>] [--out <file>]
      Hash every shader in <source> (a dmsh_vk.lib, a vk_delta.tsv manifest,
      a directory containing dmsh_vk.lib, or a directory of loose .spv files)
      and write a pure-hash TSV (no game bytes, no SPIR-V).

  compare <base> <head> [--game <tid>] [--shader-map <file>] [--json]
      Compare two digests (or libraries / directories of <tid>.tsv digests)
      and print changed/added/removed/unchanged counts (and per-stage counts
      when shader_map.tsv is available).

  run --base <ref> --head <ref> --dumps <dir> --cache <dir> [--games <id,...>]
      [--out <report.json>]
      Translate locally available shader packages at <base> (in a temporary
      git worktree) and <head>, cache per-commit digests under <cache>, and
      write a JSON summary suitable for `pr_ready.py --digests <report.json>`.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
GFX_TOOLS = REPO / 'dm/gfx/tools'
DIGEST_FORMAT = 'peanuts-shader-digest-v1'
TID_RE = re.compile(r'^[0-9A-Fa-f]{16}$')
SPV_KEY_RE = re.compile(r'^([0-9a-fA-F]{16})(?:_([A-Za-z0-9_-]+))?\.spv$')
HASH_LEN = 16


def _load_zstd():
    try:
        from compression import zstd
        return zstd
    except ImportError:
        try:
            from backports import zstd  # type: ignore[import-not-found]
            return zstd
        except ImportError:
            return None


def _load_delta_module():
    p = str(GFX_TOOLS)
    if p not in sys.path:
        sys.path.insert(0, p)
    import vk_android_delta as delta  # type: ignore[import-not-found]
    return delta


def hash_spv_dir(folder: Path) -> dict[str, str]:
    """Hash loose .spv files in folder, grouping variants under their 16-hex shader key."""
    grouped: dict[str, list[tuple[str, Path]]] = collections.defaultdict(list)
    for entry in sorted(folder.iterdir()):
        if not entry.is_file() or entry.suffix.lower() != '.spv':
            continue
        m = SPV_KEY_RE.match(entry.name)
        if m:
            key = m.group(1).lower()
            variant = m.group(2) or ''
        else:
            key = entry.stem.lower()
            variant = ''
        grouped[key].append((variant, entry))
    out: dict[str, str] = {}
    for key, items in sorted(grouped.items()):
        h = hashlib.sha256(b'DMSPVDIR1')
        for variant, path in sorted(items, key=lambda x: x[0]):
            data = path.read_bytes()
            h.update(variant.encode('utf-8') + b'\0' + len(data).to_bytes(8, 'little') + data)
        out[key] = h.hexdigest()[:HASH_LEN]
    return out


def parse_digest_tsv(path: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Read a peanuts-shader-digest-v1 or vk_delta.tsv file -> (meta, {key: hash})."""
    meta: dict[str, str] = {}
    hashes: dict[str, str] = {}
    for raw in path.read_text(encoding='utf-8', errors='replace').splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith('#'):
            m = re.match(r'^#\s*([a-z0-9_]+)\s*:\s*(.*)$', line)
            if m:
                meta[m.group(1)] = m.group(2).strip()
            continue
        cols = line.split('\t')
        if len(cols) < 2:
            continue
        k, v = cols[0].strip(), cols[1].strip()
        if k in ('version', 'game', 'inputs'):
            meta[k] = v
            continue
        if k in ('from', 'stamp'):
            continue
        if re.fullmatch(r'[0-9a-fA-F]{16}', k) or len(cols) == 2:
            hashes[k.lower()] = v.lower()
    return meta, hashes


def read_hashes(source: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Read {shader_key: hash} from a digest TSV, vk_delta.tsv, dmsh_vk.lib, or directory."""
    if source.is_file():
        if source.name == 'dmsh_vk.lib' or source.suffix.lower() == '.lib':
            delta = _load_delta_module()
            lib, hashes = delta.library_hashes(str(source), _load_zstd())
            try:
                meta = {'game': lib.game, 'version': lib.version, 'chain': lib.chain, 'inputs': lib.inputs}
            finally:
                lib.close()
            return meta, hashes
        return parse_digest_tsv(source)
    if source.is_dir():
        direct_lib = source / 'dmsh_vk.lib'
        if direct_lib.is_file():
            return read_hashes(direct_lib)
        v_libs = sorted(source.glob('v-*/dmsh_vk.lib'), key=lambda p: p.stat().st_mtime, reverse=True)
        if v_libs:
            return read_hashes(v_libs[0])
        spv_dir = source / 'spv' if (source / 'spv').is_dir() else source
        if any(p.suffix.lower() == '.spv' for p in spv_dir.iterdir() if p.is_file()):
            return {'version': 'spv-dir'}, hash_spv_dir(spv_dir)
        delta_tsv = source / 'vk_delta.tsv'
        if delta_tsv.is_file():
            return parse_digest_tsv(delta_tsv)
    raise ValueError(f'{source}: not a digest TSV, vk_delta.tsv, dmsh_vk.lib, or .spv directory')


def format_digest_tsv(hashes: dict[str, str], game: str = '', ref: str = '', version: str = '') -> str:
    lines = [
        f'# format: {DIGEST_FORMAT}',
        f'# game: {game or "-"}',
        f'# ref: {ref or "-"}',
        f'# version: {version or "-"}',
        f'# count: {len(hashes)}',
    ]
    for k in sorted(hashes):
        lines.append(f'{k}\t{hashes[k]}')
    return '\n'.join(lines) + '\n'


def load_stage_map(path: Path) -> dict[str, str]:
    """Read {shader_key: stage} from a profile's shader_map.tsv."""
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
        if not line or line.startswith('#'):
            continue
        cols = line.split('\t')
        if len(cols) >= 4 and re.fullmatch(r'[0-9a-fA-F]{16}', cols[3].strip()):
            out[cols[3].strip().lower()] = cols[2].strip()
    return out


def compare_hashes(base_h: dict[str, str], head_h: dict[str, str], stages: dict[str, str] | None = None) -> dict:
    """Return counts-only comparison dict between two {key: hash} mappings."""
    bkeys, hkeys = set(base_h), set(head_h)
    common = bkeys & hkeys
    changed_keys = sorted(k for k in common if base_h[k] != head_h[k])
    added_keys = sorted(hkeys - bkeys)
    removed_keys = sorted(bkeys - hkeys)
    unchanged = len(common) - len(changed_keys)
    result = {
        'changed': len(changed_keys),
        'added': len(added_keys),
        'removed': len(removed_keys),
        'unchanged': unchanged,
        'total': len(bkeys | hkeys),
    }
    if stages:
        by_stage: dict[str, int] = collections.Counter()
        for k in changed_keys:
            by_stage[stages.get(k, 'unknown')] += 1
        result['by_stage'] = dict(sorted(by_stage.items()))
    return result


def is_multi_digest_dir(path: Path) -> bool:
    if not path.is_dir():
        return False
    return any(TID_RE.match(p.stem) and p.suffix == '.tsv' for p in path.iterdir() if p.is_file())


def compare_paths(base: Path, head: Path, game: str = '', shader_map: Path | None = None, repo: Path = REPO) -> dict:
    """Compare either two multi-game digest dirs or two single-game digest/library sources."""
    games: dict[str, dict] = {}
    if is_multi_digest_dir(base) and is_multi_digest_dir(head):
        base_files = {p.stem.upper(): p for p in base.iterdir() if p.is_file() and p.suffix == '.tsv' and TID_RE.match(p.stem)}
        head_files = {p.stem.upper(): p for p in head.iterdir() if p.is_file() and p.suffix == '.tsv' and TID_RE.match(p.stem)}
        for tid in sorted(set(base_files) & set(head_files)):
            _, bh = read_hashes(base_files[tid])
            _, hh = read_hashes(head_files[tid])
            smap = repo / 'dm/games' / tid / 'shader_map.tsv'
            stages = load_stage_map(smap) if smap.is_file() else None
            games[tid] = compare_hashes(bh, hh, stages)
        return {'format': DIGEST_FORMAT, 'games': games}

    bm, bh = read_hashes(base)
    hm, hh = read_hashes(head)
    tid = (game or hm.get('game') or bm.get('game') or '').upper()
    if not tid or tid == '-':
        tid = head.stem.upper() if TID_RE.match(head.stem) else 'UNKNOWN'
    smap = shader_map or (repo / 'dm/games' / tid / 'shader_map.tsv' if TID_RE.match(tid) else None)
    stages = load_stage_map(smap) if smap and smap.is_file() else None
    games[tid] = compare_hashes(bh, hh, stages)
    return {'format': DIGEST_FORMAT, 'games': games}


def _git_sha(repo: Path, ref: str) -> str:
    r = subprocess.run(['git', '-C', str(repo), 'rev-parse', f'{ref}^{{commit}}'], capture_output=True, text=True, check=True)
    return r.stdout.strip()


def _find_game_package(dumps: Path, tid: str) -> Path | None:
    """Find a local Switch shader package directory (containing *.pack / shader files) for tid."""
    candidates = [
        dumps / tid / 'shaders',
        dumps / tid / 'package',
        dumps / tid,
        dumps / f'{tid}-work' / 'shaders',
        dumps / f'{tid}_build' / 'shaders',
    ]
    for c in candidates:
        if c.is_dir() and (any(c.glob('*.pack')) or (c / 'dmsh_vk.lib').is_file() or any(c.glob('v-*/dmsh_vk.lib'))):
            return c
    return None


def _translate_and_digest(tree: Path, tid: str, pkg: Path, out_digest: Path, ref: str) -> None:
    """Translate pkg using tree's vk_android_build.py and write its digest TSV."""
    if (pkg / 'dmsh_vk.lib').is_file() or list(pkg.glob('v-*/dmsh_vk.lib')):
        meta, hashes = read_hashes(pkg)
        out_digest.parent.mkdir(parents=True, exist_ok=True)
        out_digest.write_text(format_digest_tsv(hashes, game=tid, ref=ref, version=meta.get('version', '')), encoding='utf-8')
        return
    with tempfile.TemporaryDirectory(prefix=f'peanuts_digest_{tid}_') as work:
        env = dict(os.environ, DM_GAME=tid)
        cmd = [sys.executable, str(tree / 'dm/gfx/tools/vk_android_build.py'), '--target', 'vulkan', str(pkg), work]
        r = subprocess.run(cmd, cwd=str(tree), env=env, capture_output=True, text=True, encoding='utf-8', errors='replace')
        if r.returncode != 0:
            raise RuntimeError(f'{tid} at {ref}: vk_android_build.py failed ({r.returncode}): {(r.stderr or r.stdout)[-400:]}')
        meta, hashes = read_hashes(Path(work))
        out_digest.parent.mkdir(parents=True, exist_ok=True)
        out_digest.write_text(format_digest_tsv(hashes, game=tid, ref=ref, version=meta.get('version', '')), encoding='utf-8')


def cmd_digest(args) -> int:
    src = Path(args.source).resolve()
    meta, hashes = read_hashes(src)
    game = (args.game or meta.get('game') or '').upper()
    if game == '-':
        game = ''
    text = format_digest_tsv(hashes, game=game, ref=args.ref or '', version=meta.get('version', ''))
    if args.out:
        out = Path(args.out).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding='utf-8', newline='\n')
        print(f'wrote {len(hashes)} shader digests to {out}')
    else:
        sys.stdout.write(text)
    return 0


def format_compare_table(report: dict) -> str:
    games = report.get('games', {})
    if not games:
        return 'shader_digest: no games compared'
    lines = ['game\tchanged\tadded\tremoved\tunchanged\ttotal\tstages']
    tot_changed = 0
    for tid, info in sorted(games.items()):
        st = ', '.join(f'{k}:{v}' for k, v in info.get('by_stage', {}).items()) if info.get('by_stage') else '-'
        lines.append(f'{tid}\t{info["changed"]}\t{info["added"]}\t{info["removed"]}\t{info["unchanged"]}\t{info["total"]}\t{st}')
        tot_changed += info['changed']
    changed_games = sum(1 for info in games.values() if info['changed'] or info['added'] or info['removed'])
    lines.append(f'summary: {changed_games}/{len(games)} games changed, {tot_changed} shaders changed')
    return '\n'.join(lines)


def cmd_compare(args) -> int:
    rep = compare_paths(Path(args.base).resolve(), Path(args.head).resolve(), game=args.game or '',
                        shader_map=Path(args.shader_map).resolve() if args.shader_map else None)
    if args.json:
        print(json.dumps(rep, indent=2, sort_keys=True))
    else:
        print(format_compare_table(rep))
    return 0


def cmd_run(args) -> int:
    repo = Path(args.repo).resolve() if args.repo else REPO
    dumps = Path(args.dumps).resolve()
    cache = Path(args.cache).resolve()
    if repo in cache.parents or cache == repo:
        print('shader_digest: --cache must be outside the git repository (digests are never committed)', file=sys.stderr)
        return 2
    base_sha = _git_sha(repo, args.base)
    head_sha = _git_sha(repo, args.head)
    if args.games:
        tids = [g.strip().upper() for g in args.games.split(',') if g.strip()]
    else:
        tids = sorted(d.name.upper() for d in (repo / 'dm/games').iterdir() if d.is_dir() and TID_RE.match(d.name))
    avail = [(tid, pkg) for tid in tids if (pkg := _find_game_package(dumps, tid)) is not None]
    if not avail:
        print(f'shader_digest: no local shader packages found under {dumps}', file=sys.stderr)
        return 1
    base_dir = cache / base_sha[:12]
    head_dir = cache / head_sha[:12]

    def ensure_ref(sha: str, target_dir: Path, use_cwd: bool) -> None:
        missing = [(tid, pkg) for tid, pkg in avail if not (target_dir / f'{tid}.tsv').is_file()]
        if not missing:
            return
        if use_cwd:
            for tid, pkg in missing:
                _translate_and_digest(repo, tid, pkg, target_dir / f'{tid}.tsv', sha[:12])
            return
        with tempfile.TemporaryDirectory(prefix='peanuts_digest_wt_') as wt:
            subprocess.run(['git', '-C', str(repo), 'worktree', 'add', '--detach', wt, sha], check=True, capture_output=True)
            try:
                for tid, pkg in missing:
                    _translate_and_digest(Path(wt), tid, pkg, target_dir / f'{tid}.tsv', sha[:12])
            finally:
                subprocess.run(['git', '-C', str(repo), 'worktree', 'remove', '--force', wt], capture_output=True)

    cur_head = _git_sha(repo, 'HEAD')
    ensure_ref(base_sha, base_dir, False)
    ensure_ref(head_sha, head_dir, head_sha == cur_head)
    rep = compare_paths(base_dir, head_dir, repo=repo)
    rep['base'] = base_sha[:12]
    rep['head'] = head_sha[:12]
    if args.out:
        out = Path(args.out).resolve()
        if repo in out.parents or out == repo:
            print('shader_digest: --out must be outside the git repository', file=sys.stderr)
            return 2
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(rep, indent=2, sort_keys=True) + '\n', encoding='utf-8')
        print(f'wrote comparison report to {out}')
    print(format_compare_table(rep))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog='shader_digest.py', description='Local translator shader digest and diff tool')
    sub = ap.add_subparsers(dest='cmd', required=True)

    p_dig = sub.add_parser('digest', help='hash shaders in a library, manifest, or .spv folder')
    p_dig.add_argument('source', help='dmsh_vk.lib, vk_delta.tsv, or directory')
    p_dig.add_argument('--game', help='16-hex title ID')
    p_dig.add_argument('--ref', help='git commit or ref label')
    p_dig.add_argument('--out', help='output digest TSV path (stdout if omitted)')
    p_dig.set_defaults(fn=cmd_digest)

    p_cmp = sub.add_parser('compare', help='compare two digests, libraries, or digest directories')
    p_cmp.add_argument('base', help='base digest TSV, library, or directory of <tid>.tsv')
    p_cmp.add_argument('head', help='head digest TSV, library, or directory of <tid>.tsv')
    p_cmp.add_argument('--game', help='16-hex title ID (single-game mode)')
    p_cmp.add_argument('--shader-map', help='shader_map.tsv for per-stage counts')
    p_cmp.add_argument('--json', action='store_true', help='emit JSON for pr_ready.py --digests')
    p_cmp.set_defaults(fn=cmd_compare)

    p_run = sub.add_parser('run', help='translate local dumps at base and head, cache digests, and compare')
    p_run.add_argument('--base', required=True, help='base git ref')
    p_run.add_argument('--head', default='HEAD', help='head git ref (default: HEAD)')
    p_run.add_argument('--dumps', required=True, help='local directory holding per-game shader packages')
    p_run.add_argument('--cache', required=True, help='local cache directory outside the repo')
    p_run.add_argument('--games', help='comma-separated title IDs (default: all profiles found in --dumps)')
    p_run.add_argument('--repo', help='git repository root (default: auto)')
    p_run.add_argument('--out', help='write JSON summary to this path outside the repo')
    p_run.set_defaults(fn=cmd_run)

    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except (ValueError, RuntimeError, OSError) as e:
        print(f'shader_digest: {e}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
