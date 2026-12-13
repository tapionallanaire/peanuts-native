#!/usr/bin/env python3
"""PEANUTS: can this change move a released game onto behaviour nobody checked it with? (CI: .github/workflows/default-gates.yml; also by hand)
It answers that question only, so a failure never means paperwork. It fails when, between the merge-base and the head:
  default  a switch's default moves, or a new switch is on by default, without a default gate (peanuts-docs/development/development.md, "Default gates")
  gate     a default gate goes away while games still keep its old default
  row      a release game loses a row that repairs something for it: an `option` or `recommend`, or a key the ledger (dm/tools/docs_patches.py
           SWITCH_BINDING) marks `goal: host`
Two things settle a finding: a default gate (an epoch in the switch's row), or, where a gate cannot help, a verdict by one of REVIEWERS who is not the
pull request's author, as a line in an approving review that names the item:
  Verdict: shared DM_VK_EXAMPLE. Reason: ...     every game may take it
  Verdict: temporary tex_flush_upload. Reason: ... Exit: ...     the game keeps it until the exit condition; the finding stands
  Verdict: title tex_flush_upload. Reason: ...     the game keeps it for good; the finding stands
Not seen: shared code that changes with no switch (a note says so), a default set by anything but a VKA_ENV call or the switch table's "default <n>", a
recommend row that keeps its setting and matches other phones.
  default_gates.py [--base origin/dev] [<head>]   [--author <login> --reviews <file>: GitHub's reviews of the pull request, as JSON]
Exit 0 when nothing is open, 1 when something is, 2 on a usage or git error."""
import argparse
import ast
import json
import re
import subprocess
import sys

REVIEWERS = ('igawa6', 'davdxpx', 'tapionallanaire')
TABLE = 'peanuts-docs/reference/env_switches.tsv'
LEDGER = 'dm/tools/docs_patches.py'
RELEASE = 'peanuts/release-titles.txt'
RUNTIME = ('dm/host', 'dm/gfx/nvn', 'dm/gfx/vk_android')
NUMBER = re.compile(r'-?[0-9]+(\.[0-9]+)?')
READ = re.compile(r'VKA_ENVF?\(\s*"(DM_\w+)"\s*,\s*((?:[^()]|\([^()]*\))*)\)')

