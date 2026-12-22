#!/usr/bin/env python3
"""Runs what request.json asks for, inside a checkout of the code. Lines that start with `PROBE|` are the result.

request.json: {"name", "sha", "group", "suites": [[cargo args]], "checks": [[cargo args]],
               "test": [cargo args], "breaks": [{"name", "file", "old", "new", "expect": [...]} or {"name", "edits": [...], "expect"}]}
"""
import json, os, re, subprocess, sys, time

REQ = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'request.json'), encoding='utf-8'))


def cargo(args):
    t = time.time()
    r = subprocess.run(['cargo', *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
    out = r.stdout
    failed = sorted(set(re.findall(r'^test (\S+) \.\.\. FAILED', out, re.M)))
    # The totals of each test binary: a line of a single test can be broken up by other output.
    totals = re.findall(r'test result: \w+\. (\d+) passed; (\d+) failed; (\d+) ignored', out)
    passed, ignored = sum(int(t[0]) for t in totals), sum(int(t[2]) for t in totals)
    return r.returncode, out, failed, passed, ignored, round(time.time() - t)


def errors(out, most=60):
    """The compiler's errors and the panics, without the noise."""
    keep, lines = [], out.splitlines()
    for i, l in enumerate(lines):
        if l.startswith('error') or 'panicked at' in l or l.startswith('Diff in'):
            keep += lines[i:i + 9]
        if len(keep) > most:
            break
    return keep[:most] or lines[-25:]


def main():
    mode = sys.argv[1]
    if mode == 'outputs':
        print(f"sha={REQ['sha']}")
        print(f"group={REQ['group']}")
        return 0
    bad = 0
    if mode in ('test', 'lint'):
        for args in REQ['suites'] if mode == 'test' else REQ['checks']:
            code, out, failed, passed, ignored, secs = cargo(args)
            print(f"PROBE|{'suite' if mode == 'test' else 'check'}|{' '.join(args)}|exit {code}|passed {passed}|failed {len(failed)}|ignored {ignored}|{secs}s", flush=True)
            for f in failed:
                print(f'PROBE|failed|{f}')
            if code:
                bad = 1
                for l in errors(out):
                    print(f'PROBE|err|{l}')
        return bad
    for b in REQ.get('breaks', []):
        kept, note = {}, None
        try:
            for e in b.get('edits') or [b]:
                s = open(e['file'], encoding='utf-8').read()
                kept.setdefault(e['file'], s)
                n = s.count(e['old'])
                if n != 1:
                    note = f"{n} matches of `old` in {e['file']}"
                    break
                open(e['file'], 'w', encoding='utf-8').write(s.replace(e['old'], e['new']))
            if note:
                bad = 1
                print(f"PROBE|break|{b['name']}|NOT APPLIED|{note}", flush=True)
                continue
            code, out, failed, passed, _, secs = cargo(b.get('test') or REQ['test'])
            compiled = 'could not compile' not in out
            missing = [x for x in b.get('expect', []) if not any(f.endswith(x) for f in failed)]
            ok = compiled and failed and not missing
            bad |= not ok
            verdict = 'NOTICED' if ok else ('DOES NOT COMPILE' if not compiled else 'NOT NOTICED')
            print(f"PROBE|break|{b['name']}|{verdict}|failed: {', '.join(failed) or '-'}|passed {passed}|{secs}s" + (f'|not failing: {missing}' if missing else ''), flush=True)
            for l in (errors(out, 24) if compiled else errors(out)):
                print(f'PROBE|out|{l}')
        finally:
            for p, s in kept.items():
                open(p, 'w', encoding='utf-8').write(s)
    return bad


sys.exit(main())
