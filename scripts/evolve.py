"""Carry short, local implementation notes between sessions in the same checkout."""

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".vnkit-local" / "lessons.jsonl"
TOPICS = ("timeline", "picture", "motion", "audio", "score", "delivery", "tooling")
PLATFORMS = ("any", "darwin", "linux", "win32")


def source(name):
    # Only hash explicit source paths. Never index a project folder or copy file contents.
    path = (ROOT / name).resolve()
    if not path.is_relative_to(ROOT) or not path.is_file():
        raise ValueError("Use an existing source path inside this checkout")
    rel = path.relative_to(ROOT)
    if rel.parts[0] not in {"vnkit", "native", "live2d", "scripts", "references"} and str(
        rel
    ) not in {
        "AGENTS.md",
        "SKILL.md",
        "README.md",
        "Makefile",
        "pyproject.toml",
        "package.json",
        ".clang-format",
        ".prettierrc.json",
        "requirements-dev.txt",
    }:
        raise ValueError(f"Unsupported source file: {rel}")
    if len(rel.parts) > 1 and path.suffix not in {
        ".py",
        ".cjs",
        ".mm",
        ".hpp",
        ".cpp",
        ".metal",
        ".md",
        ".yaml",
    }:
        raise ValueError("Select source files, not generated data")
    return rel.as_posix(), hashlib.sha256(path.read_bytes()).hexdigest()


def note(text):
    text = text.strip()
    if not 1 <= len(text) <= 500 or any(ord(c) < 32 for c in text):
        raise ValueError("Use one short line of plain text, up to 500 characters")
    return text


# Record a concrete reason only when it will help future work. Source changes are
# made directly in the checkout. This append-only log never applies code or runs commands.
def remember(args):
    record = dict(
        at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        platform=args.platform,
        topic=args.topic,
        reason=note(args.reason),
        change=note(args.change),
        sources=dict(source(p) for p in args.files),
    )
    STATE.parent.mkdir(mode=0o700, exist_ok=True)
    with STATE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def recall(args):
    if not STATE.is_file():
        return []
    results = []
    for line in STATE.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if args.topic and row["topic"] != args.topic:
            continue
        if not args.all_platforms and row["platform"] not in ("any", sys.platform):
            continue
        changed = []
        for name, prior in row["sources"].items():
            try:
                if source(name)[1] == prior:
                    continue
            except (ValueError, OSError):
                pass
            changed.append(name)
        # A changed digest is a cue to inspect the current implementation first.
        row["changed_since_note"] = changed
        results.append(row)
    return results[-args.limit :]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest="action", required=True)
    get = cmd.add_parser("recall", help="Read notes for this platform and topic")
    get.add_argument("--topic", choices=TOPICS)
    get.add_argument("--all-platforms", action="store_true")
    get.add_argument("--limit", type=int, default=6)
    add = cmd.add_parser(
        "remember", help="Record an implementation decision without copying source"
    )
    add.add_argument("--topic", choices=TOPICS, required=True)
    add.add_argument("--platform", choices=PLATFORMS, default="any")
    add.add_argument("--reason", required=True)
    add.add_argument("--change", required=True)
    add.add_argument("files", nargs="+")
    args = parser.parse_args()
    if STATE.is_symlink() or STATE.parent.is_symlink():
        parser.error("Use a local notes directory")
    try:
        if args.action == "recall" and args.limit < 1:
            raise ValueError("Choose a positive note limit")
        result = remember(args) if args.action == "remember" else recall(args)
    except (OSError, KeyError, ValueError, TypeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
