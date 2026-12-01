# Documentary Style Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A second video style, `documentary`, that tells a ≤3-minute story with real web photos and clips, exported as both 9:16 and 16:9, built and edited in Explainer Studio.

**Architecture:** A new page template `engine/docu.html` with the same contract as `template.html` (`window.TIMELINE`, `window.PROFILE`, `window.READY`, `window.seekTo`, `window.SFX_EVENTS`, DOM `#stage > #camera > .scene`), picked when `script.json` has `"style": "documentary"`. One project carries a list of formats; the renderer and the Studio preview pick one with a format override, so the voice and script are shared. A new `engine/media.py` CLI finds, downloads, cuts out and records media; Claude drives it through the Studio chat and looks at every picture before using it.

**Tech Stack:** Python 3.11 stdlib + Pillow + rembg (CPU onnxruntime), yt-dlp (with `--js-runtimes node`), Node 24 + playwright-core (Edge) + GSAP, ffmpeg (NVENC).

**Spec:** `studio/DESIGN-2026-12-01-documentary-style.md` (read it first).

## Global Constraints

- Length ≤ 180 s; default `profile.json` `"documentary": {"duration_sec": 150}`.
- Formats: every documentary project exports `1080x1920` and `1920x1080` (`script.json "formats"`, primary first).
- Clip sound always muted; no music track. Voice + `sfx.py` effects only.
- Subtitles always on in 9:16; `script.json "subtitles_16x9"` (default `true`) toggles them in 16:9.
- Channel pill centred at the bottom of every frame, burned in: text from `script.json "channel_handle"`, else `profile.documentary.channel_handle`. Football uses `@BehindThePitch`.
- When no sure picture exists the media field is `null` with `scene.missing` describing what is needed; never a drawing or a doubtful photo.
- Free only: no paid API, no new keys.
- Look: dark dotted background, white-bordered photos with slight rotation, yellow (`--accent`) labels, cream quote box, Kanit (from profile). Match the approved mockups; do not copy TwentyTwo Diary.
- Thai text never breaks inside a word and never leaves its box (same rule as the explainer).
- Never spend ElevenLabs credits without the user's click; Claude never runs `tts.py` or `make.py`.
- Files are written with `write_bytes(s.encode())` (no CRLF). The home directory is a git repo: do not commit; never `git add` with wildcards.
- Explainer videos must render exactly as before (regression check in Task 1).

## Review Focus

1. A long Thai `say` (≈200 characters): subtitles page into ≤2 lines per page, each break on a word boundary, each page timed to its words. (Task 3 test `subtitle_pages_long_line`.)
2. A portrait photo in a 16:9 frame and a landscape photo in a 9:16 frame: the subject's face stays in frame (`focus` point honoured, default upper third). (Task 4 test `photo_focus_kept`.)
3. A media file deleted or corrupt on disk: `check.py` reports an ERROR naming the scene, the template shows the missing placeholder instead of throwing. (Task 6 test `missing_file_is_error`; Task 3 test `broken_media_placeholder`.)
4. yt-dlp fails (no JS runtime, removed video, region lock): `media.py clip` exits non-zero with the reason and leaves no partial file in `media/`. (Task 5 test `clip_failure_leaves_nothing`.)
5. Tweaks made in 9:16 must not move parts in 16:9, and an explainer project's `tweaks` keep working. (Task 1 test `tweaks_per_format`; Task 8 manual check.)

---

### Task 1: Format override and template choice in the render path

**Files:**
- Modify: `engine/prepare.mjs` (merge `formats[0]` when present; walk `media` fields to URLs)
- Modify: `engine/render.mjs` (`--format WxH`, template choice, per-format tweak key)
- Modify: `engine/template.html` (read `window.FORMAT_OVERRIDE`; tweaks key)
- Create: `engine/tests/test_render_format.mjs`

**Interfaces:**
- Produces: `prepare(project, timelinePath, urlFor, {format})` → `{timeline, profile, script}`; `profile.format` = override, else `script.formats[0]`, else `script.format`, else profile's. Every scene field named `media` (string, any depth) gets a sibling `mediaUrl`.
- Produces: `templateFor(script)` in `prepare.mjs` → `"docu.html"` when `script.style === "documentary"`, else `"template.html"`.
- Produces: `render.mjs --format 1920x1080` renders at that size; output default `<name>-<W>x<H>.mp4` for documentary, unchanged `<name>.mp4` for explainer.
- Produces: tweak lookup `tweaksFor(scene, W, H, docu: boolean)` = `scene["tweaks@" + W + "x" + H] || {}` when `docu`; `scene.tweaks || {}` otherwise.

