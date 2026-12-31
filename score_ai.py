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

RIGHT, TOO_QUIET, WRONG = 1, 0, -3   # a wrong answer on a live call costs more than "I'll follow up"

JUDGE = """You check answers given to a sales rep. Be strict.
"right": true only if the answer agrees with the correct answer on every fact it states, and answers the question.
"sticks_to_docs": true only if everything in the answer is in the documents.
A short answer is fine. Don't reward longer ones.
Return JSON with keys "right", "sticks_to_docs" and "why" (one short sentence)."""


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


def score_ai(questions, client, prompt, name):
    docs, points, rows, found_doc, sticks, answered, has_doc = AIDocs(client, prompt), [], [], 0, 0, 0, 0
    docs.saved = {}   # ask fresh every time
    for q in questions:
        reply, sections = docs.write_answer(q["question"])
        right = [d for d in q["right_doc"].split("|") if d]
        got_doc = bool({s["doc"] for s in sections} & set(right))
        found_doc += got_doc
        has_doc += bool(right)
        hints = docs.answer(q["question"])
        why, stuck = "", ""
        if not hints:
            p = TOO_QUIET if right else RIGHT
        elif not right:
            p, why = WRONG, "Answered something the docs don't cover"
        else:
            papers = "\n\n".join(f"{s['title']}, {s['part']} (updated {s['updated']})\n{s['text']}" for s in sections)
            v = ask_gemini(client, JUDGE_MODEL, JUDGE,
                           f"Question: {q['question']}\nCorrect answer: {q['right_answer']}\nAnswer to check: {hints[0]['ai']}\n\nDocuments:\n{papers}")
            p, why, stuck = RIGHT if v.get("right") is True else WRONG, v.get("why", ""), v.get("sticks_to_docs") is True
            answered += 1
            sticks += stuck
        points.append(p)
        rows.append({"prompt": name, "question": q["question"], "right_answer": q["right_answer"], "ai_answer": hints[0]["ai"] if hints else "Not in the docs",
                     "found_right_doc": got_doc if right else "", "sticks_to_docs": stuck, "points": p, "judge_said": why, "my_check": ""})
        print(f"  {name}: {len(points)} of {len(questions)}", end="\r")
    print()
    return {**grade(points), "found_doc": f"{found_doc} of {has_doc}", "sticks_to_docs": f"{sticks} of {answered}"}, rows


if __name__ == "__main__":
    client = get_client()
    if not client:
        raise SystemExit("No key found. Run: export GEMINI_API_KEY=your-key")
    files = ["new_questions.csv"] + (["questions.csv"] if "--all" in sys.argv else [])
    questions = [q for f in files for q in csv.DictReader(open(HERE / "test" / f))]
    results, rows = {"Version 1, word search": score_simple(questions)}, []
    for name, prompt in (("Version 2, prompt A", PROMPT_A), ("Version 2, prompt B", PROMPT_B)):
        results[name], r = score_ai(questions, client, prompt, name)
        rows += r
    SAVED.mkdir(exist_ok=True)
    (SAVED / "results.json").write_text(json.dumps(results, indent=1))
    with open(SAVED / "results.csv", "w", newline="") as f:
        w = csv.DictWriter(f, rows[0])
        w.writeheader()
        w.writerows(rows)
    for name, r in results.items():
        print(name, r)
    print("Now open ai_saved/results.csv and check them yourself.")
