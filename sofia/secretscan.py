"""Block commits that contain credentials."""

import re
import subprocess
import sys

from .core import ROOT

PATTERNS = {
    "Meta access token": r"EAA[A-Za-z0-9]{40,}",
    "Google API key": r"AIza[0-9A-Za-z_-]{35}",
    "Google OAuth token": r"ya29\.[0-9A-Za-z_-]{30,}|1//[0-9A-Za-z_-]{40,}",
    "Google client secret": r"GOCSPX-[0-9A-Za-z_-]{20,}",
    "OpenAI or Anthropic key": r"sk-(ant-|proj-)?[A-Za-z0-9_-]{32,}",
    "GitHub token": r"gh[pousr]_[A-Za-z0-9]{30,}",
    "Private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
}


def scan_text(text):
    return [name for name, pattern in PATTERNS.items() if re.search(pattern, text)]


def main():
    listed = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
                            cwd=ROOT, capture_output=True, check=True).stdout.decode()
    found = []
    for name in filter(None, listed.split("\0")):
        path = ROOT / name
        if path.is_file():
            hits = scan_text(path.read_text(encoding="utf-8", errors="ignore"))
            found += [f"{name}: {hit}" for hit in hits]
    if found:
        print("Possible secrets, commit blocked:\n" + "\n".join(found))
        return 1
    print("No secrets found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
