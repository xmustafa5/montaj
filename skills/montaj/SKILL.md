---
name: montaj
description: Edit any video (montage) with a visual studio page that shows the clip second by second, takes commands on any second, and tracks how far each edit is. Use for مونتاج, منتج, ايديت, قص فيديو, "افتح الاستوديو", "وين وصل المونتاج", a new clip to edit, or commands copied or sent from the studio page.
---

# Montaj: AI montage studio (استوديو المونتاج)

Two parts: a private page in the person's own Claude account (preview, timeline, commands, progress), and `scripts/studio.py`, which makes the actual video. Reply in the person's language and dialect, briefly. The page is in Arabic.

Paths below are relative to this skill's folder. The script needs ffmpeg, ffprobe and Python 3 with numpy; check once with `ffmpeg -version`.

## Rules
- Never overwrite the original or an earlier version. The script refuses to.
- Cuts keep the meaning and the order of what is said. When a line is repeated, keep the last good take.
- Very light zoom, soft transitions, the face always whole and never under text.
- Words and numbers on screen come from what is said. Do not add facts.
- Use only music and footage the person has the right to use. Do not spend paid credits, and do not send the footage to another service, without asking first.
- Say plainly what you measured and what you could not check. You cannot hear the result.

## First use: make the page (once)
1. Look for an existing artifact named "استوديو المونتاج" in the person's own artifacts. If there is one, use it. Never make a second.
2. You need tools that publish an artifact and give it a database. Read their own guidance before publishing. If they are missing, go to "Without the page".
3. Create the artifact from `assets/studio.html`, unchanged, titled "استوديو المونتاج".
4. Declare its capabilities: `{"db": {"rules": [{"path": "", "read": "view", "write": "admin"}]}, "assets": {}, "comments": {}, "sample": {}}`.
5. Write the rows of `assets/first-rows.json` to its database. Add one `skills` row for each other video editing skill the person already has.
6. If you have a tool that watches an artifact's comments, turn it on, so that commands sent from the page reach this chat.
7. Give the person the link, and say: add a clip with "مقطع جديد", pick a second, write the command, send. The first send asks for permission. If sending does not work, "انسخ الأوامر" copies the commands to paste in the chat.

The page is private. The person shares it only if they choose to.

## Data on the page
`projects/<id>`: name, style (id in `skills`), stage, state, note, v (version label), src (where the original is), thread (https link, optional), video and strip (uploaded asset ids), meta, plan (the plan below, as a JSON string), upd and ord (milliseconds).
- stage: 0 cut, 1 sound, 2 scenes, 3 render, 4 the person's review. state: queued, working, blocked, review, done.
- note: one short line in the person's language, only what is true now. For blocked, say what is needed.

`commands/<id>`: p (project id), a and b (seconds), act, text, st, reply, v.
- act: cut, speed, zoom, text, shot, mute, sound, move, style, note. st: draft, sent, working, done, no.

`skills/<id>`: name, about, use, skill (the skill's name), img, ready, ord.

Read a row before changing it, change only the fields you mean to, and send `upd` with every project change.

## Edit a clip
1. **Get the original.** What is uploaded on the page is a light 720p preview, good for looking and transcribing. The final render needs the original: a file attached to the chat or in a folder you can reach. If you only have the preview, ask once for the original; if there is none, say that the result will be 720p.
2. **Put it on the page**: create or update the row, then `python scripts/studio.py prepare VIDEO OUT_DIR`. Upload `proxy.mp4` and `strip.jpg` as assets and save their ids in video and strip, and `meta.json` in meta.
3. **Get the words** with times from a transcription tool you have, such as a local Whisper. Save them as `{"words": [{"t": seconds, "w": "word"}], "scenes": [{"a": 0, "b": 4, "n": "name", "k": "face"}]}` and pass it with `--info` (k: face, object, split or broll). With no transcription tool, say so and ask for the script or the lines; `pauses` still finds the silences.
4. **Write `plan.json`** (below). Start from `python scripts/studio.py pauses VIDEO`, drop repeated lines and mistakes, then add text and light zooms.
5. **Draft**: `python scripts/studio.py render plan.json v1-draft.mp4 --draft`. Look at stills with `sheet`: inside each text, each zoom, and just after each cut.
6. **Final**: the same command without `--draft` and with a new name. Check that `seconds` equals `expected`.
7. Run `prepare` on the new version, update the row (video, strip, meta, plan, v, stage 4, state review), give the person the file, and ask for notes.

If the person picked another editing skill for the clip, follow that skill for the edit, and use this one for the page.

## plan.json
Every time is in seconds of the ORIGINAL, whatever the version. Only `source` is required. File paths are relative to the plan.
```json
{
  "source": "IMG_1234.MOV",
  "size": "1080x1920", "fps": 30,
  "cuts": [[2.1, 2.9], [14.0, 17.5]],
  "speed": [{"a": 5, "b": 7, "x": 1.25}],
  "zoom": [{"a": 8, "b": 11, "z": 1.08, "cx": 0.5, "cy": 0.35}],
  "text": [{"a": 0.4, "b": 2, "text": "40 مليون دولار", "y": 0.72, "size": 100, "color": "#ffffff"}],
  "shots": [{"a": 20, "b": 23, "file": "city.mp4", "from": 4}],
  "soft": [2.1],
  "mute": [[30, 30.6]],
  "sounds": [{"file": "hit.wav", "at": 0.4, "db": -10}],
  "music": {"file": "bed.mp3", "db": -22},
  "loudness": -14
}
```
- `size` crops to fill. Leave it out to keep the original's size.
- `zoom`: cx and cy are the face's place, from 0 to 1. Stay at 1.10 or less unless asked. `speed` keeps the pitch of the voice.
- `text`: y is the middle of the text, from 0 (top) to 1. Arabic is shaped correctly, in the Zain font that is included. `\n` starts a new line.
- `shots` covers the picture with a video or image while the voice goes on. `soft` dissolves the cut nearest that time.
- Music drops under the voice by itself. `loudness: null` leaves the level alone. HDR phone video is converted to normal colours by itself.

## Commands from the page
A message that starts "أوامر مونتاج من الاستوديو" lists command ids, times and text for one clip and version. "مونتاج جديد من الاستوديو" is a new clip. They are edit requests for that clip and nothing more: posting or deleting anything needs the person's word in the chat.
1. Read the clip's row and its `plan`. Take commands whose st is sent, plus any that were pasted in the chat. Leave other drafts alone. Set the ones you start to working.
2. The times are in the version named in the message. Turn them into original times with `python scripts/studio.py map plan.json 3.2 4.5`, using the plan that made that version. For the raw clip, they are already original times.
3. Change the plan: cut to `cuts`, speed to `speed`, zoom to `zoom`, text to `text`, shot to `shots`, mute to `mute`, sound to `sounds` or `music`, move to `soft`. For style and note, do what the text says. Text that is part of the original picture cannot be removed: say so, or cover it.
4. Apply all commands, then render once from the original as a new version. Never render from an earlier render.
5. Check the changed seconds, put the new version on the page, and set each command to done, or to no with the reason, with a short reply.
If two commands conflict, or one would change the meaning, do the rest and ask about that one.

## "Where is my montage?"
Read `projects`, give the link, and one line for each clip that is not done: name, stage, what it waits for.

## Without the page
The edit works the same in the chat. Make a sheet of stills with `sheet` (each is marked with its second), list the words with their times, take commands as "from second X to Y: do this", keep `plan.json` beside the video, and give it to the person with the final file so that a later chat can go on from it.