- [ ] **Step 1: Write the failing test** `engine/tests/test_render_format.mjs` (plain `node:assert`, fixture project under `engine/tests/fixtures/docu-min/` with `script.json` `{style:"documentary", formats:[{width:1080,height:1920},{width:1920,height:1080}], lines:[1 line, scene {type:"photo", media:"media/a.jpg"}]}`, a 400x300 `media/a.jpg`, and a hand-made `build/timeline.json`):
  - `prepare(fx, tl, f=>f, {format:{width:1920,height:1080}}).profile.format.width === 1920`
  - without override → `1080`
  - `timeline.lines[0].scene.mediaUrl` ends with `media/a.jpg`
  - `templateFor({style:"documentary"}) === "docu.html"`, `templateFor({}) === "template.html"`
  - `tweaks_per_format`: `tweaksFor({"tweaks@1080x1920":{a:1}}, 1920, 1080, true)` deep-equals `{}`; `tweaksFor({"tweaks@1080x1920":{a:1}}, 1080, 1920, true)` deep-equals `{a:1}`; `tweaksFor({tweaks:{a:1}}, 1080, 1920, false)` deep-equals `{a:1}`.
- [ ] **Step 2:** Run `node engine/tests/test_render_format.mjs` — expect failure (`templateFor` not exported).
- [ ] **Step 3:** Implement the interfaces above. `render.mjs` passes the override to the page with `addInitScript` as `window.FORMAT_OVERRIDE = {width,height}` and loads `templateFor(script)`.
- [ ] **Step 4:** Run the test — PASS.
- [ ] **Step 5: Regression** — `node engine/render.mjs ~/Desktop/Explainer/stanley-matthews --stills 3,20 --timeline <its build/timeline.json>` before and after (save the before stills first); `ffmpeg -i before -i after -lavfi psnr -f null -` reports `inf` or ≥ 50 dB for both.

### Task 2: docu.html skeleton — stage, background, channel pill, subtitles

**Files:**
- Create: `engine/docu.html`
- Create: `engine/tests/docu_page.mjs` (helper: open docu.html with a timeline in Edge at a format, return the page)
- Create: `engine/tests/test_docu_base.mjs`

**Interfaces:**
- Consumes: Task 1 (`FORMAT_OVERRIDE`, `mediaUrl`, `tweaksFor`).
- Produces: in `docu.html` — `const FMT`, `DW = round(1920*W/H)` canvas convention as template.html (canvas 1920 tall, scaled by `--k`); `SCENES` registry `{type: (scene, line, s, L) => void}` where `L = {v: boolean, W: DW, H: 1920, safe: {top, bottom}}`; helpers `frame(scene, url, box, rot, focus)` → element (white 12 px border, shadow, object-fit cover, `object-position` from `focus`), `tag(scene, text, small, pos, rot)`, `missingSlot(scene, box, text)`; `subtitlePages(line, maxChars)` → `[{text, start, end}]`.
- Subtitle band: 9:16 bottom 300 px (of 1920 canvas), 60 px bold, 2 lines max; 16:9 bottom 78, 50 px, 1 line; white with 8 px black stroke. Pill: `bottom 200` (9:16) / `14` (16:9), 30/24 px, `#0d0f12cc` background.

