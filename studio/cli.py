"""Rows, previews and messages of the local studio page, for Claude. Works whether or not the page is open.

  tools/page todo                                   new clips and sent commands that wait for work
  tools/page show [projects/ID]                     rows (without the long preview data)
  tools/page update projects/ID state=working stage=2 note="..."
  tools/page update commands/ID st=done reply="..."
  tools/page version ID VIDEO --plan PLAN.json --v v1   put a rendered version on the page, for review
  tools/page inbox                                  messages from the page that were not read yet
  tools/page listen                                 the same, and keeps printing new ones as they come
"""
import argparse, json, os, sys, time

import core

P = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
S = P.add_subparsers(dest='c', required=True)
S.add_parser('todo'); S.add_parser('inbox'); S.add_parser('listen')
s = S.add_parser('show'); s.add_argument('path', nargs='?')
s = S.add_parser('update'); s.add_argument('path'); s.add_argument('fields', nargs='+')
s = S.add_parser('version'); s.add_argument('id'); s.add_argument('video'); s.add_argument('--plan', required=True); s.add_argument('--v', required=True); s.add_argument('--note')
a = P.parse_args()
core.setup()
out = lambda x: print(json.dumps(x, ensure_ascii=False, indent=1), flush=True)


def brief(p):
    m = p.get('meta') or {}
    return {**p, 'meta': {k: (f'{len(v)} items' if isinstance(v, list) else v) for k, v in m.items()}} if 'meta' in p else p


d = core.read()
if a.c == 'todo':
    out({'clips': {i: brief(p) for i, p in d['projects'].items() if p.get('state') in ('queued', 'blocked')},
         'commands': {i: c for i, c in d['commands'].items() if c.get('st') in ('sent', 'working')}})
elif a.c == 'show':
    if a.path:
        kind, i = core.split(a.path)
        if i not in d[kind]:
            sys.exit(f'no such row: {a.path}')
        out(brief(d[kind][i]))
    else:
        out({k: {i: brief(r) for i, r in rows.items()} for k, rows in d.items()})
elif a.c == 'update':
    new = {}
    for f in a.fields:
        k, eq, v = f.partition('=')
        if not eq:
            sys.exit(f'write key=value: {f}')
        try:
            new[k] = json.loads(v) if k in ('stage', 'ord', 'ready', 'a', 'b') else v
        except ValueError:
            sys.exit(f'{k} must be a number or true/false')
    if a.path.startswith('projects/'):
        new['upd'] = core.now()
    try:
        core.write('update', a.path, new)
    except (KeyError, ValueError) as e:
        sys.exit(f'no such row: {e}')
    print('ok')
elif a.c == 'version':
    if a.id not in d['projects']:
        sys.exit(f'no such clip: {a.id}')
    info = os.path.join(os.path.dirname(os.path.abspath(a.plan)), 'info.json')
    info = json.load(open(info, encoding='utf-8')) if os.path.exists(info) else {}
    core.attach(a.id, a.video, core.in_version(a.plan, info), plan=open(a.plan, encoding='utf-8').read(), v=a.v, file=os.path.abspath(a.video),
                stage=4, state='review', note=a.note or 'شوف النسخة واكتب ملاحظاتك.')
elif a.c == 'inbox':
    for m in core.unread():
        print(json.dumps(m, ensure_ascii=False))
else:
    me = str(os.getpid())
    open(core.EAR, 'w').write(me)
    while open(core.EAR).read() == me:  # a newer listener takes over, so two never share the messages
        os.utime(core.EAR)  # the page shows that Claude is listening
        for m in core.unread():
            print(json.dumps(m, ensure_ascii=False), flush=True)
        time.sleep(1)
    print('another listener took over')
