---
name: explainer
description: Make a short Thai explainer video (dark motion-graphics style, a real-photo documentary, an editorial magazine-collage music-history clip with real song hooks, a viral-footage story of at most 40 seconds that finds a viral clip by category and edits its real footage, or a "ในเมืองนี้…" twist story in blocky 3D characters rendered with Blender; ElevenLabs voice, synced kinetic captions and sound effects) from just a topic. Use for "/explainer <topic>", "ทำคลิปอธิบาย ...", artist or song history clips, viral animal/funny/kindness clip stories ("ทำคลิปไวรัล"), blocky-3D town stories ("ในเมืองนี้…", "ทำคลิปเมือง 3D"), or when the user asks to change the saved video defaults (font, length, voice, colours, ending).
---

# /explainer

Turn a topic such as `/explainer วิธีล้างแคช Chrome` into a finished MP4. Ask nothing up front
unless the topic is unclear, but always stop once for the user to review the script and pictures
(step 4 below) before spending voice credits.

Everything lives in this skill folder:

- `writing.md`: how every script is written (the documentary storytelling editor: structure, language, depth, emotion, pictures, pacing, opening and ending, accuracy). Read it before writing or rewriting spoken lines.
- `profile.json`: the saved defaults ("memory"): length, font, colours, voice, tone, ending,
  output folder. Read it first, every time.
- `engine/`: the renderer. `make.py` is the only command you normally run.

## Explainer Studio (studio/)

The user can also work in a local app: `Explainer Studio.bat` on the Desktop runs
`studio/server.py` (http://127.0.0.1:8797/) hidden, with `--close-with-window`: the server stops by
itself once no Studio window is open and no job is running, and logs to `~/.explainer/studio.log`. It shows script.txt's lines as editable cards, the
real template as a live preview (free edge-tts voice until the real voice is made), a timeline,
layout/name/fact checks, and a chat that runs Claude Code in the project folder with
`studio/claude_prompt.md` as extra instructions. The app keeps `studio.json` in each project
(`names`, `facts`, `claude_session`) and snapshots every change in `.history/` for undo. A scene may carry `tweaks` (parts the user moved or resized by hand: child-index path -> x, y, s), which the template applies; keep them unless the change makes them meaningless. Drafts go to `<name>-draft.mp4` (half size, preview voice). A video's own size goes in script.json `"format": {"width", "height"}` (default: profile.json's 1080x1920); the template lays scenes out on a canvas 1920 units tall and 1920*width/height wide, centred, and scales it to the video size. `python studio/snap.py <project> <scene numbers>` renders
stills on the preview timing, free. When the user reviews in the studio, step 4's review happens
there.

## script.txt: the script the user edits

Every project has two script files. `script.txt` is for the user: one block per scene with
only the spoken line (`พูด:`) and the on-screen caption (`จอ:`), plus read-only `#` notes.
`script.json` is what the engine reads (scenes, cues, layout). The user edits the txt, never
the json.

```
== 3 ==   # art · ONBOARD · iGPU
พูด: การ์ดจอออนบอร์ดฝังอยู่ในซีพียู ไม่มีแรมของตัวเอง ...
จอ: [ยืมแรมเครื่อง]
# คำที่ภาพรอ: ยืมแรม / ฝังอยู่ในซีพียู
```

The user can edit text, move whole blocks to reorder, delete blocks, or add one headed
`== ใหม่ ==`. `== n ==` is the scene's number at the last sync.

**Rule: always read `script.txt` first, then compare it with `script.json`.** Before touching
a project's script, and whenever the user says they edited the script, run
`python engine/script_txt.py <project>`. It decides the direction from hashes saved in the
json (`_sync`):

- txt changed: its `say`/`caption`/order go into the json (scene layouts kept), and it prints
  what changed. Then fix what the text change broke: run `check.py`; when a cue (accentCue,
  `[accent]`, step/key/highlight cues) is no longer in `say`, move it to the new wording
  (cues are listed under `# คำที่ภาพรอ`); give every new block a `scene`; keep the scene-type
  rules. Tell the user which visuals you adjusted.
- json changed (your own edits): the txt is rewritten from it. So after writing or editing
  `script.json`, run it (or `make.py`, which runs it first) so the txt never goes stale.
- both changed: nothing is written, exit code 2 and a list of differences. Merge by hand:
  the user's txt wording wins over your json text; then rerun with `--take txt` (or
  `--take json` once the json holds everything).

`script.txt` is written on the first run for older projects too.

## Changing the defaults

When the user asks to change a default ("ต่อไปทำ 60 วิ", "เปลี่ยนสี accent เป็นเขียว",
"ใช้ฟอนต์ Prompt", "ใส่ชื่อช่อง @abc"), edit `profile.json` and confirm what changed. Those
values then apply to every later video.

- Font: any Google font on Fontsource with Thai glyphs works. Install it in `engine/` with
  `npm i @fontsource/<font-id>` (for example `@fontsource/prompt`), then set `"font"` to its
  family name.
- Pronunciation: if the user says a word sounds wrong, fix its Thai spelling in
  `say_glossary` (and in the current script), then regenerate the voice. When the Thai spelling
  itself was wrong, also add it to `say_fixes` (wrong -> right): `check.py` warns whenever a
  later script uses the wrong one again. The Studio's "แก้คำอ่าน" does both, and changes the word
  in every cue that waits for it.
- Voice: `tts.elevenlabs.voice_id`. On the free ElevenLabs plan, only premade voices and voices the
  user made themselves (Voice Design) work through the API; Voice Library voices return
  HTTP 402. If the measured speaking rate changes, update `tts.chars_per_sec`.
- Preview voice (the Studio's free voice before the real one): `tts.preview` is `"edge"` (the
  user's choice since 2026-12-06) or `"gemini"`. With no key or no quota left a Gemini preview
  falls back to Edge TTS by itself.
- Real voice: the profile's `tts.provider` (`"elevenlabs"`) unless a clip's script.json says
  `"tts": {"provider": "gemini"}`. The Studio's "พากย์เสียงจริง" dialog asks every time
  (ElevenLabs, credits; or Google Gemini, free daily quota) and saves the pick in script.json.
  Gemini (`tts.gemini.model` / `voice` / `style`, key `GEMINI_API_KEY` saved from the Studio's
  settings) reads the whole script in one request, the take is cut per line in the pause where whisper hears each line end (pause lengths alone when whisper cannot follow it)
  (a take the preview already made is reused), and words are spread evenly over each line. It
  reads one narrator only: a script with a `cast` needs ElevenLabs. Quota used up: HTTP 429.
- A one-off override for a single video goes in that video's `script.json` (`duration_sec`, or a
  `tts` block) instead of the profile.

## Making a video

1. **Read `profile.json`.** (`output_dir` may start with `~`, the home folder:
   `~/Desktop/Explainer` means `C:/Users/<name>/Desktop/Explainer`.) Note `duration_sec`, `tone`, `ending`, `ending_note`, `output_dir`,
   `tts.chars_per_sec`.
2. **Get the facts right.** For how-to topics, check the current steps, menu names and shortcuts
   (web search when unsure: UIs get renamed). Never invent numbers, benchmarks or results. A
   counter scene must show a real, sourced value or a clearly labelled example (label like
   `DEMO PC`).
3. **Write the script** to `<output_dir>/<type>/<slug>/script.json`: `<type>` is the clip's `style`
   folder (`explainer`, `documentary`, `editorial` or `viral`; `explainer` when there is no style),
   `slug` a short ASCII folder name such as `chrome-clear-cache`, unique across all types. Older clips
   may still sit at `<output_dir>/<slug>/`; finished videos are also linked into
   `<output_dir>/videos/<type>/` (the Studio does that). **Write it as the storyteller in `writing.md`** (read it first:
   hook, storytelling, pictures that tell the story, natural Thai, accuracy). Format below. Size it to the target length:
   about `(duration_sec - 1.5) * chars_per_sec` spoken characters in total (45 s ≈ 535 with Roger).
   For 45 s that is **6–8 lines** of about 70–95 characters each, so every scene gets 5–7
   seconds and the viewer can follow. Cut ideas rather than squeeze them: fewer, stronger points
   beat a complete list.
   Prepare every picture the scenes use too (repo captures, the user's images, and a still
   sketch of each drawing), then run `python engine/script_txt.py <project>` and
   `python engine/check.py <project>` (free; no voice yet) and fix every `ERROR`.
