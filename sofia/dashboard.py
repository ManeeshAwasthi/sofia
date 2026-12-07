"""A private approval page on this computer only. It is the one place a person approves reels."""

import html
import re
import secrets
import threading
import time
import webbrowser
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import brief as briefs
from . import connections, instagram, queue, youtube
from .core import AgentError, Draft, read_json, settings

STYLE = """body{font:15px/1.5 system-ui,sans-serif;background:#0f1115;color:#eceef2;margin:0 auto;max-width:900px;padding:20px}
a{color:#9cc4ff}.card{display:flex;gap:18px;flex-wrap:wrap;background:#191c23;border-radius:12px;padding:16px;margin:14px 0}
video{width:240px;aspect-ratio:9/16;background:#000;border-radius:8px}.info{flex:1;min-width:260px}
pre{white-space:pre-wrap;font:inherit;background:#11141a;padding:10px;border-radius:8px}
button{font:inherit;padding:8px 14px;border-radius:8px;border:0;background:#3a7afe;color:#fff;cursor:pointer;margin:4px 4px 0 0}
button.no{background:#5a2b35}nav a{margin-right:14px}input.key{display:block;width:100%;max-width:420px;margin:4px 0 8px}input{font:inherit;padding:7px;border-radius:8px;border:1px solid #333;background:#11141a;color:#fff}
.warn{color:#ffcf6b}.err{color:#ff8b8b}form{display:inline}form.keys{display:block;margin-top:10px}body,.info{overflow-wrap:anywhere}"""

ORDER = {"check": 0, "failed": 1, "ready": 2, "approved": 3, "posting": 4, "new": 5, "posted": 6, "rejected": 7}


def e(value):
    return html.escape(str(value), quote=True)


def _button(csrf, action, label, draft="", extra="", css=""):
    return (f'<form method="post" action="/{action}"><input type="hidden" name="csrf" value="{csrf}">'
            f'<input type="hidden" name="draft" value="{e(draft)}">{extra}<button class="{css}">{e(label)}</button></form>')


def _card(draft, csrf):
    record = draft.data()
    status = record["status"]
    brief = read_json(draft.path("brief.json"), default={})
    qa = read_json(draft.path("qa.json"), default={})
    out = ['<div class="card">']
    if draft.path("final.mp4").is_file():
        out.append(f'<video controls preload="metadata" src="/video/{e(draft.id)}"></video>')
    out.append(f'<div class="info"><b>{e(brief.get("topic", record["request"]))}</b><br>Status: {e(status)}')
    approval = record.get("approval")
    if approval:
        out.append(f' &middot; posts {e(approval["post_at"].replace("T", " "))} &middot; approved by {e(approval["by"])}')
    if record.get("error"):
        out.append(f'<p class="err">{e(record["error"])}</p>')
    if status == "check":
        out.append('<p class="err">Instagram may or may not have this reel. Check the profile, then choose.</p>')
        out.append(_button(csrf, "it-is-posted", "It is on Instagram", draft.id))
        out.append(_button(csrf, "not-posted", "It is not there", draft.id, css="no"))
    for warning in qa.get("warnings", []):
        out.append(f'<p class="warn">{e(warning)}</p>')
    if brief:
        try:
            out.append(f"<pre>{e(briefs.full_caption(brief))}</pre>")
            idea = brief["idea"]
            links = " ".join(f'<a href="{e(s)}" rel="noreferrer noopener" target="_blank">source</a>'
                             for s in idea["sources"] if s.startswith("https://"))
            out.append(f"<p>Idea: {e(idea['summary'])} {links}</p>")
        except (KeyError, TypeError, AttributeError):
            out.append('<p class="err">The brief is incomplete.</p>')
    for platform, result in (record.get("publish") or {}).items():
        if str(result.get("url", "")).startswith("https://"):
            out.append(f'<p><a href="{e(result["url"])}" target="_blank" rel="noreferrer noopener">{e(platform)}</a></p>')
    if record.get("insights"):
        out.append("<p>" + e(", ".join(f"{k} {v}" for k, v in record["insights"].items())) + "</p>")
    if status in ("ready", "failed"):
        out.append(_button(csrf, "approve-slot", "Approve for next posting time", draft.id))
        out.append(_button(csrf, "approve-now", "Post now", draft.id))
    if status in ("ready", "failed", "approved", "new"):
        reason = '<input name="reason" placeholder="Why? (the agent learns from this)">'
        out.append("<br>" + _button(csrf, "reject", "Reject", draft.id, reason, "no"))
    out.append("</div></div>")
    return "".join(out)


