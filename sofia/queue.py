"""Approval, posting times, autopilot and publishing. Only the dashboard calls the approval functions."""

from datetime import datetime, timedelta

from . import brief as briefs
from . import brandkit, instagram, render, youtube
from .core import AgentError, file_lock, read_json, settings, sha256


def _times(kit):
    times = []
    for value in kit.get("posting_times", []):
        hour, minute = value.split(":")
        times.append((int(hour), int(minute)))
    return sorted(times)


def next_slot(brand, now=None):
    """The next posting time (this computer's clock) that no approved draft already holds."""
    now = now or datetime.now()
    taken = {d.data()["approval"]["post_at"] for d in brand.drafts() if d.data()["status"] == "approved"}
    times = _times(brand.kit())
    if not times:
        raise AgentError("Add posting_times to the brand kit.")
    for day in range(60):
        for hour, minute in times:
            slot = (now + timedelta(days=day)).replace(hour=hour, minute=minute, second=0, microsecond=0)
            text = slot.isoformat(timespec="minutes")
            if slot > now and text not in taken:
                return text
    raise AgentError("No free posting time in the next 60 days.")


def confirm_brand(brand):
    found = brandkit.problems(brand.kit())
    if found:
        raise AgentError("Fix the brand kit first: " + " ".join(found))
    brand.save_state(confirmed_sha=sha256(brand.kit_path))


def approve(draft, when="slot", by="person", now=None):
    now = now or datetime.now()
    brand = draft.brand
    with draft.lock():
        record = draft.data()
        if record["status"] not in ("ready", "failed"):
            raise AgentError(f"A draft that is '{record['status']}' cannot be approved.")
        if not brand.confirmed():
            raise AgentError("Confirm the brand kit first.")
        if not render.unchanged_since_check(draft):
            raise AgentError("The video or brief changed after the checks. Render it again.")
        briefs.load(draft)  # The brand rules may have changed since the render.
        post_at = now.isoformat(timespec="minutes") if when == "now" else next_slot(brand, now)
        qa_hashes = {"video_sha256": sha256(draft.path("final.mp4")), "brief_sha256": sha256(draft.path("brief.json"))}
        draft.update(f"approved by {by}", status="approved",
                     approval={**qa_hashes, "by": by, "post_at": post_at}, error="")
    if by == "person" and record["status"] == "ready":
        brand.save_state(streak=brand.state()["streak"] + 1)


def reject(draft, reason):
    with draft.lock():
        if draft.data()["status"] not in ("new", "ready", "approved", "failed"):
            raise AgentError("This draft can no longer be rejected.")
        draft.update("rejected", status="rejected", rejected_reason=reason[:500], approval=None)
    draft.brand.save_state(streak=0)


def resolve(draft, on_instagram):
    """A person looked at the profile and says whether an uncertain reel is there."""
    with draft.lock():
        record = draft.data()
        if record["status"] != "check":
            raise AgentError("Nothing to resolve.")
        results = record["publish"]
        if on_instagram:
            results["instagram"]["media_id"] = results["instagram"].get("media_id") or "confirmed-by-person"
        else:
            results["instagram"] = {}
        draft.update("resolved by person", status="failed", publish=results, approval=None,
                     error="Approve again to finish the remaining platforms." if on_instagram else "")
        if on_instagram and set(draft.brand.kit()["platforms"]) <= {"instagram"}:
            draft.update("posted", status="posted", error="")


def recover(brand):
    """Run once at start-up, when no other scheduler can be running: clear what a crash left behind."""
    (brand.dir / ".tick.lock").unlink(missing_ok=True)
    for draft in brand.drafts():
        record = draft.data()
        if record["status"] == "posting":
            draft.path(".lock").unlink(missing_ok=True)
            ig = (record.get("publish") or {}).get("instagram", {})
            unknown = ig.get("publish_attempted") and not ig.get("media_id")
            draft.update("recovered after a stop", status="check" if unknown else "failed",
                         error="Posting was interrupted.")


