#!/usr/bin/env python3
"""Render README.md from data/questions.json for Product Management questions.

README.md keeps <!-- TABLE_START --> / <!-- TABLE_END --> around the question
table. Only PM questions whose date_added falls within the 7 calendar days
ending on generated_at (inclusive) are displayed. Older questions stay in
data/questions.json.

Usage: python3 scripts/render_readme.py
"""
import json
import os
import sys
from datetime import date, datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUESTIONS = os.path.join(ROOT, "data", "questions.json")
README = os.path.join(ROOT, "README.md")
START, END = "<!-- TABLE_START -->", "<!-- TABLE_END -->"

ROLE = "pm"
CTA_TEXT = "Real-Time AI Interview Assistant by Linkjob.ai"
CTA_URL = "https://www.linkjob.ai/?utm_source=github&utm_medium=table&utm_campaign=pm"
WINDOW_DAYS = 7
MONTHS = {
    m: i
    for i, m in enumerate(
        ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
        1,
    )
}


def esc(s):
    return (s or "").replace("|", "\\|").replace("\n", " ").strip()


def parse_generated_at(value):
    return datetime.strptime(value, "%Y-%m-%d").date()


def parse_date_added(date_added, generated):
    mon, day = date_added.split()
    month = MONTHS[mon]
    candidate = date(generated.year, month, int(day))
    if candidate > generated:
        candidate = date(generated.year - 1, month, int(day))
    return candidate


def format_date_with_year(date_added, generated):
    parsed = parse_date_added(date_added, generated)
    return f"{date_added}, {parsed.year}"


def december_dates_with_wrong_year(text, generated):
    wrong = []
    for day in range(1, 32):
        date_added = f"Dec {day}"
        parsed = parse_date_added(date_added, generated)
        labeled = f"{date_added}, {generated.year}"
        if parsed.year != generated.year and labeled in text:
            wrong.append(labeled)
    return wrong


def date_key(date_added, generated):
    parsed = parse_date_added(date_added, generated)
    return (parsed.year, parsed.month, parsed.day)


def window_bounds(generated):
    start = generated - timedelta(days=WINDOW_DAYS - 1)
    return start, generated


def in_display_window(question, generated):
    start, end = window_bounds(generated)
    added = parse_date_added(question["date_added"], generated)
    return start <= added <= end


def with_utm(url):
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}utm_source=github&utm_medium=blog_link&utm_campaign={ROLE}"


def cta():
    return f"[{CTA_TEXT}]({CTA_URL})"


def render_row(q):
    guide = f"[📖 Guide]({with_utm(q['related_guide'])})" if q.get("related_guide") else "—"
    return "| " + " | ".join(
        [
            f"**{esc(q['company'])}**",
            esc(q["track"]),
            esc(q["round"]),
            esc(q["question"]),
            guide,
            cta(),
            esc(q["date_added"]),
        ]
    ) + " |"


