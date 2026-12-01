# Editor-style layout Implementation Plan

**Goal:** Start modal, no script panel, editable ซับ/จอ lanes in the timeline, stale-voice marks, port 8797.
**Spec:** DESIGN-2026-11-28-editor-layout.md (same folder). Execution: inline, user said go.
No test suite exists; each task is verified in the browser pane against a copy-safe project.

## Review Focus
- Editing a sub while the preview is still refreshing: edits must queue, not be lost (reuse queueSave).
- Empty sub text: refuse to save an empty `say` (voice would break); show status error.
- Esc / click-away while editing: cancel without saving; Enter saves; Shift+Enter newline.
- Start modal with zero projects: shows only "new project".
- Thai keyboard: new shortcuts go through keyOf(e).

### Task 1: Port
- server.py:1042 default 8790 -> 8797; docstring line 3 too.

### Task 2: Start modal
- index.html: `#home` section becomes `<dialog id="start">`, two columns (new | recent).
- app.js goHome(): showModal start dialog; cancel event blocked when no project open.
  openProject closes it. Workspace stays visible behind (empty state when no project).

### Task 3: Remove script panel
- index.html: drop `#left`; style.css grid -> `"mid right" "tl tl"`.
- app.js: renderScenes/renderCues/renderSceneTimes/renderSceneIssues/clearDrop and card refs
  become no-ops or are removed; selectScene/watch/fixReading stop touching `#scenes`.
  fixReading(i, word) edits S.state lines and queueSave.

### Task 4: Sub + จอ lanes
- index.html: lane heads ซับ (`trkSubs`, class s) and จอ (`trkCaps`).
- renderTimeline(): sub blocks from `lines[i].say`, class `stale` if i in realVoice.stale,
  `bad` if line has error issues.
- dblclick block -> `openLaneEditor(i, key)`: textarea over block (min 260px wide),
  Enter save via queueSave(i,key,val) + immediate local render; Esc cancel;
  selection shows hear / real / fix-reading bar (old sayTools logic).
- contextmenu on sub/scene block -> menu: แยกประโยคตรงนี้ (sub editor caret), รวมกับประโยคถัดไป,
  เพิ่มฉากต่อจากนี้, ทำซ้ำ, ลบ. split: sceneOp duplicate then PUT both halves; merge: PUT joined then delete i+1.

### Task 5: Stale voice
- server.py state: `realVoice.stale` = indexes where script say != build/timeline.json say
  (only when that file exists and line counts match; otherwise all changed lines unknown -> []).
- CSS: `.lane.s .blk.stale` orange dashed outline + dot, title "เสียงจริงยังไม่ตรงกับซับ".

### Task 6: Verify like a user
- Open Studio on 8797, modal shows, open a copy of a project, edit a sub, see stale mark,
  split/merge on the copy, undo restores. Delete the copy afterwards.
