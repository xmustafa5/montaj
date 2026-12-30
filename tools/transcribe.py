"""Write the words of a video with their times, in the shape `studio prepare --info` reads.

Runs locally on the CPU; nothing is uploaded. Scenes already in INFO.json are kept.
"""
import argparse, json, os, subprocess, sys

P = argparse.ArgumentParser(description=__doc__)
P.add_argument('video')
P.add_argument('info')
P.add_argument('--lang', default='ar', help='ar, en, ... or auto')
P.add_argument('--model', default='large-v3-turbo')
P.add_argument('--hint', help='names and terms that are said, to help the spelling')
a = P.parse_args()
if not os.path.isfile(a.video):
    sys.exit(f'file not found: {a.video}')

import numpy as np
from faster_whisper import WhisperModel

# ffmpeg reads the sound: faster-whisper's own reader breaks with newer PyAV versions
p = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-i', a.video, '-map', '0:a:0', '-ac', '1', '-ar', '16000', '-f', 'f32le', '-'], capture_output=True)
if p.returncode or not p.stdout:
    sys.exit('no sound could be read:\n' + p.stderr.decode(errors='replace')[-1500:])
audio = np.frombuffer(p.stdout, np.float32)

old = json.load(open(a.info, encoding='utf-8')) if os.path.exists(a.info) else {}
model = WhisperModel(a.model, device='cpu', compute_type='int8', cpu_threads=min(8, os.cpu_count() or 4))
segments, info = model.transcribe(audio, language=None if a.lang == 'auto' else a.lang, word_timestamps=True,
                                  vad_filter=True, condition_on_previous_text=False, initial_prompt=a.hint)
words, unsure = [], []
for s in segments:
    for w in s.words or []:
        text = w.word.strip()
        if text:
            words.append({'t': round(w.start, 2), 'e': round(w.end, 2), 'w': text})
            if w.probability < .5:
                unsure.append(f'{w.start:.1f}s {text}')
json.dump({'words': words, 'scenes': old.get('scenes', [])}, open(a.info, 'w', encoding='utf-8'), ensure_ascii=False)
print(f'{a.info}: {len(words)} words, language {info.language}')
if unsure:
    print('check these by eye or ear: ' + ', '.join(unsure[:40]))
