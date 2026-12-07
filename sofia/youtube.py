"""YouTube Shorts upload with the owner's own Google OAuth desktop client."""

import base64
import hashlib
import json
import secrets
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

from .core import AgentError, http, http_json, read_json, write_json

SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"
TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status"


def _form(url, fields, hide):
    return http_json(url, method="POST", data=urlencode(fields).encode(), hide=hide,
                     headers={"Content-Type": "application/x-www-form-urlencoded"})


def login(brand):
    """Run by a person: opens Google's consent page and stores the refresh token outside the repo."""
    client_id, client_secret = brand.secret("YOUTUBE_CLIENT_ID"), brand.secret("YOUTUBE_CLIENT_SECRET")
    verifier, state = secrets.token_urlsafe(64), secrets.token_urlsafe(24)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    result = {}

    class Callback(BaseHTTPRequestHandler):
        def do_GET(self):
            query = parse_qs(urlparse(self.path).query)
            if query.get("state") == [state] and "code" in query:
                result["code"] = query["code"][0]
            self.send_response(200 if result else 400)
            self.end_headers()
            self.wfile.write(b"You can close this tab." if result else b"Not accepted.")

        def log_message(self, *args):
            pass

    with HTTPServer(("127.0.0.1", 0), Callback) as server:
        server.timeout = 300
        redirect = f"http://127.0.0.1:{server.server_port}"
        url = "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
            "client_id": client_id, "redirect_uri": redirect, "response_type": "code", "scope": SCOPES,
            "code_challenge": challenge, "code_challenge_method": "S256", "state": state})
        print(f"Open this address if the browser does not:\n{url}")
        webbrowser.open(url)
        server.handle_request()
    if not result:
        raise AgentError("Sign-in was not completed.")
    token = _form(TOKEN_URL, {"client_id": client_id, "client_secret": client_secret, "code": result["code"],
                              "code_verifier": verifier, "grant_type": "authorization_code",
                              "redirect_uri": redirect}, (client_secret,))
    write_json(brand.secrets_dir / "youtube.json", {"refresh_token": token["refresh_token"]})


def access_token(brand):
    client_id, client_secret = brand.secret("YOUTUBE_CLIENT_ID"), brand.secret("YOUTUBE_CLIENT_SECRET")
    refresh = read_json(brand.secrets_dir / "youtube.json")["refresh_token"]
    return _form(TOKEN_URL, {"client_id": client_id, "client_secret": client_secret, "refresh_token": refresh,
                             "grant_type": "refresh_token"}, (client_secret, refresh))["access_token"]


def publish(brand, video, title, description, ai_generated, record, save):
    if record.get("media_id"):
        return record
    token = access_token(brand)
    auth = {"Authorization": f"Bearer {token}"}
    size = video.stat().st_size

    def done(body):
        record["media_id"] = json.loads(body)["id"]
        record["url"] = f"https://youtube.com/shorts/{record['media_id']}"
        record.pop("session", None)
        save()
        return record

    offset = 0
    if record.get("session"):  # Ask what arrived before sending anything again.
        status, headers, body = http(record["session"], method="PUT", data=b"", hide=(token,), ok=(308,),
                                     headers={**auth, "Content-Length": "0", "Content-Range": f"bytes */{size}"})
        if status in (200, 201):
            return done(body)
        received = headers.get("Range")
        offset = int(received.rsplit("-", 1)[1]) + 1 if received else 0
    else:
        meta = {"snippet": {"title": title, "description": description, "categoryId": "22"},
                "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False,
                           "containsSyntheticMedia": ai_generated}}
        _, headers, _ = http(UPLOAD_URL, method="POST", data=json.dumps(meta).encode(), hide=(token,), headers={
            **auth, "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": "video/mp4"})
        session = headers.get("Location", "")
        if urlparse(session).scheme != "https" or not urlparse(session).netloc.endswith("googleapis.com"):
            raise AgentError("Unexpected upload address; stopping.")
        record["session"] = session
        save()

    with open(video, "rb") as handle:
        handle.seek(offset)
        data = handle.read()
    headers = {**auth, "Content-Type": "video/mp4", "Content-Length": str(len(data))}
    if offset:
        headers["Content-Range"] = f"bytes {offset}-{size - 1}/{size}"
    _, _, body = http(record["session"], method="PUT", data=data, headers=headers, hide=(token,))
    return done(body)