COMMENT = re.compile(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|//[^\n]*|/\*.*?\*/', re.S)   # a string too, so that one with /* in it opens no comment


def git(*a, ok=(0,)):
    r = subprocess.run(['git', *a], capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode not in ok:
        print(f'git {" ".join(a[:3])}: {r.stderr.strip()}', file=sys.stderr)
        sys.exit(2)
    return r.stdout


def blob(ref, path):
    """the file's text at ref, '' when it is not there"""
    return git('show', f'{ref}:{path}') if git('ls-tree', ref, '--', path) else ''


def defaults(ref):
    """{switch: the defaults its VKA_ENV reads name}"""
    out = {}
    for p in git('grep', '-lE', r'VKA_ENVF?\(', ref, '--', *RUNTIME, ':(exclude)*/tests/*', ok=(0, 1)).splitlines():
        text = COMMENT.sub(lambda m: m[0] if m[0][0] in '"\'' else ' ', git('show', p))   # p is <ref>:<path>
        for n, d in READ.findall(text): out.setdefault(n, set()).add(' '.join(d.split()))
    return out


def table(ref):
    """{switch: (the default its meaning states or '', its epoch or '')}, and the names of another class (a log or a probe changes no game)"""
    out, other = {}, set()
    for l in blob(ref, TABLE).splitlines()[1:]:
        f = l.split('\t')
        if len(f) < 3: continue
        if f[1] != 'switch':
            other.add(f[0])
            continue
        m = re.search(r'\bdefault `?(-?[0-9]+(?:\.[0-9]+)?)', f[2])
        out[f[0]] = (m[1] if m else '', f[3].strip() if len(f) > 3 else '')
    return out, other


def one_number(d):
    return len(d) == 1 and NUMBER.fullmatch(next(iter(d))) is not None


def show(d):
    return ' / '.join(sorted(d)) if d else 'none'


def switch_findings(base, head):
    """[(item names, text)] for the switches whose default reaches released games without a default gate"""
    out = []
    old, new, (told, wasother), (tnew, other) = defaults(base), defaults(head), table(base), table(head)
    for n in sorted((set(new) | set(tnew) | {n for n, t in told.items() if t[1]}) - (other - set(told))):   # a switch relabelled as a log is still looked at
        was, now = told.get(n, ('', '')), tnew.get(n, ('', ''))
        if was[1] and not now[1]:
            out.append(((n,), f'gate: {n}: its default gate (epoch {was[1]}) goes away, so every game with a baseline below {was[1]} takes the new default now'))
            continue
        if now[1] and now[1] != was[1]: continue   # gated by this change
        a, b = old.get(n, set()), new.get(n, set())
        if n not in old and n not in told and n not in wasother:
            b = b | {now[0]} - {''}   # a switch read by anything but VKA_ENV has its default in the table only
            if any(float(x) != 0 if NUMBER.fullmatch(x) else not re.fullmatch(r'DM_GAME_\w+', x) for x in b):   # DM_GAME_*: a profile key, so a game asks for it
                out.append(((n,), f'default: {n}: a new switch, on by default ({show(b)}): make 0 the default, or give it a default gate'))
        elif a and b and a != b or was[0] and now[0] and was[0] != now[0]:
            x, y = (show(a), show(b)) if a and b and a != b else (was[0], now[0])
            how = 'give it a default gate (epoch, old_default, retire_by)' if one_number(a) and one_number(b) else \
                  'a default gate needs one number read through VKA_ENV before and after; without that it needs a verdict'
            out.append(((n,), f'default: {n}: {x} becomes {y} for every game: {how}'))
    return out


def repair_keys(ref):
    """the game.tsv keys SWITCH_BINDING marks goal: host, read from the source and not imported (the ref is not checked out)"""
    keys = set()
    for n in ast.walk(ast.parse(blob(ref, LEDGER) or '')):
        if isinstance(n, ast.Assign) and any(getattr(t, 'id', '') == 'SWITCH_BINDING' for t in n.targets):
            for t in getattr(n.value, 'elts', []):
                if not (isinstance(t, ast.Tuple) and len(t.elts) == 3 and isinstance(t.elts[0], ast.Constant) and isinstance(t.elts[2], ast.Dict)): continue
                d = {k.value: getattr(v, 'value', None) for k, v in zip(t.elts[2].keys, t.elts[2].values) if isinstance(k, ast.Constant)}
                if d.get('goal') == 'host': keys.add(t.elts[0].value)
    return keys


def rows(text, keys):
    """{(key, what identifies the row)}: an option by the switch it names, so rewording one is no loss; a recommend by each setting and value it recommends
    (option.DM_X=on as DM_X=on, pso_async=off, driver=18), whatever phones it matches; any other key by its values"""
    out = set()
    for l in text.splitlines():
        f = [x.strip() for x in l.split('\t')]
        if f[0] == 'option' and len(f) > 1: out.add(('option', f[1]))
        elif f[0] == 'recommend': out |= {('recommend', s.removeprefix('option.')) for c in f[2:] for s in c.split() if '=' in s}
        elif f[0] in keys: out.add((f[0], ' '.join(f[1:])))
    return out


def row_findings(base, head):
    """[(item names, text)] for the release games that lose a repair row; one finding per row, with every game that loses it"""
    release = set(re.findall(r'(?m)^([0-9A-F]{16})\b', blob(base, RELEASE)))
    keys, lost = repair_keys(base), {}
    for p in git('diff', '--name-only', '--no-renames', f'{base}...{head}', '--', 'dm/games').splitlines():
        m = re.fullmatch(r'dm/games/([0-9A-F]{16})/game\.tsv', p)
        if not m or m[1] not in release: continue
        for r in rows(blob(base, p), keys) - rows(blob(head, p), keys): lost.setdefault(r, []).append(m[1])
    out = []
    for (key, what), games in sorted(lost.items()):
        name = what.split('=')[0] if key in ('option', 'recommend') else key
        out.append(((name,), f'row: {key} {what}: {len(games)} release game{"s" if len(games) > 1 else ""} lose{"" if len(games) > 1 else "s"} it'
                             f' ({", ".join(games)}): keep the row until each game has its own run without it, or get a verdict'))
    return out


def verdicts(reviews, author):
    """{item: (verdict, login)}: the newest review of each of REVIEWERS but the author, when it approves. Where two differ on an item, the one that keeps the
    game where it is counts. A verdict names its item and not a commit, so it holds after a rebase"""
    newest = {}
    for r in reviews:   # GitHub lists them oldest first; a comment changes no approval
        who = ((r.get('user') or {}).get('login') or '').lower()
        if who in REVIEWERS and who != author.lower() and r.get('state') != 'COMMENTED': newest[who] = r
    out = {}
    for who, r in newest.items():
        if r.get('state') != 'APPROVED': continue
        for v, items in re.findall(r'(?mi)^\W*Verdict:\W*(shared|title|temporary)\s+([^.;:\r\n]+)', r.get('body') or ''):
            for i in re.findall(r'\w+', items):
                if out.get(i, ('shared',))[0] == 'shared': out[i] = (v.lower(), who)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default='origin/dev')
    ap.add_argument('--author', default='')
    ap.add_argument('--reviews')
    ap.add_argument('head', nargs='?', default='HEAD')
    a = ap.parse_args()
    base = git('merge-base', a.base, a.head).strip()
    said = {}
    if a.reviews:
        if not a.author: ap.error('--reviews needs --author')
        with open(a.reviews, encoding='utf-8') as f: said = verdicts(json.load(f), a.author)
    left = 0
    for names, text in switch_findings(base, a.head) + row_findings(base, a.head):
        v = next((said[n] for n in names if n in said), None)
        if v and v[0] == 'shared':
            print(f'ok    {text}\n      verdict by {v[1]}: shared')
            continue
        left += 1
        print(f'OPEN  {text}' + (f'\n      verdict by {v[1]}: {v[0]}, so the game keeps it' if v else ''))
    if not left and git('diff', '--name-only', f'{base}...{a.head}', '--', *RUNTIME, ':(exclude)*/tests/*').strip():
        print('note: shared runtime code changes. This check sees defaults and rows only: say in the pull request whether any game behaves differently.')
    if left:
        others = [r for r in REVIEWERS if r != a.author.lower()]
        print(f'\n{left} open: each would move a released game onto behaviour it was not checked with. For a verdict ask {" or ".join(others)}: an approving review'
              ' with the line\n  Verdict: shared <item>. Reason: ...\nand then re-run this check')
        sys.exit(1)
    print('default gates: nothing open')


if __name__ == '__main__':
    main()
