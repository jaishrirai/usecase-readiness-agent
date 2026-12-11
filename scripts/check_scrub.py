"""Pre-publish check for this repo. Exit code 0 means clean, 1 means problems, 2 means it could not run.

Copied from roadmap-engine and adapted for Agent A (Step 6). The original is not changed.

What it checks, on what will be published (tracked files plus new files that are not ignored):
1. A private blocklist of names. The blocklist is an argument and is never written into the repo.
   A matched term, the blocklist path and the repo path are never printed: only a file and a line.
2. House style: no em dash or en dash, and the banned word for a live business system is not used.
3. Forbidden files: environment files, databases, traces, keys and internal documents.
4. Strings that look like an API key.
5. The whole git history: every older version of every file, and every commit message. A push
   publishes all of it, not only the current files.

    python scripts/check_scrub.py --blocklist <path to the private blocklist> [--allow-context <public text>]

--allow-context names a public text (for example your own repo URL) in which a blocked term is
acceptable inside file contents. The same term anywhere else, in a file name or in a commit message
is still reported. The allowed text is given on the command line, never saved, and never printed.
"""
from __future__ import annotations

import argparse
import io
import re
import subprocess
import sys
import zipfile
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parents[1]
TEXT_SUFFIXES = {".py", ".md", ".txt", ".toml", ".yml", ".yaml", ".cfg", ".json", ".csv", ".ps1", ".gitignore", ""}
ARCHIVE_SUFFIXES = {".xlsx", ".docx", ".pptx"}
STYLE_EXEMPT = {"LICENSE", "check_scrub.py"}  # license text is verbatim; this script names the banned word
DASHES = (chr(0x2014), chr(0x2013))  # em dash, en dash (written as codes so this file stays clean)
BANNED_WORD = re.compile(r"\bprod" + r"uction\b", re.I)
FORBIDDEN_SUFFIXES = {".sqlite", ".sqlite3", ".db", ".jsonl", ".pem", ".key", ".p12"}
SECRET_PATTERNS = [
    re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"AIza[0-9A-Za-z_\-]{35}"),
    re.compile(r"(?i)\b[A-Z_]*API_KEY\s*=\s*['\"]?[A-Za-z0-9_\-]{16,}"),
]


def git(root: Path, *args: str, stdin: bytes | None = None) -> bytes:
    cmd = ["git", "-C", str(root), "-c", "core.quotepath=off", *args]
    return subprocess.run(cmd, input=stdin, capture_output=True, check=True).stdout


def forbidden_reason(path: str) -> str | None:
    parts = path.replace("\\", "/").split("/")
    name = parts[-1]
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return "environment file"
    if Path(name).suffix.lower() in FORBIDDEN_SUFFIXES:
        return "database, trace or key file"
    if "traces" in parts[:-1]:
        return "trace folder"
    if "project_kit" in parts[:-1]:
        return "project kit"
    if re.match(r"Agent_A_.*\.md$", name) or name.startswith("Work_Summary_"):
        return "internal document"
    return None


def text_of(data: bytes, name: str) -> tuple[str, bool]:
    """Return (text, is_archive). Binary files other than office archives give empty text."""
    suffix = Path(name).suffix.lower()
    if suffix in ARCHIVE_SUFFIXES:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                return "\n".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith(".xml")), True
        except zipfile.BadZipFile:
            return "", True
    if suffix in TEXT_SUFFIXES or Path(name).name in {"LICENSE", ".gitignore"}:
        return data.decode("utf-8", "ignore"), False
    return "", False


def load_terms(path_text: str) -> list[str]:
    path = Path(path_text)
    if not path.is_file():
        print("blocklist file not found; the check did not run", file=sys.stderr)
        sys.exit(2)
    terms = [t.strip() for t in path.read_text(encoding="utf-8").splitlines() if t.strip() and not t.startswith("#")]
    if not terms:
        print("blocklist has no terms; the check did not run", file=sys.stderr)
        sys.exit(2)
    return terms


