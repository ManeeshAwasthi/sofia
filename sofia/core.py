"""Paths, settings, secrets, storage and HTTP shared by every module."""

import contextlib
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class AgentError(Exception):
    """An expected failure with a message meant for the person running the tool."""


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        if default is not None:
            return default
        raise AgentError(f"Missing file: {path}") from None
    except json.JSONDecodeError as exc:
        raise AgentError(f"Invalid JSON in {path}: {exc}") from None


def write_json(path, data):
    """Atomic write, so an interrupted run never leaves half a record."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for attempt in range(20):
        try:
            return os.replace(tmp, path)
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.05)


def settings():
    return read_json(ROOT / "config" / "settings.json")


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def stamp():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


@contextlib.contextmanager
def file_lock(path):
    try:
        handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise AgentError(f"Busy. If nothing else is running, delete {path}") from None
    try:
        yield
    finally:
        os.close(handle)
        Path(path).unlink(missing_ok=True)


class Brand:
    """One brand's workspace. Nothing here is ever committed to git."""

    def __init__(self, slug):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", slug):
            raise AgentError("A brand id uses lowercase letters, numbers and hyphens.")
        self.slug = slug
        self.dir = Path(os.environ.get("SOFIA_HOME") or ROOT / "workspaces") / slug
        self.kit_path = self.dir / "brand.json"
        self.drafts_dir = self.dir / "drafts"
        self.secrets_dir = Path(os.environ.get("SOFIA_SECRETS") or Path.home() / ".sofia") / slug

    def kit(self):
        if not self.kit_path.is_file():
            raise AgentError(f"No brand '{self.slug}'. Create it with: python -m sofia brand-new {self.slug}")
        return read_json(self.kit_path)

    def state(self):
        base = {"autopilot": False, "streak": 0, "confirmed_sha": "", "used_slots": []}
        return {**base, **read_json(self.dir / "state.json", default={})}

    def save_state(self, **changes):
        write_json(self.dir / "state.json", {**self.state(), **changes})

    def confirmed(self):
        """The owner confirms an exact version of the kit; any edit needs a new confirmation."""
        return self.kit_path.is_file() and self.state()["confirmed_sha"] == sha256(self.kit_path)

    def secret(self, key, required=True):
        value = os.environ.get(key, "")
        path = self.secrets_dir / "secrets.env"
        if not value and path.is_file():
            for line in path.read_text(encoding="utf-8-sig").splitlines():
                name, sep, rest = line.partition("=")
                if sep and name.strip() == key:
                    value = rest.strip().strip("\"'")
        if not value and required:
            raise AgentError(f"{key} is not set. Add it to {path} (see HANDOVER.md).")
        return value

    def drafts(self):
        if not self.drafts_dir.is_dir():
            return []
        return [Draft(self, p.name) for p in sorted(self.drafts_dir.iterdir()) if (p / "draft.json").is_file()]


class Draft:
    def __init__(self, brand, draft_id):
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", draft_id):
            raise AgentError(f"Invalid draft id: {draft_id}")
        self.brand = brand
        self.id = draft_id
        self.dir = brand.drafts_dir / draft_id
        if not (self.dir / "draft.json").is_file():
            raise AgentError(f"No such draft: {draft_id}")

    @classmethod
    def create(cls, brand, title):
        brand.kit()
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:30].strip("-") or "reel"
        base = f"{time.strftime('%Y%m%d-%H%M%S')}-{slug}"
        draft_id, n = base, 1
        while (brand.drafts_dir / draft_id).exists():
            n += 1
            draft_id = f"{base}-{n}"
        folder = brand.drafts_dir / draft_id
        for sub in ("clips", "voice", "review"):
            (folder / sub).mkdir(parents=True)
        write_json(folder / "draft.json", {"id": draft_id, "request": title, "status": "new", "history": []})
        return cls(brand, draft_id)

    def path(self, name):
        return self.dir / name

    def data(self):
        return read_json(self.path("draft.json"))

    def update(self, event, **changes):
        record = self.data()
        record.update(changes)
        record["history"].append({"at": stamp(), "event": event})
        write_json(self.path("draft.json"), record)

    def lock(self):
        return file_lock(self.path(".lock"))


def redact(text, *values):
    for value in values:
        if value:
            text = text.replace(value, "[redacted]")
    return re.sub(r"(access_token|refresh_token|client_secret|key|upload_id)=[^&\s\"']+", r"\1=[redacted]", text)


def http(url, *, method="GET", headers=None, data=None, timeout=300, hide=(), ok=()):
    """Return (status, headers, body). Statuses in `ok` are returned instead of raised."""
    request = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    safe_url = redact(url, *hide)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.headers, response.read()
    except urllib.error.HTTPError as exc:
        if exc.code in ok:
            return exc.code, exc.headers, exc.read()
        body = exc.read().decode("utf-8", "replace")[:500]
        raise AgentError(redact(f"HTTP {exc.code} from {safe_url}: {body}", *hide)) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise AgentError(redact(f"Request to {safe_url} failed: {exc}", *hide)) from None


def http_json(url, **kwargs):
    body = http(url, **kwargs)[2]
    try:
        return json.loads(body or b"{}")
    except json.JSONDecodeError:
        raise AgentError("The service returned something that is not JSON.") from None
