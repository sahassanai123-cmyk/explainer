# SDD ledger — plan: /c/Users/SuperBigz/.claude/skills/explainer/studio/PLAN-2026-12-01-documentary-style.md
Setup: Ruling: no worktree, no commits — skill lives in the home-dir git repo the user never commits to (plan Global Constraints) — cost if wrong: no per-task git history; ledger is the record.
Pre-flight: T1 produces prepare({format})/templateFor/tweaksFor/FORMAT_OVERRIDE consumed by T2,T3,T7,T8 — consistent. T5 manifest media/sources.json consumed by T6,T8 — consistent. T3/T4 scene fields consumed by T6 limits — consistent.
Task 1: Ruling: no window.FORMAT_OVERRIDE; prepare() resolves the size and writes the chosen size's tweaks into scene.tweaks, so templates need no change — simpler single place — cost if wrong: Studio must re-run prepare per format (planned in T8 via prepare CLI 5th arg WxH).
Task 1: complete (no commits, tests: node engine/tests/test_render_format.mjs → ok; explainer regression stills PSNR 109 dB / inf)
Task 2: Ruling: added a 'chapter' scene type (chapter title card) so the base fixture has a scene before T3 — spec lists chapters — cost if wrong: one extra scene type to document.
Task 2: Ruling: frame()/tag()/missingSlot() helpers move to Task 3, where they are first used and tested — cost if wrong: none.
Task 2: Ruling: subtitle rows break at spaces first, and never inside keep words (studio.json names + glossary readings + script.keep_words, passed as timeline.keep_words) — found 'แมนเชส|เตอร์' split by Intl.Segmenter in the visual check — cost if wrong: an unlisted transliterated name inside an overlong phrase can still split.
Task 2: complete (no commits, tests: node engine/tests/test_docu_base.mjs → ok; visual check both sizes)
Task 3: Ruling: the 'full' scene must cover the frame (bleeds past it with the camera drift) instead of sitting inside it — full-bleed by definition — cost if wrong: none.
Task 3: complete (no commits, tests: node engine/tests/test_docu_scenes.mjs → ok; visual sheet both sizes checked)
Task 4: Ruling: added a test that no tag/quote/table/number/item/cut sits under the visible subtitle band, and moved quote/person/table layouts to pass it — found overlap in 16:9 visual check — cost if wrong: none.
Task 4: complete (no commits, tests: node engine/tests/test_docu_story.mjs → ok; T1–T3 tests still ok)
Task 5: Ruling: rembg's default model (bria-rmbg, 1 GB in ~/.rembg, ~30 s per cutout on CPU) kept for cut quality; checked on a Moyes photo — clean edges — cost if wrong: slow cutouts (person scenes only).
Task 5: Live checks — commons 3 files; grab Wikipedia page 1 image; yt search 3 results; clip 30–33 s → video-only 1920x1080 mp4; cutout OK. A made-up BBC URL gave a clear 404 error JSON.
Task 5: complete (no commits, tests: python -m pytest engine/tests/test_media.py → 6 passed)
Task 6: Ruling: check messages in English like every existing check (plan said Thai); the Studio translates them via studio/checks.py THAI table — entries added in Task 8 — cost if wrong: untranslated lines in the issues tab until T8.
Task 6: Ruling: also checks cue-in-say, around labels ≤16, required fields per type, and a 'few scene kinds' warning — follow the explainer's rules — cost if wrong: none.
Task 6: complete (no commits, tests: python -m pytest engine/tests/test_check_docu.py → 12 passed; explainer projects still check clean)
Task 7: Ruling: fixed a pre-existing make.py bug — the preview sheet crashed (xstack) for a single scene — cost if wrong: none.
Task 7: snap.py --format added and run by hand on docu-scenes (both sizes, stills kept apart as still_<t>_<WxH>.png).
Task 7: complete (no commits, tests: python -m pytest engine/tests/test_make_docu.py → 2 passed)
Task 8: Ruling: dropped/uploaded media travel as JSON base64 (server already parses JSON bodies), not multipart — cost if wrong: ~33% bigger uploads; 200 MB cap in the page.
Task 8: Ruling: the shown size lives in server memory per project (VIEW_FMT); refresh/thumbs/draft follow it; drafts keep the name <name>-draft.mp4 of the size on screen — cost if wrong: switching size re-runs prepare.
Task 8: Ruling: candidates list every picture in media/cand (scene matches first), not only that scene's — Claude's search records no scene until 'use' — cost if wrong: a longer list.
Task 8: UI checked by real clicks on a test copy (port 8799, deleted after): size switch 9:16↔16:9 with thumbs, scene menu 'เปลี่ยนภาพ' swapped a candidate and cleared missing, new-clip dialog documentary choice hides sizes. Not clicked: drag-to-move in 16:9, file drop, export of both files (covered by smoke_docu and test_make_docu).
Task 8: complete (no commits, tests: python studio/tests/smoke_docu.py → ok)
Final review: fresh reviewer (opus, feature-dev:code-reviewer) — 1 critical, 6 important, 6 minor.
Final: fixed snap stills broke the project list — test_project_list_survives_size_stills RED→GREEN, suite 27/27 + 4 node + smoke
Final: fixed GIF treated as picture/clip inconsistently (GIF = clip; error on picture scenes; not offered as candidate) — test_gif_on_photo_scene_is_error RED→GREEN
Final: fixed video dropped on photo scene (becomes clip; quote/person/etc refuse) — test_video_drop_makes_clip RED→GREEN
Final: fixed corrupt clip stopped prepare and passed check (prepare skips frames for docu, check ffprobes) — test_corrupt_clip RED→GREEN
Final: fixed media.py clip cleanup deleting sibling clips — test_clip_cleanup_keeps_other_clips RED→GREEN
Final: fixed documentary without formats exported nothing (common.doc_sizes default both sizes) — test_default_sizes RED→GREEN
Final: fixed non-SVG bg read as drawing text — test_photo_bg_not_inlined RED→GREEN
Final: Ruling: second drag / show-all ignoring per-size tweaks fixed with tweaksOf() in app.js without an automated test (no JS harness for app.js) — cost if wrong: drag offsets reset in documentaries; to verify by hand in Task 10.
Final: minor (deferred): swap_media path check is a string prefix (media/cand2 passes); dest can overwrite a same-name file in media/
Final: minor (deferred): no server-side upload size cap; scene index validated only in add_media; content type not sniffed
Final: minor (deferred): an unsplittable subtitle piece wider than the band overflows; stroke not counted in width
Final: minor (deferred): person scene 'bg' backdrop not implemented (now ignored safely)
Final: minor (deferred): set_tweaks accepts any fmt string
Task 9: chat dry run — Studio chat (Claude CLI) made manutd-after-fergie: 4 scenes, ~30 s, Commons + FourFourTwo photos, Mourinho cutout, check.py 0 errors, Claude Read stills in both sizes. No voice credits spent.
Final: fixed focus kept the point at the crop edge, not centred (Moyes' head cut in 9:16) — found in the dry run; focus point now centred as far as the picture moves — test_docu_scenes 'focus point centred' RED→GREEN, story test still ok.
Task 9: complete (docs: SKILL.md Documentary section, claude_prompt.md, profile.json documentary key)
Task 10: half-size drafts of manutd-after-fergie rendered in both sizes (540x960, 960x540, 30.6 s, ~10 s each); frames checked: faces right, pill centred, subtitles break between words. Real voice + final export left to the user's buttons.
Follow-up 2026-12-01: paper-tear scene change (default for documentaries, script.json transition 'fade' to opt out) + 'tear' sound in sfx.py — tests: node engine/tests/test_docu_tear.mjs RED→GREEN; mid-tear stills checked on manutd-after-fergie both sizes.
Follow-up 2026-12-01: user feedback — clips full screen (no frame), mix ~70% clips / 20% photos / 10% graphics (check.py warns under 60% clips), clip backdrops for number/quote, fallback: clip of the player from that period in that team's kit before leaving a scene missing. Tests: test_docu_scenes clip-no-border, test_check_docu mix + clip backdrop RED→GREEN; all suites green.
Follow-up 2026-12-01: reworked neymar-500 to 15/22 clips (68%), 4 photos, 3 graphics; 10 new clips verified on storyboards and frame sheets (official LaLiga/PSG/FIFA/TNT/Globo footage where available); quote with a clip now plays it full screen behind (test_docu_scenes RED→GREEN). Undo snapshot 'ก่อนเปลี่ยนเป็นคลิป 70%'.
Follow-up 2026-12-01: user saw blurry pictures and a penalty clip that hid taker and goal. Cause: 16:9 clips cover-cropped into 9:16 (1/3 of width, ~1.8x upscale) and a 190x466 cut-out. Fix: in 9:16 wide clip/full media show whole across the width over a blurred copy ('fit': 'cover' to crop close-ups) — test_docu_scenes fit RED→GREEN; check.py warns on sources too small for where they show — test_low_resolution_warns RED→GREEN; neymar-500 scene 16 now a 1080p return-match clip; drafts re-rendered.
Follow-up 2026-12-01: user rejected the blur-box. Now: wide shots in 9:16 show big (62% tall) with top/bottom fading into a dark blur; close-ups fill and crop on the person. media.py analyze (rembg u2net_human_seg, 3 frames) writes media/analysis.json; media.py clip runs it; prepare merges closeup/focus; fit 'cover'/'wide' override. Tests: test_docu_scenes soft/closeup, test_render_format analysis merge, test_media shot_kind RED→GREEN; suite 31 + 5 node + smoke green.
