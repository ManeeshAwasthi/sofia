"""FFmpeg assembly (motion graphics or Flow clips), word-timed captions and quality checks."""

import json
import re
import shutil
import subprocess

from . import brief as briefs
from .core import AgentError, read_json, settings, sha256, write_json

VIDEO_TYPES = (".mp4", ".mov", ".webm")
VOICE_TYPES = (".wav", ".mp3", ".m4a")


def run(args, cwd=None):
    if not shutil.which(args[0]):
        raise AgentError(f"{args[0]} was not found. Install FFmpeg and reopen the terminal.")
    result = subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode:
        raise AgentError(f"{args[0]} failed:\n{result.stderr[-1500:]}")
    return result


def probe(path):
    out = run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)]).stdout
    data = json.loads(out)
    pick = lambda kind: next((s for s in data["streams"] if s["codec_type"] == kind), None)
    return {"duration": float(data["format"].get("duration", 0)), "video": pick("video"), "audio": pick("audio")}


def _find(folder, stem, types):
    return next((folder / f"{stem}{e}" for e in types if (folder / f"{stem}{e}").is_file()), None)


def _clock(seconds):
    centis = round(seconds * 100)
    hours, centis = divmod(centis, 360000)
    minutes, centis = divmod(centis, 6000)
    return f"{hours}:{minutes:02d}:{centis // 100:02d}.{centis % 100:02d}"


def _clean(text):
    return re.sub(r"[{}\\]", "", " ".join(text.split()))


def _ass_colour(hex_colour):
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", hex_colour):
        raise AgentError(f"Colour must look like #RRGGBB: {hex_colour}")
    return f"&H00{hex_colour[5:7]}{hex_colour[3:5]}{hex_colour[1:3]}".upper()


def word_timings(text, start, length):
    """Estimate when each word is spoken, in proportion to its length."""
    words = _clean(text).split()
    weight = sum(len(w) + 1 for w in words)
    timings, at = [], start
    for word in words:
        span = length * (len(word) + 1) / weight
        timings.append((word, at, at + span))
        at += span
    return timings


def captions(brief, kit, conf, speech_lengths):
    """ASS file: animated headlines, a highlighted word-by-word caption, and the handle."""
    colours = kit["colors"]
    text, accent = _ass_colour(colours["text"]), _ass_colour(colours["accent"])
    font = re.sub(r"[,\r\n]", "", kit.get("font", "Arial"))
    motion = brief["style"] == "motion"
    size, align, margin = (118, 5, 0) if motion else (76, 8, 260)
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {conf['width']}", f"PlayResY: {conf['height']}",
        "WrapStyle: 0", "", "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, "
        "Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Head,{font},{size},{text},&H00000000,&H64000000,-1,1,4,2,{align},90,90,{margin},1",
        f"Style: Word,{font},62,{text},&H00000000,&H64000000,-1,1,5,0,2,110,110,430,1",
        f"Style: Handle,{font},40,{accent},&H00000000,&H64000000,-1,1,2,0,7,70,70,90,1",
        "", "[Events]", "Format: Layer, Start, End, Style, Text",
    ]
    total = sum(s["seconds"] for s in brief["shots"])
    if kit.get("handle"):
        lines.append(f"Dialogue: 0,{_clock(0)},{_clock(total)},Handle,{_clean(kit['handle'])}")
    start = 0
    for i, shot in enumerate(brief["shots"]):
        headline = _clean(shot["headline"])
        if headline:
            effect = "{\\fad(120,80)\\fscx80\\fscy80\\t(0,220,\\fscx100\\fscy100)}"
            lines.append(f"Dialogue: 1,{_clock(start)},{_clock(start + shot['seconds'])},Head,{effect}{headline}")
        timings = word_timings(shot["voiceover"], start, speech_lengths[i] or shot["seconds"])
        for group_start in range(0, len(timings), 3):
            group = timings[group_start:group_start + 3]
            for index, (_, begin, end) in enumerate(group):
                shown = " ".join(
                    f"{{\\c{accent}&}}{w}{{\\c{text}&}}" if j == index else w for j, (w, _, _) in enumerate(group))
                lines.append(f"Dialogue: 2,{_clock(begin)},{_clock(end)},Word,{shown}")
        start += shot["seconds"]
    return "\n".join(lines) + "\n"


