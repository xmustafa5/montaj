"""The studio page on this computer: http://localhost:4310. Start it with ./start"""
import argparse, json, os, re, secrets, shutil, subprocess, sys, tempfile, threading, traceback, urllib.request, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import core

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = {'/': ('index.html', 'text/html; charset=utf-8'), '/shim.js': ('shim.js', 'text/javascript; charset=utf-8')}
CLAUDE = shutil.which('claude') or shutil.which('claude', path=os.path.expanduser('~/.local/bin'))
ONE = threading.Semaphore(1)  # one clip is prepared at a time, so the computer stays usable


class Say(Exception):
    """A problem the person can read on the page."""


def look(path):
    try:
        return core.studio.probe(path)
    except (SystemExit, Exception):
        raise Say('هذا الملف مو فيديو أكدر أفتحه.')


# ---------------------------------------------------------------- a new clip
def start(b):
    i, name = str(b.get('id', '')), str(b.get('name', '')).strip()[:80]
    core.split('projects/' + i)
    up, src = str(b.get('upload') or ''), str(b.get('src') or '').strip().strip('"\'')
    if up:
        if not re.fullmatch(r'[a-f0-9]{24}', up) or not os.path.isdir(os.path.join(core.INCOMING, up)):
            raise Say('الملف ما موجود، اختاره مرة ثانية.')
        d = core.folder(name, i)
        f = os.listdir(os.path.join(core.INCOMING, up))[0]
        src = os.path.join(d, 'original' + os.path.splitext(f)[1])
        shutil.move(os.path.join(core.INCOMING, up, f), src)
        os.rmdir(os.path.join(core.INCOMING, up))
    else:
        src = os.path.abspath(os.path.expanduser(src))
        if not os.path.isfile(src):
            raise Say('ما لكيت ملف بهذا المسار. اكتب المسار الكامل أو اختار الملف.')
        look(src)
        d = core.folder(name, i)
    style, ask = str(b.get('style', '')), str(b.get('ask', '')).strip()[:1500]
    core.write('set', 'projects/' + i, {'name': name or os.path.basename(d), 'src': src, 'dir': d, 'style': style, 'ask': ask, 'stage': 0, 'state': 'working',
                                        'note': 'الحاسبة تجهز المعاينة.', 'v': 'الخام', 'upd': core.now(), 'ord': core.now()})
    threading.Thread(target=ready, args=(i, name, src, d, style, ask), daemon=True).start()


def ready(i, name, src, d, style, ask):
    """Preview, then the words, then the message to Claude."""
    row = lambda **f: core.write('update', 'projects/' + i, {**f, 'upd': core.now()})
    try:
        with ONE:
            core.attach(i, src, note='الحاسبة تفرّغ الكلام.')
            info = os.path.join(d, 'info.json')
            p = subprocess.run([os.path.join(core.ROOT, 'tools', 'transcribe'), src, info, '--lang', 'auto'], capture_output=True, text=True)
            words = []
            if p.returncode == 0:
                words = json.load(open(info, encoding='utf-8'))['words']
                meta = core.read()['projects'][i]['meta']
                row(meta={**meta, 'words': words})
            said = p.stdout.strip() if words else 'ماكو كلام: ' + (p.stderr.strip().splitlines() or ['ما انسمع كلام'])[0]
        row(state='queued', note='جاهز، وينتظر كلود يبدأ المونتاج.')
        core.tell(f'مونتاج جديد من الاستوديو\nالمقطع: {name} ({i})\nالأصلي: {src}\nالمجلد: {d}\nالكلام: {said}\nالمهارة: {style}\nالمطلوب: {ask or "ماكو ملاحظات"}')
    except KeyError:
        pass  # the clip was removed from the page meanwhile
    except (Exception, SystemExit) as e:
        traceback.print_exc()
        with_note = str(e).strip().splitlines()[-1:] or ['خطأ']
        try:
            row(state='blocked', note='ما كدرت أجهز المقطع: ' + with_note[0][:200])
        except KeyError:
            return
        core.tell(f'المقطع {name} ({i}) ما تجهز: {e}')


