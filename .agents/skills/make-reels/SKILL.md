---
name: make-reels
description: Use when the person asks to make, draft or plan reels or Shorts for a brand in workspaces/. Not for approving or posting.
---

# Make reels

Ask which brand if more than one exists, and how many reels (default one). Take the style and voice from
the brand's `workflow`: `video_source` motion → style `motion`; flow → `flow`; own → `clips` (footage from
any tool the person uses). Write toward `workflow.goal` and end on `workflow.call_to_action`.

1. `python -m sofia doctor <brand>`. Read `workspaces/<brand>/brand.json`.
2. `python -m sofia report <brand>`: avoid repeating topics, learn from rejection reasons and results.
3. Find ideas:
   - `python -m sofia ideas <brand>` (needs watch lists and tokens; skip if not set up).
   - Search the web for what the brand's audience is discussing now. Open the pages you cite.
   Prefer posts doing far better than usual. Drop anything off-brand, sensitive or unverifiable.
4. Show the person 3 ideas, one line each with the source and why it fits. Let them pick.
5. `python -m sofia new <brand> "<short title>"`.
6. Write `brief.json` in the draft folder (`python -m sofia example` shows the shape).
   - First shot is the hook: a specific problem or surprise, under 8 words on screen.
   - One idea per reel, one next step at the end.
   - Spoken lines at most about 2.3 words per second.
   - `idea.sources`: pages you really read.
   - `flow_prompt`: subject, setting, light, camera move, "vertical 9:16, no text, no logos".
     No identifiable real people. Never fake a customer's or studio's real work.
   - `contains_ai_media`: true if any image, footage or voice is AI-made.
7. `python -m sofia check <brand> <draft>`; fix every problem.
8. `flow` and `clips` styles: `python -m sofia shotpack <brand> <draft>`, give the person the file, and wait
   until the clips are saved.
9. Voiceover: `python -m sofia voice <brand> <draft>` (needs a Gemini key and network access, so
   ask for permission). Without it the person can record `voice/shot-01.wav` and so on, or skip voice.
10. `python -m sofia render <brand> <draft>`. Open the stills in `review/` and look at them: cut-off
    text, unreadable contrast, distorted anatomy, stray logos. Fix and render again.
11. Report: topic, length, warnings, and that it is waiting in the dashboard for the person's decision.
