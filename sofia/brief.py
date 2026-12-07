"""The brief is the contract between the coding agent (writer) and the tools. Validate it strictly."""

import re
from urllib.parse import urlparse

from .core import AgentError, read_json, settings

STYLES = ("motion", "flow", "clips")

EXAMPLE = {
    "topic": "The idea in one line",
    "style": "motion",
    "flow_model": "veo-3.1-lite",
    "idea": {"summary": "What is working, and why it fits this brand, in your own words.",
             "sources": ["https://example.com/where-you-saw-it"]},
    "shots": [
        {"seconds": 3, "headline": "Hook in a few words", "voiceover": "Say the hook here.",
         "flow_prompt": "Only needed for style flow. Vertical 9:16, describe subject, light, camera. No text, no logos."},
        {"seconds": 5, "headline": "The payoff", "voiceover": "Deliver the value and the next step.",
         "flow_prompt": "Only needed for style flow. Vertical 9:16, describe subject, light, camera. No text, no logos."},
    ],
    "keep_clip_audio": False,
    "music": "",
    "title": "Short title, used for YouTube",
    "caption": "Caption with a clear next step.",
    "hashtags": ["#Example"],
    "claims_used": [],
    "contains_ai_media": False,
}


def full_caption(brief):
    return f"{brief['caption'].strip()}\n\n{' '.join(brief['hashtags'])}".strip()


def public_texts(brief):
    """Every string the audience will see or hear."""
    texts = [("title", brief["title"]), ("caption", brief["caption"]), ("hashtags", " ".join(brief["hashtags"]))]
    for i, shot in enumerate(brief["shots"], 1):
        texts += [(f"shot {i} headline", shot["headline"]), (f"shot {i} voiceover", shot["voiceover"])]
    return texts


def _strings(value):
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _shape(brief):
    errors = []
    if not isinstance(brief, dict):
        return ["The brief must be a JSON object."]
    for key in ("topic", "title", "caption"):
        if not isinstance(brief.get(key), str) or not brief[key].strip():
            errors.append(f"'{key}' must be a non-empty string.")
    if brief.get("style") not in STYLES:
        errors.append("'style' must be 'motion', 'flow' or 'clips'.")
    for key in ("hashtags", "claims_used"):
        if not _strings(brief.get(key)):
            errors.append(f"'{key}' must be a list of strings.")
    for key in ("keep_clip_audio", "contains_ai_media"):
        if not isinstance(brief.get(key), bool):
            errors.append(f"'{key}' must be true or false.")
    if not isinstance(brief.get("music"), str):
        errors.append("'music' must be a file name or an empty string.")
    idea = brief.get("idea")
    if not isinstance(idea, dict) or not isinstance(idea.get("summary"), str):
        errors.append("'idea' needs a 'summary' and 'sources'.")
    elif not _strings(idea.get("sources")) or not idea["sources"] or any(
            urlparse(s).scheme != "https" for s in idea["sources"]):
        errors.append("'idea.sources' needs at least one https link you actually read.")
    shots = brief.get("shots")
    if not isinstance(shots, list) or not 1 <= len(shots) <= 12 or not all(isinstance(s, dict) for s in shots):
        errors.append("'shots' must be a list of 1 to 12 objects.")
    else:
        for i, shot in enumerate(shots, 1):
            for key in ("headline", "voiceover"):
                if not isinstance(shot.get(key), str):
                    errors.append(f"Shot {i}: '{key}' must be a string (may be empty).")
            if type(shot.get("seconds")) is not int:
                errors.append(f"Shot {i}: 'seconds' must be a whole number.")
    return errors


