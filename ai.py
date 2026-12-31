"""Version 2: search by meaning, then have Gemini write a one-line answer from what it found.

Run `python ai.py` once to get it ready. It saves two files in ai_saved/:
  doc_numbers.npz  every doc section turned into numbers (embeddings)
  answers.json     answers for the fake calls, so the demo plays without using your key
"""
import csv
import hashlib
import json
import os
import re
import time

import numpy as np

from helper import HERE, Docs, add_words, handle_line

# Model names change. If one stops working, look here: https://ai.google.dev/gemini-api/docs/models
SEARCH_MODEL = "gemini-embedding-001"
ANSWER_MODEL = "gemini-3.1-flash-lite"

SECTIONS_TO_READ = 5   # my course said 3 to 10. 3 was too few on the calls, it missed the right section.
NOT_ANSWERS = {"questions-to-ask"}   # a list of questions for reps to ask. It has no answers in it.
SAVED = HERE / "ai_saved"
COMMON = set("the and for you your our with that this are can not but is it in on of to we do at or an if per".split())

# Prompt A is the bare minimum. Prompt B has rules and examples. score_ai.py compares them.
PROMPT_A = """Answer the customer's question using the documents.
Return JSON with keys "found" (true or false), "answer" and "doc" (the id of the document you used)."""

PROMPT_B = """You help a sales rep during a live customer call. The rep will glance at your answer while talking.

Rules:
1. Use only the documents below. Never use outside knowledge and never guess.
2. One sentence, 25 words at most.
3. If documents disagree, use the one with the newest "updated" date.
4. If the documents don't answer the question, set "found" to false and leave "answer" empty. A wrong answer is much worse than no answer.
5. A document that is only about a similar topic does not count as an answer.
6. The recent conversation only tells you what the customer means. Never answer from it.
7. Only say yes if a document says so. If the last thing they said isn't really a question, set "found" to false.
8. If they ask when, give the time frame in the documents and any dates that are blocked. Don't work out a date yourself.
9. Never repeat internal details, like who approves a discount or how far it can go.
10. Never say something is free or included unless a document says so. If the price depends on something, say what it depends on.
11. If they ask for a total, add up everything they named, including the plan. If a price is missing, set "found" to false.
12. If they ask what it costs without naming a plan, use the plan that fits what they said about their business and name it.

Return JSON with keys "found" (true or false), "answer" and "doc" (the id of the document you used).

Examples (made up, not from the real documents):

Documents: [id: parking | updated: 2026-03-01] Visitors can park free for 2 hours in Lot B.
Question: Where do we park when we visit?
{"found": true, "answer": "Lot B, free for 2 hours.", "doc": "parking"}

Documents: [id: lunch-old | updated: 2024-01-05] Lunch is at noon. [id: lunch-new | updated: 2026-05-02] Lunch is at 1 pm.
Question: What time is lunch?
{"found": true, "answer": "Lunch is at 1 pm.", "doc": "lunch-new"}

Documents: [id: parking | updated: 2026-03-01] Visitors can park free for 2 hours in Lot B.
Question: Do you have a bike rack?
{"found": false, "answer": "", "doc": ""}"""


def get_key():
    if os.environ.get("GEMINI_API_KEY"):
        return os.environ["GEMINI_API_KEY"]
    try:
        import streamlit as st
        return st.secrets.get("GEMINI_API_KEY", "")
    except Exception:
        return ""


def get_client():
    key = get_key()
    if not key:
        return None
    from google import genai
    return genai.Client(api_key=key)


def try_again(call, tries=5):
    """Wait and retry when Gemini says slow down or the connection drops. Waiting doesn't help with the daily limit, so stop there."""
    for n in range(tries):
        try:
            return call()
        except Exception as e:
            busy = any(code in str(e) for code in ("429", "503", "RESOURCE_EXHAUSTED", "UNAVAILABLE"))
            dropped = any(word in type(e).__name__ for word in ("Connect", "ReadError", "WriteError", "Timeout", "Protocol"))
            if "PerDay" in str(e) or not (busy or dropped) or n == tries - 1:
                raise
            time.sleep(8 * (n + 1))


def ask_gemini(client, model, rules, message):
    reply = try_again(lambda: client.models.generate_content(
        model=model, contents=message,
        # temperature 0: same question, same answer (or as close as it gets)
        config={"system_instruction": rules, "temperature": 0, "response_mime_type": "application/json"}))
    data = json.loads(reply.text)
    return data[0] if isinstance(data, list) else data


