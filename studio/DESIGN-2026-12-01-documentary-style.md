# Documentary style: real photos and clips instead of drawings (2026-12-01)

## Why
The user wants a second kind of video besides the drawn motion-graphics explainer: a short
narrated story built from real photos and real video clips, the way Thai football story
channels such as TwentyTwo Diary tell a player's or club's story. They want to type a topic
and have the AI do the rest: research, script, find pictures and clips, cut people out, lay
it all out and voice it, then fine-tune in the Studio as today.

The reference channel is inspiration only; nothing is copied (no logo, no exact layout).
What the user liked about it:
- real news photos, match footage, press-conference and training clips, changing every
  3–6 seconds;
- people cut out of their background and placed next to a name label;
- highlight boxes for a quote or a key sentence, and big numbers ("400,000", "30 ล้านยูโร")
  as their own beat;
- club logos around a player, league tables, the odd meme or cartoon insert for a joke;
- a calm patterned background with the media in frames on top.

## Decisions the user made
- **Sources:** photos and clips may come from anywhere on the web (news photos, YouTube
  highlights), like the reference channel. The user accepts the copyright-claim risk.
- **Length:** at most 3 minutes.
- **Platforms:** all of them. Every project exports **two files: 9:16 and 16:9**, from the
  same script and voice.
- **Look:** close to the reference in spirit, not a copy. Our own design, built on the
  profile's font and colours.
- **Music:** none. Voice and sound effects only, as today.
- **Topics:** football first, but other topics (business, history, celebrities) must work.
- **Anti-reupload mark:** a small channel tag (`@handle` in a dark pill, slightly
  transparent) centred at the bottom of every frame, just under the subtitle band, in both
  formats, burned in for the whole video. Football videos use the channel "BEHIND THE
  PITCH", handle `@BehindThePitch` (confirmed by the user). The handle
  lives in the profile / script.json so other topics can use another channel.
- **Clip sound:** always muted. Only the voice and sound effects are heard.
- **No sure picture:** when Claude cannot find media it is sure shows the right person, team
  or match, it leaves that scene's media slot empty and flags it for the user (in the review
  step and in the Studio's issues tab) to supply a picture. It never substitutes a drawing or
  a doubtful photo.

## Goals
- A new style, **documentary**, inside the existing explainer engine and Explainer Studio
  (my call: not a separate program, so free preview voice, ElevenLabs on confirm, the
  timeline, chat edits, history/undo and the export queue all carry over).
- From a topic, Claude:
  1. researches the facts (sourced, as today; studio.json keeps facts and names);
  2. writes the script, ≤ 3 minutes;
  3. finds media per scene: photos by web image search, short clips by searching YouTube
     and downloading only the needed seconds with yt-dlp;
  4. **looks at every picture it found** before using it and rejects wrong people, wrong
     teams, wrong era, watermarked or tiny images. A wrong face is the worst failure this
     style can have;
  5. cuts people out where the scene calls for it (local background-removal model,
     on the GPU);
  6. lays the scenes out and stops for the user's review as the explainer flow does now.
- Scene kinds the documentary style needs (names are the builder's choice):
  - framed photo with slow pan/zoom;
  - framed video clip (trimmed, muted);
  - cut-out person with a name label;
  - quote / key-sentence box over or beside media;
  - big number with a short label;
  - logos or several images arranged around a subject;
  - a simple table or list (e.g. league table rows);
  - full-frame media for an opening hook.
- **Two layouts from one project.** Each scene kind defines how it sits in 9:16 and in
  16:9 (e.g. 16:9 puts media left and label right; 9:16 stacks them). The user can still
  drag/resize parts per format in the Studio (tweaks are stored per format).
- **Subtitles:** always on in 9:16; a toggle for 16:9 (on by default is the builder's call).
- **Studio:** the new-clip dialog gets a style choice (explainer / documentary). Swapping a
  picture in a scene is possible: ask Claude in chat, or pick from the other candidates
  Claude found for that scene. Export produces both files.
- Media found is stored inside the project (`media/`), with where each file came from, so
  re-renders never depend on the web.

## Non-goals
- Background music.
- Longer videos (20–30 min like the reference). Nothing should block it later, but it is
  not designed or tested for.
- Copying the reference channel's logo, grid-paper exact look, or graphics.
- Legal clearance / licence tracking beyond recording the source URL of each file.
- AI-generated video or images (Higgsfield etc.); out of scope for now.

## Anti-goals (would be a failure even if it runs)
- A photo of the wrong person, or a clip from the wrong match, presented as the subject.
- Thai text overflowing frames or labels (same rule as the explainer).
- Unsourced facts or numbers.
- Spending ElevenLabs credits without the user confirming (unchanged rule).
- One layout simply squeezed into the other format.

## Constraints
- Windows 10, RTX 4060 (8 GB), Python 3.11, Node 24, Edge via Playwright, ffmpeg with NVENC.
- yt-dlp is installed (2026.11.23); no deno, so it needs `--js-runtimes node` or similar.
- No background-removal package is installed yet (onnxruntime is); adding one is expected.
- Claude runs through the user's Claude Code login (paid plan), not an API key; image
  search and page fetches go through Claude Code's own web tools or plain HTTP.
- Studio runs on port 8797. The home directory is a git repo: never stage with wildcards.
- Rendering is frame-by-frame in Edge, so video clips must be pre-extracted to frames
  (prepare.mjs already does this for `video` scenes).

## Calls I made (user to check)
- **Length:** a separate `documentary_duration_sec` in profile.json, default 150 s. Claude may
  go shorter when the story is small; never over 180 s. At a cut every 3–6 s that is about
  30–45 pieces of media.
- **Text on screen:** in this style the subtitle (the spoken line) replaces the explainer's
  big kinetic `จอ` caption. Other on-screen words come only from name labels, quote boxes,
  big numbers and tables, so 9:16 layouts plan for one subtitle band plus those parts.
  The 16:9 subtitle toggle hides only the subtitle band.
- **Services:** free only. No new paid API or key; image search goes through Claude Code's
  web tools, background removal is a free local package.

## Left to the builder
- Scene type names, the script.json schema additions and how format-specific layout and
  tweaks are stored.
- Which background-removal model, which image-search route, how many candidates per scene.
- Visual design of the documentary look (to be shown to the user as stills before the
  full build).
- How sound effects map to the new scene kinds.
