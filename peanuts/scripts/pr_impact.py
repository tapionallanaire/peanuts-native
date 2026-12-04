#!/usr/bin/env python3
"""PR impact report and baseline/gate adoption analyzer for Peanuts Native.

Reuses the shared-code category map from pr_ready.py, inspects default flips
(gated switches with an epoch in docs/env_switches.tsv), per-game baselines and
holds in dm/games/*/game.tsv, smoke.tsv coverage, and optional local translator
shader digest diffs (from peanuts/scripts/shader_digest.py).

Always non-blocking (exits 0 on normal runs; 2 on usage or git error).

Usage:
  pr_impact.py [--base <ref>] [--digests <file>] [--gates] [--json] [<head>]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

EVERY_GAME = re.compile(r'^(dm/(host|gfx|peanuts|third_party)/|android/host/|dm/tools/patch_nso\.py$|scripts/|android/app/.*\.(java|kt|gradle|kts)$)')
TRANSLATOR = re.compile(r'^(dm/gfx/tools/(dmsh_|vk_android_)|dm/gfx/nvn/dmsh_abi|dm/third_party/ryujinx/)')
TESTS = re.compile(r'(^|/)tests?/|(^|/)test_[^/]*\.py$|Test\.(java|kt)$|_test\.(c|cc|cpp)$')
PROFILE = re.compile(r'^dm/games/([0-9A-Fa-f]{16})/')

# Shared-code subsystem matchers: (path pattern, area label, profile predicate on (keys, text_lower))
IMPACT_RULES = [
    (re.compile(r'(uepak|ue_cvar|ue_region|hle_uemalloc|hle_uecvar)'), 'Unreal Engine games',
     lambda k, t: 'unreal' in t or '.pak' in t or 'ue_fps_cvar' in k or 'ue_texture_pool' in k),
    (re.compile(r'unityfs'), 'Unity games',
     lambda k, t: 'unity' in t or '.assets' in t or '.bundle' in t),
    (re.compile(r'(hle_movie|movie_avc|hle_codec|hle_audio)'), 'games with video/audio playback',
     lambda k, t: bool(k & {'avc_low_latency', 'av1_decoder'}) or any(w in t for w in ('movie', '.mp4', '.webm', '.usm'))),
    (re.compile(r'(hle_fpslock|fpslocker)'), 'games with frame-rate controls',
     lambda k, t: bool(k & {'fps_limit', 'fps_target', 'fps_modes', 'fpslocker', 'fps_plan', 'fps_memory', 'fps_decouple', 'fps_steps'})),
    (re.compile(r'(dm/gfx/gl/|hle_gl|egl)'), 'OpenGL / EGL games',
     lambda k, t: 'opengl' in t or 'glsl' in t),
    (re.compile(r'dm/gfx/vk/'), 'Vulkan guest-layer games',
     lambda k, t: 'vulkan' in t or 'no nvn' in t),
    (re.compile(r'hle_cheats'), 'games with cheats', lambda k, t: 'cheats' in k),
    (re.compile(r'hle_render'), 'games with render_cfg', lambda k, t: 'render_cfg' in k),
    (re.compile(r'aspect_plan'), 'games with aspect_plan', lambda k, t: 'aspect_plan' in k),
    (re.compile(r'vka_soft'), 'games with soft textures', lambda k, t: 'tex_soft' in k),
    (re.compile(r'vka_tbuf'), 'games with storage-buffer texel sync', lambda k, t: 'sb_gw' in k),
    (re.compile(r'vka_lowram'), 'games with low-RAM keys',
     lambda k, t: bool(k & {'low_ram_place_part_mb', 'low_ram_img_cache_max_mb', 'low_ram_app_pool_mb'})),
    (re.compile(r'vka_dlss'), 'games with DLSS stand-in', lambda k, t: 'dlss_standin' in k),
    (re.compile(r'dm/peanuts/import'), 'every game import (base + update)', lambda k, t: t.count('\nbuild\t') >= 2),
    (re.compile(r'(shader_split|dmsh_|vk_android_|dm/third_party/)'), 'every NVN game shader split/translation',
     lambda k, t: 'no nvn' not in t),
    (re.compile(r'(dm/gfx/vk_android/|dm/gfx/nvn/)'), 'every NVN game on the Vulkan replay',
     lambda k, t: 'no nvn' not in t),
]


def _git(*a: str, cwd: str | None = None, stdin: str | None = None) -> str:
    r = subprocess.run(['git', *a], cwd=cwd, capture_output=True, input=stdin and stdin.encode())
    if r.returncode:
        raise RuntimeError(r.stderr.decode('utf-8', 'replace').strip() or f'git {a[0]} failed')
    return r.stdout.decode('utf-8', 'replace')


def _blob_exists(rev: str, path: str, cwd: str | None = None) -> bool:
    return subprocess.run(['git', 'cat-file', '-e', f'{rev}:{path}'], cwd=cwd, capture_output=True).returncode == 0


def default_base(cwd: str | None = None) -> str:
    for ref in ('upstream/dev', 'origin/dev', 'dev'):
        if subprocess.run(['git', 'rev-parse', '-q', '--verify', f'{ref}^{{commit}}'], cwd=cwd, capture_output=True).returncode == 0:
            return ref
    raise RuntimeError('no upstream/dev, origin/dev or dev: fetch dev, or name the base with --base')


def parse_switches_text(text: str) -> dict[str, dict]:
    """Parse docs/env_switches.tsv (3-col or 5-col) -> {name: {class, epoch, old_default, meaning}}."""
    out: dict[str, dict] = {}
    lines = text.splitlines()
    if not lines:
        return out
    head = [c.strip() for c in lines[0].split('\t')]
    has_epoch = 'epoch' in head and 'old_default' in head
    i_ep = head.index('epoch') if has_epoch else -1
    i_od = head.index('old_default') if has_epoch else -1
    i_m = head.index('meaning') if 'meaning' in head else (4 if has_epoch else 2)
    for line in lines[1:]:
        if not line.strip():
            continue
        f = line.split('\t')
        if len(f) < 3 or not f[0].strip():
            continue
        name = f[0].strip()
        cls = f[1].strip()
        ep_raw = f[i_ep].strip() if has_epoch and i_ep < len(f) else ''
        od_raw = f[i_od].strip() if has_epoch and i_od < len(f) else ''
        meaning = f[i_m].strip() if i_m < len(f) else ''
        epoch = int(ep_raw) if ep_raw.isdigit() and int(ep_raw) > 0 else 0
        out[name] = {'class': cls, 'epoch': epoch, 'old_default': od_raw, 'meaning': meaning}
    return out


def load_switches(rev: str, cwd: str | None = None) -> dict[str, dict]:
    if not _blob_exists(rev, 'docs/env_switches.tsv', cwd=cwd):
        return {}
    return parse_switches_text(_git('show', f'{rev}:docs/env_switches.tsv', cwd=cwd))


def load_profiles(rev: str, cwd: str | None = None) -> list[dict]:
    """Load all dm/games/<id>/game.tsv at rev, release titles first."""
    rel = []
    if _blob_exists(rev, 'peanuts/release-titles.txt', cwd=cwd):
        rel = [l.strip() for l in _git('show', f'{rev}:peanuts/release-titles.txt', cwd=cwd).splitlines()
               if l.strip() and not l.startswith('#')]
    rank = {tid: i for i, tid in enumerate(rel)}
    if not _blob_exists(rev, 'dm/games', cwd=cwd):
        return []
    names = _git('ls-tree', '--name-only', rev, 'dm/games/', cwd=cwd).splitlines()
    tids = sorted(p.split('/')[-1] for p in names if re.fullmatch(r'dm/games/[0-9A-Fa-f]{16}', p))
    if not tids:
        return []
    smoke_set = set()
    smoke_req = ''.join(f'{rev}:dm/games/{t}/smoke.tsv\n' for t in tids).encode()
    smoke_out = subprocess.run(['git', 'cat-file', '--batch-check'], cwd=cwd, input=smoke_req, capture_output=True).stdout.decode('utf-8', 'replace')
    for tid, line in zip(tids, smoke_out.splitlines()):
        parts = line.split()
        if len(parts) >= 2 and parts[1] == 'blob':
            smoke_set.add(tid)

    req = ''.join(f'{rev}:dm/games/{t}/game.tsv\n' for t in tids).encode()
    raw = subprocess.run(['git', 'cat-file', '--batch'], cwd=cwd, input=req, capture_output=True).stdout
    out, pos = [], 0
    for tid in tids:
        nl = raw.find(b'\n', pos)
        if nl < 0:
            break
        hdr = raw[pos:nl].decode('utf-8', 'replace').split()
        pos = nl + 1
        if len(hdr) < 3 or hdr[1] != 'blob':
            continue
        sz = int(hdr[2])
        text = raw[pos:pos + sz].decode('utf-8', 'replace')
        pos += sz + 1
        keys, gname, baseline, holds = set(), tid, 0, []
        for l in text.splitlines():
            if not l.strip() or l.lstrip().startswith('#'):
                continue
            cols = l.split('\t')
            k = cols[0].strip()
            keys.add(k)
            if k == 'name' and len(cols) > 1 and cols[1].strip():
                gname = cols[1].strip()
            elif k == 'baseline' and len(cols) > 1 and cols[1].strip().isdigit():
                baseline = int(cols[1].strip())
            elif k == 'hold' and len(cols) > 1 and cols[1].strip():
                holds.append(cols[1].strip())
        out.append({
            'tid': tid,
            'name': gname,
            'keys': keys,
            'text_lower': '\n' + text.lower(),
            'is_release': tid in rank,
            'rank': rank.get(tid, 10**9),
            'has_smoke': tid in smoke_set,
            'baseline': baseline,
            'holds': holds,
        })
    out.sort(key=lambda r: (r['rank'], r['tid']))
    return out


def load_digest_report(path: str | None) -> dict[str, dict]:
    """Load optional local shader_digest.py JSON report -> {TID: {changed, added, removed, unchanged, total}}."""
    p = path or os.environ.get('DM_DIGEST_REPORT', '').strip()
    if not p:
        return {}
    fp = Path(p)
    if not fp.is_file():
        raise RuntimeError(f'cannot read --digests {p}: file not found')
    data = json.loads(fp.read_text(encoding='utf-8'))
    raw = data.get('games', data) if isinstance(data, dict) else {}
    return {k.upper(): v for k, v in raw.items() if isinstance(v, dict)}


def diff_gates(base_sw: dict[str, dict], head_sw: dict[str, dict]) -> tuple[list[dict], list[dict]]:
    """Return (flipped_gates, retired_gates) between base and head env_switches.tsv."""
    flipped, retired = [], []
    for name in sorted(set(base_sw) | set(head_sw)):
        b = base_sw.get(name, {})
        h = head_sw.get(name, {})
        be, he = b.get('epoch', 0), h.get('epoch', 0)
        bo, ho = b.get('old_default', ''), h.get('old_default', '')
        if he > 0 and (he != be or ho != bo):
            flipped.append({'name': name, 'epoch': he, 'old_default': ho, 'prev_epoch': be})
        elif be > 0 and he == 0:
            retired.append({'name': name, 'prev_epoch': be, 'prev_old_default': bo})
    return flipped, retired


def gate_matrix(switches: dict[str, dict], profiles: list[dict]) -> dict:
    """Compute per-gate adoption counts, retirement list, and stale holds."""
    active_gates = sorted(
        [{'name': n, 'epoch': d['epoch'], 'old_default': d['old_default']}
         for n, d in switches.items() if d.get('epoch', 0) > 0],
        key=lambda g: (g['epoch'], g['name']),
    )
    gate_by_name = {g['name']: g for g in active_gates}
    rows = []
    retire = []
    for g in active_gates:
        adopted, below, held = [], [], []
        for pr in profiles:
            if pr['baseline'] < g['epoch']:
                below.append(pr['tid'])
            elif g['name'] in pr['holds']:
                held.append(pr['tid'])
            else:
                adopted.append(pr['tid'])
        if not below and not held:
            state = 'ready to retire'
            retire.append(g['name'])
        elif adopted:
            state = 'adopting'
        else:
            state = 'default'
        rows.append({
            'name': g['name'],
            'epoch': g['epoch'],
            'old_default': g['old_default'],
            'adopted': len(adopted),
            'below': len(below),
            'held': len(held),
            'holders': held,
            'state': state,
        })
    stale_holds = []
    for pr in profiles:
        for h in pr['holds']:
            if h not in gate_by_name:
                stale_holds.append({'tid': pr['tid'], 'name': pr['name'], 'switch': h, 'reason': 'not an active gate'})
            elif pr['baseline'] < gate_by_name[h]['epoch']:
                stale_holds.append({'tid': pr['tid'], 'name': pr['name'], 'switch': h,
                                    'reason': f'redundant (baseline {pr["baseline"]} < epoch {gate_by_name[h]["epoch"]})'})
    return {
        'current_epoch': max((g['epoch'] for g in active_gates), default=0),
        'total_profiles': len(profiles),
        'gates': rows,
        'retire': retire,
        'stale_holds': stale_holds,
    }


def analyze(base: str, head: str = 'HEAD', digests_path: str | None = None, cwd: str | None = None) -> dict:
    """Compute structured PR impact report for base...head."""
    mb = _git('merge-base', base, head, cwd=cwd).strip()
    diff_lines = _git('diff', '--no-renames', '--name-status', f'{base}...{head}', cwd=cwd).splitlines()
    status = {}
    for l in diff_lines:
        if '\t' in l:
            st, p = l.split('\t', 1)
            status[p] = st
    paths = [p for p, st in status.items() if st != 'D']
    shared = sorted(p for p in paths if EVERY_GAME.match(p) and not TESTS.search(p))
    translator_touched = [p for p in shared if TRANSLATOR.search(p)]
    own_profiles = sorted({PROFILE.match(p).group(1) for p in paths if PROFILE.match(p)})

    base_sw = load_switches(mb, cwd=cwd)
    head_sw = load_switches(head, cwd=cwd)
    flipped, retired = diff_gates(base_sw, head_sw)
    all_profs = load_profiles(head, cwd=cwd)
    digests = load_digest_report(digests_path)

    categories: dict[str, list[str]] = {}
    affected: dict[str, dict] = {}
    narrowest: list[dict] | None = None
    for p in shared:
        rule = next((r for r in IMPACT_RULES if r[0].search(p)), None)
        label = rule[1] if rule else 'every game'
        categories.setdefault(label, []).append(p)
        if all_profs:
            matched = [pr for pr in all_profs if rule[2](pr['keys'], pr['text_lower'])] if rule else list(all_profs)
            if not matched:
                matched = list(all_profs)
            for pr in matched:
                affected[pr['tid']] = pr
            if narrowest is None or len(matched) < len(narrowest):
                narrowest = matched

    # Per-game sheet rows for digested games, gate-affected games, touched profiles, and shortlist
    own_set = set(own_profiles)
    game_rows = []
    for pr in all_profs:
        tid = pr['tid']
        dig = digests.get(tid)
        sh_changed = dig.get('changed') if dig is not None else None
        g_flipped = [g['name'] for g in flipped if pr['baseline'] >= g['epoch'] and g['name'] not in pr['holds']]
        g_held_bl = [g for g in flipped if pr['baseline'] < g['epoch']]
        g_held_ex = [g for g in flipped if pr['baseline'] >= g['epoch'] and g['name'] in pr['holds']]
        in_scope = tid in affected or tid in own_set or dig is not None or bool(flipped)
        if not in_scope:
            continue
        if tid in own_set:
            decision = "its PR's own device run"
        elif flipped and not g_flipped and (sh_changed is None or sh_changed == 0) and (g_held_bl or g_held_ex):
            if g_held_ex:
                decision = f'held (hold {g_held_ex[0]["name"]})'
            else:
                decision = f'held (baseline {pr["baseline"]} < epoch {g_held_bl[0]["epoch"]})'
        elif sh_changed == 0 and not g_flipped and (translator_touched and not (set(shared) - set(translator_touched))):
            decision = 'unaffected'
        elif sh_changed == 0 and not g_flipped and not shared:
            decision = 'unaffected'
        elif pr['has_smoke']:
            decision = 'run smoke, then adopt'
        else:
            decision = 'device check'
        game_rows.append({
            'tid': tid,
            'name': pr['name'],
            'is_release': pr['is_release'],
            'baseline': pr['baseline'],
            'has_smoke': pr['has_smoke'],
            'shaders_changed': sh_changed,
            'gates_flipped': g_flipped,
            'gates_held': [g['name'] for g in g_held_bl] + [g['name'] for g in g_held_ex],
            'decision': decision,
        })

    # Smoke shortlist (up to 4 games) + single suggested regression check (back-compat with pr_ready.py)
    pool = narrowest or list(affected.values())
    suggested = None
    if pool:
        suggested = (next((pr for pr in pool if pr['is_release'] and pr['tid'] not in own_set), None)
                     or next((pr for pr in pool if pr['tid'] not in own_set), None)
                     or next((pr for pr in pool if pr['is_release']), None)
                     or pool[0])

    shortlist = []
    if game_rows:
        def _rank_row(r: dict):
            needs = r['decision'] in ('run smoke, then adopt', 'device check')
            sh_hit = 1 if (r['shaders_changed'] or 0) > 0 else 0
            g_hit = 1 if r['gates_flipped'] else 0
            return (0 if needs else 1, -sh_hit, -g_hit, 0 if r['has_smoke'] else 1, 0 if r['is_release'] else 1, r['tid'])
        ranked = [r for r in sorted(game_rows, key=_rank_row) if r['decision'] in ('run smoke, then adopt', 'device check')]
        shortlist = ranked[:4]

    matrix = gate_matrix(head_sw, all_profs)
    return {
        'base': base,
        'head': head,
        'merge_base': mb[:8],
        'shared': shared,
        'translator_touched': translator_touched,
        'categories': categories,
        'own_profiles': own_profiles,
        'flipped_gates': flipped,
        'retired_gates': retired,
        'affected_count': len(affected),
        'affected_release': sum(1 for pr in affected.values() if pr['is_release']),
        'affected_source': sum(1 for pr in affected.values() if not pr['is_release']),
        'affected_smoke': sum(1 for pr in affected.values() if pr['has_smoke']),
        'total_profiles': len(all_profs),
        'digests_count': len(digests),
        'digests_changed_games': sum(1 for v in digests.values() if v.get('changed', 0) > 0),
        'suggested': {'tid': suggested['tid'], 'name': suggested['name']} if suggested else None,
        'shortlist': shortlist,
        'game_rows': game_rows,
        'gate_matrix': matrix,
    }


def format_pr_ready_lines(data: dict) -> list[str]:
    """Render the non-blocking impact analysis lines for pr_ready.py."""
    shared = data['shared']
    flipped = data['flipped_gates']
    retired = data['retired_gates']
    stale = data['gate_matrix']['stale_holds']
    if not shared and not flipped and not retired and not data['digests_count'] and not stale:
        return []
    lines: list[str] = []
    if shared:
        areas = list(data['categories'].keys())
        lines.append(
            f'touched shared code ({len(shared)} file(s)): '
            f'{", ".join(shared[:5])}{", ..." if len(shared) > 5 else ""} ({"; ".join(areas)})'
        )
    if flipped:
        desc = ', '.join(f'{g["name"]} (epoch {g["epoch"]}, old_default={g["old_default"]})' for g in flipped)
        lines.append(f'default flips: {len(flipped)} gate(s): {desc}')
    if retired:
        lines.append(f'retired gates: {len(retired)}: {", ".join(g["name"] for g in retired)}')
    if data['digests_count']:
        lines.append(f'translator digest: {data["digests_changed_games"]}/{data["digests_count"]} local game(s) changed')
    elif data['translator_touched']:
        lines.append('translator digest: not run locally (run peanuts/scripts/shader_digest.py and pass --digests <json>)')
    if data['total_profiles']:
        if shared:
            lines.append(
                f'affected profiles: {data["affected_release"]} release, {data["affected_source"]} source-built '
                f'({data["affected_count"]} total), {data["affected_smoke"]} with smoke.tsv'
            )
        if data['shortlist']:
            items = []
            for r in data['shortlist']:
                parts = [r['tid']]
                if r['has_smoke']:
                    parts.append('smoke')
                if r['shaders_changed'] is not None:
                    parts.append(f'{r["shaders_changed"]} shaders')
                items.append(f'{r["name"]} ({", ".join(parts)})')
            lines.append(f'smoke shortlist ({len(items)}): {", ".join(items)}')
        if data['suggested']:
            lines.append(f'suggested regression check (1 game): {data["suggested"]["name"]} ({data["suggested"]["tid"]})')
    elif shared:
        lines.append('suggested regression check (1 game): pick 1 unaffected release game that exercises the changed path')

    # Compact per-game preview when digests or gate flips are present
    preview = [r for r in data['game_rows'] if r['shaders_changed'] is not None or r['gates_flipped'] or r['gates_held']]
    if preview:
        lines.append('per-game impact (sample / digested):')
        for r in preview[:10]:
            sh = str(r['shaders_changed']) if r['shaders_changed'] is not None else '-'
            gf = ', '.join(r['gates_flipped']) if r['gates_flipped'] else f'none (baseline {r["baseline"]})'
            sm = 'yes' if r['has_smoke'] else 'no'
            lines.append(f'  {r["name"]} ({r["tid"]}): shaders={sh}, gates={gf}, smoke={sm} -> {r["decision"]}')
        if len(preview) > 10:
            lines.append(f'  ... ({len(preview) - 10} more; run peanuts/scripts/pr_impact.py for the full table)')

    gm = data['gate_matrix']
    if gm['gates'] and (flipped or retired or shared):
        lines.append(f'active gates: {len(gm["gates"])} (current epoch {gm["current_epoch"]}, ready to retire: {len(gm["retire"])})')
        if gm['retire']:
            lines.append(f'retirement list: {", ".join(gm["retire"])}')
    if stale:
        lines.append(f'stale holds ({len(stale)}): ' + ', '.join(f'{s["tid"]} {s["switch"]} ({s["reason"]})' for s in stale[:5]))
    if shared:
        lines.append(
            'follow your changes through that game (or another affected release game you have on hand) and post the regression findings in the PR'
            ' (code path exercised, what you ran, and whether anything changed)'
        )
    return lines


def format_gate_matrix(matrix: dict) -> str:
    lines = [f'gates (current epoch {matrix["current_epoch"]}, {matrix["total_profiles"]} profiles):']
    if not matrix['gates']:
        lines.append('  none')
    else:
        lines.append('  switch\tepoch\told_default\tadopted\tbelow\theld\tstate')
        for g in matrix['gates']:
            lines.append(f'  {g["name"]}\t{g["epoch"]}\t{g["old_default"]}\t{g["adopted"]}\t{g["below"]}\t{g["held"]}\t{g["state"]}')
    if matrix['retire']:
        lines.append('ready to retire: ' + ', '.join(matrix['retire']))
    holders = [g for g in matrix['gates'] if g['holders']]
    if holders:
        lines.append('held by profiles:')
        for g in holders:
            lines.append(f'  {g["name"]}: {", ".join(g["holders"])}')
    if matrix['stale_holds']:
        lines.append('stale holds:')
        for s in matrix['stale_holds']:
            lines.append(f'  {s["tid"]} ({s["name"]}): {s["switch"]} - {s["reason"]}')
    return '\n'.join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog='pr_impact.py', description='PR impact report and baseline/gate matrix')
    ap.add_argument('--base', help='base branch (default: upstream/dev, origin/dev, or dev)')
    ap.add_argument('--digests', help='JSON report from peanuts/scripts/shader_digest.py compare --json')
    ap.add_argument('--gates', action='store_true', help='print the gate-by-game adoption matrix and retirement list')
    ap.add_argument('--json', action='store_true', help='emit machine-readable JSON')
    ap.add_argument('head', nargs='?', default='HEAD')
    args = ap.parse_args(argv)
    try:
        if args.gates:
            sw = load_switches(args.head)
            profs = load_profiles(args.head)
            gm = gate_matrix(sw, profs)
            if args.json:
                print(json.dumps(gm, indent=2, sort_keys=True))
            else:
                print(format_gate_matrix(gm))
            return 0
        base = args.base or default_base()
        data = analyze(base, args.head, digests_path=args.digests)
        if args.json:
            print(json.dumps(data, indent=2, sort_keys=True))
            return 0
        lines = format_pr_ready_lines(data)
        if lines:
            print(f'pr_impact: {args.head} against {base} (merge-base {data["merge_base"]})')
            for l in lines:
                print('  ' + l)
        else:
            print(f'pr_impact: no shared code, gate changes, or shader digests ({args.head} against {base})')
        return 0
    except RuntimeError as e:
        print(f'pr_impact: {e}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