def _head(brand, message):
    kit = brand.kit()
    out = (f"<!doctype html><meta charset='utf-8'><title>Sofia: {e(kit['name'])} reels</title><style>{STYLE}</style>"
           f"<h1>Sofia &middot; {e(kit['name'])} reels</h1><nav><a href='/'>Drafts</a><a href='/connections'>Connections</a></nav>")
    return out + (f'<p class="warn">{e(message)}</p>' if message else "")


def connections_page(brand, csrf, message=""):
    body = [_head(brand, message), "<h2>Connections</h2><p>Your accounts, stored on this computer in "
            f"{e(brand.secrets_dir)}. Saved values are never shown again.</p>"]
    for name, (title, note, keys) in connections.GROUPS.items():
        ready = all(connections.is_set(brand, key) for key in keys)
        fields = "".join(
            f"<label>{key} ({'saved' if connections.is_set(brand, key) else 'empty'})"
            f"<input class='key' type='password' name='{key}' autocomplete='off'></label>" for key in keys)
        body.append(f'<div class="card"><div class="info"><b>{e(title)}</b>: {"filled" if ready else "not connected"}'
                    f"<br>{e(note)}")
        body.append(f'<form class="keys" method="post" action="/save-connection"><input type="hidden" name="csrf" value="{csrf}">'
                    f"{fields}<button>Save</button></form><br>")
        extra = f'<input type="hidden" name="group" value="{name}">'
        if name == "instagram" and ready:
            body.append(_button(csrf, "test-instagram", "Test"))
        if name == "youtube-posting" and ready:
            signed_in = (brand.secrets_dir / "youtube.json").is_file()
            body.append(_button(csrf, "youtube-sign-in", "Sign in again" if signed_in else "Sign in with Google"))
        body.append(_button(csrf, "remove-connection", "Remove", extra=extra, css="no"))
        body.append("</div></div>")
    body.append("<h2>Files and settings</h2>")
    for title, ready, note in connections.local_slots(brand):
        body.append(f"<p><b>{e(title)}</b>: {'ready' if ready else 'not yet'}<br>{e(note)}</p>")
    body.append("<p><b>Writer</b>: your own Codex or Claude Code, opened in the project folder.<br>"
                "<b>Google Flow</b>: used in your own browser; save clips into the draft's clips folder.</p>")
    return "".join(body)


def page(brand, csrf, message=""):
    kit, state = brand.kit(), brand.state()
    needed = settings()["autopilot_unlock_approvals"]
    body = [_head(brand, message)]
    if not brand.confirmed():
        body.append("<h2>Confirm your brand kit</h2><p>Nothing posts until you confirm that every claim is true "
                    "and every rule is right. Any later edit asks you again.</p>")
        body.append(f"<pre>{e(brand.kit_path.read_text(encoding='utf-8-sig'))}</pre>")
        body.append(_button(csrf, "confirm-brand", "I confirm this brand kit"))
    if state["autopilot"]:
        body.append("<p><b>Autopilot is ON.</b> Ready drafts post at your posting times. "
                    + _button(csrf, "autopilot-off", "Turn off", css="no") + "</p>")
    else:
        body.append(f"<p>Ask-first mode. Approvals in a row: {min(state['streak'], needed)} of {needed}. ")
        if state["streak"] >= needed and brand.confirmed():
            body.append(_button(csrf, "autopilot-on", "Turn on autopilot"))
        body.append("</p>")
    drafts = sorted(brand.drafts(), key=lambda d: (ORDER.get(d.data()["status"], 9), d.id))
    body += [_card(d, csrf) for d in drafts] or ["<p>No drafts yet. Ask your agent to make a reel.</p>"]
    return "".join(body)


def _sign_in(brand):
    try:
        youtube.login(brand)
        print("YouTube connected.")
    except Exception as exc:  # Runs in the background; report it in the terminal.
        print(f"YouTube sign-in failed: {exc}")


def act(brand, action, form):
    """Perform one button press; return a message to show, if any."""
    if action == "save-connection":
        return "Saved: " + ", ".join(connections.save(brand, form))
    if action == "remove-connection":
        connections.remove(brand, form.get("group", ""))
        return "Removed from this computer. Also revoke it in Meta or Google if you are disconnecting."
    if action == "test-instagram":
        return f"Instagram connected: @{instagram.whoami(brand).get('username')}"
    if action == "youtube-sign-in":
        threading.Thread(target=_sign_in, args=(brand,), daemon=True).start()
        return "Finish the sign-in in the Google tab that opens, then reload this page."
    draft_id = form.get("draft", "")
    if action == "confirm-brand":
        queue.confirm_brand(brand)
    elif action == "autopilot-on":
        queue.set_autopilot(brand, True)
    elif action == "autopilot-off":
        queue.set_autopilot(brand, False)
    elif action == "approve-slot":
        queue.approve(Draft(brand, draft_id), when="slot")
    elif action == "approve-now":
        queue.approve(Draft(brand, draft_id), when="now")
    elif action in ("it-is-posted", "not-posted"):
        queue.resolve(Draft(brand, draft_id), action == "it-is-posted")
    elif action == "reject":
        queue.reject(Draft(brand, draft_id), form.get("reason", ""))
    else:
        raise AgentError("Unknown action.")


