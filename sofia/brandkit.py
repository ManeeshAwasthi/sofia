"""Check a brand kit before anyone relies on it."""

import re

from .core import ROOT, read_json

TEXT = ("name", "website", "what_it_is", "language", "tone")
LISTS = ("market", "audience", "banned_phrases", "rules")


def _strings(value):
    return isinstance(value, list) and all(isinstance(v, str) and v.strip() for v in value)


def problems(kit):
    """Return what still needs fixing. An empty list means the kit can be confirmed."""
    if not isinstance(kit, dict):
        return ["The brand kit must be a JSON object."]
    found = []
    for key in TEXT:
        if not isinstance(kit.get(key), str) or not kit[key].strip():
            found.append(f"'{key}' must be filled in.")
    for key in LISTS:
        if not _strings(kit.get(key)):
            found.append(f"'{key}' must be a list of text.")
    claims = kit.get("approved_claims")
    if not isinstance(claims, list) or not all(
            isinstance(c, dict) and isinstance(c.get("id"), str) and isinstance(c.get("text"), str) for c in claims):
        found.append("'approved_claims' must be a list of {id, text}. It may be empty.")
    colors = kit.get("colors")
    for key in ("background", "background2", "text", "accent"):
        if not isinstance(colors, dict) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(colors.get(key, ""))):
            found.append(f"'colors.{key}' must look like #RRGGBB.")
    workflow = kit.get("workflow")
    if not isinstance(workflow, dict):
        found.append("'workflow' is missing.")
    else:
        for key in ("goal", "call_to_action"):
            if not str(workflow.get(key, "")).strip():
                found.append(f"'workflow.{key}' must be filled in.")
        if workflow.get("video_source") not in ("motion", "flow", "own"):
            found.append("'workflow.video_source' must be motion, flow or own.")
        if workflow.get("voice") not in ("ai", "own", "none"):
            found.append("'workflow.voice' must be ai, own or none.")
    platforms = kit.get("platforms")
    if not _strings(platforms) or not platforms or set(platforms) - {"instagram", "youtube"}:
        found.append("'platforms' must list instagram, youtube or both.")
    times = kit.get("posting_times")
    if not _strings(times) or not times or not all(re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", t) for t in times):
        found.append("'posting_times' must be a list such as [\"13:00\"].")

    template = read_json(ROOT / "brands" / "example.brand.json")
    for key in ("name", "website", "handle", "what_it_is", "market", "audience", "tone", "approved_claims"):
        if key in kit and kit[key] == template[key]:
            found.append(f"'{key}' still has the template's placeholder.")
    return found