def render(draft):
    with draft.lock():
        record = draft.data()
        sent = any(r.get("media_id") or r.get("publish_attempted") or r.get("session")
                   for r in (record.get("publish") or {}).values())
        if record["status"] in ("posted", "posting", "check") or sent:
            raise AgentError("This draft has already gone to a platform. Make a new draft.")
        report = _render(draft)
        draft.update("rendered", status="ready" if report["passed"] else "new", approval=None)
        return report


def _render(draft):
    brief = briefs.load(draft)
    kit, conf = draft.brand.kit(), settings()
    width, height, fps = conf["width"], conf["height"], conf["fps"]
    work = draft.path("work")
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()
    segments, speech, has_sound, missing_voice = [], [], False, False

    for i, shot in enumerate(brief["shots"], 1):
        seconds = shot["seconds"]
        voice = _find(draft.path("voice"), f"shot-{i:02d}", VOICE_TYPES) if shot["voiceover"].strip() else None
        length = probe(voice)["duration"] if voice else 0
        if length > seconds + 0.15:
            raise AgentError(f"{voice.name} is {length:.1f}s but shot {i} is {seconds}s. Shorten the line.")
        speech.append(min(length, seconds))
        missing_voice = missing_voice or bool(shot["voiceover"].strip() and not voice)

        args, filters, sources = ["ffmpeg", "-y", "-v", "error"], [], []
        if brief["style"] in ("flow", "clips"):
            clip = _find(draft.path("clips"), f"shot-{i:02d}", VIDEO_TYPES)
            if not clip:
                raise AgentError(f"Missing clip: {draft.path('clips') / f'shot-{i:02d}.mp4'}")
            info = probe(clip)
            if not info["video"] or info["duration"] < seconds - 0.25:
                raise AgentError(f"{clip.name} is too short; shot {i} needs {seconds}s.")
            args += ["-i", str(clip)]
            filters.append(f"[0:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
                           f"crop={width}:{height},fps={fps},setsar=1,format=yuv420p,"
                           "tpad=stop_mode=clone:stop_duration=1[v]")
            if brief["keep_clip_audio"] and info["audio"]:
                filters.append(f"[0:a]aresample=48000,volume={0.2 if voice else 1.0},apad[a0]")
                sources.append("[a0]")
        else:
            first, second = (kit["colors"][k] for k in ("background", "background2"))
            _ass_colour(first), _ass_colour(second)
            if i % 2 == 0:
                first, second = second, first
            args += ["-f", "lavfi", "-i", f"gradients=s={width}x{height}:r={fps}:d={seconds}:speed=0.008:"
                     f"c0=0x{first[1:]}:c1=0x{second[1:]}:seed={i}"]
            filters.append("[0:v]setsar=1,format=yuv420p[v]")
        if voice:
            args += ["-i", str(voice)]
            filters.append("[1:a]aresample=48000,apad[a1]")
            sources.append("[a1]")
        has_sound = has_sound or bool(sources)
        if not sources:
            filters.append("anullsrc=r=48000:cl=stereo[a]")
        elif len(sources) == 1:
            filters.append(f"{sources[0]}aformat=channel_layouts=stereo[a]")
        else:
            filters.append("".join(sources) + "amix=inputs=2:normalize=0,aformat=channel_layouts=stereo[a]")
        segment = work / f"seg-{i:02d}.mkv"
        run(args + ["-filter_complex", ";".join(filters), "-map", "[v]", "-map", "[a]", "-t", str(seconds),
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-c:a", "pcm_s16le", str(segment)])
        segments.append(segment)

    total = sum(s["seconds"] for s in brief["shots"])
    (work / "list.txt").write_text("".join(f"file '{s.name}'\n" for s in segments), encoding="utf-8")
    (work / "captions.ass").write_text(captions(brief, kit, conf, speech), encoding="utf-8")

    # FFmpeg runs inside work/ so filter arguments never contain Windows drive paths.
    args = ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", "list.txt"]
    graph, video, audio, index = ["[0:v]ass=captions.ass[vs]"], "[vs]", "[0:a]", 1
    logo = draft.brand.dir / "logo.png"
    if logo.is_file():
        args += ["-i", str(logo.resolve())]
        graph.append(f"[{index}:v]scale=180:-1[logo];{video}[logo]overlay=W-w-70:80[vl]")
        video, index = "[vl]", index + 1
    if brief["music"]:
        music = (draft.brand.dir / "music" / brief["music"]).resolve()
        licence = music.with_name(music.name + ".license.txt")
        if not music.is_file() or not licence.is_file():
            raise AgentError(f"Music needs both {music} and proof of rights in {licence.name}.")
        args += ["-stream_loop", "-1", "-i", str(music)]
        graph.append(f"[{index}:a]aresample=48000,volume={0.15 if has_sound else 0.8},atrim=0:{total}[m];"
                     "[0:a][m]amix=inputs=2:duration=first:normalize=0[am]")
        audio, has_sound = "[am]", True
    graph.append(f"{audio}{'loudnorm=I=-14:TP=-1.5:LRA=11,' if has_sound else ''}aresample=48000[aout]")
    run(args + ["-filter_complex", ";".join(graph), "-map", video, "-map", "[aout]", "-t", str(total),
                "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-maxrate", "20M", "-bufsize", "40M",
                "-pix_fmt", "yuv420p", "-g", str(fps * 2), "-flags", "+cgop", "-c:a", "aac", "-b:a", "128k",
                "-ar", "48000", "-ac", "2", "-movflags", "+faststart", "-use_editlist", "0", "out.mp4"], cwd=work)
    (work / "out.mp4").replace(draft.path("final.mp4"))
    shutil.rmtree(work)
    return check(draft, brief, missing_voice)


def check(draft, brief, missing_voice=False):
    """Technical checks plus one still per shot for a visual review."""
    conf = settings()
    final = draft.path("final.mp4")
    info = probe(final)
    total = sum(s["seconds"] for s in brief["shots"])
    video, audio = info["video"] or {}, info["audio"] or {}
    problems, warnings = [], []
    if (video.get("width"), video.get("height")) != (conf["width"], conf["height"]):
        problems.append("Wrong frame size.")
    if video.get("codec_name") != "h264" or audio.get("codec_name") != "aac":
        problems.append("Video must be H.264 with AAC audio.")
    if abs(info["duration"] - total) > 0.5:
        problems.append(f"Duration is {info['duration']:.1f}s, expected {total}s.")
    if final.stat().st_size > 300 * 1000 * 1000:
        problems.append("File is over Instagram's 300 MB limit.")
    log = run(["ffmpeg", "-i", str(final), "-vf", "blackdetect=d=0.5:pix_th=0.02", "-af", "volumedetect",
               "-f", "null", "-"]).stderr
    if "black_start" in log:
        warnings.append("There is a black section of half a second or more.")
    loudest = re.search(r"max_volume: (-?[\d.]+) dB", log)
    if not loudest or float(loudest.group(1)) < -50:
        warnings.append("The video is silent.")
    elif missing_voice:
        warnings.append("Some shots have captions but no voiceover.")

    review = draft.path("review")
    for old in review.glob("*.jpg"):
        old.unlink()
    start = 0
    for i, shot in enumerate(brief["shots"], 1):
        run(["ffmpeg", "-y", "-v", "error", "-ss", str(start + shot["seconds"] / 2), "-i", str(final),
             "-frames:v", "1", "-vf", "scale=540:-1", str(review / f"shot-{i:02d}.jpg")])
        start += shot["seconds"]

    report = {"passed": not problems, "problems": problems, "warnings": warnings,
              "video_sha256": sha256(final), "brief_sha256": sha256(draft.path("brief.json"))}
    write_json(draft.path("qa.json"), report)
    return report


def unchanged_since_check(draft, hashes=None):
    """True when the video and brief are exactly what was checked (or approved)."""
    expected = hashes or read_json(draft.path("qa.json"), default={})
    final, brief = draft.path("final.mp4"), draft.path("brief.json")
    return (final.is_file() and brief.is_file() and expected.get("video_sha256") == sha256(final)
            and expected.get("brief_sha256") == sha256(brief))
