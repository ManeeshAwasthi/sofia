# Sofia

**New here?** Give [START_HERE.md](START_HERE.md) to ChatGPT or Codex and say: "Follow this file and set up
Sofia with me, one step at a time."

Sofia is a reel agent each brand runs on its own computer, with its own AI plan and accounts.

Ideas from what is working → script → video → checks → **you approve** → Instagram Reels and YouTube Shorts.

| Part | Where |
|---|---|
| Writer and researcher | Codex or Claude Code (`AGENTS.md`) |
| Video | Motion graphics (automatic) or Google Flow clips (you generate) |
| Approval and scheduling | A private page on your computer |
| Posting | Official Instagram and YouTube APIs |

Needs Python 3.11+, FFmpeg and Codex or Claude Code. No Python packages to install.

**Set up:** open this folder in Codex or Claude Code and say *"hi"*. Sofia checks what is missing and asks you for it.
No agent? Run `python -m sofia start`.

**Make it yours:** everything about a brand lives in `workspaces/<brand>/`: voice, audience, colours, font,
allowed claims, banned words, rules, platforms, posting times and pages to watch. No code changes needed.
One installation can hold several brands.

**Daily use**

```powershell
python -m sofia serve yourbrand
```

Keep that window open, ask your agent to *"make a reel for yourbrand"*, then approve it on the page.

**Fit it into your workflow**

- *Your agent:* any coding agent that reads `AGENTS.md`. Built for Codex and Claude Code; others are untested.
- *Your footage:* motion graphics, Google Flow, or clips from any camera or tool dropped into the draft folder.
- *Your automation:* every step is a command with an exit code, and `python -m sofia status` prints JSON.
  Approval stays on the dashboard, so automation can prepare drafts but not approve them.
- *Your storage:* set `SOFIA_HOME` to keep brand folders somewhere else, such as a synced drive.

There are no ready-made connectors for services such as n8n or Zapier.

**How it works:** see [WORKFLOW.md](WORKFLOW.md).

**Tests:** `python -m unittest discover -s tests`