def question_table(rows):
    lines = [
        "| Company | Role / Track | Round | Question | Related Guide | Real-Time AI Help | Date Added |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for q in rows:
        lines.append(render_row(q))
    return lines


def stored_pm_questions(data):
    return [q for q in data["questions"] if q.get("role") == ROLE]


def displayed_questions(data):
    generated = parse_generated_at(data["generated_at"])
    rows = [q for q in stored_pm_questions(data) if in_display_window(q, generated)]
    return sorted(rows, key=lambda q: date_key(q["date_added"], generated), reverse=True)


def build_block(data):
    generated = parse_generated_at(data["generated_at"])
    rows = displayed_questions(data)
    latest = format_date_with_year(rows[0]["date_added"], generated) if rows else ""
    out = []
    if latest:
        out.append(
            f'<p align="center"><sub>Last updated: <b>{latest}</b> · '
            f"{len(rows)} questions shown from the last {WINDOW_DAYS} days</sub></p>"
        )
        out.append("")
    out.extend(question_table(rows))
    return "\n".join(out).rstrip() + "\n\n"


def split_row(line):
    parts = []
    buf = []
    escaped = False
    for ch in line.strip():
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if ch == "\\":
            buf.append(ch)
            escaped = True
            continue
        if ch == "|":
            parts.append("".join(buf).strip())
            buf = []
            continue
        buf.append(ch)
    parts.append("".join(buf).strip())
    if parts and parts[0] == "":
        parts = parts[1:]
    if parts and parts[-1] == "":
        parts = parts[:-1]
    return parts


def resolve_targets(md_path, text, errors):
    base = os.path.dirname(md_path)
    rel = os.path.relpath(md_path, ROOT)
    targets = []
    i = 0
    while True:
        img = text.find('src="', i)
        href = text.find('href="', i)
        md = text.find("](", i)
        candidates = [(n, k) for n, k in ((img, 5), (href, 6), (md, 2)) if n != -1]
        if not candidates:
            break
        pos, skip = min(candidates)
        start = pos + skip
        end_char = '"' if skip != 2 else ")"
        end = text.find(end_char, start)
        if end == -1:
            errors.append(f"{rel}: unclosed link at {pos}")
            break
        targets.append(text[start:end].strip())
        i = end + 1
    for url in targets:
        if url.startswith(("http://", "https://", "mailto:")):
            if any(c.isspace() for c in url):
                errors.append(f"{rel}: URL contains whitespace: {url}")
            continue
        if url.startswith("#"):
            continue
        path = url.split("#", 1)[0]
        if not path:
            continue
        fs = os.path.normpath(os.path.join(base, path))
        if not os.path.exists(fs):
            errors.append(f"{rel}: missing file for {url}")


def validate(data):
    errors = []
    readme = open(README, encoding="utf-8").read()
    if readme.count(START) != 1 or readme.count(END) != 1 or readme.find(START) > readme.find(END):
        errors.append(f"marker pair broken: {START} / {END}")
        block = ""
    else:
        block = readme.split(START, 1)[1].split(END, 1)[0]

    stored = stored_pm_questions(data)
    unknown = sorted({q.get("role") for q in data["questions"]} - {ROLE})
    if unknown:
        errors.append(f"questions.json has non-PM roles: {unknown}")
    if any(q.get("role") != ROLE for q in data["questions"]):
        errors.append("questions.json contains a non-PM question")

    generated = parse_generated_at(data["generated_at"])
    start, end = window_bounds(generated)
    rows = displayed_questions(data)
    hidden = [q for q in stored if q not in rows]

    if "github.com/hilinkjob/" in readme:
        errors.append("README links to a hilinkjob GitHub repository")
    if "utm_medium=repo&utm_campaign=pm" not in readme:
        errors.append("primary README CTA was dropped")
    if "utm_medium=full_list&utm_campaign=pm" not in readme:
        errors.append("complete-list CTA was dropped")
    if "Only interview questions added in the last 7 days are listed due to capacity constraints." not in readme:
        errors.append("7-day notice is missing")
    if 'src="./static/img/linkjob-cta.svg"' not in readme:
        errors.append("centered Linkjob button image is missing")
    if 'src="./static/img/full-guides-cta.svg"' not in readme:
        errors.append("complete-list image is missing")

    if rows:
        expected_updated = format_date_with_year(rows[0]["date_added"], generated)
        if f"Last updated: <b>{expected_updated}</b>" not in block:
            errors.append(
                f"Last updated must use the year-rolled latest date ({expected_updated})"
            )
    wrong_december = december_dates_with_wrong_year(readme, generated)
    if wrong_december:
        errors.append(
            "README shows December dates with the generated year instead of the rolled year: "
            + ", ".join(wrong_december)
        )

    table_rows = [ln for ln in block.splitlines() if ln.startswith("| **")]
    if len(table_rows) != len(rows):
        errors.append(f"README table has {len(table_rows)} rows, expected {len(rows)}")
    if block.count(CTA_URL) != len(rows):
        errors.append("table CTA count does not match displayed questions")
    if block.count(CTA_TEXT) != len(rows):
        errors.append("table is missing the exact CTA text")

    displayed_ids = {q["id"] for q in rows}
    for q in hidden:
        if q["question"] in block:
            errors.append(f"question {q['id']} is outside the 7-day window but still displayed")

    parsed_dates = []
    for q, line in zip(rows, table_rows):
        cols = split_row(line)
        if len(cols) != 7:
            errors.append(f"README row for {q['id']} has {len(cols)} columns")
            continue
        if render_row(q) not in block:
            errors.append(f"row for {q['id']} drifted from the shared table renderer")
        added = parse_date_added(q["date_added"], generated)
        if not (start <= added <= end):
            errors.append(f"{q['id']} date {q['date_added']} is outside {start}..{end}")
        if q.get("related_guide"):
            if with_utm(q["related_guide"]) not in cols[4]:
                errors.append(f"guide link missing for {q['id']}")
        elif cols[4] != "—":
            errors.append(f"unexpected guide for {q['id']}")
        if CTA_TEXT not in cols[5] or CTA_URL not in cols[5]:
            errors.append(f"CTA cell wrong for {q['id']}")
        parsed_dates.append(cols[6])
        if q["id"] not in displayed_ids:
            errors.append(f"{q['id']} was rendered but is not in the display window")
    if parsed_dates != [q["date_added"] for q in rows]:
        errors.append("README table is not sorted newest first")

    resolve_targets(README, readme, errors)
    for err in errors:
        print("INVALID:", err)
    print(
        f"validated README.md: stored {len(stored)} PM questions, "
        f"displayed {len(rows)} in {start.isoformat()}..{end.isoformat()}, "
        f"issues: {len(errors)}"
    )
    return not errors


def main():
    data = json.load(open(QUESTIONS, encoding="utf-8"))
    if not data.get("generated_at"):
        sys.exit("questions.json is missing generated_at")
    unknown = sorted({q.get("role") for q in data["questions"]} - {ROLE})
    if unknown:
        sys.exit(f"questions.json has roles other than pm: {unknown}")
    readme = open(README, encoding="utf-8").read()
    if readme.count(START) != 1 or readme.count(END) != 1:
        sys.exit("README.md must contain exactly one TABLE_START and one TABLE_END marker")

    pre, rest = readme.split(START, 1)
    _, post = rest.split(END, 1)
    readme = pre + START + "\n" + build_block(data) + END + post
    with open(README, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(readme)

    rows = displayed_questions(data)
    stored = stored_pm_questions(data)
    generated = parse_generated_at(data["generated_at"])
    start, end = window_bounds(generated)
    dates = []
    for q in rows:
        if q["date_added"] not in dates:
            dates.append(q["date_added"])
    print(f"README.md updated: {len(rows)} of {len(stored)} PM questions rendered")
    print(f"display window: {start.isoformat()} through {end.isoformat()} inclusive")
    print("displayed dates: " + (", ".join(dates) if dates else "(none)"))
    if not validate(data):
        sys.exit(1)


if __name__ == "__main__":
    main()
