"""First run: find out where someone is, ask what is missing, and say what to do next."""

import shutil
import sys

from . import brandkit, connections
from .core import ROOT, AgentError, Brand, read_json, write_json

VIDEO_SOURCES = {"motion": "Animated text made automatically",
                 "flow": "Clips you generate in Google Flow",
                 "own": "Clips from your camera or any other tool"}
VOICES = {"ai": "AI voiceover (needs a Gemini key)", "own": "You record it", "none": "No voiceover"}


def brand_ids():
    root = Brand("x").dir.parent
    if not root.is_dir():
        return []
    return sorted(p.name for p in root.iterdir() if (p / "brand.json").is_file())


def brand_status(slug):
    """Where one brand stands, and the next actions in order."""
    brand = Brand(slug)
    found = brandkit.problems(brand.kit())
    if found:
        return {"brand": slug, "stage": "finish the brand kit", "next": found}
    if not brand.confirmed():
        return {"brand": slug, "stage": "waiting for the owner to confirm",
                "next": [f"Owner runs: python -m sofia serve {slug}, reads the kit and presses confirm."]}
    kit = brand.kit()
    needed = []
    if "instagram" in kit["platforms"]:
        needed.append("instagram")
    if "youtube" in kit["platforms"]:
        needed.append("youtube-posting")
    if kit["workflow"]["voice"] == "ai":
        needed.append("voice")
    missing = [f"Owner connects '{connections.GROUPS[g][0]}' on the dashboard's Connections page."
               for g in needed if not all(connections.is_set(brand, k) for k in connections.GROUPS[g][2])]
    if "youtube" in kit["platforms"] and not (brand.secrets_dir / "youtube.json").is_file():
        missing.append("Owner presses 'Sign in with Google' on the Connections page.")
    if missing:
        return {"brand": slug, "stage": "connect accounts", "next": missing,
                "note": "Drafts can already be made; posting waits for these."}
    return {"brand": slug, "stage": "ready", "next": [f"Ask for a reel for {slug}."]}


def status():
    machine = [name for name in ("ffmpeg", "ffprobe") if not shutil.which(name)]
    report = {"python_ok": sys.version_info >= (3, 11), "missing_programs": machine, "brands": []}
    for slug in brand_ids():
        try:
            report["brands"].append(brand_status(slug))
        except AgentError as exc:
            report["brands"].append({"brand": slug, "stage": "needs repair", "next": [str(exc)]})
    if not report["brands"]:
        report["next"] = ["No brand yet. Onboard one: follow .agents/skills/onboard/SKILL.md, "
                          "or a person runs: python -m sofia start"]
    return report


def _ask(prompt, ask, say, default="", required=True):
    while True:
        answer = ask(f"{prompt}{f' [{default}]' if default else ''}: ").strip() or default
        if answer or not required:
            return answer
        say("This one is needed.")


def _list(prompt, ask, say, default="", required=True):
    answer = _ask(f"{prompt} (separate with ;)", ask, say, default, required)
    return [part.strip() for part in answer.split(";") if part.strip()]


def _choose(prompt, options, ask, say):
    say(prompt)
    keys = list(options)
    for number, key in enumerate(keys, 1):
        say(f"  {number}. {options[key]}")
    while True:
        answer = ask("Number: ").strip()
        if answer.isdigit() and 1 <= int(answer) <= len(keys):
            return keys[int(answer) - 1]
        say("Pick one of the numbers.")


def wizard(ask=input, say=print):
    """Terminal onboarding for a person without an agent at hand."""
    say("Hi, I'm Sofia. A few questions and your brand is set up. Do not type any password or key here.\n")
    name = _ask("Brand name", ask, say)
    while True:
        slug = _ask("Short id (lowercase letters, numbers, hyphens)", ask, say)
        try:
            brand = Brand(slug)
        except AgentError as exc:
            say(str(exc))
            continue
        if not brand.kit_path.exists():
            break
        say("That id is taken.")

    kit = read_json(ROOT / "brands" / "example.brand.json")
    kit["name"] = name
    kit["website"] = _ask("Website or main page link", ask, say)
    kit["what_it_is"] = _ask("What do you sell, in one sentence", ask, say)
    kit["market"] = _list("Where are your customers", ask, say)
    kit["audience"] = _list("Who should watch the reels", ask, say)
    kit["language"] = _ask("Language of the reels", ask, say, "English")
    kit["tone"] = _ask("How should the brand sound", ask, say)
    kit["handle"] = _ask("Social handle shown on videos (blank for none)", ask, say, required=False)
    claims = _list("Facts you can prove and want said (blank for none)", ask, say, required=False)
    kit["approved_claims"] = [{"id": f"claim-{i}", "text": text} for i, text in enumerate(claims, 1)]
    kit["banned_phrases"] += _list("Extra words never to use (blank for none)", ask, say, required=False)
    kit["rules"] += _list("Topics or industry rules to respect (blank for none)", ask, say, required=False)
    platforms = _choose("Where should reels go?", {"instagram": "Instagram", "youtube": "YouTube Shorts",
                                                   "both": "Both"}, ask, say)
    kit["platforms"] = ["instagram", "youtube"] if platforms == "both" else [platforms]
    kit["workflow"] = {
        "goal": _ask("What should the reels achieve", ask, say),
        "call_to_action": _ask("The one thing viewers should do", ask, say),
        "video_source": _choose("Where does the video come from?", VIDEO_SOURCES, ask, say),
        "voice": _choose("Voiceover?", VOICES, ask, say),
        "existing_tools": _ask("Tools or process you already use (blank for none)", ask, say, required=False),
    }
    while True:
        kit["posting_times"] = _list("Posting times, 24-hour clock", ask, say, "13:00; 19:30")
        if not any("posting_times" in p for p in brandkit.problems(kit)):
            break
        say("Use times such as 09:00 or 18:30.")

    write_json(brand.kit_path, kit)
    (brand.dir / "music").mkdir(exist_ok=True)
    say(f"\nSaved {brand.kit_path}")
    for line in brand_status(slug)["next"]:
        say(f"Next: {line}")
    return slug
