#!/usr/bin/env python3
"""Montage studio: prepare a video for the page, and render edits from a plan.

  studio.py prepare VIDEO OUT_DIR [--info INFO.json]   proxy.mp4, strip.jpg, meta.json for the page
  studio.py pauses  VIDEO [--min 0.45] [--db -32]      suggested pause cuts, as JSON
  studio.py render  PLAN.json OUT.mp4 [--draft]        new version; never overwrites a file
  studio.py map     PLAN.json T [T ...]                time in the rendered version -> time in the original
  studio.py sheet   VIDEO OUT.jpg T [T ...]            stills at these seconds, to check by eye

Needs Python 3 with numpy, and ffmpeg with ffprobe. PLAN times are seconds in the ORIGINAL video.
"""
import argparse, json, os, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.join(HERE, '..', 'assets', 'fonts')
MAX = 30 * 1024 * 1024
TW, TH, COLS = 108, 192, 10
ENC = ['-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709']


def run(args, **kw):
    p = subprocess.run(['ffmpeg', '-hide_banner', '-nostdin', '-v', kw.pop('v', 'error')] + [str(a) for a in args], capture_output=True, **kw)
    if p.returncode:
        sys.exit('ffmpeg failed:\n' + p.stderr.decode(errors='replace')[-3000:])
    return p


def probe(v):
    if not os.path.isfile(v):
        sys.exit(f'file not found: {v}')
    j = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', v]))
    s = next((x for x in j['streams'] if x['codec_type'] == 'video'), None)
    if not s:
        sys.exit(f'no picture in {v}')
    a, b = map(int, s.get('avg_frame_rate', '0/0').split('/'))
    if not a or not b:
        a, b = map(int, s['r_frame_rate'].split('/'))
    w, h = s['width'], s['height']
    turn = next((abs(int(d['rotation'])) for d in s.get('side_data_list', []) if 'rotation' in d), 0)
    if turn % 180 == 90:
        w, h = h, w
    dur = float(s.get('duration') or j['format']['duration'])
    return {'dur': dur, 'fps': a / b, 'w': w, 'h': h, 'sound': any(x['codec_type'] == 'audio' for x in j['streams']),
            'hdr': s.get('color_transfer') in ('arib-std-b67', 'smpte2084')}


def sdr(p):
    """HDR phone footage to normal colours; without this, faces look washed out."""
    if not p['hdr']:
        return ''
    return 'zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt709,tonemap=mobius:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p,'


