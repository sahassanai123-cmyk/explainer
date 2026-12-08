# Setup (for the AI to run)

The user installed Claude Code, put this folder at `%USERPROFILE%\.claude\skills\explainer`, and
asked you to install everything (for example "อ่านไฟล์ SETUP.md แล้วติดตั้งทุกอย่างให้หน่อย").
Do the whole setup for them, one step at a time.

- Reply in the user's language (Thai by default), in short sentences with no jargon.
- Run every command yourself, and check before installing: skip anything that already works.
- Say in one line what each step is for.
- Never ask the user to paste a password or an API key into the chat.

Windows 10/11 only: the renderer drives Microsoft Edge (installed with Windows) through Playwright,
and the ElevenLabs key is read from a Windows user variable. If this is not Windows, stop and say so.

## 0. Check the folder

`SKILL.md`, `profile.json`, `engine/` and `studio/` must sit directly in
`%USERPROFILE%\.claude\skills\explainer`. If they are one level deeper (a zip unpacked into an extra
folder), move them up. Claude Code loads the skill from there in every session.

## 1. Programs (winget)

Check each one with `<tool> --version` and install only what is missing:

```powershell
winget install -e --id Python.Python.3.11
winget install -e --id OpenJS.NodeJS.LTS
winget install -e --id Gyan.FFmpeg
winget install -e --id Git.Git
```

Programs just installed are not on PATH in an already-open shell. Open a new shell, or call them by
their full path. `engine/common.py` also finds a winget FFmpeg on its own.

## 2. Python packages

```powershell
python -m pip install --upgrade numpy pillow edge-tts gTTS yt-dlp faster-whisper rembg onnxruntime
```

What each package is for:

| package | used for |
|---|---|
| numpy, pillow | sound effects, contact sheets, picture checks |
| edge-tts, gTTS | the free preview voice (and the free narrator when there is no ElevenLabs key) |
| yt-dlp | YouTube search, clips and song audio for the documentary and editorial styles |
| faster-whisper | finding the hook in a song (editorial style); downloads a ~500 MB model on first use |
| rembg, onnxruntime | cutting people out of photos (documentary `person` scenes); downloads a model on first use |

## 3. Node packages (the renderer)

```powershell
cd "$env:USERPROFILE\.claude\skills\explainer\engine"
npm install
```

This installs GSAP, Playwright (it uses the installed Edge, so no browser download is needed) and
the fonts Kanit, Anton and Oswald.

## 4. The user's own settings in profile.json

`profile.json` holds the saved defaults. Change only what belongs to the machine and leave the rest:

- `output_dir`: the default `~/Desktop/Explainer` (`~` is the home folder) is right when the
  Desktop is `C:\Users\<name>\Desktop`. Check with `[Environment]::GetFolderPath("Desktop")`: if
  OneDrive moved it, set the full path with forward slashes instead
  (`C:/Users/<name>/OneDrive/Desktop/Explainer`). Create the folder.
- `channel_name` / `documentary.channel_handle`: ask the user for their channel name or @handle, or
  leave them `null`.
- `say_glossary`: keep it. It is shared pronunciation data.

## 5. Voice (ElevenLabs, optional)

- **Has an ElevenLabs account:** after step 7, ask the user to open the Studio's Settings (gear icon),
  paste their API key under ElevenLabs, and press บันทึก. The Studio stores it as the Windows user
  variable `ELEVENLABS_API_KEY`. On the free plan only premade voices work through the API. The
  default voice (Roger, `CwhRBWXzGAHq8TQ4Fs17`) is a premade voice.
- **No account:** set `"tts": {"provider": "edge", ...}` in `profile.json`. Every voice is then the
  free Edge TTS voice `th-TH-PremwadeeNeural`.

## 6. Claude Code for the Studio chat

The Studio runs Claude Code to write scripts and apply the user's requests. It finds `claude` on
PATH, or the desktop app's bundled `claude.exe`. If the Studio says Claude is not connected, the user
presses "เชื่อมบัญชี" in its Settings and logs in once.

## 7. Desktop shortcut

Create a shortcut named `Explainer Studio` on the user's Desktop that runs
`%USERPROFILE%\.claude\skills\explainer\studio\Explainer Studio.bat`. Use the
`WScript.Shell` COM object from PowerShell, and set the working directory to the `studio` folder.
The `.bat` starts the local server on http://127.0.0.1:8797 (hidden, through `pythonw`) and opens it
in a Chrome or Edge app window; closing that window stops the server once no job is running.

## 8. Self-test (free, no credits)

1. `python -c "import numpy, PIL, edge_tts, gtts, yt_dlp, faster_whisper, rembg"` prints nothing,
   and `node -e "require('playwright-core'); require('gsap')"` run in `engine/` prints nothing.
2. Make a tiny project in `<output_dir>/setup-test/` with a 2-line `script.json`: one `hero` scene
   and one `cta` scene, with short Thai `say` and `caption` and the fields SKILL.md lists for
   those types. Run `python engine/check.py <project>` and fix any ERROR.
3. Run `python engine/make.py <output_dir>/setup-test --storyboard`. This uses estimated timings
   and no voice. Read `build/preview.png` and check that two scenes are drawn.
4. Optional, if the user wants a test clip: `python engine/make.py <project>` with
   `"tts": {"provider": "edge"}` in that project's script.json, so no credits are spent. Open the
   MP4 for them.

Delete `setup-test` afterwards unless the user wants to keep it.

## 9. Finish

Read `SKILL.md`. Then tell the user, in their language, in at most 6 short lines:

- the three styles: อธิบาย, สารคดี, นิตยสาร
- how to start: double-click Explainer Studio, then "สร้างโปรเจคใหม่"; or type `/explainer <หัวข้อ>`
  in Claude Code
- that every video stops for their review before voice credits are spent
- where videos are saved (`output_dir`)
- that real photos, MV footage and songs may get copyright claims when posted

## Posting to YouTube and Facebook (optional, later)

Only when the user wants the Studio's **โพสต์** button. Walk them through it one screen at a time and
ask for screenshots; never ask them to paste a secret into the chat. Keys go to
`%USERPROFILE%\.explainer\` (create it). Details: SKILL.md "Posting".

1. YouTube: Google Cloud project → enable YouTube Data API v3 → OAuth consent screen (External, the
   channel owner's email as a test user) → OAuth client "Desktop app" → download JSON → save as
   `.explainer\youtube_client.json` → run `python engine/publish.py youtube-login` (they allow in the
   browser).
2. Facebook: developers.facebook.com → Create App → use case "Manage everything on your Page" (no
   business portfolio needed) → add `pages_manage_posts` and `pages_read_engagement` → App ID and
   App Secret into `.explainer\facebook_app.json` → Graph API Explorer: that app, the three
   permissions, Generate Access Token, choose the Pages → token into `user_token` → run
   `python engine/publish.py facebook-setup` right away (that token lasts about an hour).
