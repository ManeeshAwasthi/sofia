"""End-to-end and safety tests. No network: every platform call is faked."""

import json
import os
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from sofia import brief as briefs
from sofia import brandkit, dashboard, ideas, instagram, onboarding, queue, render, secretscan, voice
from sofia.core import ROOT, AgentError, Brand, Draft, read_json, redact, write_json

TEMPLATE = read_json(ROOT / "brands" / "example.brand.json")
KIT = {**TEMPLATE, "name": "Acme", "website": "https://acme.test", "handle": "@acme", "what_it_is": "Acme sells kites.",
       "market": ["Anywhere"], "audience": ["Kite fans"], "tone": "Cheerful.",
       "approved_claims": [{"id": "kites", "text": "We make kites"}],
       "workflow": {"goal": "Sell kites", "call_to_action": "Visit the shop", "video_source": "motion",
                    "voice": "none", "existing_tools": ""}}


def good_brief(**changes):
    brief = json.loads(json.dumps(briefs.EXAMPLE))
    brief.update(changes)
    return brief


class Workspace(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        env = {"SOFIA_HOME": str(self.tmp / "ws"), "SOFIA_SECRETS": str(self.tmp / "secrets"),
               "IG_USER_ID": "1", "IG_ACCESS_TOKEN": "TESTTOKEN"}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.brand = Brand("acme")
        write_json(self.brand.kit_path, KIT)

    def fake_ready(self, name="reel"):
        """A draft that looks rendered, without running FFmpeg."""
        draft = Draft.create(self.brand, name)
        write_json(draft.path("brief.json"), good_brief())
        draft.path("final.mp4").write_bytes(b"video-" + name.encode())
        write_json(draft.path("qa.json"), {"passed": True, "warnings": [],
                   "video_sha256": render.sha256(draft.path("final.mp4")),
                   "brief_sha256": render.sha256(draft.path("brief.json"))})
        draft.update("rendered", status="ready")
        return draft


class BriefRules(unittest.TestCase):
    def test_example_is_valid(self):
        self.assertEqual(briefs.validate(briefs.EXAMPLE, KIT), [])
        self.assertEqual(briefs.validate(good_brief(style="flow", shots=[
            {**s, "seconds": 4} for s in briefs.EXAMPLE["shots"]]), KIT), [])

    def test_blocks_banned_claims_numbers_prices_and_paths(self):
        for changes in ({"caption": "Results guaranteed"}, {"caption": "Save 70 today"},
                        {"title": "Only $5"}, {"music": "..\\x.mp3"}, {"hashtags": ["no hash"]},
                        {"idea": {"summary": "x", "sources": ["file:///etc/passwd"]}}):
            self.assertTrue(briefs.validate(good_brief(**changes), KIT), changes)

    def test_wrong_types_do_not_crash(self):
        for bad in (None, [], {"shots": [{"seconds": "3"}]}):
            self.assertTrue(briefs.validate(bad, KIT))


class Approval(Workspace):
    def test_untouched_template_cannot_be_confirmed(self):
        write_json(self.brand.kit_path, TEMPLATE)
        with self.assertRaises(AgentError):
            queue.confirm_brand(self.brand)
        self.assertEqual(brandkit.problems(KIT), [])
        self.assertTrue(brandkit.problems({**KIT, "posting_times": ["25:00"], "platforms": ["tiktok"]}))

    def test_needs_confirmed_brand_and_unchanged_video(self):
        draft = self.fake_ready()
        with self.assertRaises(AgentError):
            queue.approve(draft)
        queue.confirm_brand(self.brand)
        draft.path("final.mp4").write_bytes(b"swapped")
        with self.assertRaises(AgentError):
            queue.approve(draft)

    def test_editing_the_kit_removes_confirmation(self):
        queue.confirm_brand(self.brand)
        write_json(self.brand.kit_path, {**KIT, "tone": "new"})
        self.assertFalse(self.brand.confirmed())

    def test_change_after_approval_blocks_publishing(self):
        draft = self.fake_ready()
        queue.confirm_brand(self.brand)
        queue.approve(draft, when="now")
        write_json(draft.path("brief.json"), good_brief(caption="different"))
        with mock.patch.object(instagram, "publish") as send, self.assertRaises(AgentError):
            queue.publish(draft)
        send.assert_not_called()

    def test_two_approvals_take_two_slots(self):
        queue.confirm_brand(self.brand)
        a, b = self.fake_ready("a"), self.fake_ready("b")
        now = datetime(2027, 1, 1, 9, 0)
        queue.approve(a, now=now)
        queue.approve(b, now=now)
        self.assertEqual([d.data()["approval"]["post_at"] for d in (a, b)],
                         ["2027-01-01T13:00", "2027-01-01T19:30"])

    def test_autopilot_unlocks_after_ten_and_posts_once_per_slot(self):
        queue.confirm_brand(self.brand)
        with self.assertRaises(AgentError):
            queue.set_autopilot(self.brand, True)
        self.brand.save_state(streak=10)
        queue.set_autopilot(self.brand, True)
        first, second = self.fake_ready("a"), self.fake_ready("b")
        slot = datetime(2027, 1, 1, 13, 5)
        with mock.patch.object(instagram, "publish") as send:
            queue.tick(self.brand, now=slot, log=lambda *_: None)
            queue.tick(self.brand, now=slot + timedelta(minutes=1), log=lambda *_: None)
        self.assertEqual(send.call_count, 1)
        self.assertEqual(first.data()["status"], "posted")
        self.assertEqual(second.data()["status"], "ready")

    def test_missed_posting_time_asks_again(self):
        queue.confirm_brand(self.brand)
        draft = self.fake_ready()
        queue.approve(draft, when="now", now=datetime(2027, 1, 1, 9, 0))
        with mock.patch.object(instagram, "publish") as send:
            queue.tick(self.brand, now=datetime(2027, 1, 2, 9, 0), log=lambda *_: None)
        send.assert_not_called()
        self.assertEqual(draft.data()["status"], "ready")

    def test_unknown_publish_result_is_never_retried(self):
        queue.confirm_brand(self.brand)
        draft = self.fake_ready()
        queue.approve(draft, when="now")
        replies = [{"id": "c1", "uri": "https://rupload.facebook.com/x"}, {"success": True},
                   {"status_code": "FINISHED"}, AgentError("timeout")]
        with mock.patch.object(instagram, "http_json", side_effect=replies) as call:
            with self.assertRaises(AgentError):
                queue.publish(draft)
        self.assertEqual(draft.data()["status"], "check")
        with self.assertRaises(AgentError):
            queue.approve(draft)
        self.assertEqual(call.call_count, 4)
        queue.resolve(draft, True)
        self.assertEqual(draft.data()["status"], "posted")


class Onboarding(Workspace):
    def test_status_walks_through_the_stages(self):
        write_json(self.brand.kit_path, TEMPLATE)
        stage = lambda: onboarding.status()["brands"][0]["stage"]
        self.assertEqual(stage(), "finish the brand kit")
        write_json(self.brand.kit_path, KIT)
        self.assertEqual(stage(), "waiting for the owner to confirm")
        queue.confirm_brand(self.brand)
        with mock.patch.dict(os.environ, {"IG_USER_ID": "", "IG_ACCESS_TOKEN": ""}):
            self.assertEqual(stage(), "connect accounts")
        self.assertEqual(stage(), "ready")
        self.assertNotIn("TESTTOKEN", json.dumps(onboarding.status()))

    def test_wizard_builds_a_complete_kit_and_rejects_bad_input(self):
        answers = iter(["Bolt", "Bad Id", "acme", "bolt", "https://bolt.test", "", "We fix bikes.", "Pune",
                        "Commuters", "", "Friendly", "", "", "", "", "9", "1", "More bookings", "Book online",
                        "3", "3", "", "25:00", "18:00"])
        said = []
        slug = onboarding.wizard(ask=lambda _: next(answers), say=said.append)
        kit = Brand(slug).kit()
        self.assertEqual(brandkit.problems(kit), [])
        self.assertEqual((kit["workflow"]["video_source"], kit["posting_times"]), ("own", ["18:00"]))
        self.assertIn("This one is needed.", said)

    def test_own_footage_needs_no_flow_model(self):
        brief = good_brief(style="clips", flow_model="")
        self.assertEqual(briefs.validate(brief, KIT), [])


class InstagramCalls(Workspace):
    def test_success_and_token_stays_out_of_urls(self):
        video = self.tmp / "v.mp4"
        video.write_bytes(b"x")
        replies = [{"id": "c1", "uri": "https://rupload.facebook.com/x"}, {"success": True},
                   {"status_code": "FINISHED"}, {"id": "m1"}, {"permalink": "https://instagram.com/p"}]
        record = {}
        with mock.patch.object(instagram, "http_json", side_effect=replies) as call:
            instagram.publish(self.brand, video, "c", True, record, lambda: None)
        self.assertEqual(record["media_id"], "m1")
        self.assertFalse([c for c in call.call_args_list if "TESTTOKEN" in c.args[0]])

    def test_token_not_sent_to_a_strange_upload_host(self):
        video = self.tmp / "v.mp4"
        video.write_bytes(b"x")
        with mock.patch.object(instagram, "http_json", return_value={"id": "c", "uri": "https://evil.test/"}):
            with self.assertRaises(AgentError):
                instagram.publish(self.brand, video, "c", True, {}, lambda: None)


class Dashboard(Workspace):
    def setUp(self):
        super().setUp()
        self.server, self.key = dashboard.make_server(self.brand, 0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def status(self, path, data=None, headers=None):
        try:
            request = urllib.request.Request(self.base + path, data=data, headers=headers or {})
            with urllib.request.urlopen(request) as response:
                return response.status, response.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as exc:
            return exc.code, ""

    def test_locked_without_key_and_csrf(self):
        draft = self.fake_ready("<script>alert(1)</script>")
        self.assertEqual(self.status("/")[0], 403)
        self.assertEqual(self.status("/?key=wrong")[0], 403)
        self.assertEqual(self.status("/approve-now", data=b"draft=x")[0], 403)
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
        page = opener.open(f"{self.base}/?key={self.key}").read().decode()
        self.assertNotIn("<script>", page)
        body = urllib.parse.urlencode({"csrf": "wrong", "draft": draft.id}).encode()
        with self.assertRaises(urllib.error.HTTPError):
            opener.open(f"{self.base}/confirm-brand", data=body)
        self.assertFalse(self.brand.confirmed())
        csrf = page.split('name="csrf" value="')[1].split('"')[0]
        opener.open(f"{self.base}/confirm-brand", data=urllib.parse.urlencode({"csrf": csrf}).encode())
        self.assertTrue(self.brand.confirmed())

    def test_connections_are_stored_outside_and_never_shown(self):
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
        opener.open(f"{self.base}/?key={self.key}")
        page = opener.open(f"{self.base}/connections").read().decode()
        csrf = page.split('name="csrf" value="')[1].split('"')[0]

        def post(action, **fields):
            data = urllib.parse.urlencode({"csrf": csrf, **fields}).encode()
            return opener.open(f"{self.base}/{action}", data=data).read().decode()

        after = post("save-connection", GEMINI_API_KEY="very-secret-value")
        self.assertIn("Saved: GEMINI_API_KEY", after)
        self.assertNotIn("very-secret-value", after)
        stored = self.brand.secrets_dir / "secrets.env"
        self.assertIn("GEMINI_API_KEY=very-secret-value", stored.read_text())
        self.assertIn("does not look like", post("save-connection", YOUTUBE_API_KEY="a\nIG_USER_ID=9"))
        self.assertNotIn("IG_USER_ID", stored.read_text())
        post("remove-connection", group="voice")
        self.assertNotIn("very-secret-value", stored.read_text())

    def test_connections_page_needs_the_key(self):
        self.assertEqual(self.status("/connections")[0], 403)

    def test_rejects_foreign_host_header(self):
        self.assertEqual(self.status(f"/?key={self.key}", headers={"Host": "evil.test"})[0], 403)


class Other(Workspace):
    def test_outliers(self):
        now = datetime(2027, 1, 10, tzinfo=timezone.utc)
        posts = [{"views": v, "published": "2027-01-05T10:00:00+0000"} for v in (100, 100, 100, 100, 450)]
        found = ideas.outliers(posts, now=now)
        self.assertEqual([p["times_usual"] for p in found], [4.5])

    def test_voice_saves_audio(self):
        draft = self.fake_ready()
        reply = {"steps": [{"type": "model_output", "content": [{"type": "audio", "data": "UklGRg=="}]}]}
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}), mock.patch.object(
                voice, "http_json", return_value=reply):
            self.assertEqual(len(voice.speak(draft)), 2)
        self.assertTrue(draft.data()["ai_voice"])

    def test_redaction_and_secret_scan(self):
        self.assertNotIn("abc123", redact("https://x/?access_token=abc123"))
        self.assertTrue(secretscan.scan_text("AIza" + "a" * 35))
        self.assertEqual(secretscan.scan_text("nothing here"), [])


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg not installed")
class RealRender(Workspace):
    def test_motion_with_voice(self):
        draft = Draft.create(self.brand, "motion")
        write_json(draft.path("brief.json"), good_brief())
        for i in (1, 2):
            render.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=2",
                        str(draft.path("voice") / f"shot-{i:02d}.wav")])
        report = render.render(draft)
        self.assertEqual((report["problems"], report["warnings"]), ([], []))
        self.assertEqual(draft.data()["status"], "ready")

    def test_flow_clips(self):
        draft = Draft.create(self.brand, "flow")
        shots = [{**s, "seconds": 4, "voiceover": ""} for s in briefs.EXAMPLE["shots"]]
        write_json(draft.path("brief.json"), good_brief(style="flow", shots=shots, keep_clip_audio=True))
        with self.assertRaises(AgentError):
            render.render(draft)
        for i in (1, 2):
            render.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=720x1280:d=4",
                        "-f", "lavfi", "-i", "sine=d=4", "-pix_fmt", "yuv420p", "-shortest",
                        str(draft.path("clips") / f"shot-{i:02d}.mp4")])
        self.assertTrue(render.render(draft)["passed"])
        path, credits = briefs.shotpack(draft, briefs.load(draft))
        self.assertEqual(credits, 20)


if __name__ == "__main__":
    unittest.main()