# ---------------------------------------------------------------- page files
def prepare(a):
    import numpy as np
    os.makedirs(a.out, exist_ok=True)
    p, proxy = probe(a.video), os.path.join(a.out, 'proxy.mp4')
    small = min(720, p['w'], p['h'])
    scale = f"scale='if(lt(iw,ih),{small},-2)':'if(lt(iw,ih),-2,{small})'"
    rate = min(2600, int(MAX * 8 / p['dur'] / 1000 * .9) - 128)
    if rate < 150:
        sys.exit('the video is too long for one preview; split it')
    run(['-y', '-i', a.video, '-vf', f'{sdr(p)}{scale},fps=30,format=yuv420p', *ENC, '-preset', 'fast', '-crf', '23',
         '-maxrate', f'{rate}k', '-bufsize', f'{rate * 2}k', '-g', '15', '-c:a', 'aac', '-ac', '2', '-b:a', '128k', '-movflags', '+faststart', proxy])
    dur = probe(proxy)['dur']
    n = max(1, int(np.ceil(dur - .01)))
    run(['-y', '-i', proxy, '-vf', f'select=not(mod(n\\,30)),scale={TW}:{TH}:force_original_aspect_ratio=increase,crop={TW}:{TH},'
         f'tile={COLS}x{-(-n // COLS)}', '-vsync', '0', '-frames:v', '1', '-q:v', '4', os.path.join(a.out, 'strip.jpg')])
    peaks = []
    if p['sound']:
        pcm = np.frombuffer(run(['-i', proxy, '-ac', '1', '-ar', '8000', '-f', 's16le', '-']).stdout, np.int16).astype(np.float64)
        r = np.array([np.sqrt(np.mean(pcm[i:i + 800] ** 2)) for i in range(0, len(pcm), 800)])
        peaks = [int(x) for x in np.round(r / max(r.max(), 1) * 100)] if len(r) else []
    info = json.load(open(a.info, encoding='utf-8')) if a.info else {}
    meta = {'dur': round(dur, 2), 'fps': round(p['fps'], 2), 'size': f"{p['w']}x{p['h']}", 'strip': {'cols': COLS, 'w': TW, 'h': TH, 'n': n},
            'peaks': peaks, 'scenes': info.get('scenes', []), 'words': info.get('words', [])}
    json.dump(meta, open(os.path.join(a.out, 'meta.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    print(f"{a.out}: {dur:.2f}s, {n} thumbnails, preview {os.path.getsize(proxy) / 1048576:.1f} MB")


def pauses(a):
    err = run(['-i', a.video, '-vn', '-af', f'silencedetect=n={a.db}dB:d={a.min}', '-f', 'null', '-'], v='info').stderr.decode(errors='replace')
    s = [float(x) for x in re.findall(r'silence_start: (-?[\d.]+)', err)]
    e = [float(x) for x in re.findall(r'silence_end: ([\d.]+)', err)] + [probe(a.video)['dur']]
    # a little air stays on both sides so that no word is clipped
    print(json.dumps([[round(max(0, x) + (.12 if x > .05 else 0), 2), round(y - .1, 2)] for x, y in zip(s, e) if y - x > .3]))


# ---------------------------------------------------------------- the plan
class Plan:
    KEYS = {'source', 'cuts', 'speed', 'zoom', 'mute', 'text', 'shots', 'soft', 'sounds', 'music', 'loudness', 'size', 'fps'}

    def __init__(self, path):
        d = json.load(open(path, encoding='utf-8'))
        if set(d) - self.KEYS:
            sys.exit(f'unknown keys in the plan: {sorted(set(d) - self.KEYS)}')
        self.d, self.dir = d, os.path.dirname(os.path.abspath(path))
        self.src = self.file(d['source'])
        self.p = p = probe(self.src)
        self.fps = min(60, float(d.get('fps') or round(p['fps'], 3)))
        w, h = map(int, d['size'].lower().split('x')) if d.get('size') else (p['w'], p['h'])
        self.w, self.h = w // 2 * 2, h // 2 * 2
        for k in ('speed', 'zoom', 'text', 'shots'):
            for x in d.get(k, []):
                if not 0 <= x['a'] < x['b']:
                    sys.exit(f'{k}: a must be before b: {x}')
        snap = lambda t: round(min(max(0, t), p['dur']) * self.fps) / self.fps
        marks = {0, snap(p['dur'])}
        cuts = [(snap(x), snap(y)) for x, y in d.get('cuts', [])]
        speed = [(snap(x['a']), snap(x['b']), float(x['x'])) for x in d.get('speed', [])]
        if any(not .5 <= s[2] <= 4 for s in speed):
            sys.exit('speed x must be from 0.5 to 4')
        for r in cuts + speed:
            marks |= {r[0], r[1]}
        marks, self.seg, t = sorted(marks), [], 0
        for x, y in zip(marks, marks[1:]):
            m = (x + y) / 2
            if y - x < .5 / self.fps or any(c[0] <= m < c[1] for c in cuts):
                continue
            f = next((s[2] for s in speed if s[0] <= m < s[1]), 1)
            if self.seg and self.seg[-1][1] == x and self.seg[-1][2] == f:
                self.seg[-1][1] = y
            else:
                self.seg.append([x, y, f, 0])
        for s in self.seg:
            s[3], t = t, t + (s[1] - s[0]) / s[2]
        if not self.seg:
            sys.exit('the cuts remove the whole video')
        self.dur = t

    def file(self, f):
        return f if os.path.isabs(f) else os.path.join(self.dir, f)

    def out(self, t):
        """original time -> version time; a time inside a cut lands on the join"""
        for a, b, f, o in self.seg:
            if t < a:
                return o
            if t <= b:
                return o + (t - a) / f
        return self.dur

    def back(self, t):
        for a, b, f, o in self.seg:
            if t < o + (b - a) / f:
                return a + (t - o) * f
        return self.seg[-1][1]


def ass_time(t):
    c = int(round(t * 100))
    return f'{c // 360000}:{c // 6000 % 60:02d}:{c // 100 % 60:02d}.{c % 100:02d}'


def ass(pl, path):
    col = lambda c: '&H00{2}{1}{0}&'.format(*re.findall('..', (c or '#ffffff').lstrip('#').upper()))
    unit = min(pl.w, pl.h) / 1080
    L = ['[Script Info]', 'ScriptType: v4.00+', f'PlayResX: {pl.w}', f'PlayResY: {pl.h}', 'WrapStyle: 0', 'ScaledBorderAndShadow: yes', 'YCbCr Matrix: TV.709', '',
         '[V4+ Styles]', 'Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding',
         f'Style: S,Zain ExtraBold,90,&H00FFFFFF,&H00FFFFFF,&H50000000,&H80000000,0,0,0,0,100,100,0,0,1,{3 * unit:.1f},{2 * unit:.1f},5,{int(70 * unit)},{int(70 * unit)},0,-1', '',
         '[Events]', 'Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text']
    for x in pl.d.get('text', []):
        a, b = pl.out(x['a']), pl.out(x['b'])
        if b - a < .05:
            continue
        y, s = float(x.get('y', .72)) * pl.h, float(x.get('size', 90)) * unit
        t = str(x['text']).replace('\\', '').replace('{', '(').replace('}', ')').replace('\n', '\\N')
        tag = f"{{\\an5\\move({pl.w // 2},{y + 14 * unit:.0f},{pl.w // 2},{y:.0f},0,180)\\fad(140,120)\\fs{s:.0f}\\1c{col(x.get('color'))}\\blur{1.2 * unit:.1f}}}"
        L.append(f'Dialogue: 0,{ass_time(a)},{ass_time(b)},S,,0,0,0,,{tag}{t}')
    open(path, 'w', encoding='utf-8').write('\n'.join(L) + '\n')


def zoom(pl, z):
    """Smooth push in and out, without the pixel steps of a crop."""
    f, a, b = pl.fps, z['a'] * pl.fps, z['b'] * pl.fps
    k, cx, cy = float(z.get('z', 1.08)) - 1, float(z.get('cx', .5)), float(z.get('cy', .4))
    if not 0 < k <= 1:
        sys.exit('zoom z must be above 1 and at most 2')
    e = max(1, min(.5 * f, (b - a) / 2))
    r = f'min(1,max(0,min((in-{a:.2f})/{e:.2f},({b:.2f}-in)/{e:.2f})))'
    c = f'(1-1/(1+{k}*({r})*({r})*(3-2*({r}))))'
    x0, x1, y0, y1 = f'W*{cx}*{c}', f'W-W*{1 - cx:.4f}*{c}', f'H*{cy}*{c}', f'H-H*{1 - cy:.4f}*{c}'
    q = lambda s: s.replace(',', '\\,')
    return 'perspective=' + ':'.join(f"{n}='{q(v)}'" for n, v in zip(('x0', 'y0', 'x1', 'y1', 'x2', 'y2', 'x3', 'y3'), (x0, y0, x1, y0, x0, y1, x1, y1))) + ':interpolation=cubic:eval=frame'


def sound(pl, tmp):
    """Voice, effects and music in one pass, then a measured gain to the target loudness."""
    d, wav = pl.d, os.path.join(tmp, 'mix.wav')
    I, F, mix = [], [], []
    fmt = 'aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo'
    if pl.p['sound']:
        I += ['-i', pl.src]
        mute = ''.join(f",volume=0:enable='between(t,{a},{b})'" for a, b in d.get('mute', []))
        n = len(pl.seg)
        F.append(f'[0:a:0]{fmt}{mute},apad,atrim=0:{pl.p["dur"]:.4f},asplit={n}' + ''.join(f'[s{i}]' for i in range(n)))
        for i, (a, b, f, o) in enumerate(pl.seg):
            t = (b - a) / f
            tempo = '' if f == 1 else (f',atempo={f}' if f <= 2 else f',atempo=2,atempo={f / 2}')
            F.append(f'[s{i}]atrim={a:.5f}:{b:.5f},asetpts=PTS-STARTPTS{tempo},apad,atrim=0:{t:.5f},afade=t=in:d=0.008,afade=t=out:st={max(0, t - .008):.5f}:d=0.008[c{i}]')
        F.append(''.join(f'[c{i}]' for i in range(n)) + f'concat=n={n}:v=0:a=1[voice]')
    else:
        I += ['-f', 'lavfi', '-t', f'{pl.dur:.4f}', '-i', 'anullsrc=r=48000:cl=stereo']
        F.append(f'[0:a]{fmt}[voice]')
    k = 1
    m = d.get('music')
    if m:
        I += ['-stream_loop', '-1', '-i', pl.file(m['file'])]
        F.append('[voice]asplit[voice0][key]')
        F.append(f"[{k}:a:0]{fmt},atrim=0:{pl.dur:.4f},volume={float(m.get('db', -20))}dB,afade=t=in:d=0.4,afade=t=out:st={max(0, pl.dur - 1):.3f}:d=1[mu]")
        F.append('[mu][key]sidechaincompress=threshold=0.03:ratio=4:attack=30:release=400[mus]')
        mix += ['[voice0]', '[mus]']; k += 1
    else:
        mix += ['[voice]']
    for x in d.get('sounds', []):
        I += ['-i', pl.file(x['file'])]
        F.append(f"[{k}:a:0]{fmt},volume={float(x.get('db', -8))}dB,adelay={int(pl.out(x['at']) * 1000)}:all=1[f{k}]")
        mix.append(f'[f{k}]'); k += 1
    F.append(''.join(mix) + f'amix=inputs={len(mix)}:normalize=0:duration=first,apad,atrim=0:{pl.dur:.5f}[o]')
    run(['-y', *I, '-filter_complex', ';'.join(F), '-map', '[o]', '-c:a', 'pcm_f32le', wav])
    target = d.get('loudness', -14)
    lufs = loud(wav)
    if target is None or lufs < -60:
        return wav, lufs
    fin = os.path.join(tmp, 'final.wav')
    run(['-y', '-i', wav, '-af', f'volume={target - lufs:.2f}dB,aresample=192000,alimiter=limit=0.84:level=0:attack=5:release=60,aresample=48000', '-c:a', 'pcm_s24le', fin])
    return fin, loud(fin)


def loud(f):
    err = run(['-i', f, '-map', '0:a:0', '-af', 'ebur128', '-f', 'null', '-'], v='info').stderr.decode(errors='replace')
    v = re.findall(r'I:\s+(-?[\d.]+|-inf|nan) LUFS', err)
    return float(v[-1]) if v and v[-1] not in ('-inf', 'nan') else -99.0


def render(a):
    if os.path.exists(a.out):
        sys.exit(f'{a.out} already exists. Use a new version name.')
    pl = Plan(a.plan); d, p, W, H, R = pl.d, pl.p, pl.w, pl.h, f'{pl.fps:g}'
    if os.path.abspath(a.out) == os.path.abspath(pl.src):
        sys.exit('the output cannot be the original')
    with tempfile.TemporaryDirectory() as tmp:
        wav, lufs = sound(pl, tmp)
        cover = f'scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},setsar=1'
        I, F, n = ['-i', pl.src, '-i', wav], [], len(pl.seg)
        zs = ''.join(',' + zoom(pl, z) for z in d.get('zoom', []))
        # one pass over the frames: keep those inside a segment and move each to its new time
        h = .5 / pl.fps  # half a frame, so that rounding never takes a neighbour's frame
        keep = '+'.join(f'between(t,{x - h:.5f},{y - h:.5f})' for x, y, f, o in pl.seg)
        move = '+'.join(f'between(T,{x - h:.5f},{y - h:.5f})*({o:.5f}+(T-{x:.5f})/{f})' for x, y, f, o in pl.seg)
        F.append(f"[0:v:0]setpts=PTS-STARTPTS,{sdr(p)}fps={R},{cover}{zs},select='{keep}',setpts='({move})/TB',fps={R},tpad=stop_mode=clone:stop=3[x0]")
        last, k, z = 'x0', 2, 0
        for s in d.get('shots', []):
            t0, t1 = pl.out(s['a']), pl.out(s['b'])
            if t1 - t0 < .1:
                continue
            f, L = pl.file(s['file']), t1 - t0
            still = f.lower().endswith(('.jpg', '.jpeg', '.png', '.webp'))
            I += (['-loop', '1', '-framerate', R, '-t', f'{L:.3f}', '-i', f] if still else ['-ss', float(s.get('from', 0)), '-t', f'{L:.3f}', '-i', f])
            q = '' if still else sdr(probe(f))
            fd = min(.2, L / 4)
            F.append(f'[{k}:v:0]setpts=PTS-STARTPTS,{q}fps={R},{cover},format=yuva420p,fade=t=in:d={fd:.3f}:alpha=1,fade=t=out:st={L - fd:.3f}:d={fd:.3f}:alpha=1,setpts=PTS+{t0:.4f}/TB[i{k}]')
            F.append(f'[{last}][i{k}]overlay=eof_action=pass[y{z}]'); last = f'y{z}'; k += 1; z += 1
        for t in d.get('soft', []):
            j = min(range(n), key=lambda i: abs(pl.seg[i][1] - t))
            if j == n - 1 or abs(pl.seg[j][1] - t) > .6 and not pl.seg[j][1] <= t <= pl.seg[j + 1][0]:
                sys.exit(f'soft: no cut near {t}')
            png = os.path.join(tmp, f'hold{j}.png'); end = pl.seg[j][1]
            run(['-y', '-ss', f'{max(0, end - 1.5 / pl.fps):.4f}', '-i', pl.src, '-frames:v', '1', '-vf', f'{sdr(p)}{cover}', png])
            I += ['-loop', '1', '-framerate', R, '-t', '0.35', '-i', png]
            F.append(f'[{k}:v:0]format=yuva420p,fade=t=out:st=0:d=0.33:alpha=1,setpts=PTS-STARTPTS+{pl.seg[j + 1][3]:.4f}/TB[i{k}]')
            F.append(f'[{last}][i{k}]overlay=eof_action=pass[y{z}]'); last = f'y{z}'; k += 1; z += 1
        tail = 'format=yuv420p'
        if d.get('text'):
            ass(pl, os.path.join(tmp, 't.ass'))
            import shutil
            shutil.copytree(FONTS, os.path.join(tmp, 'fonts'))
            tail = 'ass=t.ass:fontsdir=fonts,' + tail
        if a.draft:
            tail = "scale='if(lt(iw,ih),540,-2)':'if(lt(iw,ih),-2,540)'," + tail
        F.append(f'[{last}]{tail}[o]')
        I = [os.path.abspath(x) if isinstance(x, str) and os.path.isfile(x) else x for x in I]
        part = os.path.join(tmp, 'v.mp4')
        run(['-y', *I, '-filter_complex', ';'.join(F), '-map', '[o]', '-map', '1:a:0', *ENC, '-preset', 'veryfast' if a.draft else 'medium',
             '-crf', '26' if a.draft else '17', '-c:a', 'aac', '-b:a', '256k', '-t', f'{pl.dur:.5f}', '-movflags', '+faststart', part], cwd=tmp)
        import shutil
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        shutil.move(part, a.out)
    q = probe(a.out)
    print(json.dumps({'file': a.out, 'seconds': round(q['dur'], 2), 'expected': round(pl.dur, 2), 'size': f"{q['w']}x{q['h']}", 'fps': round(q['fps'], 2),
                      'lufs': round(lufs, 1), 'hdr_converted': p['hdr']}))


def tmap(a):
    pl = Plan(a.plan)
    print(json.dumps({t: round(pl.back(float(t)), 2) for t in a.t}))


def sheet(a):
    with tempfile.TemporaryDirectory() as tmp:
        import shutil
        shutil.copy(os.path.join(FONTS, 'Zain-ExtraBold.ttf'), os.path.join(tmp, 'f.ttf'))
        for i, t in enumerate(a.t):
            run(['-y', '-ss', t, '-i', os.path.abspath(a.video), '-frames:v', '1', '-vf', 'scale=270:480:force_original_aspect_ratio=decrease,pad=270:480:(ow-iw)/2:(oh-ih)/2,'
                 f"drawtext=fontfile=f.ttf:text='{float(t):g}':x=8:y=6:fontsize=30:fontcolor=white:box=1:boxcolor=black@0.6:boxborderw=5", f'{i:03d}.png'], cwd=tmp)
        n = len(a.t); c = min(6, n)
        run(['-y', '-framerate', '1', '-i', os.path.join(tmp, '%03d.png'), '-vf', f'tile={c}x{-(-n // c)}:padding=6', '-frames:v', '1', '-q:v', '3', a.out])
    print(a.out)


if __name__ == '__main__':
    P = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    S = P.add_subparsers(dest='c', required=True)
    s = S.add_parser('prepare'); s.add_argument('video'); s.add_argument('out'); s.add_argument('--info'); s.set_defaults(f=prepare)
    s = S.add_parser('pauses'); s.add_argument('video'); s.add_argument('--min', type=float, default=.45); s.add_argument('--db', type=float, default=-32); s.set_defaults(f=pauses)
    s = S.add_parser('render'); s.add_argument('plan'); s.add_argument('out'); s.add_argument('--draft', action='store_true'); s.set_defaults(f=render)
    s = S.add_parser('map'); s.add_argument('plan'); s.add_argument('t', nargs='+'); s.set_defaults(f=tmap)
    s = S.add_parser('sheet'); s.add_argument('video'); s.add_argument('out'); s.add_argument('t', nargs='+'); s.set_defaults(f=sheet)
    a = P.parse_args(); a.f(a)