4. **Stop for the user's review. Always, for every video, before any voice or render.**
   - Send a notification when a notification tool is available (e.g. PushNotification):
     "บทคลิป <slug> เสร็จแล้ว รอตรวจ".
   - Send `script.txt` and every picture the scenes use (each `# ภาพ:` file, drawings as
     rendered still sketches) with the file-sending tool when available; otherwise give their
     full paths.
   - Say, in Thai: the script is ready; open `<project>/script.txt` to check and edit the
     lines (`พูด:` spoken, `จอ:` on screen; move, delete, or add `== ใหม่ ==` blocks); look at
     the pictures and say which to change; reply "โอเค" when done. Mention the estimated length
     and ElevenLabs credits from `check.py`.
   - End the turn and wait. Do not run `make.py` until the user approves.
   - When they reply: run `script_txt.py` first, apply their edits and picture changes, fix
     cues. If they changed pictures or anything beyond small wording fixes, show the changed
     parts again and wait for another OK.
5. **Check**: `python engine/make.py <project> --preview`. It syncs `script.txt`, validates the script, makes the voice
   (ElevenLabs, one request per line with the neighbouring lines as context; about one credit
   per character, and only lines whose `say` changed are voiced again), then writes `build/preview.png`, one still per scene. Fix every `ERROR`; fix
   warnings unless there is a reason not to. Look at the preview image: text must not
   overlap or run off-screen, each scene must read clearly.
6. **Length.** The preview prints the real length. If it misses the target by more than about
   15%, add or trim lines in `say` and run the preview again. Each rerun with changed text spends
   credits again, so get the length close on the first try.
7. **Render**: `python engine/make.py <project>` (about 1 minute for 80 s: 6 browser pages capture in parallel and the GPU encodes with NVENC, falling back to x264 on the CPU without one; `--workers N` changes the page count). It prints JSON
   with `frames_ok`, `lufs` and `peak_dbfs`; `frames_ok` must be true and loudness near the
   profile target.
8. **Report** the video path, its length, the script in brief, the credits used, and anything you
   could not verify. Send the MP4 to the user if a file-sending tool is available.

## script.json

```json
{
  "name": "chrome-clear-cache",
  "lines": [
    {
      "say": "เว็บโหลดช้า รูปไม่อัปเดตใช่มั้ย",
      "caption": "เว็บ[ช้า]?",
      "scene": { "type": "hero", "icon": "browser", "label": "CHROME · CACHE" }
    },
    {
      "say": "กด คอนโทรล ชิฟต์ อีเอสซี เพื่อเปิด ทาสก์ แมเนเจอร์",
      "caption": "เปิด [Task Manager]",
      "accentCue": "ทาสก์ แมเนเจอร์",
      "scene": { "type": "keys", "label": "SHORTCUT", "keys": [
        { "key": "Ctrl", "cue": "คอนโทรล" }, { "key": "Shift", "cue": "ชิฟต์" }, { "key": "ESC", "cue": "อีเอสซี" }
      ] }
    }
  ]
}
```

Per line:

- `say`: exactly what the voice reads. Thai, conversational, in the profile's `tone`.
  **Thai script only** (`profile.say_thai_only`): write every English word, brand, UI name and
  key as its Thai reading, so the voice pronounces it like a Thai speaker: `Task Manager` →
  `ทาสก์ แมเนเจอร์`, `Ctrl Shift Delete` → `คอนโทรล ชิฟต์ ดีลีท`, `Chrome` → `โครม`. Use
  `profile.say_glossary` for the spelling when the word is there, so it stays consistent across
  videos; add new words you transliterate to the glossary. Names of people, teams and places
  use the spelling Thai media use (search Thai news when the name is not in the glossary), never
  a spelling on the left of `profile.say_fixes`. Loanwords Thai people already write
  in Thai (แคช คุกกี้ แอป ไฟล์ เว็บ) stay as they are. Numbers may stay as digits.
- `caption`: the big on-screen words, usually 2–10 characters and never more than 16. Not a
  subtitle: pick the punchline of the line. On screen, English UI names stay in English as the
  viewer sees them in the app (`เปิด [Task Manager]`). Put the one stressed word in `[brackets]`; it turns
  accent-coloured, glows and lands with a "pop" exactly when it is spoken. At most one
  `[accent]` per caption.
  The part outside the brackets shows from the start of the line, alone, until the accent lands,
  so it must read as a setup on its own (`121 → [303]`, `ดูความเร็ว[รวม]`), never a dangling
  fragment like `ดู[...]` or `[...] เมก`. If no setup reads well, bracket the whole caption.
- `accentCue`: the phrase in `say` the accent should land on, whenever the accent text is not
  written the same way in `say`. Always needed for English accents, since `say` is Thai:
  caption `เปิด [Task Manager]` → `"accentCue": "ทาสก์ แมเนเจอร์"`.
- `scene`: the layout for this line (see below).

Every cue (`accentCue`, `[accent]` text, `cue` fields, item texts) must appear **verbatim** in
that line's `say`: that is how visuals sync to the voice. Labels, rows, steps and keys may show
English, but then their `cue` must be the Thai reading from `say`. `check.py` enforces both
rules: English letters in `say` are an error, and it suggests the glossary spelling.

### Scenes

All scenes share the dark style and the caption. Never use the same type twice in a row
(except `hero`); spread at least five different types across a video.

