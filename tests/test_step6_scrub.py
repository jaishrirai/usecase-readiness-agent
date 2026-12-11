"""Step 6: tests for scripts/check_scrub.py (the pre-publish check).

The script is run as a real command against small throwaway git repos, so these tests
need `git` on the PATH (CI has it). The terms used here are invented.
"""
import subprocess
import sys
import zipfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_scrub.py"
EM = chr(0x2014)
EN = chr(0x2013)
WORD = "prod" + "uction"  # the banned word, built so this file stays clean
TERM = "zebrafinch"  # an invented blocked term


def git(repo, *args):
    cmd = ["git", "-C", str(repo), "-c", "user.email=t@example.com", "-c", "user.name=t",
           "-c", "commit.gpgsign=false", *args]
    return subprocess.run(cmd, check=True, capture_output=True, text=True, encoding="utf-8")


def make_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    return repo


def commit(repo, message="init"):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)


def write(repo, rel, text):
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def make_blocklist(tmp_path, terms=(TERM,)):
    p = tmp_path / "private" / "list.txt"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("# comment line\n" + "\n".join(terms) + "\n", encoding="utf-8")
    return p


def run(repo, blocklist, *extra):
    cmd = [sys.executable, str(SCRIPT), "--root", str(repo), "--blocklist", str(blocklist), *extra]
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")


def clean_repo(tmp_path):
    repo = make_repo(tmp_path)
    write(repo, "README.md", "A clean readme.\n")
    commit(repo)
    return repo


def out_of(r):
    return r.stdout + r.stderr


def test_clean_repo_passes(tmp_path):
    repo = clean_repo(tmp_path)
    r = run(repo, make_blocklist(tmp_path))
    assert r.returncode == 0, out_of(r)
    assert "0 problem(s)" in r.stdout


def test_blocked_term_in_a_tracked_file_gives_file_and_line_but_never_the_term(tmp_path):
    repo = clean_repo(tmp_path)
    write(repo, "notes.txt", f"first line\nthis names {TERM} here\n")
    commit(repo, "add notes")
    r = run(repo, make_blocklist(tmp_path))
    assert r.returncode == 1
    assert "notes.txt:2" in r.stdout
    assert TERM not in out_of(r).lower()


def test_term_match_ignores_case_but_needs_a_whole_word(tmp_path):
    repo = clean_repo(tmp_path)
    write(repo, "a.txt", f"{TERM.upper()}\n")
    write(repo, "b.txt", f"{TERM}es are fine here\n")
    commit(repo, "two files")
    r = run(repo, make_blocklist(tmp_path))
    assert "a.txt:1" in r.stdout
    assert "b.txt" not in r.stdout


def test_an_untracked_file_that_is_not_ignored_is_scanned(tmp_path):
    repo = clean_repo(tmp_path)
    write(repo, "new.md", f"{TERM}\n")  # never added to git
    r = run(repo, make_blocklist(tmp_path))
    assert r.returncode == 1
    assert "new.md:1" in r.stdout


def test_an_ignored_file_is_not_scanned(tmp_path):
    repo = make_repo(tmp_path)
    write(repo, ".gitignore", "secret.txt\n")
    write(repo, "README.md", "ok\n")
    commit(repo)
    write(repo, "secret.txt", f"{TERM} {EM} {WORD}\n")
    r = run(repo, make_blocklist(tmp_path))
    assert r.returncode == 0, out_of(r)


def test_a_blocked_term_inside_an_xlsx_is_found(tmp_path):
    repo = clean_repo(tmp_path)
    with zipfile.ZipFile(repo / "data.xlsx", "w") as z:
        z.writestr("xl/sharedStrings.xml", f"<si><t>{TERM}</t></si>")
    commit(repo, "add workbook")
    r = run(repo, make_blocklist(tmp_path))
    assert r.returncode == 1
    assert "data.xlsx" in r.stdout
    assert TERM not in out_of(r).lower()


