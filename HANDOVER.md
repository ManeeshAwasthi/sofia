# Handover: set up Sofia

**To the assistant (ChatGPT, Codex or Claude Code):** guide the person through this one step at a time.
Wait for them to confirm each step. Meta and Google change their menus: if a screen differs, check their
current documentation. Never ask them to paste a password, token or key into the chat; keys go only into
the file in step 3. `<brand>` is a short id for your brand, such as `acme`.

Facts here were checked on 8 December 2026. The Instagram, YouTube and voice connections have been
tested with fake responses only, never against live accounts. Treat step 8 as the real test.

## 1. Install

On macOS and Linux, type `python3` wherever this guide says `python`.

Windows (PowerShell):

```powershell
winget install Python.Python.3.13
```

```powershell
winget install Gyan.FFmpeg
```

macOS: `brew install python ffmpeg`. Install Codex or Claude Code, open this folder in it, mark it trusted.

## 2. Create the brand

Easiest: open the folder in your agent and say "hi". Sofia checks what is missing and asks you.
Without an agent, answer the questions in a terminal instead: `python -m sofia start`.

Manual route:

```powershell
python -m sofia brand-new <brand> --website https://yourbrand.com
```

(Skip this if `workspaces/<brand>/brand.json` was handed to you.) The assistant then follows
`.agents/skills/onboard/SKILL.md`: it reads your website, asks you what it cannot know, and fills
`brand.json`. Check every claim, rule, colour and handle yourself. Optional: `logo.png` in the brand
folder, and music files in `music/`, each with `<file name>.license.txt` saying where the rights come from.
`posting_times` use this computer's clock.

## 3. Connect your accounts

Easiest: start the dashboard (`python -m sofia serve <brand>`), open **Connections**, paste each value
into its box and press Save. Type them yourself; never give them to the assistant.

Or edit the file by hand. Create `.sofia/<brand>/secrets.env` in your home folder (on Windows `C:\Users\you\.sofia\<brand>\`).
Never put it inside the project.

```text
IG_USER_ID=
IG_ACCESS_TOKEN=
GEMINI_API_KEY=
YOUTUBE_API_KEY=
YOUTUBE_CLIENT_ID=
YOUTUBE_CLIENT_SECRET=
```

Only the Instagram two are needed for Instagram posting. The rest are optional.

## 4. Instagram

1. Switch the Instagram account to Business or Creator and link it to a Facebook Page you manage.
2. At developers.facebook.com create an app and add the Instagram API **with Facebook Login**
   (Facebook Login for Business; the video upload used here requires it).
3. Keep the app for your own accounts. People with a role on the app posting to accounts they manage use
   Standard Access, which needs no App Review.
4. In Meta Business settings create a **system user**, assign it the app, the Page and the Instagram
   account, and generate a token with `instagram_basic`, `instagram_content_publish`,
   `instagram_manage_insights`, `pages_read_engagement`, `pages_show_list` (add `business_management`
   if asked). Put it in `IG_ACCESS_TOKEN`.
5. `IG_USER_ID`: in the Graph API Explorer, request `me/accounts`, then
   `<page id>?fields=instagram_business_account`.
6. Check: `python -m sofia doctor <brand> --online` shows your username.

## 5. Voice (optional)

Create a Gemini API key at aistudio.google.com and set `GEMINI_API_KEY`. This is billed separately from a
Google AI Pro subscription. Use a paid tier for private material and read Google's data terms.

## 6. Competitor ideas (optional)

In `brand.json`, add public professional Instagram usernames and YouTube handles to `watch`.
Instagram uses the token above. YouTube needs `YOUTUBE_API_KEY` (Google Cloud, YouTube Data API v3).
Whether Meta allows this lookup with Standard Access is not documented: try it.

## 7. YouTube Shorts (optional)

1. In Google Cloud enable YouTube Data API v3 and create an OAuth client of type **Desktop app**.
2. Set the consent screen to **In production**. In "Testing", the sign-in expires after 7 days.
3. Fill the two `YOUTUBE_CLIENT_...` values, then you (not the agent) run:

```powershell
python -m sofia youtube-login <brand>
```

4. Add `"youtube"` to `platforms` in `brand.json`. After the first upload, check it is public; Google can
   restrict uploads from unaudited projects.

## 8. First reel

1. In your own terminal, start the dashboard and open the printed link:

```powershell
python -m sofia serve <brand>
```

2. Read the brand kit on the page and press **I confirm**.
3. Ask your agent: "make a reel for <brand>".
4. Watch it on the page, then approve or reject. Test on a spare Instagram account first if you can.

## Google Flow

For `flow` style the agent writes a shot pack; you generate the clips in Flow with your credits and save
them in the draft's `clips/` folder. Flow has no official API, so this step is manual on purpose.

## Good to know

- Posting happens only while `serve` is running and the computer is awake. A post more than 6 hours late
  is not sent; approve it again.
- Autopilot unlocks after 10 approvals in a row. It posts drafts that are ready and have no warnings.
  It does not create them: ask your agent for several at once.
- Leave Codex command network access off; approve it only when the agent asks to fetch ideas or voice.
- The approval page and the "never read secrets" rule are guard rails. A program running as your user
  could still reach those files, so use an agent only with its permission prompts on.
- To disconnect: remove the system user token in Meta, revoke access at myaccount.google.com/permissions,
  and delete the `.sofia/<brand>` folder.