# ---------------------------------------------------------------- suggestions
def suggest(prompt):
    if not CLAUDE:
        raise Say('كلود مو منصّب على هاي الحاسبة.')
    env = {k: v for k, v in os.environ.items() if not k.startswith('CLAUDE')}
    with tempfile.TemporaryDirectory() as tmp:  # no tools, no project files: text in, text out
        p = subprocess.run([CLAUDE, '-p', '--model', 'sonnet', '--safe-mode', '--strict-mcp-config', '--no-session-persistence', '--tools', ''],
                           input=prompt, capture_output=True, text=True, timeout=120, cwd=tmp, env=env)
    m = re.search(r'\{.*\}', p.stdout, re.S)
    if p.returncode or not m:
        print('suggest failed:', p.returncode, p.stdout[-500:], p.stderr[-500:], file=sys.stderr)
        raise Say('ما طلع اقتراح.')
    return json.loads(m.group())


class Page(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    timeout = 60

    def log_message(self, *a):
        pass

    def send(self, code, body=b'', kind='application/json; charset=utf-8', **head):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        if code != 204:
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        for k, v in head.items():
            self.send_header(k.replace('_', '-'), v)
        self.end_headers()
        if code != 204:
            self.wfile.write(body)

    def mine(self):
        """Only this computer's own page: other websites cannot read or change anything here."""
        port = self.server.server_port
        ok = self.headers.get('Host') in (f'localhost:{port}', f'127.0.0.1:{port}')
        if self.command == 'POST':
            ok = ok and self.headers.get('X-Studio') == '1' and self.headers.get('Origin') in (None, f'http://localhost:{port}', f'http://127.0.0.1:{port}')
        if not ok:
            self.close_connection = True
            self.send(403, {'error': 'refused'})
        return ok

    def do_GET(self):
        if not self.mine():
            return
        u = urlsplit(self.path)
        if u.path in FILES:
            name, kind = FILES[u.path]
            self.send(200, open(os.path.join(HERE, name), 'rb').read(), kind)
        elif u.path == '/api/db':
            v = core.version()
            self.send(204) if parse_qs(u.query).get('v') == [v] else self.send(200, {'v': v, 'db': core.read()})
        elif u.path == '/api/status':
            self.send(200, {'studio': core.ROOT, 'sample': bool(CLAUDE), 'listening': core.listening()})
        elif u.path.startswith('/_blob/'):
            self.media(core.blob(u.path[7:]))
        else:
            self.send(404, {'error': 'not found'})

    def media(self, f):
        if not f:
            return self.send(404, {'error': 'not found'})
        size = os.path.getsize(f)
        a, b, code = 0, size - 1, 200
        m = re.fullmatch(r'bytes=(\d*)-(\d*)', self.headers.get('Range') or '')
        if m and any(m.groups()):
            a, b = (int(m[1]), min(int(m[2] or b), b)) if m[1] else (max(0, size - int(m[2])), b)
            code = 206
            if a > b:
                return self.send(416, b'', Content_Range=f'bytes */{size}')
        self.send_response(code)
        self.send_header('Content-Type', 'video/mp4' if f.endswith('.mp4') else 'image/jpeg')
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Length', str(b - a + 1))
        self.send_header('Cache-Control', 'private, max-age=31536000, immutable')
        if code == 206:
            self.send_header('Content-Range', f'bytes {a}-{b}/{size}')
        self.end_headers()
        try:
            with open(f, 'rb') as h:
                h.seek(a)
                left = b - a + 1
                while left and (x := h.read(min(left, 1 << 18))):
                    self.wfile.write(x)
                    left -= len(x)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True  # the player jumped to another second

    def do_POST(self):
        if not self.mine():
            return
        u = urlsplit(self.path)
        try:
            n = int(self.headers.get('Content-Length') or 0)
            if u.path == '/api/upload':
                return self.send(200, self.upload(parse_qs(u.query).get('name', ['video.mp4'])[0], n))
            if n > 4 << 20:
                self.close_connection = True
                return self.send(413, {'error': 'too large'})
            b = json.loads(self.rfile.read(n) or b'{}')
            if u.path == '/api/write':
                core.write(b.get('op'), b.get('path'), b.get('data'))
            elif u.path == '/api/tell':
                core.tell(str(b['text'])[:8000])
            elif u.path == '/api/start':
                start(b)
            elif u.path == '/api/drop':
                core.sweep()
            elif u.path == '/api/sample':
                return self.send(200, suggest(str(b['prompt'])))
            else:
                return self.send(404, {'error': 'not found'})
            self.send(200, {'ok': True})
        except Say as e:
            self.send(400, {'error': str(e), 'say': str(e)})
        except KeyError as e:
            self.send(404, {'error': f'not found: {e}', 'code': 'not_found'})
        except (ValueError, TypeError) as e:
            self.send(400, {'error': str(e)})
        except ConnectionError:
            self.close_connection = True
        except Exception as e:
            traceback.print_exc()
            self.send(500, {'error': str(e)})

    def upload(self, name, n):
        """The original, as it is, onto this disk."""
        if shutil.disk_usage(core.DATA).free < n * 1.3 + (1 << 30):
            self.close_connection = True
            raise Say('المساحة على الحاسبة ما تكفي لهذا الملف.')
        ext = os.path.splitext(name)[1].lower()
        i = secrets.token_hex(12)
        d = os.path.join(core.INCOMING, i)
        f = os.path.join(d, 'video' + (ext if re.fullmatch(r'\.\w{1,5}', ext) else '.mp4'))
        os.makedirs(d)
        try:
            left = n
            with open(f, 'wb') as h:
                while left:
                    x = self.rfile.read(min(left, 1 << 20))
                    if not x:
                        raise ConnectionError('the upload stopped')
                    h.write(x)
                    left -= len(x)
            p = look(f)
        except BaseException:
            shutil.rmtree(d, ignore_errors=True)
            raise
        return {'id': i, 'dur': round(p['dur'], 2), 'size': f"{p['w']}x{p['h']}"}


def main():
    P = argparse.ArgumentParser(description=__doc__)
    P.add_argument('--port', type=int, default=4310)
    P.add_argument('--open', action='store_true', help='open the page in the browser')
    a = P.parse_args()
    url = f'http://localhost:{a.port}'
    try:
        s = ThreadingHTTPServer(('127.0.0.1', a.port), Page)
    except OSError as e:
        try:
            same = json.load(urllib.request.urlopen(url + '/api/status', timeout=3)).get('studio') == core.ROOT
        except Exception:
            same = False
        if not same:
            sys.exit(f'port {a.port} is used by another program ({e}). Try: ./start --port {a.port + 1}')
        print(f'The studio is already running: {url}')
        if a.open:
            webbrowser.open(url)
        return
    core.setup()
    core.sweep()
    for x in os.listdir(core.INCOMING):  # uploads that were never turned into a clip
        shutil.rmtree(os.path.join(core.INCOMING, x), ignore_errors=True)
    for i, p in core.read()['projects'].items():  # a clip whose preparation was cut off by a stop
        if p.get('state') == 'working' and not (p.get('meta') or {}).get('words') and str(p.get('note', '')).startswith('الحاسبة'):
            args = (i, p['name'], p['src'], p['dir'], p.get('style', ''), p.get('ask', ''))
            threading.Thread(target=ready, args=args, daemon=True).start()
    print(f'Montage studio: {url}   (Ctrl+C stops it)', flush=True)
    if a.open:
        webbrowser.open(url)
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        print()


if __name__ == '__main__':
    main()