| type | use for | fields |
|---|---|---|
| `hero` | the hook, a single big idea, a warning | `icon`, `label` (small caps text) |
| `cards` | a list of things with a value, e.g. apps ON/OFF | `label`, `rows: [{name, value, icon?}]` (`icon`: a line icon for the row's meaning from the icon list, else a dot), optional `toggle: {cue, to}` flips every value at the cue |
| `checklist` | options to tick or leave | `label`, `items: [{text, cue?, check?}]`; ticks each item when its `cue` (default: `text`) is spoken; `check: false` leaves one unticked |
| `steps` | a menu path or numbered steps | `label`, `steps: [{text, cue?}]`; each lights when spoken; English `text` needs a Thai `cue` |
| `keys` | a keyboard shortcut | `label`, `keys: [{key, cue}]`; `cue` is the Thai reading in `say`, e.g. `{ "key": "Ctrl", "cue": "คอนโทรล" }` |
| `counter` | a real number changing | `label`, `from`, `to`, `unit`, `cue` (rolls when spoken) |
| `compare` | before/after, A vs B | `label`, `left: {title, value}`, `right: {title, value}`, `winner: "left"\|"right"`, `cue` |
| `image` | a screenshot or picture: repo pages, README images, the user's own images | `src` (path inside the project, e.g. `assets/repo-top.png`), optional `label`, optional `focus`: one `{x, y, w, h, cue}` or a list of them (fractions 0–1 of the image); each zooms to its region and outlines it when its `cue` is spoken. Tall images scroll down slowly by themselves |
| `video` | a GIF or video clip: README GIFs/videos (`assets/readme-media-N.gif`/`.mp4`), the user's own screen recordings | `src`, optional `start`/`end` (seconds in the source), `speed` (e.g. 2 = twice as fast), `delay` (seconds into the line before it starts), `loop` (default true; false holds the last frame), `label`, `focus` like `image`. Pick the segment so what is on screen matches what is said: look at the clip first (a 1-frame-per-second contact sheet) and line its moments up with the cue times |
| `art` | a drawn illustration (after the user approved the sketch) | `svg` (path in the project, e.g. `art/card.svg`; viewBox 700x420, classes `l` white line, `t` thin line, `a` accent line, `af` accent fill, `m` muted line, `dash` for a dashed path that should flow), optional `label`, `width` (px, default 960), `highlights: [{id, cue, effect, origin?}]`: `pop` (bounce + glow), `show` (hidden until the cue), `spin` (rotates; give `origin: [x, y]` for wheels and fans, in the coordinates of the element's parent group (before that group's `transform`)), `flow` (show + the `.dash` path inside runs). Every stroke draws itself in at the start of the line. `title` also takes `svg` + `highlights` to put a drawing above the name |
| `character` | the hook: a face or mascot that drops in with squash and stretch, then tilts its head | `src` (a transparent PNG, e.g. `assets/logo.png`), optional `size` (px, default 560), optional `collapse: {cue}`: a stack of code lines folds into one bright line on the cue ("50 lines → 1") |
| `title` | the topic reveal right after the hook: the name huge, its picture, a gold star badge | `title` (the name as shown, e.g. `Ponytail`), optional `src` + `size` (picture above the name), optional `titleCue` (word in `say` where the name slams in), optional `label`, optional `stars: {value, cue}` (a gold SVG star bounces in with sparks and the count rolls up to `value`, shown as 176k). `caption` is optional here |
| `grid` | counting units: goals, trophies, wins (sports stats) | `label`, `icon`: `ball`/`trophy`/`dot`, `cols` (default 10), `groups: [{label, count, color, cue}]` (one icon per unit, coloured by group, popping in on the group's cue; a legend with counts sits below), optional `total: true` (a big running count) |
| `podium` | values side by side: trophies by age, a podium, a ranking | `label`, `icon` (`trophy`/`ball`/`goldball`/`boot`/`supercup`/`schale`/`pokal`; each bar may set its own `icon` and `iconSize`), `bars: [{label, h (0-1 height), count (icons dropped on top), cue, win}]`, optional `svg` (a character drawing) + `figureOn` (bar index) + `mood` for a figure standing on that bar |
| `show` | a big moment, the hook of a sports or news clip: headline top-left over a full scene | `label` (small caps above), the line's `caption` is the headline (one `[accent]`, may be longer than 16 characters), `size`, `top`; usually with `bg`, `figure` and `confetti: true` (or a count); optional `flip: {from: "2001", to: "2026", cue, label, tag}` (a flip clock that rolls digit by digit on its cue) |
| `globe` | where things happen: a transfer, a tour, a war, where a product is made. A 3D earth (three.js) turns to each stop as it is spoken | `stops: [{country?, lat?, lon?, zoom?, pin?, cue}]`: turns to the stop on its `cue` and lights `country` in the accent colour (Natural Earth English name, e.g. `Thailand`, `United Kingdom`; common aliases and Thai names like `อังกฤษ` work); `lat`/`lon` aim at a city instead of the country's middle; `zoom` 1 = whole globe, 2–3 = a region (default 1); `pin` puts a label on the spot. Optional `arcs: [{from, to, cue, label?}]` (a country name or `[lat, lon]`) draw a raised line that grows between two places on its cue; `label` (top, default 300) and the caption (380) sit above the globe. Keep 1–3 stops per line; with an arc, zoom out enough (≤ 1.5) that both ends show |
| `cta` | the ending | `icon` (`bell` rings), optional `pill` text with `[accent]` and its `cue` |

**Backdrops.** Any scene (not only `story`) takes `bg`: a full-frame drawing (viewBox `0 0 1080 1920`) behind it,
such as a stadium, stage with spotlights, pitch, goal or gala. Keep the top third and the middle dark enough for the
caption and the scene's content to read. Character drawings in `title`, `art` and `podium` scenes may be detailed
and in colour (fills, gradients, shading), drawn with the same puppet conventions (`#mood-<name>` groups).

**Trophies must be recognisable.** Each competition gets its own shape and colour (league plate, cup, golden boot,
golden ball...); never one generic cup for everything. Add a new icon to `unitIcon` in `template.html` when a
competition has none yet.

**Award clips open on the award.** If the news is an award or a title, line 1 is a `show` hook of that moment (the
winner from behind lifting it on a stage, confetti, headline), then the story of how they got there, and the clip
ends by asking viewers whether it was deserved.

**Channel tag.** A small brand tag sits in the top-left corner of every scene when there is a channel name:
`profile.channels.explainer` (set in the Studio's settings, one default per style), or `"channel_name"` in one video's
`script.json`, which wins (`""` turns it off for that video). `profile.channel_name` is the older setting, still read.
Football clips use `"channel_name": "BEHIND THE PITCH"`.

**Player profiles in a World Cup year.** When a video introduces or reviews a player's season and that year had
a FIFA World Cup (or the season ran into one), include their World Cup numbers: goals, standout matches, how far
their team went, awards. Verify each one like any other fact.

**Footballers and other people.** Generate players with `python engine/player.py <out.svg> '<json>'`
(view `front` | `back` | `side`, skin, hair colour, hair `style`, kit colours, stripes, number, name; see the file's
docstring). Every player must be clearly recognisable by skin tone, hair colour and hairstyle, without imitating a
real face, and with no club or league logos. The main subject faces the viewer (`front`) or is shown in profile
(`side`, a running pose) when the scene is about them alone. Anyone they are compared or ranked against is drawn
from behind (`back`) with their name and number on the shirt; for a national team without a single player in the
facts, put the country's name on the back instead. Place them with `podium` bars (`bars[i].svg`, `height`, `mood`,
`figureCue`) or with `figure` on any scene: one `{svg, x, y (feet), height, mood, from: "left"|"right", cue}` or a list.

**Illustrations.** When a scene needs a drawing (no repo image fits, e.g. explaining hardware),
draw it as line-art SVG in the clip's style (white strokes, accent yellow for the part being
talked about) and **show the user a still sketch of every drawing before animating or
rendering**; build the real scene only after they approve. Text placed over lines or shapes
must sit in a pill or box with a solid background and border, never bare on top of strokes.

For any topic, the user may also give their own images; copy them into `<project>/assets/` and
use `image` scenes.

Icons: `laptop phone browser trash gear bell chat clock check warning lock wifi folder bolt search cpu ram doc gamepad film spark fan`.

Rows, items and steps: at most 4 per scene, each text short (under ~22 characters).

### Story shape (45 s)

Every video, 6–8 lines in total:

1. **Hook (line 1, the first 3 seconds): make them stop scrolling.** Not information: a
   surprise, a tension or a character. Good shapes: a character doing something unexpected
   ("ซีเนียร์คนนี้ไม่พูดสักคำ ลบโค้ดคุณเหลือบรรทัดเดียว"), a shocking before/after, a pain the
   viewer feels right now as a question. Never open with a plain fact like a star count.
   Use `character` when there is a face or mascot, otherwise `hero` or `compare`.
   **A clip about a person, band or team says their name as the first words of line 1, with
   their picture**, the hook fact after the name; never a mystery "ชายคนหนึ่ง..." opening.
2. **Topic reveal (line 2): name the thing, big.** `title` with the name, its picture and,
   for repos, the star badge. The viewer must know exactly what the video is about by second 8.
3. **The point (2–3 lines):** what it does and how, with the strongest real proof (a real
   before/after, the README image that shows it). One idea per line.
4. **Payoff (1 line):** `counter` or `compare` with a real number, or the extra tip.
5. **Ending (1 line):** follow `ending_note`. For `follow`: `cta` with `icon: "bell"`, e.g. pill
   `กด [ติดตาม] ไว้ ทิปหน้ามาอีก` with `cue` on the spoken word.

## Story episodes (animated short films)

For a story ("ทำหนังสั้น", "แอนิเมชันเป็นตอน"), every line is a `story` shot instead of an
explainer scene. Example project: `<output_dir>/explainer/zombie-kmutnb-ep1`.

- **Cast and voices.** `script.json` gets a top-level `cast`: `{ "<id>": { "name": "เต้",
  "elevenlabs": { "voice_id": "..." } } }`, plus one entry with `"narrator": true`. Each line has
  `"who": "<id>"`; `tts.py` then voices every line separately in its speaker's voice (same credits
  per character) and joins them with short pauses. Free plan: premade voices only.
