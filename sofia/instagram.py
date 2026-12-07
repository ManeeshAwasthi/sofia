"""Instagram Reels through the official API (Facebook Login, resumable upload)."""

import json
import time

from .core import AgentError, http_json, settings

METRICS = "views,reach,likes,comments,saved,shares,ig_reels_avg_watch_time"


def _graph(path):
    return f"https://graph.facebook.com/{settings()['graph_api_version']}/{path}"


def whoami(brand):
    token, user = brand.secret("IG_ACCESS_TOKEN"), brand.secret("IG_USER_ID")
    return http_json(_graph(f"{user}?fields=username"), headers={"Authorization": f"Bearer {token}"}, hide=(token,))


def publish(brand, video, caption, ai_generated, record, save, wait=time.sleep):
    """`record` survives crashes through `save`, so a reel is never posted twice."""
    if record.get("media_id"):
        return record
    token, user = brand.secret("IG_ACCESS_TOKEN"), brand.secret("IG_USER_ID")
    auth = {"Authorization": f"OAuth {token}"}

    def call(url, method="GET", body=None, headers=None, data=None):
        headers = {**auth, **(headers or {})}
        if body is not None:
            data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
        return http_json(url, method=method, headers=headers, data=data, hide=(token,))

    if record.get("publish_attempted"):
        raise AgentError("A publish was already attempted and its result is unknown. "
                         "Check the Instagram profile before doing anything else.")
    # A failed run before the publish call is safe to restart with a fresh container.
    created = call(_graph(f"{user}/media?upload_type=resumable"), "POST",
                   {"media_type": "REELS", "upload_type": "resumable", "caption": caption,
                    "is_ai_generated": ai_generated})
    container, upload_url = created["id"], created["uri"]
    if not upload_url.startswith("https://rupload.facebook.com/"):
        raise AgentError("Unexpected upload address; stopping before sending the token.")
    record["container_id"] = container
    save()

    size = video.stat().st_size
    with open(video, "rb") as handle:
        reply = call(upload_url, "POST", headers={"offset": "0", "file_size": str(size),
                     "Content-Length": str(size), "Content-Type": "application/octet-stream"}, data=handle.read())
    if not reply.get("success"):
        raise AgentError("Instagram did not accept the upload.")

    for attempt in range(11):
        status = call(_graph(f"{container}?fields=status_code,status"))
        if status.get("status_code") == "FINISHED":
            break
        if status.get("status_code") in ("ERROR", "EXPIRED") or attempt == 10:
            raise AgentError(f"Instagram processing did not finish: {status.get('status', status.get('status_code'))}")
        wait(30)

    record["publish_attempted"] = True
    save()
    media = call(_graph(f"{user}/media_publish"), "POST", {"creation_id": container})
    record["media_id"] = media["id"]
    save()
    try:
        record["url"] = call(_graph(f"{media['id']}?fields=permalink")).get("permalink", "")
        save()
    except AgentError:
        pass  # The reel is live; a missing link is not a failure.
    return record


def insights(brand, media_id):
    token = brand.secret("IG_ACCESS_TOKEN")
    data = http_json(_graph(f"{media_id}/insights?metric={METRICS}"),
                     headers={"Authorization": f"Bearer {token}"}, hide=(token,))
    return {m["name"]: m["values"][0]["value"] for m in data.get("data", []) if m.get("values")}
