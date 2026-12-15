# Demo video — Sentry Agent Tracing cut

The narration is `video-sentry/narration.tsv` (Ava Premium, about 1:37), and the cold open is
`video-sentry/hook.json` (14 s, no voice). The video runs about 1:51 in total. Subtitles are not
burned in: `out/demo.en.srt` goes up to YouTube as the caption track. The tooling is the generic
`hackathon-record-video` skill, plus `video-sentry/assemble.sh`.

## Before the take

1. Create the demo ticket on the deployed app with `POST /tickets` (as in `video/reset-demo.py`).
   It needs a fresh id, so its Sentry conversation holds only the run shown on camera.
   - service: `software-pc`
   - severity: `high`
   - title: `PC restarts over and over after last night's Windows update`
   - description: `It boots, shows the logo, restarts. Loops forever. Started right after the update installed.`
2. Run `chrome-silent`. Set the window to 1280×800 and read `innerWidth` to confirm it. Collapse
   Sentry's side nav.
3. Keep Sentry's range at `statsPeriod=15m`. A wider range brings in older production
   conversations, and one of them still shows a visitor IP.

## The take

📌 means hold on that frame for about 4 s.

| Beat | Narration | On screen |
|---|---|---|
| 0:14 | the copilot, the reboot loop, Diagnose | App `/` → open the ticket by title → **Diagnose**. Let the evidence paint, then scroll to the diagnosis 📌 |
| 0:36 | traced with Sentry Agent Tracing | Same tab → `/explore/agents/?environment=production&project=4512597125103616&statsPeriod=15m`. Cost, runs and tool calls 📌, and the new conversation row |
| 0:50 | spans, model, tokens, tool args | Open the conversation. Header: LLM calls, tokens, cost 📌 → **Timeline** → click a `gemini-3.8-flash chat` row (model, tokens) 📌 → click a `search_memory` row (arguments, result) 📌 |
| 1:15 | the bug the traces showed | `/explore/traces/trace/05abc1e2ffab410e865d76447a437978/?environment=eval&statsPeriod=30d&tab=ai-spans`. This is TKT-001 before the fix: 6 chats, tokens 643 → 6.6K, `limit: 50`, no `submit_diagnosis` 📌 |
| 1:46 | 72-run eval | `img/slide-eval.png` (appended by `assemble.sh`) |
| 2:02 | prior hackathon, what is new | `img/slide-close.png` (appended by `assemble.sh`) |

The take ends after beat 1:15, and the human saves `video-sentry/raw.mov`.

## Assembly

```bash
video-sentry/assemble.sh "<m1>,<m2>,<m3>,<m4>"
```

The four marks are the second in `raw.mov` where each beat starts (0:14, 0:36, 0:50 and 1:15).
Find them with a contact sheet of `raw.mov`.
