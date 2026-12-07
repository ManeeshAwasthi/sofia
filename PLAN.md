# Design

Updated 8 December 2026.

## Decisions

- Any brand can use it. Each brand runs its own copy, with its own AI plan, Meta app and Google project.
  There is no central server, so no brand's data or token ever reaches us or another brand.
- Workflow: ideas, drafts, approval, posting times, optional autopilot after 10 approvals.
- The coding agent researches and writes; deterministic code validates, renders and publishes.
- Approval happens only on the local dashboard. Autopilot is off until the owner turns it on.
- The agent is named Sofia; the package and commands use `sofia`.

## Layout

| Path | Content |
|---|---|
| `sofia/` | The tools (Python standard library and FFmpeg only) |
| `workspaces/<brand>/` | Brand kit and drafts; never committed |
| `~/.sofia/<brand>/` | Keys and tokens; outside the project |

## Not built

- Automating the Google Flow website (no official API; account risk).
- Instagram hashtag search (needs Meta App Review) and library or trending audio (no documented API).
- Unattended draft creation: autopilot posts ready drafts but does not make new ones.
- Word timings are estimated from word length, not aligned to the audio.
- Rich motion design: motion style is animated text on a brand-colour gradient.
