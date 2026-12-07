"""Commands. The agent may run everything except `start`, `serve` and `youtube-login`, which belong to a person."""

import argparse
import json
import shutil
import sys

from . import brief as briefs
from . import brandkit, dashboard, ideas, instagram, onboarding, render, voice, youtube
from .core import ROOT, AgentError, Brand, Draft, read_json, write_json


def _brand_new(brand, args):
    if brand.kit_path.exists():
        raise AgentError(f"{brand.kit_path} already exists.")
    kit = read_json(ROOT / "brands" / "example.brand.json")
    if args.website:
        kit["website"] = args.website
    write_json(brand.kit_path, kit)
    (brand.dir / "music").mkdir(exist_ok=True)
    print(f"Created {brand.kit_path}. Fill every field from the real brand, then confirm it in the dashboard.")


def _brand_check(brand):
    found = brandkit.problems(brand.kit())
    print("\n".join(found) if found else "The brand kit is complete. The owner can confirm it in the dashboard.")
    return 1 if found else 0


def _doctor(brand, args):
    ok = True
    checks = [("Python 3.11+", sys.version_info >= (3, 11)), ("ffmpeg", bool(shutil.which("ffmpeg"))),
              ("ffprobe", bool(shutil.which("ffprobe"))), ("brand kit", brand.kit_path.is_file())]
    for label, passed in checks:
        ok = ok and passed
        print(f"{'ok     ' if passed else 'MISSING'} {label}")
    if not brand.kit_path.is_file():
        return 1
    print(f"{'ok     ' if brand.confirmed() else 'todo   '} brand kit confirmed by the owner")
    for key in ("IG_USER_ID", "IG_ACCESS_TOKEN", "GEMINI_API_KEY", "YOUTUBE_API_KEY",
                "YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET"):
        print(f"{'set    ' if brand.secret(key, required=False) else 'not set'} {key}")
    if args.online:
        print(f"Instagram account: @{instagram.whoami(brand).get('username')}")
    return 0 if ok else 1


def _report(brand):
    rows = []
    for draft in brand.drafts():
        record = draft.data()
        brief = read_json(draft.path("brief.json"), default={})
        rows.append({"draft": draft.id, "status": record["status"], "topic": brief.get("topic", record["request"]),
                     "style": brief.get("style"), "rejected_reason": record.get("rejected_reason"),
                     "insights": record.get("insights"), "error": record.get("error")})
    print(json.dumps(rows, indent=2, ensure_ascii=False))


def _insights(brand):
    for draft in brand.drafts():
        media = (draft.data().get("publish") or {}).get("instagram", {}).get("media_id")
        if media:
            draft.update("insights refreshed", insights=instagram.insights(brand, media))
            print(f"updated {draft.id}")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="sofia")
    sub = parser.add_subparsers(dest="command", required=True)

    def command(name, help_text, draft=False):
        p = sub.add_parser(name, help=help_text)
        if name == "serve":
            p.add_argument("brand", nargs="?")
        elif name not in ("example", "status", "start"):
            p.add_argument("brand")
        if draft:
            p.add_argument("draft")
        return p

    command("status", "what is set up and what to do next (JSON, safe for any workflow)")
    command("start", "PERSON ONLY: guided setup questions in the terminal")
    command("brand-new", "create a brand workspace").add_argument("--website")
    command("brand-check", "list what the brand kit still needs")
    command("doctor", "check the setup").add_argument("--online", action="store_true")
    command("ideas", "find posts doing better than usual on watched pages")
    command("new", "start a draft").add_argument("title")
    command("example", "print an example brief")
    command("check", "validate a draft's brief", draft=True)
    command("shotpack", "write the shot list for footage", draft=True)
    command("voice", "generate voiceover", draft=True).add_argument("--overwrite", action="store_true")
    command("render", "build and check the video", draft=True)
    command("report", "history, rejections and results")
    command("insights", "refresh Instagram results")
    command("serve", "PERSON ONLY: dashboard and scheduler")
    command("youtube-login", "PERSON ONLY: connect YouTube")
    args = parser.parse_args(argv)

    try:
        if args.command == "example":
            print(json.dumps(briefs.EXAMPLE, indent=2))
            return 0
        if args.command == "status":
            print(json.dumps(onboarding.status(), indent=2, ensure_ascii=False))
            return 0
        if args.command == "start":
            if not sys.stdin.isatty():
                raise AgentError("'start' needs a person at a terminal. An agent follows the onboard skill instead.")
            try:
                onboarding.wizard()
            except (EOFError, KeyboardInterrupt):
                raise AgentError("Setup stopped; nothing was saved.") from None
            return 0
        if args.command == "serve" and not args.brand:
            found = onboarding.brand_ids()
            if len(found) != 1:
                raise AgentError("Name the brand: python -m sofia serve <brand>" if found
                                 else "No brand yet. Run: python -m sofia start")
            args.brand = found[0]
        brand = Brand(args.brand)
        if args.command == "brand-new":
            _brand_new(brand, args)
        elif args.command == "brand-check":
            return _brand_check(brand)
        elif args.command == "doctor":
            return _doctor(brand, args)
        elif args.command == "ideas":
            print(json.dumps(ideas.collect(brand), indent=2, ensure_ascii=False))
        elif args.command == "new":
            draft = Draft.create(brand, args.title)
            print(f"{draft.id}\nWrite the brief to {draft.path('brief.json')}")
        elif args.command == "check":
            briefs.load(Draft(brand, args.draft))
            print("Brief is valid.")
        elif args.command == "shotpack":
            draft = Draft(brand, args.draft)
            path, credits = briefs.shotpack(draft, briefs.load(draft))
            print(f"{path}\nAbout {credits} Flow credits per take.")
        elif args.command == "voice":
            made = voice.speak(Draft(brand, args.draft), args.overwrite)
            print("Made: " + (", ".join(made) or "nothing new"))
        elif args.command == "render":
            draft = Draft(brand, args.draft)
            report = render.render(draft)
            print(json.dumps({k: report[k] for k in ("passed", "problems", "warnings")}, indent=2))
            print(f"Video: {draft.path('final.mp4')}\nStills to look at: {draft.path('review')}")
            return 0 if report["passed"] else 1
        elif args.command == "report":
            _report(brand)
        elif args.command == "insights":
            _insights(brand)
        elif args.command == "serve":
            dashboard.serve(brand)
        elif args.command == "youtube-login":
            youtube.login(brand)
            print("YouTube connected.")
        return 0
    except AgentError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"File or system error: {exc}", file=sys.stderr)
        return 1
