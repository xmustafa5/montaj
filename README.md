# Montaj

Edit videos by telling Claude what you want. A studio page on your own computer shows the clip second by
second: you pick a moment, write a command, and Claude Code makes a new version. The original file is never changed.

استوديو مونتاج يشتغل على حاسبتك: تحدد الثانية، تكتب الأمر، وكلود ينفّذ المونتاج.

## What it does

- **Cuts**: removes pauses and mistakes, and keeps the meaning and the order of what is said
- **Speed**: 0.5× to 4×, and the voice keeps its pitch
- **Zoom**: a smooth push in and out on the point you choose
- **Text**: words on screen, with correct Arabic shaping (the Zain font is included)
- **Cover shots**: a video or an image over the picture while the voice goes on
- **Sound**: mute a part, add sound effects, add music that drops under the voice by itself, and bring the
  whole clip to one loudness (−14 LUFS unless you change it)
- **Speech to text** on your computer (Whisper), so commands and text can follow the words
- HDR phone video is converted to normal colours
- Every render is a new file (`v1.mp4`, `v2.mp4`, ...); nothing is overwritten

The page, the rendering and the speech to text run on your computer, and your videos are not uploaded.
Claude Code works as it always does: what it reads while editing (the transcript, the plan, still frames)
goes to Anthropic.

## How it works

| Part | Folder | What it does |
|---|---|---|
| The skill | `skills/montaj/` | Tells Claude how to edit. Its `scripts/studio.py` renders a video from a `plan.json` with ffmpeg |
| The page | `studio/` | http://localhost:4310: preview, timeline, commands and progress. The interface is in Arabic |
| The tools | `tools/` | The commands Claude runs: `page`, `studio`, `transcribe` |

1. You add a clip on the page. The server makes a light preview and writes out the speech with its times.
2. You mark a second or a range, write what you want, and send it.
3. Claude Code, listening in your terminal, turns the commands into a `plan.json` and renders a new version from the original.
4. The new version appears on the page for your review.

## Requirements

- Linux or macOS. Made and tested on Ubuntu 24.04; macOS is untested, and Windows needs WSL
- Python 3.12
- ffmpeg and ffprobe, with the `ass`, `zscale` and `perspective` filters
- [Claude Code](https://claude.com/claude-code)
- About 2 GB of disk space for the speech model

Check your ffmpeg; this must print three lines:

```sh
ffmpeg -hide_banner -filters | grep -E ' (ass|zscale|perspective) '
```

## Setup

```sh
git clone https://github.com/xmustafa5/montaj.git
cd montaj

# 1. The Python environment
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 2. The skill, for Claude Code
mkdir -p ~/.claude/skills
cp -r skills/montaj ~/.claude/skills/

# 3. The speech model, once (about 1.6 GB, from Hugging Face)
.venv/bin/python -c "from faster_whisper import WhisperModel; WhisperModel('large-v3-turbo', device='cpu', compute_type='int8')"
```

After step 3 the speech to text works offline.

## Use

```sh
./start      # opens http://localhost:4310
claude       # in this folder; then say: افتح الاستوديو  (open the studio)
```

On the page:

1. Press **مقطع جديد** (new clip) and choose a video, or paste its path.
2. Wait for the preview and the transcript. This runs on your processor, so a long video takes longer.
3. Pick a second or a range on the timeline, write the command, and send it.
4. Claude renders a new version and puts it on the page. Watch it, and send more commands if you want changes.

You can also talk to Claude in the terminal: "cut the pauses", "zoom in at 0:12", "put this text at the start".

To use another port: `./start --port 4311`.

## The commands

Claude runs these for you; you can run them yourself too.

```sh
tools/transcribe clips/NAME/original.mp4 clips/NAME/info.json --lang ar   # words with their times
tools/studio pauses  clips/NAME/original.mp4                              # suggested pause cuts
tools/studio render  clips/NAME/plan.json clips/NAME/v1-draft.mp4 --draft # quick small draft
tools/studio render  clips/NAME/plan.json clips/NAME/v1.mp4               # final
tools/studio sheet   clips/NAME/v1.mp4 clips/NAME/v1-sheet.jpg 1 2.5 4    # stills at these seconds
tools/page todo                                                           # what waits on the page
```

`tools/page --help` and `tools/studio --help` list the rest.

## The plan

One edit is one JSON file. Every time is in seconds of the original video, and only `source` is required.

```json
{
  "source": "original.mp4",
  "size": "1080x1920",
  "cuts": [[2.1, 2.9], [14.0, 17.5]],
  "speed": [{"a": 5, "b": 7, "x": 1.25}],
  "zoom": [{"a": 8, "b": 11, "z": 1.08, "cx": 0.5, "cy": 0.35}],
  "text": [{"a": 0.4, "b": 2, "text": "40 مليون دولار", "y": 0.72, "size": 100}],
  "shots": [{"a": 20, "b": 23, "file": "../../library/footage/city.mp4", "from": 4}],
  "music": {"file": "../../library/music/bed.mp3", "db": -22},
  "loudness": -14
}
```

The full reference is in [skills/montaj/SKILL.md](skills/montaj/SKILL.md).

## Folders

```
montaj/
├── skills/montaj/     the Claude skill: SKILL.md, scripts/studio.py, assets/
├── studio/            the local page and its server
├── tools/             the commands: page, studio, transcribe
├── clips/             your videos, one folder each
├── library/           your music, sounds and footage
├── start              starts the page
├── requirements.txt   the Python packages
└── CLAUDE.md          instructions for Claude Code in this project
```

| Folder | What is in it |
|---|---|
| `clips/NAME/` | One folder per video: the original, `info.json`, `plan.json` and the versions. Not pushed to git |
| `library/music`, `library/sounds`, `library/footage` | Your own media, shared by all clips. Not pushed to git |
| `studio/data/` | The page's rows and previews. Not pushed to git |

## The skill alone, in claude.ai

The folder `skills/montaj/` also works as a skill in claude.ai, without this project: zip the folder,
turn on code execution in Settings → Capabilities, upload the zip under Skills, and say "افتح استوديو المونتاج".
There the page is a private page in your own Claude account. The names of the buttons can differ by version.

## Notes

- The page is in Arabic, right to left. Claude answers in your language.
- Use only music and footage that you have the right to use.
- "Suggest" on the page runs the `claude` command with no tools, and uses your Claude usage.

## Licence

MIT: see [LICENSE](LICENSE). The Zain font is under the SIL Open Font License
([OFL.txt](skills/montaj/assets/fonts/OFL.txt)).
