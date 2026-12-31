"""Checks the helper against the answer key. Run: python score.py"""
import csv
from collections import defaultdict
from helper import HERE, Docs, handle_line


def score_questions(docs, file="questions.csv"):
    rows = []
    for q in csv.DictReader(open(HERE / "test" / file)):
        found = [h["doc"] for h in docs.answer(q["question"])]
        right = [d for d in q["right_doc"].split("|") if d]
        ok = bool(set(found) & set(right)) if right else not found
        rows.append({"type": q["type"], "question": q["question"], "ok": ok,
                     "should_find": q["right_doc"] or "nothing", "found": ", ".join(found) or "nothing"})
    return rows


def score_calls(docs):
    rows = []
    for path in sorted((HERE / "calls").glob("*.csv")):
        lines, shown = list(csv.DictReader(open(path))), set()
        for i, l in enumerate(lines):
            r = handle_line(lines, i, docs, shown)
            rows.append({"call": path.stem, "line": l["text"], "should_speak": l["show_hint"] == "yes", "spoke": bool(r["kind"])})
    return rows


if __name__ == "__main__":
    docs = Docs()
    groups = defaultdict(list)
    for file in ("questions.csv", "new_questions.csv"):
        for r in score_questions(docs, file):
            groups[file.replace(".csv", "") + " / " + r["type"]].append(r["ok"])
            if not r["ok"]:
                print("MISS", r)
    for k, v in groups.items():
        print(f"{k}: {sum(v)} of {len(v)}")
    c = score_calls(docs)
    yes, no = [r for r in c if r["should_speak"]], [r for r in c if not r["should_speak"]]
    print("spoke up when it should:", sum(r["spoke"] for r in yes), "of", len(yes))
    print("stayed quiet when it should:", sum(not r["spoke"] for r in no), "of", len(no))
    for r in c:
        if r["should_speak"] != r["spoke"]:
            print("WRONG CALL", r)