- **Shot fields.** `bg` (full-frame drawing, viewBox `0 0 1080 1920`, floor around y 1460-1520),
  `cast: [{id, svg, x, y, scale, face: "left"|"right", mood, hidden, sway, z}]` (x, y = where the
  feet stand), `actions: [{who?, do, cue | at, dur, ...}]`, optional `speaker` (whose mouth moves;
  default the line's `who`) and `overlay: {title, tag, cue, top}` (episode title, "ติดตามตอนที่ 2").
- **Actions.** Actor: `enter {from, x?, run}`, `exit {to, run}`, `move {x, run}`, `jump`, `shake`,
  `mood {to}`, `turn {face}`, `show`, `hide`, `growl`. Shot: `camera {zoom, x, y}` (point to centre
  on), `shakecam`, `flash {color}`, `sfx {kind}` (`whoosh pop click tick hit growl step drone ring bang tear`;
  takes come from `engine/sfx_lib/`, made with Earshot by `engine/sfx_lib.py`).
  Every `cue` must be verbatim in `say`; `at` is seconds from the line start.
- **Puppet drawings** (`art/<name>.svg`, feet at the bottom centre of the viewBox, drawn facing
  right): `#mood-<name>` groups (one shown at a time; arms and eyes can live in them), `#mouth` and
  `#mouth-open` (lip-sync while that actor speaks), `.eye` (blinks). **Characters are in colour**
  (skin, hair, clothes); backgrounds stay line-art. Each character's palette sits on its root:
  `<svg ... style="--skin:#f0c49a;--hair:#2b1d16;--top:#2f5d9e;--bottom:#2f333b;--shoe:#18191c">`,
  used by the classes `skin hair top bottom shoe white ink inkf`, and for limbs a `limb` outline
  path under the same path with `limb-top`, `limb-bottom` or `limb-skin`. Background classes:
  `s` (filled, white outline), `l t a m d` lines, `wf af mf kf` fills, `flicker` for a failing
  light, `glow`/`wglow`. Reuse the same character files in every episode so they stay
  on-model.
- **Captions** in story shots are subtitles: the full spoken sentence as the viewer should read
  it (`มจพ.` on screen while `say` reads `มอจอพอ`), with one `[accent]`; no 16-character limit.
- **Storyboard before the voice.** `python engine/make.py <project> --storyboard` renders the
  contact sheet from estimated timings without spending credits. Send that `build/preview.png`
  with `script.txt` at the review stop (step 4); it replaces separate sketches for story shots.
- Length: 1-minute episodes, about 10-12 lines; end on a cliffhanger that sets up the next
  episode.

## Topics about a GitHub repository

When the topic is a repo (a name like "repo ponytail", or a github.com link), the video must
show the real thing:

1. Find the exact repository. If the name is ambiguous (several repos share it), pick the
   clearly most popular match only when it is obvious; otherwise ask the user for the link
   before spending credits.
2. Capture it: `node engine/capture.mjs <project> https://github.com/<owner>/<repo>`. It writes
   screenshots to `<project>/assets/` and `assets/manifest.json` (description, stars, forks, and
   each shot's kind and size): `repo-top` (name, star/fork buttons, file list), `repo-about`,
   `repo-files`, `readme-top` (tall, scrolls), `readme-image-N` (real images from the README),
   `readme-code` (first code block, often the install command), `readme-media-N.gif`/`.mp4`
   (animated GIFs and videos from the README, with their duration; use them in `video` scenes,
   they are usually the strongest proof that the tool works).
3. Look at the screenshots before writing (read the PNGs). Use what they really show; facts in
   `say` come from the README and the page, not guesses.
4. Use `assets/logo.png` (kind `logo`, transparent) for the `character` hook and the `title`
   reveal when the repo has a logo or mascot. Then use at least 2 `image` scenes: README images
   whose alt text (in `manifest.json`) matches the point being made, and the code block for
   "how to install". Use `focus` on the part being
   talked about (the star count, the install command), with the region measured from the
   screenshot. Mix the image scenes with the regular scenes; never two image scenes in a row.
5. **Install on every platform the README supports, not just one.** Read the README's install
   section (and INSTALL.md if it points there) and say which agents it works with, e.g.
   "ติดตั้งได้ทั้งคล็อดโค้ด และโคเด็กซ์". Show each platform's command: one `steps` scene
   with a row per platform, or an `image` of the install section with a `focus` per platform.
   If there are many (Cursor, Gemini, Copilot…), name the two main ones and say the rest are
   listed in the README. Never imply a repo is Claude Code only when it is not.
6. Stars and numbers come from `manifest.json` (read on the day of capture; say "ตอนนี้"). Show
   stars with the `title` scene's `stars` badge (a gold star, not an outline on a screenshot).
7. Only screenshots of the repo page and images the user supplies go in the video. Never pull
   images from other sites.

## Documentary videos (real photos and clips)

A second style: a story told with real web photos and short real clips instead of drawings,
like Thai football story channels (inspiration only; never copy another channel's look, logo
or edited footage). Use it when the user asks for a real-photo story, or a Studio message
carries `[สไตล์ สารคดี]`.

**Fixed rules**
- **A story about a person, team or band names them in the first 3 seconds** (same rule as the
  editorial style, the user 2026-12-11): line 1's `say` starts with the name, the `headline`
  carries the name, and line 1's picture or clip shows them so a stranger knows who it is. Never
  open on "ชายคนหนึ่ง..." or a place; the hook fact follows the name in the same line.
- At most 180 s; aim for `profile.documentary.duration_sec` (150) unless the story is small.
- Every project exports **both** 1080x1920 and 1920x1080 from one script and one voice.
- Clips are always muted; no music. Voice and the usual sound effects only.
- Subtitles (the spoken line) are always on in 9:16; `"subtitles_16x9": false` hides them in 16:9.
  There is no big kinetic caption: on-screen words come from name tags, quotes, numbers, tables.
- `@handle` pill burned into every frame, centred at the bottom: `"channel_handle"` in
  script.json, else `profile.channels.documentary` (the Studio's settings), else the older
  `profile.documentary.channel_handle`. Football: `"@BehindThePitch"`.
- **Mix: about 40% clips, 40% photos, 10% graphics, 10% drawings.** Graphics are number, table,
  chapter (and quote without a picture); drawings are `drawing` scenes (an SVG you draw: a
  formation board, a timeline, a map, a simple diagram; never a drawn replay of a real match
  moment). Clips and photos play full screen, never in a frame (news look). `check.py` warns when
  clips or photos fall under 30% or go over 55%, or there is no drawing (8+ lines).
- **News look** (the default, `"look": "news"`; `"look": "classic"` brings back tilted print
  frames and paper tears): sports-news style. `"headline"` (script.json, ≤ about 40 characters,
  `[words]` in yellow) shows big with a heavy black outline over line 1, under a red `"kicker"`
  pill ("ข่าวด่วน", "อัปเดต", "ย้อนตำนาน"); any line may carry its own `"headline"` for a big
  turn. Name tags are red pills. Cuts are a red swipe (`"transition": "fade"` or `"tear"` to
  change). Every scene with someone else's picture or clip shows **"ที่มา: <credit>"** in the top
  right: the YouTube channel for clips (`media.py clip` records it; `media.py credits <project>`
  fills older projects), the author for Commons photos, else the site; a scene's `"source"`
  overrides it. Take style cues from Thai football news channels only; never copy a channel's
  name, logo or graphics.
- No sure photo for a moment? Use a clip of that player (or team) **from that period, in that
  team's kit**: highlights of that season, a goal, a celebration, training. Only when neither a
  sure photo nor a sure clip exists, leave the scene's `media` as `null` with
  `"missing": "<what is needed, in Thai>"`; the Studio flags it for the user. Never fill the gap
  with a drawing or a doubtful picture.

**script.json**

```json
{
  "name": "manutd-after-fergie", "style": "documentary", "channel_handle": "@BehindThePitch",
  "formats": [{ "width": 1080, "height": 1920 }, { "width": 1920, "height": 1080 }],
  "keep_words": ["แมนเชสเตอร์ ยูไนเต็ด"],
  "lines": [
    { "say": "...", "scene": { "type": "photo", "media": "media/moyes-2013.jpg", "label": "เดวิด มอยส์", "role": "ผู้จัดการทีม 2013–2014" } }
  ]
}
```

Scenes change with a red swipe in the news look, a paper tear in the classic look (the old
picture rips in two and pulls apart); `"transition": "fade"` | `"tear"` | `"wipe"` picks one.
`say` follows the normal rules (Thai script only, glossary spellings). `keep_words`: names the
subtitles must never split across rows (studio.json `names` and the glossary are kept already).
Scene types (media paths are inside the project, under `media/`):

| type | use for | fields |
|---|---|---|
| `photo` | one real photo: full screen in the news look, a white print border in the classic look | `media`, optional `label` + `role` (yellow name tag), `focus: {x, y}` (0–1 point of the picture kept in the middle of the frame, e.g. the face; default upper third), `move: "out"` (zoom out instead of in), `cue` (tag lands on it) |
| `clip` | most scenes: a short muted clip, full screen, darkened under the subtitles | `media` (mp4 from `media.py clip`), `moment` (the second in the file the key action happens: the ball going in; the scene then shows the part leading to it, see below), `start`/`end` (seconds in the file), `speed`, `focus`, `label` (tag top-left), `fit: "cover"` (see below) |
| `full` | the opening hook, a big moment: full-bleed photo or clip | `media`, optional `label`, `focus` |
| `person` | a person cut out of the background, with a name tag | `media` (the `-cut.png` from `media.py cutout`), `name` (≤24), `role` (≤32), `cue` |
| `quote` | something someone said | `text` (Thai, ≤60), `en` (the original words), `by` (≤32), optional `media` (their photo, or a clip) |
| `number` | one striking number | `value` ("30", counts up when whole), `label` (≤28), `sub`, optional `media` (photo or clip, dimmed behind), `cue` |
| `around` | a subject and who/what surrounds it (clubs chasing a player) | `media` (centre, a cut-out works best), `items: [{media, label (≤16)}]` up to 6, `cue` |
| `table` | standings, a short list of numbers | `title`, `columns`, `rows` (≤6, cells ≤16), `highlight` (row index), `cue` |
| `chapter` | a chapter card between parts of the story | `label` ("บทที่ 2"), `title` |
| `drawing` | about 10% of scenes: something drawn (formation, timeline, map, transfer path) | `svg` (your file in the project, e.g. `art/plan.svg`, any viewBox; stroked shapes draw themselves in, filled shapes and text fade in after), optional `title`, `cue` |

**Wide clips on a tall screen.** In 9:16, a 16:9 clip (or wide photo) in a `clip`/`full` scene that
is a **wide shot** shows big across the middle (sides trimmed a little) with its top and bottom
fading into a dark blurred copy, so a penalty keeps both the taker and the goal. A **close-up**
fills the tall screen, cropped around the person. `media.py clip` and `media.py use` decide this by themselves (`media.py analyze <project>` redoes
it for every file; results in `media/analysis.json`). The person's head becomes `focus`, so every
crop (clips, photos, the editorial picture boxes) keeps the face in frame. Override per scene: `"fit": "cover"` (always fill) or
`"fit": "wide"` (always the soft wide view). **Sharpness:** use clips of 1080p (at least 1280
wide), cut-outs from photos at least ~700 px tall, framed photos at least ~600 px on the short
side; `check.py` warns about anything smaller ("will look blurry").

**Little match footage: at most ~12 s of clips in a whole video** (`profile.documentary.footage_sec`).
Rights holders (Premier League highlights and the like) let a Short use their footage only up to a
length they set; past it YouTube blocks the Short worldwide (a 72 s clip with ~25 s of match
footage was blocked). So a clip scene is only the moment: a short line of 2–4 s (about 25–45
spoken characters), `moment` on the goal, and the story around it (what led up to it, what it
means, the reaction) goes on the next line over a photo, a number or a drawing. Split a long goal
line in two rather than hold the clip. Clips behind a `quote` or `number` count too; prefer photos
there. The 40% clips in the mix is a share of scenes, not of seconds: many short clip scenes, all
quick. `check.py` warns past the limit and names the clip lines over 4 s.

**Never cut off the goal.** A scene lasts only as long as its line (4–6 s) while a clip is often
longer, so played from the top the end never shows, and the end is where the goal is. After
cutting a clip, run `media.py frames <project> <clip>` (two frames a second, stamped with the
second) and **Read it**: find the frame where the ball goes in (the save, the tackle, the red card)
and give the scene `"moment": <that second>`. The part shown is then picked to reach it about 60%
into the scene and hold the last frame. `check.py` warns about a clip longer than its scene with
no `moment`/`start`. A scene about a goal must show that goal, never only the build-up or the
celebration. Highlight videos cut straight to the next chance: if the sheet shows a cut to
another play soon after the moment, give `start`/`end` instead so the scene ends before it.

A cut every 3–6 seconds: about one line per picture; split long lines rather than hold one
still for more than ~8 s. Mix at least four scene types.

**Finding pictures: `python engine/media.py`** (all output JSON; candidates land in
`<project>/media/cand/`, and `media/sources.json` records where every file came from)

1. For each scene, get 3–6 candidates: `media.py commons <project> "<query>"` (Wikimedia
   Commons, free licences), `media.py grab <project> <article URL>` (the main photos of a news
   or Wikipedia page you found with web search), `media.py url <project> <image URL> --page <page>`.
2. Look at them: `media.py sheet <project> media/cand/a.jpg media/cand/b.jpg ...` and **Read the
   sheet**. Keep only pictures that certainly show the right person, team, match and year, with
   no watermark and at least 480 px. Compare faces with a picture you trust when unsure.
3. `media.py use <project> media/cand/<file> <scene#> [--as <name>]` moves it into `media/`.
   Leave the other candidates in `media/cand/`: the user can swap to them in the Studio.
4. People for `person` / `around`: `media.py cutout <project> media/<file>` (about 30 s each).
5. Clips (most of the video): `media.py yt <project> "<query>"` (search, e.g. "Arda Güler
   Fenerbahçe 2022-23 goals"), `media.py yt-sheet <project> <url>` (a timestamped storyboard;
   Read it to pick the seconds), `media.py clip <project> <url> <start> <end>` (3–8 s, muted).
   Check on the storyboard that the player is on screen, in the right kit and the right era
   for what the line says. Only match, press-conference, training or official footage; never
   other creators' edits or the user's reference videos.

Then `python engine/script_txt.py <project>`, `python engine/check.py <project>` (it errors on
missing pictures, unreadable files, files without a source, over-long text, over 180 s), and
`python studio/snap.py <project> <scenes>` (both sizes) and Read every still: faces right, no
text out of its box, nothing under the subtitles. `make.py` renders `<name>-1080x1920.mp4` and
`<name>-1920x1080.mp4`; `make.py --preview` writes `build/preview-<size>.png`.

## Editorial videos (magazine collage, music history)

A third style for an artist's, band's or song's story: a magazine page on a dotted grid, paper /
black / one band colour, big condensed type (Anton for Latin, Kanit Black for Thai), halftone and
duotone photos, white-bordered stickers, real MV footage, and **the real song's hook** whenever a
famous song is named. Use it when the user asks for this look or a Studio message carries
`[สไตล์ นิตยสาร]`. Template: `engine/editorial.html`.

**Fixed rules**
- Like a documentary, every project exports **both** 1080x1920 (first; the Studio previews it by
  default) and 1920x1080 from one script and one voice: script.json `"style": "editorial"`,
  `"formats": [{"width": 1080, "height": 1920}, {"width": 1920, "height": 1080}]` (the default when
  omitted). The template has its own layout for each shape; hand tweaks are kept per size
  (`tweaks@1080x1920`). Check both sizes with snap.py.
- **Name the artist in the first 3 seconds** (the user, 2026-12-11: every clip opened on
  "เด็กหนุ่มคนหนึ่ง..." over a station photo, and nobody knew whose story it was without reading
  the post). The general "hook before topic reveal" order does **not** apply here: line 1 is a
  `title` scene whose `say` **starts with the artist's name**, prints the name huge (`title`,
  `titleCue` on the name), and shows the artist's most recognisable photo or footage (the face
  at their famous peak: never a place, a building, a record or an object). The hook rides in the
  same line right after the name: name + the surprising fact ("เดอะโรลลิงสโตนส์ วงร็อกที่เล่นมา
  หกสิบปี ทุกอย่างเริ่มจากแผ่นเสียงสองแผ่น บนชานชาลารถไฟ"). The story from the beginning starts
  at line 2. script.json carries `"artist": {"say": "เดอะโรลลิงสโตนส์", "show": "THE ROLLING STONES"}`
  and `check.py` errors when line 1 does not say it within 2.5 s or print it. Read line 1's picture
  before the review stop: a stranger must recognise the artist from it.
- At most 180 s (`check.py` counts the song breaks too); the length the user picked, else about 75 s.
- `"theme": {"paper", "ink", "accent"}` in the artist's colours (2Pac: cream / black / bandana red).
- **Song hooks.** A line that names a famous song ends on the song's name, and carries
  `"song": {"media": "media/audio/<id>.m4a", "start": <s>, "hold": 4, "fade": 1}`.
  The voice stops after the line, the hook plays at full level for `hold` seconds (3–5), then fades
  out over `fade` while the next line is already speaking (`tts.py` leaves the gap, `songs.py`
  builds `build/songs.wav`, `render.mjs` mixes it; the Studio preview plays it too). Use the scene
  type `song` there.
- **Song level is automatic.** `songs.py` measures each hook (EBU R128 over its `hold` seconds) and
  the voice, and sets every hook `profile.song_over_voice_db` (2 dB) above the narration, whatever
  the source file's own level. Never set a `gain` (old scripts' `gain` is ignored); only when the
  user says one hook is too loud or soft, nudge it with `"trim_db"` on that song.
- **Which part of the song.** The few seconds anyone knows in one second, never a verse line:
  - the **chorus hook**, usually the line with the title ("Billie Jean is not my lover", "We are
    the champions, my friends", "No woman, no cry"), the first time it is sung;
  - or the **signature riff** when the song is famous for it before anyone sings (Smells Like
    Teen Spirit's guitar riff, Come As You Are's riff, Seven Nation Army): start where the full
    riff comes in, the `intro` or first `repeat` candidate.
  Find the studio recording ("<artist> <song> official audio", or the "<artist> - Topic" upload),
  not a music video with a talking intro or a live take, then run
  `python engine/media.py song <project> <url> --title "<song>" --hook "<the hook lyric as you know it>"`.
  It prints `hooks`, best first: `hook` is the first time the song sings something like your
  `--hook` (whisper mishears sung words, so it matches loosely; later times are listed in its
  `why`), skipping times it is sung softer than the full chorus (a cappella or a quiet first chorus,
  more than 3 dB under the loudest time: Whitney's "I will always love you" is the 3:09 band-in
  chorus, not the 0:42 a cappella one), then `title`, `chorus`, `repeat` (a loud section the music repeats) and `intro` (the
  instrumental opening, for riff songs). Take the `hook` start for a chorus, the `intro`/`repeat`
  start for a riff. Read its `lyric`: when it is not the hook you meant, take the next time in
  `why` or the `title`/`chorus` candidate, never a verse line.
- No subtitles: the words on screen are the caption (`setup [accent] tail`) and labels.
- Timing: each part lands when the voice says it. The setup waits for its words (or the start of
  one of them: `หนีไป` lands on `หนีความรุนแรง`), the accent on its cue, the tail after it. So the
  setup must be words from `say`, and a phrase that reads on its own (`ยกกระเป๋า [ที่สนามบิน]`,
  never `ยก [กระเป๋า]`): a lone short word on screen means nothing while it waits. `check.py` warns
  on both.
- Never an empty screen: when a words-only scene (`type`, `number` without a picture) has its words
  late in the line, give it a related `media` picture. It shows big from the start and shrinks to
  its corner when the words land. Without one the template fills the wait with a huge outlined
  `labelSub` year (or `label` place), which is only a fallback. `check.py` warns when the words land
  more than ~1.5 s in.
- Channel: an `@handle` pill centred low on every frame: `"channel_handle"` in script.json, else
  `profile.channels.editorial`; none when both are empty.
- Footage: official MVs, live and interview clips only (`media.py yt / yt-sheet / clip`); stills are
  frames cut from those clips (record them in `media/sources.json`) or free photos from Commons.

**Scene types** (all take `label` (red chip) + `labelSub`, `media` (picture or clip), `focus`,
`start`/`end` for clips, `bg`: `paper`/`dark`/`red` to override the default, and `mood`)

**`mood` sets the sound effects of the scene. Give every scene one that fits what the line says:**
- `calm` (the default): telling the story. Soft cuts and accents, no click on every word.
- `dark`: death, loss, grief, prison, a tragedy. No pops, clicks or ticks; a soft whoosh, a low
  sinking boom on the big word, a quiet drone under the scene.
- `tense`: danger, a feud, a threat, a mystery building. A drone under the scene, heavy hits.
- `hype`: a record, an award, a peak, a triumph. Big cinematic impacts and every accent.
Never put playful sounds on a sad line: a scene about a death is `dark`, even inside a fun clip.

| type | default bg | use for | fields |
|---|---|---|---|
| `cover` | dark | the hook | `rows` (stacked Thai lines; the caption's accent comes below, huge), `stamp` + `stampCue`, `fig` (small caption under the sticker) |
| `title` | paper | line 1: the name reveal | `title` (huge Latin), `titleCue`, `name`, `years`; duotone photo on the left half; `tone: "color"` when the duotone hides the face (line 1 must be recognisable) |
| `photo` | paper | a fact with a picture | `side`: `left`/`right`, `tone` (`ht` halftone, `duo`, `mono`, `color`), `fig` |
| `footage` | dark | real footage full screen | `tone` (default `mono`) |
| `song` | dark | the song moment (with `"song"` on the line) | `title`, `year`; a record spins, the title slams in on the accent, flashes when the hook hits |
| `number` | red | one big number counting up | `value`, `cue`, `rows` (two Thai lines), optional sticker `media`, `fig` |
| `type` | dark | words only (dates, turning points) | the caption's accent is huge; `media`: a related picture, big while the words wait, then a small sticker |
| `cta` | paper | the ending | `pills: [{text, cue}]` (comment / follow), optional sticker `media` |

Cuts are a red-and-black panel wipe with a whoosh (soft in a `dark` scene). Thai inside a Latin display line is set in Kanit
Black automatically. Check every scene with `python studio/snap.py <project> <n...>`.

## Viral footage stories (real viral clips, about 60 s)

A fourth style: one real viral story (an animal moment, a rescue, a strange place, a kind act) told
over its own footage, 9:16, **at most 40 s** (aim for about 36 s; `check.py` errors past 40). Template: `engine/viral.html`. Use it when the user asks for
this kind of clip, names a category ("ทำคลิปไวรัล หมวดสัตว์"), or a Studio message carries
`[สไตล์ ไวรัล]`. Inspiration: viral-clip story channels; never copy another channel's name,
logo, graphics or edit, and never re-use another creator's already-edited version of a story.
**Never repeat a story.** `media.py used x` lists every viral clip made so far, deleted ones too (kept in `<output_dir>/videos/made.json`, or only the name of their video in `videos/viral/`) (topic, story, source
videos); `stories` already leaves those videos out. The Studio's topic box is optional for this
style: left empty, the message says เลือกเรื่องไวรัลเอง, so search every category (`stories <project>
any`), pick the strongest unused story and build it without asking first.

**Copyright, said plainly to the user every time.** The footage belongs to whoever filmed it or to
the agency that licenses it (ViralHog, Jukin, Storyful, Newsflare, Latest Sightings…). Those
agencies run Content ID: a video built on their clip may be claimed (revenue goes to them) or
blocked. Prefer clips marked Creative Commons (`media.py yt --cc`), but a CC mark on a re-upload
proves nothing: only the original filmer's upload counts. Every scene shows "ที่มา: <channel>".
`check.py` lists the sources that are not CC. Tell the user which agency owns the clip before the
review stop, so they choose knowingly.

**1. Find the story (offer 3).**
- `python engine/media.py stories <project> <category> [--cc]` (categories: animals, cats, dogs,
  funny, places, kindness, nature, or any words): most-viewed YouTube videos for the category.
  Also web-search for viral stories in that category (Reddit threads, news "video goes viral").
  Reddit's API refuses scripts here: find Reddit stories through web search only.
- Skip compilations ("Top 10…", "Part 37") and other channels' story edits: a story is **one
  event** with its **original footage**, at least ~20 s of it, 720p or better.
- Check every story against news reports (who, where, when, what happened after). Never invent a
  name, place, year or ending; leave out what no source confirms.
- Offer the user **3** stories in Thai: one line each with the hook, the footage source and
  length, and how sure the facts are. Wait for their pick.

**2. Get the footage.** `media.py clip <project> <url> <start> <end>` (cut the whole usable part,
the credit and licence are recorded), then look at it second by second:
`media.py frames <project> <clip>` (or an ffmpeg 1-fps sheet of the part that matters) and **Read
it**. Note the second of each beat: the setup, the key action (the punch, the jump, the save),
the reaction, the ending. A second angle or the uploader's own slow-motion replay is worth
cutting too: replays are where the slow-motion shots come from.

**3. Script.** 9–12 lines, about `(36 - 1.5) * chars_per_sec` spoken characters (≈ 420 with
Roger). **One line = one shot of 2–4 s**; the picture changes every line. Cut the story to its
spine: the hook, the build-up in one or two lines, the key action, the reaction, one fact about
what happened after, the like.
- Line 1 (the hook, 0.00 s): the key moment itself, or the tension right before it, with a `mark`
  on the subject from the first frame. Never open on the build-up.
- Then back to the start of the story, the build-up, the key action (slowed down, punched in,
  frozen on the word that lands), the reaction, what happened after (from the news), and the
  ending: one line asking the viewer something about the story, then the like.
- Write as the storyteller in `writing.md`: short spoken Thai, no English letters in `say`.
- **Never cut the key action.** Show it unbroken from the wind-up to the reaction, across as many
  lines as it takes. `check.py` lists every jump between back-to-back lines on one clip: Read those
  seconds on the frames sheet before accepting a jump.
- **No footage twice**: each line shows seconds of the clip no other line shows (`check.py`
  warns). Plan the seconds before writing: a line of 4 s at speed 1 uses 4 s of footage; at 0.5 it
  uses 2 s.

**script.json**

```json
{
  "name": "kangaroo-punch", "style": "viral", "mark_style": "red-arrow",
  "keep_words": ["เกร็ก ทองกินส์"],
  "lines": [
    { "say": "จิงโจ้ตัวนี้ กำลังล็อกคอหมา ไม่ยอมปล่อย",
      "scene": { "type": "clip", "media": "media/clip-xyz-0.mp4", "start": 23.5,
                 "mark": { "path": [[0, 0.47, 0.62], [3, 0.3, 0.62]] }, "hl": ["ล็อกคอหมา"] } },
    { "say": "แล้วเขาก็ต่อยเข้าหน้าจิงโจ้เต็มๆ",
      "scene": { "type": "clip", "media": "media/clip-xyz-0.mp4", "start": 32, "speed": 0.4,
                 "punch": { "cue": "ต่อย", "zoom": 1.6, "x": 0.5, "y": 0.45 }, "freeze": { "cue": "เต็มๆ" } } },
    { "say": "ถ้าเป็นคุณ จะกล้าช่วยแบบเขามั้ย กดไลก์ไว้ แล้วไปดูเรื่องต่อไปกัน",
      "scene": { "type": "clip", "media": "media/clip-xyz-0.mp4", "start": 64.5, "like": { "cue": "กดไลก์" } } }
  ]
}
```

Scene types: `clip` (a video) or `photo` (a still). Fields:

| field | what it does |
|---|---|
| `media`, `start`, `end`, `moment` | the footage and which seconds (as in documentaries; a clip holds its last frame, `"loop": true` loops it) |
| `moment` + `momentCue` | **the key action pinned to a word**: `moment` is the second in the file it happens (the fist landing, measured on a 4-fps `--grid` sheet), `momentCue` the word in `say` it must land on (`"ต่อย"`). Always use this on the key-action line instead of guessing `start`: a guessed start once froze 0.2 s before the punch and the punch never showed. `freeze` must come after the moment (`check.py` errors) |
| `speed` | 0.25–3: `0.4`–`0.6` slow motion on the key action, `1.5`–`2` to rush through a walk-up |
| `mark` | a circle or arrow on the subject: `x`, `y` (0–1 of the picture), `r` (radius, fraction of its width, default 0.11), `cue` or `at` (default: the line's start), `until` (cue), `path: [[seconds into the line, x, y], …]` to follow a moving subject, `style` to override. **Line 1 must have one from frame 0** (`check.py` errors). **Measure, never guess:** `media.py frames <project> <clip> --from <start> --to <end> --fps 1 --grid` draws a 0–1 grid on each second (with `speed`, one second of the line covers `speed` seconds of the file); Read it, write the path, then check stills |
| `punch` | a fast zoom-in on the action with a jolt and an impact sound: `cue`/`at`, `zoom` (1.3–1.7), `x`, `y` (the point to zoom into), optional `out` (cue to zoom back); one or a list |
| `freeze` | `{cue}`: the picture stops on that word with a white flash and a low boom |
| `hl` | words of `say` whose caption turns yellow (names, the key verb): one or two per line |
| `sfx` | extra beats: `[{kind, cue, gain}]` (`growl`, `hit`, `bang`, `ding`, `whoosh`…) |
| `focus`, `pan` | the footage **fills the whole 9:16 screen** (a 16:9 clip shows about a third of its width): `focus: {x, y}` is the point kept in the middle (0–1 of the picture; default from `media.py analyze`), `pan: [[seconds into the line, x], …]` slides the crop to follow a moving subject. Measure them from the `--grid` sheet like a mark, and check stills: the subject must stay on screen |
| `fit`, `band` | `"band"` (or `"wide"`): when filling the screen would crop away the key action (two subjects far apart, a wide scene): the footage sits in a band across the middle over a blurred copy of itself. `band` is the band's height as a fraction of the screen (0.25–1, default 0.6). Look at the `--grid` sheet: if the subject and what it reacts to do not both fit a 9:16 crop, use the band |
| `blur` | `{y, h, x?, w?}` (0–1 of the picture): blurs a strip of the footage, for subtitles or a watermark burned into the source. Our own subtitles then sit on that strip, covering it. Find the strip on the `--grid` sheet |
| `like` | on the last line: `{cue, x?, y?, text?}`: a finger taps the footage twice and a red heart pops there and floats up with small hearts, like a double-tap like on TikTok. `x` (0–1, default 0.5) and `y` (pixels, default 880) place the tap; keep it off the subject's face |

**Tone: exciting, "wow".** Tell it like an excited friend who cannot wait to show you: line 1 drops the viewer straight into the wildest moment with a shock or a question (ใครจะไปคิดว่า… / ดูดีๆ นะ… / นี่มันอะไรกัน!), then short punchy lines that build up (แต่แล้ว… / จู่ๆ… / และนี่คือจุดที่ทุกคนต้องอึ้ง), one wow word on the key moment (ว้าว! / โอ้โห! / เต็มๆ!), never a flat report of facts. Sound effects come by themselves (a bottle pop opens every clip; each mark, punch and freeze has its own sound); add "sfx" only for a beat the footage itself needs.
Sounds (viral.html, takes in `engine/sfx_lib/`, made with Earshot by `sfx_lib.py`): **few, on
purpose**: the user found the old set "ไม่ได้เรื่อง" and the next one (a sound on every cut, mark,
punch, freeze and tap) far too busy. Now only: `bottle_open` (cork/bottle) at 0 s, the clip's first
mark (`mark_arrow` arrow/hit, `mark_circle` teleport/in, `mark_ring` gem/sparkle), one `riser` into
a hit on the first punch or freeze (`punch_hit` hit/crit, `freeze_hit` boom/deep), and `heart_pop`
on the double-tap ending. Add a line's own `sfx` only when the footage truly needs one.

Script-level: **no music by default** (voice and sound effects only; the user turned it off).
Only when the user asks for music: `"music"`: `warm` (kindness, cute), `playful` (funny), `tense`
(danger, a chase) or `epic` (a rescue, a fight back), composed by `engine/music.py`, nobody's
copyright, ducked under the voice. `"mark_style"`: `neon-circle`, `red-arrow`, `yellow-circle`, `cyan-ring`,
`pink-arrow`; **use a different one from the last viral clip** (left out, one is picked from the
name). Subtitles come from `say` by themselves: a short phrase at a time (up to ~24 characters,
broken at the spaces in `say`), small white text with a thin black outline, low on the screen
like a phone clip's own captions: no `caption` field. So put a space in `say` wherever a
subtitle may break. The `@handle` pill comes from `profile.channels.viral` (set in the Studio's
settings), else script.json `"channel_handle"`; none set, no pill. `"category"` (`animals`,
`cats`, `dogs`, `funny`, `places`, `kindness`, `nature`…) sets the tone of the post text: the
caption is one short line (at most 60 characters) in that category's tone, then 1-2 emoji and 3
hashtags; the YouTube title is the same kind of line.

**4. Review stop** as usual (step 4 of "Making a video"): `script.txt`, stills of every scene
(`python studio/snap.py <project> all`, Read them: the mark on the subject, the action in frame,
captions readable), the footage owner and licence, the estimated length and credits. A free draft:
`python studio/voice.py <project>` then `python engine/make.py <project> --free-voice --draft`.
Then the real voice and `make.py` as usual; the output is `<name>.mp4` (9:16 only, at most 40 s).

## Town stories (blocky 3D, "ในเมืองนี้…")

A fifth style: an original short story set in a town with one strange rule ("ในเมืองนี้ เงาฆ่าเจ้าของได้"),
told in moving 3D shots of blocky toy-like characters, **one shot per line**, big karaoke subtitles,
a title kept at the top, and a twist at the end. 9:16, about 60 s (`check.py` errors past 75). Use it
when the user asks for "ในเมืองนี้…" stories, Roblox-like story shorts, or a Studio message carries
`[สไตล์ เมือง3D]`. Inspiration: blocky-avatar story channels; never copy a channel's episodes, maps
or characters. Characters are Roblox-style R15 avatars dressed in free Roblox catalog items (below);
sets, cameras and lights are built by `engine/town/kit.py` (Blender, headless).

**Story.** 12–16 lines, about `(60 - 1.5) * chars_per_sec` spoken characters. Line 1 states the town's
rule as the hook (ในเมืองนี้ …). Then: what the rule does to people (show it happen once), the one
person it does not fit, what everyone thinks, the turn, and the **twist** that re-reads everything
before it. Last line: a question to the viewer + follow. Write as the storyteller in `writing.md`.
Original stories only: never retell another creator's episode.

**Characters first: sheet, approval, lock (never skip).** The production order is: read the story →
list every character → design each one (protagonist designed for *this* story: its setting, genre,
personality, job and role, never a generic hero) → `town.py <project> --sheet` → check → **stop for
the user's approval** → `town.py <project> --approve` (locks the designs) → only then the storyboard
stills and shots (`town.py` refuses to render them before the lock, and again whenever an actor's
look changes after it).
- Each actor in `actors` needs `name`, `role`, `personality`, `identity` (what viewers remember), and
  optionally `special`; exactly one has `"protagonist": true`.
- Every character must look different in shape, not only colour: `check.py` errors when two actors
  differ in fewer than 3 shape features (build, hair style, eyes, brows, face extras, top kind or
  pattern, bottom, accessories) or wear the same top colour, and when the protagonist resembles one
  from an earlier episode (`<output_dir>/town/characters.json`, the registry `--approve` keeps).
- `--sheet` renders every actor from the front, three-quarter, side, back and a face close-up and lays
  them out with every field in `characters.png` (all characters together) and `characters.md`.
  **Read `characters.png`** before showing it: no two alike, the protagonist fits the story.
- **Assets: Roblox R15 avatars in free catalog items** (the user's decision, 2026-12-09: any look is
  fine as long as the item is free). An actor with a `"roblox"` block becomes an R15 blocky body
  (`engine/town/r15.py`) wearing real catalog items that `engine/town/rbx.py` downloads straight from
  Roblox's asset servers into `build/town/rbx/<actor>/` (no Roblox Studio needed):
  `"roblox": {"shirt": id, "pants": id, "tshirt": id, "accessories": [id, …], "draw": ["hair", "bow", …]}`.
  - Find items with `python engine/town/rbx.py browse <hair|hat|face_acc|back|neck|shirt|pants|tshirt> <keyword|-> <sheet.png> [pages]`
    and **read the picture**; every id comes from that search, never from memory or invention.
    `rbx.py info <id>…` shows name, creator, price. `prepare` refuses any item that is not free.
  - Only items marked neither `[layered]` (fitted to the body at run time; not supported) nor
    `[locked 401]` (newer community items need a signed-in download) work: in practice the
    Roblox-made free items (about 12 hairs, caps and fedoras, a few glasses, 14 classic shirts,
    8 pants, 100+ t-shirts).
  - When no free item fits, leave `shirt`/`pants` out and the actor's own `top`/`bottom`/`shoes` words
    are drawn as a classic clothing template; `draw` lists the hair (`"hair"`) and accessory kinds
    (`cap`, `backpack`, `bow`, …) drawn from the look's words. Faces are always drawn (`face` + `expr`),
    so expressions change per shot.
  - The sheet's "Model / source" line lists every item with its catalog id, creator and URL, and
    what was drawn. Pick items that fit the character; keep brand logos (KFC, Asahi, …) off.
  - An actor without `"roblox"` keeps the older all-primitive blocky body.
- After approval a shot may change only an actor's expression (`"look": {"expr": "scared"}`) or
  glowing eyes (`glow`); hair, face, clothes, accessories and build stay as approved (`check.py`).
- Look vocabulary (`engine/town/chars.py` docstring): `build` (normal slim broad kid tall chubby),
  `hair` {style: short spiky messy side_part fringe long ponytail pigtails bun bob afro curly mohawk
  buzz bald, color}, `face` {eyes: oval dot wide sleepy lashes tired; brows: none thin thick angled;
  extras: freckles blush mustache beard glasses round_glasses eye_bags bandaid scar}, `expr`, `top`
  {kind: tshirt hoodie jacket sweater shirt_tie dress tank, color, color2, pattern: stripes},
  `bottom` {kind: pants shorts skirt, color}, `shoes`, `accessories` [{kind: cap beanie headphones
  backpack scarf bow glasses hood_up badge, color}].

**script.json**

```json
{ "name": "shadow-town", "style": "town", "title": "ในเมืองนี้ [เงา]ฆ่าเจ้าของได้",
  "actors": { "ton": { "name": "ต้น", "role": "ตัวเอก", "protagonist": true, "personality": "เงียบ ขี้สงสัย",
      "identity": "ฮู้ดกรมขอบแดง รองเท้าแดง ใต้ตาคล้ำ", "skin": "#f0d9b5", "build": "kid",
      "hair": { "style": "messy", "color": "#141414" }, "face": { "eyes": "tired", "brows": "thin", "extras": ["eye_bags"] },
      "expr": "neutral", "top": { "kind": "hoodie", "color": "#2b2f45", "color2": "#c0392b" },
      "bottom": { "kind": "pants", "color": "#3a3d46" }, "shoes": "#d63a2f", "accessories": [],
      "roblox": { "draw": ["hair"] } },
    "kid": { "…": "…", "roblox": { "shirt": 382538059, "pants": 382537806, "accessories": [48474313] } } },
  "lines": [
    { "say": "ในเมืองนี้ เงาของทุกคน ฆ่าเจ้าของได้",
      "scene": { "set": "street", "time": "dusk", "sun": "front",
        "cast": [ { "id": "ton", "at": [3, 0], "act": "look_down", "face": 200, "look": { "expr": "scared" },
                    "shadow": { "rise": [[0, 0], [1.2, 0], [2.6, 1]], "eyes": "#ff2a2a", "figure_act": "reach" } } ],
        "cam": { "move": "low", "target": "ton", "dist": 13 }, "hl": ["ฆ่า"] } } ] }
```

- `title`: kept at the top of every frame; `[words]` turn red. `actors`: id → the approved character
  (above).
- `scene.set`: `street` (road along Y, x −6..6; sidewalks x ±6..10; houses beyond ±12), `plaza` (open
  light square around 0,0, fountain at 0,24), `room` (inside: bed, desk, window), `void` (empty dark
  floor for a memory or a close-up). `time`: `day` `dusk` `night`.
  Shadows read best on light ground (`plaza`, sidewalks): put shadow shots there.
- `cast`: `id`, `at: [x, y]`, `to: [x, y]` (walks/runs there; `speed`, `delay` seconds, `then` the act
  once arrived), `act` (`idle` `walk` `run` `sneak` `talk` `wave` `point` `scared` `look_down`
  `look_back` `shrug` `jump` `fall` `sit` `reach` `cheer` `freeze`), `face` (degrees, when not walking),
  `look` (this shot's expression or glowing eyes only: `{"expr": "scared"}`), `sink: [[s, depth]…]`
  (sinks into the ground), `shadow`: the character's own shadow acting on its own: `act`, `stay: true`
  (stays where the character started), `at`, `rise` (0 on the ground … 1 standing up as a dark
  figure; a number or `[[s, value]…]`), `eyes` (glowing eye colour), `figure_act`.
- `scene.sun`: `back` (default: behind the subject as the camera sees it, so shadows stretch towards
  the lens), `side`, `front` (lights the face; shadows fall behind), or `sun_az`/`sun_el` outright.
- `cam`: `move` (`push` `pull` `orbit` `dolly` `low` `top` `follow` `static` `close` `crane`),
  `target` (an actor id, or `<id>_shadow` for the middle of its shadow), `az` (degrees around the
  target, **0 = in front of its face**, 180 = behind), `el`, `dist`, `dist_to`, `az_to`, `el_to`,
  `lens`, `lens_to`, `height`, `look_at: [x, y, z]`, `shake`. Vary the move from line to line
  (`check.py` warns on repeats). On a street the camera is kept out of the houses, and set pieces
  between the lens and the subject are hidden from the camera.
- Overlays the HTML layer adds (no re-render): `hl` (words underlined in the karaoke line), `punch`,
  `freeze`, `sfx`, as in viral clips. No music unless the user asks ("music": a mood, as in viral).

**Make it.**
0. Characters: `--sheet`, Read `characters.png`, send it with `characters.md`, wait for the user's OK,
   then `--approve`. Changing an approved character means a new sheet and a new OK.
1. Write script.json, `check.py`, then `python engine/town.py <project> --stills` (about 1 min:
   one still per line at 60% of the shot) and **Read `build/town/stills.png`**: every subject in
   frame and readable, the shadow or action the line is about visible, nothing blocking the lens.
   Fix the shot (camera az/dist, set, sun) and re-render only that line: `--lines 3,7`.
2. Review stop as usual, with `script.txt` and `stills.png`.
3. A free draft: `python studio/voice.py <project>` then `python engine/make.py <project> --free-voice
   --draft` (half-size shots, a few minutes). Final: `make.py` renders the full-size shots from the
   real voice's line lengths (about 0.5 s a frame on the RTX 4060: ~15 min for 60 s; run it in the
   background), each shot cached in `media/shot-NN.mp4`, so changing one line re-renders one shot.

## Troubleshooting

- `ElevenLabs error 402 ... library voices`: free plan; switch to a premade/own voice.
- `ELEVENLABS_API_KEY is not set`: the user sets it themselves as a Windows user variable; never
  ask them to paste the key into chat.
- `script.json lines changed since the voice was made`: run `make.py` (it regenerates the voice);
  `render.mjs` alone does not.
- Fonts render as a fallback: the Fontsource package for `profile.font` is not installed in `engine/`.

## Posting (YouTube and Facebook)

`engine/publish.py` posts finished videos through the official APIs; the Studio's **โพสต์** button
(shown once a video is exported) drives it. Keys live only in `%USERPROFILE%\.explainer\`, never in
the skill folder: `youtube_client.json` (an OAuth "Desktop app" client from Google Cloud with the
YouTube Data API v3 on), `youtube_token.json` (saved by `publish.py youtube-login`),
`facebook_app.json` (`app_id`, `app_secret`, and a one-time `user_token` from Graph API Explorer
with `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`) and `facebook_token.json`
(Page tokens that do not expire, saved by `publish.py facebook-setup`).

- YouTube: uploads from a Google Cloud project YouTube has not audited stay **private**; the user
  makes them public in YouTube Studio. In testing mode the sign-in lasts 7 days ("เชื่อมใหม่").
- Facebook: a Page video, or a Reel (9:16, 3–90 s, at most 30 per Page per day). Scheduling: 10
  minutes to 30 days ahead.
- The dialog picks the Facebook Page whose name matches the video's channel, remembers each style's
  choices in `profile.json` "publish", and lets Claude draft the title, description, tags and
  caption (`studio/post_draft.py`, from the script and the checked facts only). Results are kept in
  the project's `studio.json` "posts".
- Never post without the user pressing "ยืนยันโพสต์"; posting is public and immediate on Facebook.