def set_autopilot(brand, on):
    if on:
        needed = settings()["autopilot_unlock_approvals"]
        if not brand.confirmed():
            raise AgentError("Confirm the brand kit first.")
        if brand.state()["streak"] < needed:
            raise AgentError(f"Autopilot unlocks after {needed} approvals in a row.")
    brand.save_state(autopilot=bool(on))


def publish(draft):
    brand = draft.brand
    with draft.lock():
        record = draft.data()
        approval = record.get("approval")
        if record["status"] != "approved" or not approval:
            raise AgentError("Not approved.")
        if not brand.confirmed() or not render.unchanged_since_check(draft, approval):
            draft.update("approval voided: something changed", status="ready", approval=None)
            raise AgentError("The video, brief or brand kit changed after approval.")
        brief = briefs.load(draft)
        platforms = brand.kit().get("platforms") or []
        if not platforms or set(platforms) - {"instagram", "youtube"}:
            raise AgentError("'platforms' must list instagram, youtube or both.")
        ai = bool(brief["contains_ai_media"] or brief["style"] == "flow" or record.get("ai_voice"))
        results = record.get("publish") or {}
        draft.update("posting", status="posting", publish=results)

        def save():
            draft.update("progress", publish=results)

        video, caption = draft.path("final.mp4"), briefs.full_caption(brief)
        try:
            for platform in platforms:
                result = results.setdefault(platform, {})
                if platform == "instagram":
                    instagram.publish(brand, video, caption, ai, result, save)
                else:
                    youtube.publish(brand, video, brief["title"], caption, ai, result, save)
        except Exception as exc:
            ig = results.get("instagram", {})
            unknown = ig.get("publish_attempted") and not ig.get("media_id")
            draft.update("publish failed", status="check" if unknown else "failed", publish=results, error=str(exc))
            raise
        draft.update("posted", status="posted", publish=results)


def tick(brand, now=None, log=print):
    """One scheduler pass: autopilot picks a draft at a posting time, then due drafts are posted."""
    now = now or datetime.now()
    conf = settings()
    brand.dir.mkdir(parents=True, exist_ok=True)
    with file_lock(brand.dir / ".tick.lock"):
        state = brand.state()
        if state["autopilot"] and brand.confirmed():
            for hour, minute in _times(brand.kit()):
                slot = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
                key = slot.isoformat(timespec="minutes")
                late = now - slot
                if not timedelta() <= late <= timedelta(minutes=conf["autopilot_grace_minutes"]):
                    continue
                if key in state["used_slots"]:
                    continue
                drafts = brand.drafts()
                covered = any((d.data().get("approval") or {}).get("post_at") == key for d in drafts)
                if not covered:
                    ready = next((d for d in drafts if d.data()["status"] == "ready"
                                  and not read_json(d.path("qa.json"), default={}).get("warnings")), None)
                    if not ready:
                        continue
                    try:
                        approve(ready, when="now", by="autopilot", now=slot)
                    except AgentError as exc:
                        log(f"autopilot skipped {ready.id}: {exc}")
                        continue
                state["used_slots"] = (state["used_slots"] + [key])[-50:]
                brand.save_state(used_slots=state["used_slots"])

        for draft in brand.drafts():
            record = draft.data()
            if record["status"] != "approved":
                continue
            due = datetime.fromisoformat(record["approval"]["post_at"])
            if now < due:
                continue
            if now - due > timedelta(hours=conf["missed_post_hours"]):
                draft.update("posting time missed", status="ready", approval=None,
                             error="Posting time was missed (computer off?). Approve again.")
                continue
            try:
                publish(draft)
                log(f"posted {draft.id}")
            except Exception as exc:  # One bad draft must not stop the queue; the record keeps the error.
                log(f"could not post {draft.id}: {exc}")