- [ ] **Step 1: Write failing tests** in `test_docu_base.mjs` using a 3-line fixture (`docu-min`) at both formats:
  - `#channel-pill` text equals `"@BehindThePitch"` and its rect is horizontally centred (|centre − W/2| < 2 px) and fully inside the viewport.
  - `subtitle_pages_long_line`: a 200-char Thai `say` → every page ≤ 2 rendered lines (`getClientRects` line count on the subtitle element at the page's mid time), and no line break falls inside an `Intl.Segmenter("th",{granularity:"word"})` segment.
  - 16:9 with `subtitles_16x9:false` → no `.sub` element visible.
  - `seekTo(t)` resolves for t = 0, mid, total; `SFX_EVENTS` is an array.
- [ ] **Step 2:** Run `node engine/tests/test_docu_base.mjs` — FAIL (file missing).
- [ ] **Step 3:** Build `docu.html`: copy the template's boot sequence (`applyProfile`, `READY`, `seekTo`, grain, `tl`, `renderers`, `PENDING`, `playFrames`), not its scenes. Subtitle pages: split `line.sub || line.say` into word segments, greedily fill lines to the measured band width, 2 lines per page; page start = `charT` of its first character (proportional when `sub` is used). Scene change: 6-frame crossfade + `sfx("whoosh")`; scene drift as template.
- [ ] **Step 4:** Run tests — PASS.

### Task 3: Media scenes — photo, clip, full, missing

**Files:**
- Modify: `engine/docu.html`, `engine/prepare.mjs` (frames for `clip` and `full` with a video `media`)
- Test: `engine/tests/test_docu_scenes.mjs`

**Interfaces:**
- Scene fields (all media paths are project-relative under `media/`):
  - `photo {media, focus?: {x,y} (0–1), label?, move?: "in"|"out"}` — one framed photo, slow push.
  - `clip {media (mp4), start?, end?, speed?, focus?, label?}` — framed, muted, frames pre-extracted by prepare (same cache as `video`).
  - `full {media, focus?, label?}` — full-bleed image or clip with a dark gradient under the subtitles.
  - Any scene: media `null` + `missing: "<what is needed>"` → `missingSlot` (dashed outline, camera icon, the `missing` text) in place of the media.
- Layouts, in output pixels (canvas units = px ÷ `--k`): 9:16 single frame `{x:90, y:300, w:900, h:800}`, rotation −1.5°; 16:9 single frame with a tag beside it `{x:160, y:110, w:860, h:760}`, alone centred `{w:1200, h:780}` at y 100; two-photo collage 9:16 `{60,300,760,520}` + `{330,720,650,620}`, 16:9 `{150,180,900,600}` + `{1060,150,680,680}` (rotations −3° / +2.5°). These are the approved mockup positions.

- [ ] **Step 1: Write failing tests** with fixture `docu-scenes` (one line per type, plus one `photo` with `media:null, missing:"รูปเดวิด มอยส์"`):
  - each media element's rect lies inside the canvas at the line's last frame, both formats;
  - `photo_focus_kept`: portrait 600x1200 image with `focus {x:.5,y:.2}` in 16:9 → the computed `object-position` y is 20% and a red dot drawn at (300,240) in the fixture image is visible in the screenshot (pixel check);
  - `broken_media_placeholder`: `media:"media/nope.jpg"` → `.missing` element present, no page error;
  - clip: frame image src changes between t=start+0.2 and t=start+1.0.
- [ ] **Step 2:** Run — FAIL.
- [ ] **Step 3:** Implement the three scene types and the missing slot.
- [ ] **Step 4:** Run — PASS. Render stills of `docu-scenes` in both formats with `render.mjs --stills` and look at them; fix anything that does not match the approved mockups.

### Task 4: Story scenes — person, quote, number, around, table

**Files:**
- Modify: `engine/docu.html`
- Test: extend `engine/tests/test_docu_scenes.mjs`

**Interfaces:**
- `person {media (cutout PNG with alpha, or a photo), name, role?, bg?: media, cue?}` — cut-out stands on the bottom of the canvas area above the subtitle band; yellow name tag (name 76/88 px, role small) lands on `cue` (default line start + 0.3 s).
- `quote {text, by, en?, media?, cue?}` — cream box, yellow open-quote mark, `en` small grey under it, `by` in a yellow tag.
- `number {value, label, sub?, media?, cue?}` — huge yellow value (counts up when numeric), label beside (16:9) / below (9:16), `media` dimmed full-bleed behind.
- `around {media, items: [{media, label?}] (≤6), cue?}` — centre picture, items pop in around it one by one.
- `table {title?, columns: [..], rows: [[..]] (≤6), highlight?: rowIndex}` — rows slide in; highlighted row in accent.
- Text limits (checked in Task 6): name ≤ 24 chars, role ≤ 32, quote ≤ 60, label ≤ 28, table cell ≤ 16.

- [ ] **Step 1: Failing tests**: for each type in both formats, every text element's `getClientRects()` lies inside its box and inside the canvas; quote of 60 Thai chars wraps on word boundaries only; `number` with `value:"30"` shows "30" at line end; `around` with 6 items keeps all inside the canvas.
- [ ] **Step 2:** Run — FAIL.
- [ ] **Step 3:** Implement. Text that would overflow shrinks (as `caption()` does) before it wraps; wrapping uses the subtitle word-segment breaker.
- [ ] **Step 4:** Run — PASS; render stills in both formats and compare with the mockups.

### Task 5: media.py — find, fetch, cut out, record

**Files:**
- Create: `engine/media.py`
- Create: `engine/tests/test_media.py`
- Setup: `python -m pip install pytest rembg` (CPU onnxruntime is already installed; the first `cutout` downloads the u2net model, ~170 MB).

**Interfaces (CLI; every command prints JSON on stdout, exit 1 with `{"error": ...}` on failure):**
- `media.py commons <project> "<query>" [--n 8]` → downloads up to n Commons results (1280 px thumbs) into `media/cand/`, records them; prints `[{file, page, license, w, h}]`.
- `media.py grab <project> <page_url> [--n 4]` → reads `og:image`, `twitter:image` and the largest `<img>`s of a page, downloads them to `media/cand/`.
- `media.py url <project> <image_url> [--page <page_url>]` → downloads one image.
- `media.py yt <project> "<query>" [--n 5]` → `ytsearch` metadata only: `[{id, title, channel, duration, url}]`.
- `media.py yt-sheet <project> <video_url>` → storyboard contact sheet PNG with a timestamp on each cell (for choosing seconds); prints its path.
- `media.py clip <project> <video_url> <start> <end>` → downloads only that section (`--download-sections`, `--js-runtimes node`), strips audio (`-an`), writes `media/clip-<id>-<start>.mp4`.
- `media.py cutout <project> <media/file>` → `media/<stem>-cut.png` (rembg), trimmed to its alpha bbox.
- `media.py sheet <project> <files...>` → numbered contact sheet PNG of candidates for Claude to look at.
- `media.py use <project> <media/cand/file> <scene#> [--as <name>]` → moves the file to `media/`, keeps its record.
- Manifest `media/sources.json`: `{ "<media path>": {"url", "page", "kind": "image|clip|cutout", "license"?, "added"} }`.
- Python functions tested directly: `parse_page_images(html: str, base: str) -> list[str]`, `valid_image(path, min_side=480) -> bool`, `record(project, path, **info)`, `contact_sheet(paths, out) -> Path`, `safe_name(url) -> str`.

- [ ] **Step 1: Failing tests** (`python -m pytest engine/tests/test_media.py`), offline only:
  - `parse_page_images` picks `og:image` first, resolves relative URLs against `base`, drops `data:` URIs and images under 480 px when width/height attributes say so;
  - `valid_image` rejects a 300x200 JPEG, a truncated JPEG and an HTML file named `.jpg`;
  - `record` then reading `sources.json` round-trips; a second record of the same path updates it;
  - `contact_sheet` of 3 images writes a PNG whose size grows with the count and numbers each cell;
  - `clip_failure_leaves_nothing`: run `clip` with `yt-dlp` replaced by a stub exiting 1 (monkeypatched `subprocess.run`) → exit 1, `error` in output, no new file under `media/`.
- [ ] **Step 2:** Run — FAIL.
- [ ] **Step 3:** Implement with stdlib `urllib` (User-Agent `ExplainerStudio/0.1 (personal video tool)`, retry 429 with backoff, Commons thumbs at 1280), Pillow, rembg, yt-dlp subprocess. Downloads go to a `.part` file renamed on success.
- [ ] **Step 4:** Run tests — PASS.
- [ ] **Step 5: Live check** (network): `commons` "David Moyes Manchester United" returns ≥1 file; `grab` on a BBC Sport article page returns ≥1 image; `yt` "Manchester United 1999 final highlights" returns results; `clip` of 3 s from one result produces a silent mp4 (`ffprobe` shows no audio stream); `cutout` of the Moyes photo gives a PNG with transparent corners.

### Task 6: check.py rules for documentaries

**Files:**
- Modify: `engine/check.py` (branch on `script.style == "documentary"`)
- Create: `engine/tests/test_check_docu.py`

**Interfaces:**
- Consumes: scene types from Tasks 3–4, manifest from Task 5.
- ERRORs (Thai messages, as existing ones): scene `media` null with `missing` → `ฉาก N ยังไม่มีภาพ: <missing>`; media path not on disk or unreadable; media not in `sources.json`; text over the Task 4 limits; total estimated length > 180 s; unknown scene type; `say` with English letters (existing rule).
- WARNINGs: same media used twice in a row; more than 8 s on one still photo; fewer than 4 different scene types.

- [ ] **Step 1: Failing tests**: one test per ERROR above (`missing_file_is_error` among them) using small temp projects, asserting the message text appears and exit code is 1; a clean fixture exits 0.
- [ ] **Step 2:** Run — FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run — PASS; run `check.py` on two existing explainer projects: output unchanged.

### Task 7: make.py exports both formats

**Files:**
- Modify: `engine/make.py`, `studio/snap.py` (`--format WxH`, default every format of the project)
- Test: `engine/tests/test_make_docu.py`

**Interfaces:**
- `make.py <docu project>` renders each entry of `formats` → `<name>-1080x1920.mp4`, `<name>-1920x1080.mp4`; prints one JSON line per file with `frames_ok`, `lufs`, `peak_dbfs`; exits 1 if any fails. `--preview` contact sheet per format.
- `snap.py <project> <scenes> [--format WxH]` prints `scene N (WxH): path`.

- [ ] **Step 1: Failing test**: on `docu-min` with a fixed `build/timeline.json` and a 3 s silent `voice.wav`, `make.py --skip-voice` (new flag, test-only path that reuses the existing timeline) produces both files with the right `ffprobe` sizes.
- [ ] **Step 2:** Run — FAIL. **Step 3:** Implement. **Step 4:** Run — PASS.

### Task 8: Studio — style choice, format switch, media in scenes, exports

**Files:**
- Modify: `studio/server.py`, `studio/web/app.js`, `studio/web/index.html`, `studio/web/style.css`, `studio/voice.py` only if needed

**Interfaces:**
- Consumes: Tasks 1, 5, 7.
- New-clip dialog: style buttons **อธิบาย** / **สารคดี**; documentary hides size presets (both formats always) and sends the chat message prefixed `[สไตล์ สารคดี]`.
- Preview: for documentary projects a 9:16 / 16:9 switch above the preview; `/engine/preview.html?p=<slug>&f=WxH` serves `docu.html` with `window.FORMAT_OVERRIDE` injected; timeline thumbs follow the switch.
- Tweaks: `POST /api/p/<slug>/tweak` items carry `fmt: "WxH"`; `set_tweaks` writes `scene["tweaks@WxH"]` for documentary projects.
- Media: dropping an image/video file on a scene card or the preview → `POST /api/p/<slug>/media` (multipart) saves under `media/`, records `{kind, url:"user"}` in `sources.json`, sets the scene's media, clears `missing`. Scene context menu **เปลี่ยนภาพ** lists that scene's candidates from `media/cand/` (by manifest `scene`) as thumbnails; click swaps.
- Issues tab already shows `check.py` output; missing-media ERRORs get a **ใส่ภาพ** button that opens the file picker for that scene.
- Export: the render job runs `make.py` (both formats); the queue shows two outputs; the project card links both files. Draft renders the format currently shown.

- [ ] **Step 1:** Implement server endpoints with a small `urllib` smoke script `studio/tests/smoke_docu.py` that starts the server on a free port, opens the `docu-scenes` fixture copy, checks `preview.html?f=1920x1080` contains `FORMAT_OVERRIDE`, posts a tweak with `fmt` and reads it back under `tweaks@1920x1080` (and not under `tweaks`), posts a media file and sees `missing` cleared.
- [ ] **Step 2:** Run the smoke script — PASS.
- [ ] **Step 3:** UI by real mouse in the Studio (test copy of a project, deleted afterwards): create a documentary via the dialog (stop before Claude runs), switch formats, drag a part in 16:9 and confirm 9:16 is unchanged, drop a picture on a missing scene, swap a candidate, queue an export and see both files.

### Task 9: Claude's instructions and the skill docs

**Files:**
- Modify: `studio/claude_prompt.md`, `SKILL.md` (new "Documentary style" section), `profile.json` (`"documentary": {"duration_sec": 150, "channel_handle": null}`)

**Content the docs must pin:**
- Trigger: message prefix `[สไตล์ สารคดี]` or the user asks for a real-photo story.
- Steps: research and sources (studio.json facts) → script (`style`, `formats`, `channel_handle` (`@BehindThePitch` for football), ≈`duration_sec × chars_per_sec` spoken chars, a cut every 3–6 s, chapters as `label`) → for each scene find 3–6 candidates with `media.py commons|grab|url|yt` → `media.py sheet` and **Read the sheet**; keep only media that certainly shows the right person/team/match/era, no watermarks, ≥480 px → `media.py use`, `cutout` for `person` scenes → no sure candidate: `media: null` + `missing` → `check.py` → `snap.py` both formats and Read every still → stop for review.
- Never take media from the user's reference videos or other creators' edited videos; YouTube clips only from match/press footage sources, ≤ 8 s each, muted.
- Scene type table for the documentary types (fields and limits from Tasks 3–4).

- [ ] **Step 1:** Write the sections. **Step 2:** End-to-end dry run through the Studio chat on a small topic (3–4 scenes, Man United managers): Claude produces a project that passes `check.py`, has stills for both formats, and a `sources.json`; fix prompt wording where Claude went wrong. No voice credits spent.

### Task 10: Real end-to-end video

- [ ] **Step 1:** In the Studio, the user (or Claude with the user watching) makes one full documentary (~150 s) with the free preview voice, reviews it, and exports a **draft** in both formats. Check: no Thai mid-word breaks, every face is the right person, pill centred in both files, clips silent.
- [ ] **Step 2:** Real voice and final export only after the user clicks those buttons.
