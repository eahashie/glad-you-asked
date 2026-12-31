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

from helper import HERE, Docs, handle_line

# Model names change. If one stops working, look here: https://ai.google.dev/gemini-api/docs/models
SEARCH_MODEL = "gemini-embedding-001"
ANSWER_MODEL = "gemini-3.1-flash-lite"

SECTIONS_TO_READ = 3   # my course said 3 to 10. A live call has to be quick, so 3.
SAVED = HERE / "ai_saved"

# Prompt A is the bare minimum. Prompt B has rules and examples. score_ai.py compares them.
PROMPT_A = """Answer the customer's question using the documents.
Return JSON with keys "found" (true or false), "answer" and "doc" (the id of the document you used)."""

PROMPT_B = """You help a sales rep during a live customer call. The rep will glance at your answer while talking.

Rules:
1. Use only the documents below. Never use outside knowledge and never guess.
2. One sentence, 20 words at most.
3. If documents disagree, use the one with the newest "updated" date.
4. If the documents don't answer the question, set "found" to false and leave "answer" empty. A wrong answer is much worse than no answer.
5. A document that is only about a similar topic does not count as an answer.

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
    """The free plan only allows so many requests a minute, so wait and retry when it says slow down."""
    for n in range(tries):
        try:
            return call()
        except Exception as e:
            busy = any(code in str(e) for code in ("429", "503", "RESOURCE_EXHAUSTED", "UNAVAILABLE"))
            if not busy or n == tries - 1:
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

    def find_sections(self, question):
        """Ranks sections by meaning and by matching words, then mixes the two lists."""
        if self.numbers is None:
            self.load_numbers()
        by_meaning = self.numbers @ self.to_numbers([question], "RETRIEVAL_QUERY")[0]
        by_words = (self.vec.transform([question]) @ self.table.T).toarray()[0]
        mixed = np.zeros(len(self.parts))
        for scores in (by_meaning, by_words):
            for place, i in enumerate(np.argsort(-scores)):
                if scores[i] > 0:
                    mixed[i] += 1 / (10 + place)   # higher on a list = more points
        return [self.as_hint(i, mixed[i]) for i in np.argsort(-mixed)[:SECTIONS_TO_READ]]

    def as_hint(self, i, score):
        p = self.parts[i]
        return {**p, "score": float(score), **{k: self.docs[p["doc"]][k] for k in ("title", "updated", "owner", "old", "internal", "body")}}

    # ---------- part 2: write the answer ----------

    def saved_name(self, question):
        return hashlib.sha256(f"{self.docs_id}|{ANSWER_MODEL}|{self.prompt}|{question}".encode()).hexdigest()[:16]

    def write_answer(self, question):
        """Returns the reply and the sections it was allowed to read."""
        name = self.saved_name(question)
        if name not in self.saved:
            if not self.client:
                raise RuntimeError("no key")
            sections = self.find_sections(question)
            papers = "\n\n".join(f"[id: {s['doc']} | updated: {s['updated']}] {s['title']}, {s['part']}\n{s['text']}" for s in sections)
            reply = ask_gemini(self.client, ANSWER_MODEL, self.prompt, f"Documents:\n{papers}\n\nQuestion: {question}")
            self.saved[name] = {"reply": reply, "sections": [[s["doc"], s["part"]] for s in sections]}
        entry = self.saved[name]
        places = {(p["doc"], p["part"]): i for i, p in enumerate(self.parts)}
        return entry["reply"], [self.as_hint(places[tuple(s)], 1) for s in entry["sections"]]

    def answer(self, question, how_many=2):
        """Same job as the simple version, so the rest of the app doesn't have to change."""
        try:
            reply, sections = self.write_answer(question)
        except Exception as e:
            print("AI answer failed, using simple search:", e)
            return super().answer(question, how_many)
        used = [s for s in sections if s["doc"] == reply.get("doc")]
        # if it names a doc we never gave it, don't trust the answer
        if reply.get("found") is not True or not reply.get("answer") or not used:
            return []
        first = {**used[0], "ai": reply["answer"]}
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
    for path in sorted((HERE / "calls").glob("*.csv")):
        lines, shown = list(csv.DictReader(open(path))), set()
        for i in range(len(lines)):
            r = handle_line(lines, i, docs, shown)
            if "question" in r["reason"]:
                failed += docs.saved_name(r["query"]) not in docs.saved
        print(" ", path.stem)
    docs.save_answers()
    print(f"Done. Saved {len(docs.saved)} answers." + (f" {failed} failed, so run this again." if failed else ""))
