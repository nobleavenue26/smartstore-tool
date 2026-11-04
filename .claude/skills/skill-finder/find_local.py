#!/usr/bin/env python3
"""
find_local.py - rank the skills installed for this project against a task.

Reads the frontmatter `name` and `description` of every SKILL.md under
.claude/skills/ (from the current directory up) and ~/.claude/skills/, then
scores each by how many of the query's words appear in it. Korean words match
as substrings so particles do not hide them (캡션을 still finds 캡션).

Usage
  python3 find_local.py "인스타 캡션 해시태그"
  python3 find_local.py "excel bulk upload" --top 3
  python3 find_local.py --all
  python3 find_local.py "reel 릴스" --json
"""

import argparse
import json
import os
import re
import sys

HANGUL_RE = re.compile(r"[가-힣]")

# Most skill descriptions are written in English. A Korean query word also
# searches for these English words, so 캡션 finds ig-caption. Add freely.
ALIASES = {
    "인스타": ["instagram"], "인스타그램": ["instagram"], "릴스": ["reel"], "캡션": ["caption"],
    "해시태그": ["hashtag"], "대본": ["script"], "훅": ["hook"], "스토리": ["stories", "story"],
    "캐러셀": ["carousel"], "카드뉴스": ["carousel", "slides"], "프로필": ["profile", "bio"],
    "댓글": ["comment", "reply"], "디엠": ["dm"], "메시지": ["dm", "message"],
    "계획": ["plan", "calendar"], "일정": ["plan", "calendar"], "분석": ["audit", "analy"],
    "성과": ["audit", "insights"], "떡상": ["viral"], "바이럴": ["viral"], "인기": ["viral"],
    "재활용": ["repurpose"], "말투": ["voice", "humanize"], "티": ["humanize"], "ai티": ["humanize"],
    "엑셀": ["excel", "xlsx", "spreadsheet"], "스마트스토어": ["smartstore"], "일괄등록": ["bulk upload"],
    "상품등록": ["bulk upload", "smartstore"], "네이버": ["naver"], "블로그": ["blog"],
    "문서": ["document", "docx"], "워드": ["docx", "word"], "슬라이드": ["slides", "pptx"],
    "발표": ["slides", "presentation"], "피디에프": ["pdf"], "차트": ["chart", "visualization"],
    "대시보드": ["dashboard"], "데이터": ["data"], "검토": ["review"], "코드리뷰": ["code review"],
    "스킬": ["skill"], "찾기": ["find"], "찾아줘": ["find"], "영상": ["video", "reel"],
}


def skill_roots():
    roots, here = [], os.path.abspath(os.getcwd())
    while True:
        cand = os.path.join(here, ".claude", "skills")
        if os.path.isdir(cand):
            roots.append(cand)
        parent = os.path.dirname(here)
        if parent == here:
            break
        here = parent
    home = os.path.expanduser("~/.claude/skills")
    if os.path.isdir(home) and home not in roots:
        roots.append(home)
    return roots


def frontmatter(path):
    """name and description from a SKILL.md, folded `>-` blocks included."""
    text = open(path, encoding="utf-8").read()
    m = re.match(r"---\n(.*?)\n---", text, re.DOTALL)
    meta = {"name": os.path.basename(os.path.dirname(path)), "description": ""}
    if not m:
        return meta
    key = None
    for line in m.group(1).splitlines():
        top = re.match(r"([A-Za-z_-]+):\s*(.*)$", line)
        if top:
            key, val = top.group(1), top.group(2).strip()
            if val in (">", ">-", "|", "|-"):
                val = ""
            meta[key] = val.strip("\"'")
        elif key and line.startswith(" "):
            meta[key] = (meta.get(key, "") + " " + line.strip()).strip()
    return meta


def load():
    skills = []
    for root in skill_roots():
        for name in sorted(os.listdir(root)):
            path = os.path.join(root, name, "SKILL.md")
            if os.path.isfile(path):
                meta = frontmatter(path)
                meta["path"] = os.path.relpath(path)
                skills.append(meta)
    return skills


def score(skill, terms):
    hay = (skill["name"] + " " + skill["description"]).lower()
    hits = []
    for t in terms:
        if HANGUL_RE.search(t):
            # Drop a trailing particle-length syllable if the full word misses.
            ok = t in hay or (len(t) > 2 and t[:-1] in hay)
        else:
            ok = re.search(r"\b" + re.escape(t), hay) is not None
        if ok:
            hits.append(t)
    bonus = 2 if any(t in skill["name"].lower() for t in terms) else 0
    return len(hits) + bonus, hits


def main():
    ap = argparse.ArgumentParser(description="Rank installed skills against a task.")
    ap.add_argument("query", nargs="?", default="")
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--all", action="store_true", help="list every installed skill")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    skills = load()
    if args.all or not args.query.strip():
        rows = [{**s, "score": 0, "hits": []} for s in skills]
    else:
        terms = [t.lower() for t in re.findall(r"[\w'-]+", args.query) if len(t) > 1]
        for t in list(terms):
            key = next((k for k in ALIASES if t == k or (HANGUL_RE.search(t) and t.startswith(k))), None)
            terms += [a for a in ALIASES.get(key, []) if a not in terms]
        rows = []
        for s in skills:
            n, hits = score(s, terms)
            if n:
                rows.append({**s, "score": n, "hits": hits})
        rows.sort(key=lambda r: -r["score"])
        rows = rows[: args.top]

    if args.json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
        return
    if not rows:
        print(f"no installed skill matches \"{args.query}\" ({len(skills)} installed). "
              "Try other words, or search the account and plugins next.")
        sys.exit(1)
    for r in rows:
        desc = r["description"]
        desc = desc if len(desc) <= 110 else desc[:107] + "..."
        tag = f"{r['score']:>2}  " if r["score"] else ""
        print(f"{tag}{r['name']:<18} {desc}")
        if r["hits"]:
            print(f"{'':<4}{'':<18} matched: {', '.join(r['hits'])}")
    print(f"\n{len(skills)} skills installed under: {', '.join(skill_roots())}")


if __name__ == "__main__":
    main()
