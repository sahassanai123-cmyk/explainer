# Explainer Studio: editor-style layout (2026-11-28)

## Why
The user wants the Studio to feel like a normal video editor (Premiere / CapCut): a start
modal instead of a home page, and subtitles living in the timeline where they are edited.
Pixel-art restyle was tried and shelved by the user; it is out of scope here.

## Goals
- Opening the Studio shows the editor shell with a centred start modal: "new project"
  (size presets, opens the existing new-clip dialog) and a recent-projects list.
  The home button reopens the modal. Esc closes it only while a project is open.
- The left script-card panel is removed; the preview gets the space.
- Timeline lanes: scenes, **ซับ** (the spoken line, `say`), **จอ** (on-screen words,
  `caption`), voice. Double-click a sub/จอ block to edit it in place; Enter saves,
  Esc cancels. Selecting words in the sub editor offers the old hear / real voice /
  fix-reading tools.
- Right-click a sub or scene block: split the line at the cursor, merge with next,
  add scene after, duplicate, delete.
- A sub edited after the real voice was made shows a "voice not matching" mark;
  the preview keeps using the free voice until the user presses the real-voice button.
- Default port moves from 8790 (taken by TradeBoard) to 8797.

## Non-goals
- Dragging sub edges to change timing: timing comes from the voice length, so it is
  not editable independently (told to the user).
- Drag-reordering scenes in the timeline (the old card drag is dropped; move via chat/undo).
- Pixel art, new drawing styles.

## Approaches considered
1. Inline editor over the timeline block (chosen): edits where the sub is, like CapCut.
2. Inspector side panel showing the selected line's fields: more room, but the user asked
   to edit "from there" (the timeline).
3. Keep the card panel and only add timeline editing: leaves the cramped layout the user dislikes.

## Builder notes
- Stale lines: server compares script `say` with `build/timeline.json` lines' `say`
  when that file exists; returns `realVoice.stale` (line indexes).
- Split = duplicate scene then PUT both `say` halves; merge = PUT joined `say` then delete next.