class AIDocs(Docs):
    def __init__(self, client=None, prompt=PROMPT_B, tries=5):
        super().__init__()
        self.client, self.prompt, self.tries = client, prompt, tries
        self.docs_id = hashlib.sha256("".join(p["doc"] + p["part"] + p["text"] for p in self.parts).encode()).hexdigest()[:12]
        path = SAVED / "answers.json"
        self.saved = json.loads(path.read_text()) if path.exists() else {}
        self.numbers = None

    # ---------- part 1: find the right sections ----------

    def to_numbers(self, texts, kind):
        """Turns text into numbers, so texts that mean similar things end up close together."""
        reply = try_again(lambda: self.client.models.embed_content(
            model=SEARCH_MODEL, contents=texts, config={"task_type": kind, "output_dimensionality": 768}), self.tries)
        rows = np.array([e.values for e in reply.embeddings])
        return rows / np.linalg.norm(rows, axis=1, keepdims=True)

    def load_numbers(self):
        path = SAVED / "doc_numbers.npz"
        if path.exists():
            saved = np.load(path)
            if str(saved["docs_id"]) == self.docs_id:
                self.numbers = saved["numbers"]
                return
        texts = [f"{self.docs[p['doc']]['title']}. {p['part']}. {p['text']}" for p in self.parts]
        self.numbers = np.vstack([self.to_numbers(texts[i:i + 50], "RETRIEVAL_DOCUMENT") for i in range(0, len(texts), 50)])
        SAVED.mkdir(exist_ok=True)
        np.savez(path, numbers=self.numbers, docs_id=self.docs_id)

    def find_sections(self, question, recent=""):
        """Ranks sections by meaning and by matching words, then mixes the lists.
        On a call it searches twice, once with just the question and once with what was said before it."""
        if self.numbers is None:
            self.load_numbers()
        texts = [question] + ([recent] if recent else [])
        lists = list(self.to_numbers(texts, "RETRIEVAL_QUERY") @ self.numbers.T)
        lists += [(self.vec.transform([add_words(t)]) @ self.table.T).toarray()[0] for t in texts]
        # old docs and docs with no answers in them never get read
        skip = [i for i, p in enumerate(self.parts) if self.docs[p["doc"]]["old"] or p["doc"] in NOT_ANSWERS]
        mixed = np.zeros(len(self.parts))
        for scores in lists:
            scores[skip] = 0
            for place, i in enumerate(np.argsort(-scores)):
                if scores[i] > 0:
                    mixed[i] += 1 / (10 + place)   # higher on a list = more points
        best = [i for i in np.argsort(-mixed)[:SECTIONS_TO_READ] if mixed[i] > 0]
        # Read the whole doc each section came from. The docs are short, and the price was often one section over.
        docs = list(dict.fromkeys(self.parts[i]["doc"] for i in best))
        order = [i for d in docs for i in best if self.parts[i]["doc"] == d]
        order += [i for i, p in enumerate(self.parts) if p["doc"] in docs and i not in best]
        order.sort(key=lambda i: docs.index(self.parts[i]["doc"]))   # keeps each doc together, best section first
        return [self.as_hint(i, mixed[i]) for i in order]

    def as_hint(self, i, score):
        p = self.parts[i]
        return {**p, "score": float(score), **{k: self.docs[p["doc"]][k] for k in ("title", "updated", "owner", "old", "internal", "body")}}

    # ---------- part 2: write the answer ----------

    def saved_name(self, question, recent=""):
        return hashlib.sha256(f"{self.docs_id}|{ANSWER_MODEL}|{SECTIONS_TO_READ} whole docs|{self.prompt}|{recent}|{question}".encode()).hexdigest()[:16]

    def write_answer(self, question, recent=""):
        """Returns the reply and the sections it was allowed to read."""
        name = self.saved_name(question, recent)
        if name not in self.saved:
            if not self.client:
                raise RuntimeError("no key")
            sections = self.find_sections(question, recent)
            papers = "\n\n".join(f"[id: {s['doc']} | updated: {s['updated']}] {s['title']}, {s['part']}\n{s['text']}" for s in sections)
            reply = ask_gemini(self.client, ANSWER_MODEL, self.prompt, f"Documents:\n{papers}\n\n" + (f"Recent conversation:\n{recent}\n\n" if recent else "") + f"Question: {question}")
            self.saved[name] = {"reply": reply, "sections": [[s["doc"], s["part"]] for s in sections]}
        entry = self.saved[name]
        places = {(p["doc"], p["part"]): i for i, p in enumerate(self.parts)}
        return entry["reply"], [self.as_hint(places[tuple(s)], 1) for s in entry["sections"]]

    def answer(self, question, how_many=2, recent=""):
        """Same job as the simple version, so the rest of the app doesn't have to change."""
        try:
            reply, sections = self.write_answer(question, recent)
        except Exception as e:
            print("AI answer failed, using simple search:", e)
            return super().answer(question, how_many)
        used = [s for s in sections if s["doc"] == reply.get("doc")]
        # if it names a doc we never gave it, don't trust the answer
        if reply.get("found") is not True or not reply.get("answer") or not used:
            return []
        # show the section that shares the most words with the answer, so the rep can check it
        words = lambda text: set(re.findall(r"[a-z0-9$][a-z0-9$,.]*[a-z0-9]|[0-9]", text.lower())) - COMMON
        first = {**max(used, key=lambda s: len(words(s["text"]) & words(reply["answer"]))), "ai": reply["answer"]}
        others = []
        for s in sections:
            if s["doc"] != first["doc"] and s["doc"] not in [o["doc"] for o in others]:
                others.append(s)
        return [first] + others[:how_many - 1]

    def save_answers(self):
        SAVED.mkdir(exist_ok=True)
        (SAVED / "answers.json").write_text(json.dumps(self.saved, indent=1))


if __name__ == "__main__":
    client = get_client()
    if not client:
        raise SystemExit("No key found. Run: export GEMINI_API_KEY=your-key")
    docs = AIDocs(client)
    docs.load_numbers()
    print("Docs are ready. Now answering the fake calls...")
    failed = 0
    docs.saved = {}   # start fresh so old answers don't stick around
    for path in sorted((HERE / "calls").glob("*.csv")):
        lines, shown = list(csv.DictReader(open(path))), set()
        print(f"\n== {path.stem}")
        for i in range(len(lines)):
            r = handle_line(lines, i, docs, shown)
            if "question" in r["reason"]:
                entry = docs.saved.get(docs.saved_name(r["query"], r["recent"]))
                failed += entry is None
                print("Customer: ", lines[i]["text"])
                print("Should say:", lines[i]["what_the_hint_should_say"] or "(nothing to answer)")
                print("AI said:   ", (entry["reply"].get("answer") or "Not in the docs") if entry else "FAILED", "\n")
    docs.save_answers()
    print(f"Done. Saved {len(docs.saved)} answers." + (f" {failed} failed, so run this again." if failed else ""))