def main() -> int:
    ap = argparse.ArgumentParser(description="Pre-publish check for the repo.")
    ap.add_argument("--blocklist", required=True, help="path to the private blocklist (one term per line)")
    ap.add_argument("--root", default=str(DEFAULT_ROOT), help="repo folder (default: this repo)")
    ap.add_argument("--allow-context", action="append", default=[],
                    help="public text in which a blocked term is acceptable inside file contents (repeatable)")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    root = Path(args.root)
    terms = load_terms(args.blocklist)
    patterns = [re.compile(r"(?<![A-Za-z0-9])" + re.escape(t) + r"(?![A-Za-z0-9])", re.I) for t in terms]

    allowed = [re.compile(re.escape(a), re.I) for a in args.allow_context if a.strip()]

    def has_term(text: str) -> bool:
        return any(p.search(text) for p in patterns)

    def has_term_in_content(text: str) -> bool:
        for a in allowed:
            text = a.sub(" ", text)
        return has_term(text)

    def label_of(path: str, index: int, kind: str = "file") -> str:
        return f"{kind} #{index}" if has_term(path) else path

    try:
        tracked = git(root, "ls-files", "-z").decode("utf-8", "replace").split("\0")
        others = git(root, "ls-files", "-z", "--others", "--exclude-standard").decode("utf-8", "replace").split("\0")
        staged = git(root, "ls-files", "-s", "-z").decode("utf-8", "replace").split("\0")
    except (subprocess.CalledProcessError, FileNotFoundError):
        print("could not read the git repository; the check did not run", file=sys.stderr)
        return 2
    names = sorted({n for n in tracked + others if n and (root / n).is_file()})
    current_blobs = {rec.split()[1] for rec in staged if rec.strip()}

    problems: list[str] = []

    def scan_text(text: str, label: str, prefix: str, style: bool) -> None:
        for ln, line in enumerate(text.split("\n"), 1):
            if has_term_in_content(line):
                problems.append(f"{prefix}{label}:{ln}: contains a blocked term")
            if any(p.search(line) for p in SECRET_PATTERNS):
                problems.append(f"{prefix}{label}:{ln}: looks like an API key")
            if style:
                if any(d in line for d in DASHES):
                    problems.append(f"{prefix}{label}:{ln}: contains an em dash or en dash")
                if BANNED_WORD.search(line):
                    problems.append(f"{prefix}{label}:{ln}: uses the banned word (describe it as a prototype)")

    # 1 to 4: files that will be published
    for i, name in enumerate(names, 1):
        label = label_of(name, i)
        if label != name:
            problems.append(f"a file name contains a blocked term (file number {i} in git ls-files order)")
        reason = forbidden_reason(name)
        if reason:
            problems.append(f"{label}: forbidden file ({reason})")
        text, is_archive = text_of((root / name).read_bytes(), name)
        if is_archive:
            if has_term_in_content(text):
                problems.append(f"{label}: contains a blocked term (inside the file)")
            continue
        style = Path(name).name not in STYLE_EXEMPT
        scan_text(text, label, "", style)

    # 5: history, older file versions
    versions = 0
    try:
        listing = git(root, "rev-list", "--objects", "--all")
        checked = git(root, "cat-file", "--batch-check=%(objectname) %(objecttype) %(rest)", stdin=listing)
        blobs: dict[str, str] = {}
        for rec in checked.decode("utf-8", "replace").splitlines():
            bits = rec.split(" ", 2)
            if len(bits) == 3 and bits[1] == "blob" and bits[0] not in current_blobs:
                blobs.setdefault(bits[0], bits[2])
        if blobs:
            request = "".join(f"{sha}\n" for sha in blobs).encode()
            stream = git(root, "cat-file", "--batch", stdin=request)
            pos, n = 0, len(stream)
            while pos < n:
                end = stream.index(b"\n", pos)
                sha, _typ, size = stream[pos:end].decode().split()
                body = stream[end + 1:end + 1 + int(size)]
                pos = end + 1 + int(size) + 1
                path = blobs[sha]
                versions += 1
                label = label_of(path, versions, "older file")
                if label != path:
                    problems.append(f"history: an older file name contains a blocked term (version {sha[:7]})")
                reason = forbidden_reason(path)
                if reason:
                    problems.append(f"history: {label} was committed (version {sha[:7]}): forbidden file ({reason})")
                text, is_archive = text_of(body, path)
                if is_archive:
                    if has_term_in_content(text):
                        problems.append(f"history: {label} (version {sha[:7]}): contains a blocked term (inside the file)")
                    continue
                scan_text(text, label, f"history: version {sha[:7]} of ", False)
        log = git(root, "log", "--all", "--format=%h%x1f%B%x1e").decode("utf-8", "replace")
        for entry in log.split("\x1e"):
            if "\x1f" not in entry:
                continue
            short, message = entry.strip("\n").split("\x1f", 1)
            for ln, line in enumerate(message.split("\n"), 1):
                if has_term(line):
                    problems.append(f"history: commit message of {short.strip()}, line {ln}: contains a blocked term")
                if any(p.search(line) for p in SECRET_PATTERNS):
                    problems.append(f"history: commit message of {short.strip()}, line {ln}: looks like an API key")
    except subprocess.CalledProcessError:
        pass  # a repo with no commits has no history to check

    for p in dict.fromkeys(problems):
        print(p)
    print(f"{len(set(problems))} problem(s) found, {len(terms)} blocked terms checked, "
          f"{len(names)} files and {versions} older file versions scanned")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