def test_a_blocked_term_in_a_file_name_is_found_without_printing_the_name(tmp_path):
    repo = clean_repo(tmp_path)
    write(repo, f"{TERM}_plan.md", "text\n")
    commit(repo, "named file")
    r = run(repo, make_blocklist(tmp_path))
    assert r.returncode == 1
    assert "file name" in r.stdout
    assert TERM not in out_of(r).lower()


def test_dashes_and_the_banned_word_are_reported_with_line_numbers(tmp_path):
    repo = clean_repo(tmp_path)
    write(repo, "doc.md", f"fine\na {EM} b\nc {EN} d\nthis is {WORD} code\n")
    write(repo, "LICENSE", f"verbatim text {EM} with a dash and {WORD}\n")
    commit(repo, "style cases")
    r = run(repo, make_blocklist(tmp_path))
    assert r.returncode == 1
    assert "doc.md:2" in r.stdout
    assert "doc.md:3" in r.stdout
    assert "doc.md:4" in r.stdout
    assert "LICENSE" not in r.stdout


def test_a_blocked_term_removed_from_the_latest_commit_is_still_found_in_history(tmp_path):
    repo = clean_repo(tmp_path)
    write(repo, "old.txt", f"{TERM}\n")
    commit(repo, "add a bad file")
    (repo / "old.txt").unlink()
    commit(repo, "remove it")
    r = run(repo, make_blocklist(tmp_path))
    assert r.returncode == 1
    assert "history" in r.stdout
    assert "old.txt:1" in r.stdout
    assert TERM not in out_of(r).lower()


def test_a_blocked_term_in_a_commit_message_is_found(tmp_path):
    repo = clean_repo(tmp_path)
    write(repo, "x.txt", "fine\n")
    commit(repo, f"work for {TERM}")
    r = run(repo, make_blocklist(tmp_path))
    assert r.returncode == 1
    assert "commit message" in r.stdout
    assert TERM not in out_of(r).lower()


def test_forbidden_files_are_reported_but_an_env_example_is_allowed(tmp_path):
    repo = clean_repo(tmp_path)
    write(repo, ".env", "SOMETHING=1\n")
    write(repo, ".env.example", "SOMETHING=\n")
    write(repo, "data/memory.sqlite", "x")
    write(repo, "traces/cli/run.jsonl", "{}\n")
    write(repo, "docs/Agent_A_Plan_and_Learning.md", "internal\n")
    commit(repo, "bad files")
    r = run(repo, make_blocklist(tmp_path))
    assert r.returncode == 1
    for name in (".env", "memory.sqlite", "run.jsonl", "Agent_A_Plan_and_Learning.md"):
        assert name in r.stdout, name
    assert ".env.example" not in r.stdout


def test_a_forbidden_file_that_exists_only_in_history_is_found(tmp_path):
    repo = clean_repo(tmp_path)
    write(repo, ".env", "SOMETHING=1\n")
    commit(repo, "oops")
    (repo / ".env").unlink()
    commit(repo, "remove it")
    r = run(repo, make_blocklist(tmp_path))
    assert r.returncode == 1
    assert "history" in r.stdout
    assert ".env" in r.stdout


def test_an_api_key_shaped_string_is_reported_without_printing_it(tmp_path):
    repo = clean_repo(tmp_path)
    fake = "sk-ant-" + "x" * 30
    write(repo, "config.txt", f"ok\nkey = {fake}\n")
    commit(repo, "key")
    r = run(repo, make_blocklist(tmp_path))
    assert r.returncode == 1
    assert "config.txt:2" in r.stdout
    assert fake not in out_of(r)


