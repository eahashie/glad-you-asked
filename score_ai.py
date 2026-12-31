"""Tests version 2 on the 15 new questions and compares it with version 1.

python score_ai.py          the 15 new questions
python score_ai.py --all    all 60
Then open ai_saved/results.csv and fill in my_check yourself. AI judges get things wrong too.
"""
import csv
import json
import sys

from ai import PROMPT_A, PROMPT_B, SAVED, AIDocs, ask_gemini, get_client
from helper import HERE, Docs

# Not the model that wrote the answers, because models go easy on themselves.
JUDGE_MODEL = "gemini-3.5-flash"

PROGRESS = SAVED / "test_progress.json"   # so a dropped connection doesn't mean starting over

RIGHT, TOO_QUIET, WRONG = 1, 0, -3   # a wrong answer on a live call costs more than "I'll follow up"

JUDGE = """You check answers given to a sales rep. Be strict.
"right": true only if the answer agrees with the correct answer on every fact it states, and answers the question.
"sticks_to_docs": true only if everything in the answer is in the documents.
A short answer is fine. Don't reward longer ones.
You get several answers to check, each with a number. Judge each one on its own.
Return JSON like {"grades": [{"number": 1, "right": true, "sticks_to_docs": true, "why": "one short sentence"}]} with one entry per number."""


def load_progress():
    return json.loads(PROGRESS.read_text()) if PROGRESS.exists() else {"answers": {}, "grades": {}}


def grade(points):
    names = {RIGHT: "right", TOO_QUIET: "too quiet", WRONG: "wrong"}
    count = {n: sum(names[p] == n for p in points) for n in names.values()}
    return {**count, "points": sum(points), "out_of": len(points)}


def score_simple(questions):
    """Version 1 doesn't write answers, so it's graded on finding the right doc."""
    docs, points = Docs(), []
    for q in questions:
        found, right = [h["doc"] for h in docs.answer(q["question"])], [d for d in q["right_doc"].split("|") if d]
        if not found:
            points.append(TOO_QUIET if right else RIGHT)
        else:
            points.append(RIGHT if set(found) & set(right) else WRONG)
    return grade(points)


def get_grades(client, to_check, progress):
    """All the answers go to the judge in one message, because the free plan only allows 20 a day."""
    message = "\n\n=====\n\n".join(f"Number {n}\n{text}" for n, text in enumerate(to_check, 1))
    if message not in progress["grades"]:
        reply = ask_gemini(client, JUDGE_MODEL, JUDGE, message)
        grades = {int(g["number"]): g for g in (reply["grades"] if "grades" in reply else [reply])}
        if set(grades) != set(range(1, len(to_check) + 1)):
            raise ValueError("the judge skipped an answer")
        progress["grades"][message] = [grades[n] for n in sorted(grades)]
        PROGRESS.write_text(json.dumps(progress))
    return progress["grades"][message]


def score_ai(questions, client, prompt, name):
    docs, rows, to_check = AIDocs(client, prompt), [], []
    progress = load_progress()
    docs.saved = progress["answers"]   # empty on a new run
    found_doc = has_doc = 0
    for n, q in enumerate(questions, 1):
        reply, sections = docs.write_answer(q["question"])
        PROGRESS.write_text(json.dumps(progress))
        right = [d for d in q["right_doc"].split("|") if d]
        got_doc = bool({s["doc"] for s in sections} & set(right))
        found_doc += got_doc
        has_doc += bool(right)
        hints = docs.answer(q["question"])
        row = {"prompt": name, "question": q["question"], "right_answer": q["right_answer"], "ai_answer": hints[0]["ai"] if hints else "Not in the docs",
               "found_right_doc": got_doc if right else "", "sticks_to_docs": "", "points": None, "judge_said": "", "my_check": ""}
        if not hints:
            row["points"] = TOO_QUIET if right else RIGHT
        elif not right:
            row.update(points=WRONG, judge_said="Answered something the docs don't cover")
        else:
            papers = "\n\n".join(f"{s['title']}, {s['part']} (updated {s['updated']})\n{s['text']}" for s in sections)
            to_check.append((row, f"Question: {q['question']}\nCorrect answer: {q['right_answer']}\nAnswer to check: {hints[0]['ai']}\n\nDocuments:\n{papers}"))
        rows.append(row)
        print(f"  {name}: {n} of {len(questions)}", end="\r")
    print(f"\n  {name}: grading")
    if to_check:
        for (row, _), g in zip(to_check, get_grades(client, [t for _, t in to_check], progress)):
            row.update(points=RIGHT if g.get("right") is True else WRONG, sticks_to_docs=g.get("sticks_to_docs") is True, judge_said=g.get("why", ""))
    sticks = sum(row["sticks_to_docs"] is True for row, _ in to_check)
    return {**grade([r["points"] for r in rows]), "found_doc": f"{found_doc} of {has_doc}", "sticks_to_docs": f"{sticks} of {len(to_check)}"}, rows


if __name__ == "__main__":
    client = get_client()
    if not client:
        raise SystemExit("No key found. Run: export GEMINI_API_KEY=your-key")
    files = ["new_questions.csv"] + (["questions.csv"] if "--all" in sys.argv else [])
    questions = [q for f in files for q in csv.DictReader(open(HERE / "test" / f))]
    results, rows = {"Version 1, word search": score_simple(questions)}, []
    SAVED.mkdir(exist_ok=True)
    for name, prompt in (("Version 2, prompt A", PROMPT_A), ("Version 2, prompt B", PROMPT_B)):
        try:
            results[name], r = score_ai(questions, client, prompt, name)
        except Exception as e:
            if "PerDay" in str(e):
                raise SystemExit("\nThat's the free limit for today. Your progress is saved, so run this again tomorrow and it picks up where it stopped.")
            raise SystemExit(f"\nStopped early: {type(e).__name__}. Your progress is saved, so run this again.")
        rows += r
    (SAVED / "results.json").write_text(json.dumps(results, indent=1))
    with open(SAVED / "results.csv", "w", newline="") as f:
        w = csv.DictWriter(f, rows[0])
        w.writeheader()
        w.writerows(rows)
    for name, r in results.items():
        print(name, r)
    PROGRESS.unlink(missing_ok=True)
    print("Now open ai_saved/results.csv and check them yourself.")
