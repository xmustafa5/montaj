"""Data of the local studio: rows in one JSON file, previews beside it, clips in clips/.

The server and tools/page both go through this module, so both may write at any time.
"""
import contextlib, fcntl, json, os, re, secrets, shutil, sys, time
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get('STUDIO_DATA') or os.path.join(ROOT, 'studio', 'data')
CLIPS = os.environ.get('STUDIO_CLIPS') or os.path.join(ROOT, 'clips')
PACK = os.path.join(ROOT, 'skills', 'montaj')
DB, BLOBS, INCOMING, INBOX, POS, EAR = (os.path.join(DATA, x) for x in ('db.json', 'blobs', 'incoming', 'inbox.jsonl', 'inbox.pos', 'listening'))
KINDS = ('projects', 'commands', 'skills')

sys.path.insert(0, os.path.join(PACK, 'scripts'))
import studio  # noqa: E402  the package's own script

studio.MAX = 4 << 30  # the 30 MB preview limit was for uploads; here the file stays on this disk


def now():
    return int(time.time() * 1000)


def setup():
    for d in (BLOBS, INCOMING, CLIPS):
        os.makedirs(d, exist_ok=True)
    if not os.path.exists(DB):
        first = json.load(open(os.path.join(PACK, 'assets', 'first-rows.json'), encoding='utf-8'))
        with edit() as d:
            for path, row in first.items():
                kind, i = path.split('/')
                d[kind][i] = row


def read():
    try:
        d = json.load(open(DB, encoding='utf-8'))
    except FileNotFoundError:
        d = {}
    return {k: d.get(k, {}) for k in KINDS}


def version():
    try:
        s = os.stat(DB)
        return f'{s.st_mtime_ns}-{s.st_ino}'
    except FileNotFoundError:
        return '0'


@contextlib.contextmanager
def edit():
    """Read, change, write as one step, also between processes."""
    with open(DB + '.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        d = read()
        yield d
        tmp = DB + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False)
            f.flush(); os.fsync(f.fileno())
        os.replace(tmp, DB)


def split(path):
    m = re.fullmatch(r'(projects|commands|skills)/([A-Za-z0-9_-]{1,64})', str(path))
    if not m:
        raise ValueError(f'bad path: {path}')
    return m.groups()


def write(op, path, data=None):
    kind, i = split(path)
    if op != 'delete' and not isinstance(data, dict):
        raise ValueError('data must be an object')
    with edit() as d:
        if op == 'delete':
            d[kind].pop(i, None)
        elif op == 'set':
            d[kind][i] = data
        elif op == 'update':
            if i not in d[kind]:
                raise KeyError(path)
            d[kind][i].update(data)
        else:
            raise ValueError(f'bad op: {op}')


# ---------------------------------------------------------------- previews
def blob(i):
    if not re.fullmatch(r'[a-f0-9]{24}\.(mp4|jpg)', str(i)):
        return None
    f = os.path.join(BLOBS, i)
    return f if os.path.isfile(f) else None


def sweep(age=3600):
    """Remove previews that no clip uses. Fresh ones stay: a page may still be playing one."""
    used = {x for p in read()['projects'].values() for x in (p.get('video'), p.get('strip'))}
    for i in os.listdir(BLOBS):
        f = os.path.join(BLOBS, i)
        if blob(i) and i not in used and time.time() - os.path.getmtime(f) > age:
            os.remove(f)


def attach(project, video, info=None, **fields):
    """Make the preview of a video and put it on the clip's row."""
    kind, i = split('projects/' + project)
    if i not in read()[kind]:
        raise KeyError(project)
    out = os.path.join(DATA, 'work-' + secrets.token_hex(6))
    try:
        studio.prepare(SimpleNamespace(video=video, out=out, info=None))
        meta = json.load(open(os.path.join(out, 'meta.json'), encoding='utf-8'))
        meta.update({k: v for k, v in (info or {}).items() if k in ('words', 'scenes')})
        ids = {}
        for key, name, ext in (('video', 'proxy.mp4', 'mp4'), ('strip', 'strip.jpg', 'jpg')):
            ids[key] = f'{secrets.token_hex(12)}.{ext}'
            shutil.move(os.path.join(out, name), os.path.join(BLOBS, ids[key]))
    finally:
        shutil.rmtree(out, ignore_errors=True)
    for before in (read()[kind].get(i, {}).get(k) for k in ids):
        if blob(before):
            os.utime(blob(before))  # its hour starts now
    write('update', 'projects/' + i, {**ids, 'meta': meta, 'upd': now(), **fields})
    sweep()
    return meta


def in_version(plan, info):
    """Words and scenes of the original, at their times in the version that this plan makes."""
    pl = studio.Plan(plan)
    words = []
    for w in info.get('words', []):
        a, b = w['t'], max(w.get('e', 0), w['t'] + .05)
        heard = [(max(a, x), min(b, y)) for x, y, _, _ in pl.seg if min(b, y) > max(a, x)]
        # a word may be marked as starting early, inside a cut, and still be heard after it
        if sum(y - x for x, y in heard) >= min(.12, (b - a) / 2):
            words.append({**w, 't': round(pl.out(heard[0][0]), 2), 'e': round(pl.out(heard[-1][1]), 2)})
    scenes = [{**s, 'a': round(pl.out(s['a']), 2), 'b': round(pl.out(s['b']), 2)} for s in info.get('scenes', [])]
    return {'words': words, 'scenes': [s for s in scenes if s['b'] - s['a'] > .1]}


def folder(name, fallback):
    """A new folder in clips/ for this clip."""
    base = re.sub(r'\W+', '-', name).strip('-')[:60] or fallback
    for n in range(1, 1000):
        d = os.path.join(CLIPS, base if n == 1 else f'{base}-{n}')
        try:
            os.makedirs(d)
            return d
        except FileExistsError:
            continue
    raise OSError('no free folder name')


# ---------------------------------------------------------------- messages to Claude
def tell(text):
    with open(INBOX, 'a', encoding='utf-8') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(json.dumps({'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'text': text}, ensure_ascii=False) + '\n')


def unread():
    """Messages nobody has taken yet. Each is given out once."""
    with open(POS + '.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            at = int(open(POS).read() or 0)
        except FileNotFoundError:
            at = 0
        try:
            with open(INBOX, 'rb') as f:
                f.seek(at)
                raw = f.read()
        except FileNotFoundError:
            return []
        raw = raw[:raw.rfind(b'\n') + 1]
        if raw:
            with open(POS, 'w') as f:
                f.write(str(at + len(raw)))
        return [json.loads(x) for x in raw.decode().splitlines()]


def listening():
    try:
        return time.time() - os.stat(EAR).st_mtime < 8
    except FileNotFoundError:
        return False
