# Workflow and infrastructure

Everything runs on the brand owner's computer. There is no server of ours.

## One reel, start to finish

```mermaid
flowchart TD
    A[Owner: set up brand] --> B[Agent reads website and asks questions]
    B --> C{Owner confirms brand kit}
    C --> D[Owner: make a reel]
    D --> E[Agent gathers ideas<br/>web search, watched pages, past results]
    E --> F{Owner picks an idea}
    F --> G[Agent writes brief<br/>script, caption, shots]
    G --> H{Rule check<br/>claims, banned words, limits}
    H -- fails --> G
    H -- passes --> I{Style}
    I -- motion --> J[Animated text]
    I -- flow --> K[Owner makes clips in Google Flow]
    J --> L[Voiceover, optional]
    K --> L
    L --> M[Render and quality check]
    M -- problem --> G
    M -- ok --> N[Draft on the dashboard]
    N --> O{Owner or autopilot}
    O -- reject with reason --> E
    O -- approve --> P[Waits for posting time]
    P --> Q[Post to Instagram and YouTube]
    Q -- uncertain result --> R[Owner checks the profile]
    Q -- posted --> S[Results feed the next ideas]
    S --> E
```

## Where you plug in your own things

```mermaid
flowchart LR
    subgraph Yours[Your accounts and files]
        W[Codex or Claude Code]
        BK[Brand kit, logo, music]
        FL[Google Flow credits]
        GM[Gemini API key]
        IG[Instagram and Meta app]
        YT[Google project for YouTube]
    end
    subgraph PC[Your computer]
        AG[Agent instructions and skills]
        TL[sofia tools and FFmpeg]
        DB[Dashboard and scheduler]
        SEC[(Secrets folder<br/>outside the project)]
        WS[(Brand workspace<br/>never in git)]
    end
    W --> AG --> TL
    BK --> WS --> TL
    FL -. clips saved by you .-> WS
    GM --> SEC
    IG --> SEC
    YT --> SEC
    SEC --> TL
    TL --> WS --> DB
    DB --> OUT[Instagram Reels and YouTube Shorts]
```

| Slot | Required | Where you connect it |
|---|---|---|
| Codex or Claude Code | Yes | Open the project folder in it |
| Python and FFmpeg | Yes | Install once |
| Brand kit | Yes | Agent writes it; you confirm on the dashboard |
| Instagram | To post | Dashboard, Connections |
| Gemini voice | No | Dashboard, Connections |
| YouTube ideas and posting | No | Dashboard, Connections |
| Google Flow | For footage style | Your browser; save clips into the draft |
| Logo and licensed music | No | Brand workspace folder |
| Pages to watch | No | `watch` in the brand kit |

## Who does what

| Step | Who |
|---|---|
| Research, script, caption, shot prompts | Your coding agent |
| Checks, rendering, scheduling, posting | The code |
| Brand confirmation, idea choice, Flow clips, approval | You |

## Limits

- Posting needs the computer on and the dashboard running.
- Autopilot posts ready drafts; it does not create them.
- One dashboard runs at a time, for one brand.