def validate(brief, kit, conf=None):
    """Return a list of problems. An empty list means the brief is usable."""
    conf = conf or settings()
    errors = _shape(brief)
    if errors:
        return errors
    model = conf["flow_models"].get(brief.get("flow_model"))
    if brief["style"] == "flow" and not model:
        return [f"'flow_model' must be one of: {', '.join(conf['flow_models'])}."]

    for i, shot in enumerate(brief["shots"], 1):
        if brief["style"] == "flow":
            if shot["seconds"] not in model["seconds"]:
                errors.append(f"Shot {i}: 'seconds' must be one of {model['seconds']}.")
            if len(str(shot.get("flow_prompt", "")).strip()) < 20:
                errors.append(f"Shot {i}: 'flow_prompt' must describe the shot.")
        elif not 2 <= shot["seconds"] <= 12:
            errors.append(f"Shot {i}: 'seconds' must be 2 to 12.")
        if brief["style"] == "motion" and not shot["headline"].strip():
            errors.append(f"Shot {i}: motion style needs a headline.")
        if len(shot["headline"]) > 60:
            errors.append(f"Shot {i}: headline is over 60 characters.")
        if len(shot["voiceover"].split()) > max(shot["seconds"], 0) * 2.6:
            errors.append(f"Shot {i}: voiceover is too long for {shot['seconds']} seconds.")

    total = sum(s["seconds"] for s in brief["shots"])
    if not conf["min_seconds"] <= total <= conf["max_seconds"]:
        errors.append(f"Total length is {total}s; it must be {conf['min_seconds']}-{conf['max_seconds']}s.")

    caption = full_caption(brief)
    if len(caption) > 2200 or caption.count("#") > 30 or caption.count("@") > 20:
        errors.append("Caption limits: 2200 characters, 30 hashtags, 20 mentions.")
    if len(brief["title"]) > 100 or "<" in caption + brief["title"] or ">" in caption + brief["title"]:
        errors.append("Title is over 100 characters, or the text contains < or >.")
    if any(not re.fullmatch(r"#\w+", tag) for tag in brief["hashtags"]):
        errors.append("Each hashtag must look like #Word.")

    claims = {c["id"]: c["text"] for c in kit["approved_claims"]}
    unknown = [c for c in brief["claims_used"] if c not in claims]
    if unknown:
        errors.append(f"Unknown claim ids: {', '.join(unknown)}.")

    allowed_numbers = set(re.findall(r"\d+", " ".join(claims.values())))
    for where, text in public_texts(brief):
        lowered = text.lower()
        for phrase in kit["banned_phrases"]:
            if re.search(rf"(?<!\w){re.escape(phrase.lower())}(?!\w)", lowered):
                errors.append(f"Banned phrase '{phrase}' in {where}.")
        if where != "hashtags":
            if re.search(r"[₹$€£]\s*\d|\brs\.?\s*\d", lowered):
                errors.append(f"Price in {where}; put it in an approved claim or remove it.")
            extra = set(re.findall(r"\d+", text)) - allowed_numbers
            if extra:
                errors.append(f"Number {', '.join(sorted(extra))} in {where} is not part of an approved claim.")

    music = brief["music"]
    if music and (re.search(r"[\\/:]", music) or music.startswith(".")):
        errors.append("'music' must be a plain file name inside the brand's music folder.")
    return errors


def load(draft):
    brief = read_json(draft.path("brief.json"))
    errors = validate(brief, draft.brand.kit())
    if errors:
        raise AgentError("The brief has problems:\n- " + "\n- ".join(errors))
    return brief


def shotpack(draft, brief):
    """Instructions for the person who generates the clips in Google Flow."""
    conf = settings()
    if brief["style"] == "motion":
        raise AgentError("Motion style needs no clips; run 'render'.")
    if brief["style"] == "clips":
        lines = [f"# Shot list: {brief['topic']}", "",
                 f"Film or generate each shot with any tool, 9:16, and save into `{draft.path('clips')}`.", ""]
        for i, shot in enumerate(brief["shots"], 1):
            lines += [f"## `shot-{i:02d}.mp4` (at least {shot['seconds']} s)", "",
                      str(shot.get("flow_prompt") or shot["headline"]).strip(), ""]
        path = draft.path("shotpack.md")
        path.write_text("\n".join(lines), encoding="utf-8")
        return path, 0
    model = conf["flow_models"][brief["flow_model"]]
    if "credits_per_clip" in model:
        credits = model["credits_per_clip"] * len(brief["shots"])
    else:
        credits = model["credits_per_second"] * sum(s["seconds"] for s in brief["shots"])
    lines = [f"# Shot pack: {brief['topic']}", "",
             f"1. Open Google Flow, choose **{model['label']}**, **9:16 vertical**.",
             "2. Generate each shot, download it.",
             f"3. Save into `{draft.path('clips')}` with the exact name shown.", "",
             f"About **{credits} credits** for one take of each shot (rates checked {conf['flow_rates_checked']}; "
             "trust the number Flow shows).", "",
             "Reject clips with garbled text, distorted hands or faces, or another company's logo.", ""]
    for i, shot in enumerate(brief["shots"], 1):
        lines += [f"## `shot-{i:02d}.mp4` ({shot['seconds']} s)", "", "```text", shot["flow_prompt"].strip(), "```", ""]
    path = draft.path("shotpack.md")
    path.write_text("\n".join(lines), encoding="utf-8")
    return path, credits
