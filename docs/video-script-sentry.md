# Demo video — Sentry Agent Tracing cut

The narration is `video-sentry/narration.tsv` (Ava Premium, about 1:19), written in plain English on purpose: no "span" and no "turn limit". It plays after a 14 s cold open with no voice, `video-sentry/hook.json`. The video runs about 1:35 in total. Subtitles are not burned in: `out/demo.en.srt` goes up to YouTube as the caption track. The tooling is the generic `hackathon-record-video` skill, plus `video-sentry/take.mjs` and `video-sentry/assemble.sh`.

The take is driven by Playwright (`take.mjs`), not by Claude in Chrome: the extension draws an orange cursor, action labels and a frame that show up in a screen recording and cannot be hidden from the page.

## Once

```bash
cd video-sentry && npm install
node take.mjs --login    # sign in to Sentry in the take profile (~/.cache/recall-take-profile), then quit it
node take.mjs --shots    # img/agents.png for the cold open (dark theme, side nav collapsed, Seer closed)
```

## Cold open

| Shot | Image | Text | Zoom |
|---|---|---|---|
| 1 | `img/agents.png`, production Agents dashboard | "Every agent run, traced in Sentry" | `push` 0.25 towards `focus` (the three charts) |
| 2 | `img/before-16x9.png`, TKT-001 at `e0b48b6` | "6 model calls · 6.6K tokens · no answer" | towards the boxed last `chat` |
| 3 | `img/after-16x9.png`, TKT-001 at `190bbd7` | "after the fix · 36 of 36 answered" | towards the boxed `submit_diagnosis` |
| 4–5 | black, then the title | "recall / an on-call agent, traced with sentry" | |

`remotion/src/Hook.tsx` zooms towards the box centre, or towards `focus: [x, y]` in the image's own pixels. The box draws itself once the zoom has landed.

## Before the take

1. Create a fresh ticket on the deployed app with `POST /tickets` (as in `video/reset-demo.py`). Its id keys the Sentry conversation, so a fresh one holds only the run shown on camera.
   - service: `software-pc`
   - severity: `high`
   - title: `PC keeps restarting after last night's Windows update`
   - description: `It boots, shows the logo, restarts. Loops forever. Started right after the update installed.`
2. Rehearse once with a throwaway ticket, then delete it. A rehearsal run stays in the Agents view for 15 minutes.

## The take

```bash
START_DELAY=30 node take.mjs <ticket-id> "<ticket title>"
```

The window opens and waits 30 s. In that time the human starts `Cmd+Shift+5` → record selected window (mic off) and clicks the Chromium window. The script then runs every beat and prints the marks (`mark app`, `wait`, `agents`, `conversation`, `before`, `end`), in seconds since the script started.

| Beat | Narration | On screen |
|---|---|---|
| 0:14 | what recall does, the ticket, the agent | App → open the ticket → **Diagnose** → scroll to "Most relevant incident" |
| 0:36 | Sentry records everything | Agents, `environment=production&statsPeriod=15m`. The script reloads until the run arrives, about 2 minutes: cut that wait |
| 0:50 | that run, step by step | Conversation → **Timeline** → the last `chat` (tokens) → `search_memory` (Input, then Output) |
| 1:15 | the problem Sentry showed | The old trace `05abc1e2…`, `tab=ai-spans`: scroll, then select the 6.6K-token `chat` |
| 1:46 | 72-run eval | `img/slide-eval.png` (appended by `assemble.sh`) |
| 2:02 | earlier hackathon, what is new | `img/slide-close.png` (appended by `assemble.sh`) |

## Assembly

1. Find the recording offset: the frame where the ticket page opens in `raw.mov` is the script's `app + 3 s`.
2. Build `raw-clean.mov` with one ffmpeg call:
   - crop to the page (no tab strip, no address bar);
   - keep from just before `app` to `wait`;
   - keep from `agents` to `end`.
3. Run:

   ```bash
   video-sentry/assemble.sh "<app>,<agents>,<conversation>,<before>" raw-clean.mov
   ```

   The marks are seconds inside `raw-clean.mov`. `assemble.sh` fits the take onto the first four narration beats only (`out/narration-body.wav`), appends the two slides, puts the cold open in front, shifts the captions by its length and mixes the music.
