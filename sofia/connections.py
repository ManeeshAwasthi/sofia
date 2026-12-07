"""The slots where an owner plugs in their own accounts. Values are written, never shown again."""

import os
import shutil

from .core import AgentError

GROUPS = {
    "instagram": ("Instagram posting and results", "Needed to post to Instagram. HANDOVER.md step 4.",
                  ("IG_USER_ID", "IG_ACCESS_TOKEN")),
    "voice": ("AI voiceover (Gemini)", "Optional. Billed by Google separately from AI Pro. Step 5.",
              ("GEMINI_API_KEY",)),
    "youtube-ideas": ("YouTube idea watching", "Optional. Step 6.", ("YOUTUBE_API_KEY",)),
    "youtube-posting": ("YouTube Shorts posting", "Optional. Save both, then press Sign in. Step 7.",
                        ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET")),
}
KEYS = tuple(key for group in GROUPS.values() for key in group[2])


def _write(brand, changes):
    """Rewrite secrets.env outside the project, keeping lines we do not manage."""
    path = brand.secrets_dir / "secrets.env"
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.is_file() else []
    kept = [line for line in lines if line.partition("=")[0].strip() not in changes]
    kept += [f"{key}={value}" for key, value in changes.items() if value]
    tmp = path.with_name("secrets.env.tmp")
    tmp.touch(mode=0o600)
    tmp.write_text("\n".join(kept) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def save(brand, form):
    """Store the filled fields; an empty field keeps what is already there."""
    changes = {}
    for key in KEYS:
        value = form.get(key, "").strip()
        if not value:
            continue
        if len(value) > 2000 or not value.isprintable() or " " in value:
            raise AgentError(f"{key} does not look like a key or id. Paste it without spaces or line breaks.")
        if key == "IG_USER_ID" and not value.isdigit():
            raise AgentError("IG_USER_ID is a number, not the username.")
        changes[key] = value
    if not changes:
        raise AgentError("Nothing to save.")
    _write(brand, changes)
    return sorted(changes)


def remove(brand, group):
    if group not in GROUPS:
        raise AgentError("Unknown connection.")
    _write(brand, {key: "" for key in GROUPS[group][2]})
    if group == "youtube-posting":
        (brand.secrets_dir / "youtube.json").unlink(missing_ok=True)


def is_set(brand, key):
    return bool(brand.secret(key, required=False))


def local_slots(brand):
    """Things connected by putting files or text in the brand folder."""
    kit = brand.kit()
    watch = kit.get("watch") or {}
    music = [p for p in (brand.dir / "music").glob("*") if p.with_name(p.name + ".license.txt").is_file()]
    return [
        ("FFmpeg (video engine)", bool(shutil.which("ffmpeg")), "Install it once. HANDOVER.md step 1."),
        ("Brand kit confirmed", brand.confirmed(), str(brand.kit_path)),
        ("Logo", (brand.dir / "logo.png").is_file(), f"Optional: {brand.dir / 'logo.png'}"),
        ("Licensed music", bool(music), f"Optional: {brand.dir / 'music'}, each with a .license.txt"),
        ("Pages to watch", bool(watch.get("instagram") or watch.get("youtube")), "'watch' in brand.json"),
    ]