def test_a_missing_blocklist_argument_is_an_error(tmp_path):
    repo = clean_repo(tmp_path)
    r = subprocess.run([sys.executable, str(SCRIPT), "--root", str(repo)],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 2
    assert "--blocklist" in r.stderr
    assert "required" in r.stderr


def test_a_blocklist_file_that_does_not_exist_stops_the_check(tmp_path):
    repo = clean_repo(tmp_path)
    missing = tmp_path / "nowhere" / "list.txt"
    r = run(repo, missing)
    assert r.returncode == 2
    assert "not found" in r.stderr
    assert str(missing) not in out_of(r)


def test_an_empty_blocklist_stops_the_check(tmp_path):
    repo = clean_repo(tmp_path)
    empty = tmp_path / "private" / "empty.txt"
    empty.parent.mkdir(parents=True)
    empty.write_text("# only a comment\n\n", encoding="utf-8")
    r = run(repo, empty)
    assert r.returncode == 2
    assert "no terms" in r.stderr


def test_the_blocklist_path_is_never_printed(tmp_path):
    repo = clean_repo(tmp_path)
    write(repo, "notes.txt", f"{TERM}\n")
    commit(repo, "bad")
    bl = make_blocklist(tmp_path)
    r = run(repo, bl)
    assert r.returncode == 1  # the check really ran and found the term
    assert "notes.txt:1" in r.stdout
    assert str(bl) not in out_of(r)
    assert str(bl.parent) not in out_of(r)
    assert str(repo) not in out_of(r)


ALLOW = "example.org/zebrafinch/"  # an invented public context that contains the term


def run_allow(repo, blocklist, *contexts):
    extra = []
    for c in contexts:
        extra += ["--allow-context", c]
    return run(repo, blocklist, *extra)


def test_a_term_inside_an_allowed_context_is_not_reported(tmp_path):
    repo = clean_repo(tmp_path)
    write(repo, "dep.txt", f"install from https://{ALLOW}tool.git\n")
    commit(repo, "add dependency")
    bl = make_blocklist(tmp_path)
    assert run(repo, bl).returncode == 1  # without the allow rule it is flagged
    r = run_allow(repo, bl, ALLOW)
    assert r.returncode == 0, out_of(r)


def test_the_same_term_outside_the_allowed_context_is_still_reported(tmp_path):
    repo = clean_repo(tmp_path)
    write(repo, "dep.txt", f"https://{ALLOW}tool.git\nthanks to {TERM} for this\nhttps://{ALLOW}x and {TERM} again\n")
    commit(repo, "mixed lines")
    r = run_allow(repo, make_blocklist(tmp_path), ALLOW)
    assert r.returncode == 1
    assert "dep.txt:1" not in r.stdout
    assert "dep.txt:2" in r.stdout
    assert "dep.txt:3" in r.stdout
    assert TERM not in out_of(r).lower()


def test_an_allowed_context_also_applies_to_older_versions_in_history(tmp_path):
    repo = clean_repo(tmp_path)
    write(repo, "dep.txt", f"https://{ALLOW}tool.git@one\n")
    commit(repo, "first pin")
    write(repo, "dep.txt", f"https://{ALLOW}tool.git@two\n")
    commit(repo, "second pin")
    bl = make_blocklist(tmp_path)
    assert run(repo, bl).returncode == 1
    r = run_allow(repo, bl, ALLOW)
    assert r.returncode == 0, out_of(r)


def test_an_allowed_context_never_applies_to_a_file_name_or_a_commit_message(tmp_path):
    repo = clean_repo(tmp_path)
    write(repo, f"{TERM}_notes.md", "text\n")
    commit(repo, f"message about {ALLOW}")
    r = run_allow(repo, make_blocklist(tmp_path), ALLOW)
    assert r.returncode == 1
    assert "file name" in r.stdout
    assert "commit message" in r.stdout


def test_the_allowed_context_is_never_printed(tmp_path):
    repo = clean_repo(tmp_path)
    write(repo, "dep.txt", f"https://{ALLOW}tool.git\nand {TERM}\n")
    commit(repo, "lines")
    r = run_allow(repo, make_blocklist(tmp_path), ALLOW)
    assert r.returncode == 1
    assert ALLOW not in out_of(r)