def make_server(brand, port, key=None):
    key = key or secrets.token_urlsafe(24)
    session, csrf = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    cookie_name = f"sofia_{port}"
    messages = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # Never write the access key to a log.

        def _hosts(self):
            actual = self.server.server_port
            return {f"127.0.0.1:{actual}", f"localhost:{actual}"}

        def _send(self, status, body=b"", content="text/html; charset=utf-8", headers=()):
            self.send_response(status)
            for name, value in (("Content-Type", content), ("Content-Length", str(len(body))),
                                ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                                ("X-Frame-Options", "DENY"), ("Referrer-Policy", "same-origin"),
                                ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; "
                                 "media-src 'self'; form-action 'self'; frame-ancestors 'none'"), *headers):
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def _allowed(self):
            jar = SimpleCookie(self.headers.get("Cookie", ""))
            given = jar[cookie_name].value if cookie_name in jar else ""
            return self.headers.get("Host") in self._hosts() and secrets.compare_digest(given.encode(), session.encode())

        def do_GET(self):
            url = urlparse(self.path)
            given = parse_qs(url.query).get("key", [""])[0]
            if url.path == "/" and self.headers.get("Host") in self._hosts() and secrets.compare_digest(
                    given.encode(), key.encode()):
                cookie = f"{cookie_name}={session}; HttpOnly; SameSite=Strict; Path=/"
                return self._send(303, headers=(("Location", "/"), ("Set-Cookie", cookie)))
            if not self._allowed():
                return self._send(403, b"Open the dashboard with the link printed in the terminal.")
            if url.path in ("/", "/connections"):
                message = messages.pop() if messages else ""
                view = page if url.path == "/" else connections_page
                try:
                    return self._send(200, view(brand, csrf, message).encode())
                except AgentError as exc:
                    return self._send(500, e(exc).encode())
            match = re.fullmatch(r"/video/([a-z0-9-]+)", url.path)
            if match:
                return self._video(match.group(1))
            return self._send(404, b"Not found")

        def _video(self, draft_id):
            try:
                data = Draft(brand, draft_id).path("final.mp4").read_bytes()
            except (AgentError, FileNotFoundError):
                return self._send(404, b"Not found")
            wanted = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
            if wanted and int(wanted.group(1)) < len(data):
                start = int(wanted.group(1))
                end = min(int(wanted.group(2) or len(data) - 1), len(data) - 1)
                return self._send(206, data[start:end + 1], "video/mp4",
                                  (("Content-Range", f"bytes {start}-{end}/{len(data)}"), ("Accept-Ranges", "bytes")))
            return self._send(200, data, "video/mp4", (("Accept-Ranges", "bytes"),))

        def do_POST(self):
            if not self._allowed():
                return self._send(403, b"Forbidden")
            length = int(self.headers.get("Content-Length") or 0)
            if not 0 < length <= 10000:
                return self._send(400, b"Bad request")
            form = {k: v[0] for k, v in parse_qs(self.rfile.read(length).decode("utf-8", "replace")).items()}
            if not secrets.compare_digest(form.get("csrf", "").encode(), csrf.encode()):
                return self._send(403, b"Forbidden")
            action = urlparse(self.path).path.strip("/")
            try:
                message = act(brand, action, form)
            except AgentError as exc:
                message = str(exc)
            if message:
                messages.append(message)
            back = "/connections" if action.endswith(("connection", "instagram", "sign-in")) else "/"
            return self._send(303, headers=(("Location", back),))

    class Server(ThreadingHTTPServer):
        allow_reuse_address = False  # On Windows reuse would let a second scheduler share the port.

    server = Server(("127.0.0.1", port), Handler)
    return server, key


def serve(brand):
    brand.kit()
    port = settings()["dashboard_port"]
    try:
        server, key = make_server(brand, port)
    except OSError:
        raise AgentError(f"Port {port} is busy. Is the dashboard already running?") from None
    queue.recover(brand)

    def scheduler():
        while True:
            try:
                queue.tick(brand)
            except Exception as exc:  # Keep scheduling; show the problem.
                print(f"scheduler: {exc}")
            time.sleep(30)

    threading.Thread(target=scheduler, daemon=True).start()
    link = f"http://127.0.0.1:{port}/?key={key}"
    print(f"Dashboard (keep this link private):\n  {link}")
    print("Leave this window open: approved reels post only while it runs. Ctrl+C stops it.")
    webbrowser.open(link)  # Opens in the owner's own browser, so nothing needs copying.
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")
    finally:
        server.server_close()
