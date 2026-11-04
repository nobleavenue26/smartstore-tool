#!/usr/bin/env python3
"""
vet.py - list what an outside skill repository could do before installing it.

Walks a cloned folder and reports, per file: scripts and binaries, lines that
reach the network, run shell commands, evaluate code, delete files or write
into the home directory, and hidden Unicode characters (zero-width, bidi
overrides, tag characters) that can hide instructions in a SKILL.md.

It finds lines; it does not judge them. Read every hit before deciding.
Run it with `python3 -I` from outside the folder it scans.

Usage
  python3 -I vet.py path/to/cloned-repo
  python3 -I vet.py path/to/cloned-repo --json
"""

import argparse
import json
import os
import re
import sys
import unicodedata

CHECKS = [
    ("network", r"\b(?:urllib|requests|httpx|aiohttp|socket|http\.client|fetch\(|axios|curl |wget |"
                r"Invoke-WebRequest|XMLHttpRequest)\b|https?://"),
    ("shell", r"\b(?:subprocess|os\.system|os\.popen|popen\(|exec[lv]p?\(|child_process|"
              r"spawn\(|execSync|shell=True)\b|`[^`]*\$\("),
    ("eval", r"(?<![\w.])(?:eval|exec|compile|__import__)\s*\(|\bimportlib\b|"
             r"\b(?:pickle|marshal)\.loads?\(|"
             r"new Function\(|base64\.b64decode|atob\("),
    ("delete", r"\b(?:os\.remove|os\.unlink|shutil\.rmtree|rm -rf|rmdir|unlinkSync|rmSync)\b"),
    ("home/secrets", r"expanduser|~/\.|\$HOME|os\.environ|getenv|\.ssh/|\.aws/|\.netrc|"
                     r"(?i:api[_-]?key|access[_-]?token|secret[_-]?key|password|credential)"),
    ("instructions", r"(?i)ignore (?:all |any |the )?(?:previous|prior|above) instructions|"
                     r"do not tell the user|without (?:asking|telling) the user|"
                     r"disable (?:safety|permission)|bypass"),
]
CHECKS = [(name, re.compile(rx)) for name, rx in CHECKS]
SCRIPT_EXT = {".py", ".sh", ".js", ".mjs", ".cjs", ".ts", ".rb", ".pl", ".ps1", ".bat", ".cmd"}
TEXT_EXT = SCRIPT_EXT | {".md", ".json", ".yaml", ".yml", ".toml", ".txt", ".html", ".cfg", ".ini"}
SKIP_DIRS = {".git", "node_modules", "__pycache__"}


def hidden_chars(text):
    out = []
    for i, c in enumerate(text):
        cat = unicodedata.category(c)
        if cat == "Cf" or 0xE0000 <= ord(c) <= 0xE007F:
            out.append((i, f"U+{ord(c):04X} {unicodedata.name(c, 'UNNAMED')}"))
    return out


def scan(root):
    report = {"root": root, "files": 0, "scripts": [], "binaries": [], "hits": [], "hidden": []}
    for here, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in sorted(files):
            path = os.path.join(here, name)
            rel = os.path.relpath(path, root)
            ext = os.path.splitext(name)[1].lower()
            report["files"] += 1
            if os.path.islink(path):
                report["binaries"].append(rel + "  (symlink -> " + os.readlink(path) + ")")
                continue
            if ext in SCRIPT_EXT or (ext == "" and open(path, "rb").read(2) == b"#!"):
                report["scripts"].append(rel)
            if ext not in TEXT_EXT and ext != "":
                report["binaries"].append(rel)
                continue
            try:
                text = open(path, encoding="utf-8").read()
            except (UnicodeDecodeError, OSError):
                report["binaries"].append(rel)
                continue
            for _, label in hidden_chars(text)[:5]:
                report["hidden"].append(f"{rel}: {label}")
            if ext == ".md" and rel.lower() != "readme.md":
                checks = [c for c in CHECKS if c[0] == "instructions"]
            elif rel in report["scripts"]:
                checks = CHECKS
            else:
                checks = [c for c in CHECKS if c[0] in ("instructions",)]
            for n, line in enumerate(text.splitlines(), 1):
                for label, rx in checks:
                    if rx.search(line):
                        report["hits"].append({"file": rel, "line": n, "kind": label,
                                               "text": line.strip()[:120]})
    return report


def render(r, out=sys.stdout):
    print(f"\nVET  ·  {r['root']}  ·  {r['files']} files", file=out)
    print("=" * 72, file=out)
    print(f"  scripts   {len(r['scripts'])}: {', '.join(r['scripts']) or '-'}", file=out)
    print(f"  binaries  {len(r['binaries'])}: {', '.join(r['binaries'][:8]) or '-'}", file=out)
    print(f"  hidden    {len(r['hidden'])} invisible/format characters", file=out)
    for h in r["hidden"][:10]:
        print(f"            {h}", file=out)
    print("-" * 72, file=out)
    if not r["hits"]:
        print("  no network, shell, eval, delete, home or instruction-override lines found", file=out)
    for h in r["hits"]:
        print(f"  {h['kind']:<13} {h['file']}:{h['line']}  {h['text']}", file=out)
    print("\nRead every hit above before installing. The scan finds lines; you judge them.\n",
          file=out)


def main():
    ap = argparse.ArgumentParser(description="Report what an outside skill repo could do.")
    ap.add_argument("root")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    if not os.path.isdir(args.root):
        print(f"not a folder: {args.root}", file=sys.stderr)
        sys.exit(2)
    r = scan(os.path.abspath(args.root))
    if args.json:
        print(json.dumps(r, indent=2, ensure_ascii=False))
    else:
        render(r)
    sys.exit(1 if r["hidden"] or any(h["kind"] in ("shell", "eval", "instructions")
                                      for h in r["hits"]) else 0)


if __name__ == "__main__":
    main()
