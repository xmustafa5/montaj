# Montaj: video editing workspace

Editing goes through the `montaj` skill, installed in `~/.claude/skills/`.
The folder `skills/montaj/` here is the skill's source; `tools/studio` and the page run its script from here.
Install or update the skill with `cp -r skills/montaj ~/.claude/skills/`.

- Studio page: http://localhost:4310, started with `./start`. It runs only on this computer.
- **Never make the studio an artifact.** The page of this project is the local one. This replaces "First use: make the page" and every artifact, database, asset and
  comment step in the skill.

## The page, from Claude's side

```sh
tools/page listen      # run it with the Monitor tool: each line is a message from the page
tools/page todo        # new clips and sent commands that wait, also from earlier sessions
tools/page update projects/ID state=working stage=1 note="..."
tools/page update commands/ID st=done reply="..."
tools/page version ID clips/NAME/v1.mp4 --plan clips/NAME/plan.json --v v1   # preview, plan, stage 4, review
```

- When the user says "افتح الاستوديو" or "شوف الاستوديو": start the server if it is down, run `todo`, then `listen`.
- A clip added on the page is copied to `clips/NAME/original.*`, previewed and transcribed by the server
  before the message arrives; `info.json` is already there. A clip added by its path stays where it is (`src` in the row).
- Fields and states of the rows are as in the skill, "Data on the page". `version` moves the words to the version's times.
- Code: `studio/` (`server.py`, `core.py`, `cli.py`, `shim.js`, `index.html`). Data: `studio/data/`. To test, set
  `STUDIO_DATA` and `STUDIO_CLIPS` to other folders and use `--port`, so the user's clips are not touched.

## Commands

Where the skill says `python scripts/studio.py`, run `tools/studio` instead: the system
Python may have no numpy, the project's `.venv` does.

```sh
tools/transcribe clips/NAME/original.mp4 clips/NAME/info.json --lang ar   # words with times, local Whisper
tools/studio pauses  clips/NAME/original.mp4
tools/studio render  clips/NAME/plan.json clips/NAME/v1-draft.mp4 --draft
tools/studio render  clips/NAME/plan.json clips/NAME/v1.mp4
tools/studio sheet   clips/NAME/v1.mp4 clips/NAME/v1-sheet.jpg 1 2.5 4
```

`tools/transcribe` lists the words it was unsure of. Check them before they go on screen, and
pass names and brand words with `--hint`.

## Folders

- `clips/NAME/`: one folder per video: the original, `info.json`, `plan.json`, versions `v1.mp4`, `v2.mp4`.
- `library/music`, `library/sounds`, `library/footage`: files the user has the right to use, shared by all clips.
  In a plan, their paths are relative to the plan: `../../library/music/x.mp3`.

## Setup notes

- Rebuild the Python environment: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`.
- The speech model (large-v3-turbo) is in `~/.cache/huggingface`; it runs on the CPU, offline.
- Edit suggestions on the page run the `claude` command line tool with no tools; they use the user's Claude usage.
