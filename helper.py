"""Two jobs: decide if a line needs help, then find the right company doc."""
import re
from datetime import date
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

HERE = Path(__file__).parent
MIN_SCORE = 0.13      # below this, say "not in the docs"
OLD_AFTER_DAYS = 365  # docs older than this get a warning
TODAY = date(2026, 12, 29)  # fixed so the demo always looks the same

# ---------- step 1: does this line need help? ----------

STALLING = re.compile(
    r"(give me a (sec|second|minute|moment)|one sec|let me (check|look|pull|find)|hold on|bear with me)", re.I)

ASKING = re.compile(r"(\?|^(so |and |but |okay |also )*(how|what|when|where|who|why|do|does|did|can|could|is|are|will|would)\b)", re.I)

# things that matter even when nobody asks a question
MATTERS = {
    "a problem they had": r"went down|crash|outage|wiped|deleted|lost a|got burned",
    "something they must have": r"has to|have to|must|not negotiable",
    "who decides": r"\bcfo\b|\bceo\b|my boss|sign off|approve",
    "a competitor or price": r"expensive|cheaper|bluepeak|stratus nine",
    "their setup": r"we run|sql server|kubernetes|a lot of data",
}


def needs_help(speaker, text):
    """Returns (kind, reason). kind is 'search', 'stall' or None."""
    if speaker == "Sales rep":
        if STALLING.search(text):
            return "stall", "The rep is stalling"
        return None, "The rep is talking"
    if ASKING.search(text.strip()) and not re.match(r"(maybe|probably|i think)\b", text, re.I):
        return "search", "The customer asked a question"
    for reason, pattern in MATTERS.items():
        if re.search(pattern, text, re.I):
            return "search", f"The customer mentioned {reason}"
    return None, "Just chatting"


# ---------- step 2: find the doc ----------

# people and docs use different words for the same thing
SAME_THING = {
    r"slammed|busy|surge": "traffic spike busy servers",
    r"\bcost\b|how much|price|deal\b": "pricing price per month hosting plans monthly discount",
    r"\bmove\b|moving|switch over|migrat": "moving move weeks switch",
    r"\btry\b|test it out": "trial",
    r"outages?\b|went down|crash": "outage down",
    r"wiped|deleted|get it back|burned": "deleted database restore backup",
    r"back and forth|private line": "private connection connect line",
    r"patient|health": "HIPAA BAA patient health",
    r"weekend|sunday|saturday|picks up": "support hours 24/7 urgent",
    r"sign off|cfo|approve": "decision who else has to say yes signs the contract",
    r"expensive|cheaper": "expensive pushback cheaper",
    r"soc 2|\biso\b": "certifications SOC report NDA",
    r"one person|dedicated": "named engineer",
    r"biggest discount|best deal": "discount approves extra",
    r"any time soon|are you (opening|planning|adding)": "roadmap aiming",
}


def add_words(text):
    extra = [words for pattern, words in SAME_THING.items() if re.search(pattern, text, re.I)]
    return " ".join([text] + extra)


def stem(word):
    return re.sub(r"(ing|ed|es|s)$", "", word) if len(word) > 4 else word


STOP = set("a an and are as at be but by for from had has have he her his i if in into is it its me my of on or our "
           "out she so some that the their them then there these they this to us was we were will with you your do does "
           "did can could would should what when where who why how okay yeah yep hey just like really also any get got "
           "about after than one".split())


def words(text):
    return [stem(w) for w in re.findall(r"[a-z0-9/]+", text.lower()) if w not in STOP]


# ordinary words that say nothing about the topic, so it's fine if no doc uses them
EVERYDAY = set("again appreciate best biggest burned car cares changing come compliant everything fair fast fine first "
               "forth giant great guy guys happens hey hm honestly info kinda less long look make maybe much negotiable "
               "nice november october oh okay partner put quickly quick real record records right saw second send sending "
               "set side slammed somebody something soon stuff summer sure table ten thousand thing things while wiped way "
               "form forms warehouse went would".split())


class Docs:
    def __init__(self, folder=HERE / "docs"):
        self.docs, self.parts = {}, []
        for path in sorted(Path(folder).glob("*.md")):
            head, body = path.read_text().split("---\n", 2)[1:]
            info = dict(line.split(": ", 1) for line in head.strip().splitlines())
            info["body"] = body.split("\n", 3)[-1].strip()
            info["old"] = (TODAY - date.fromisoformat(info["updated"])).days > OLD_AFTER_DAYS
            info["internal"] = info["audience"] == "internal only"
            self.docs[info["id"]] = info
            for part in re.split(r"\n(?=## )", info["body"]):
                name = re.match(r"## (.+)", part)
                self.parts.append({"doc": info["id"], "part": name[1] if name else info["title"],
                                   "text": re.sub(r"^## .+\n", "", part).strip()})
        self.vec = TfidfVectorizer(analyzer=words, sublinear_tf=True)
        self.table = self.vec.fit_transform(
            f"{self.docs[p['doc']]['title']} {self.docs[p['doc']]['title']} {p['part']} {p['part']} {p['text']}" for p in self.parts)

    def new_topics(self, question):
        """Words in the question that no document uses, like 'nonprofit' or 'AS/400'."""
        easy = {stem(w) for w in EVERYDAY}
        return [w for w in dict.fromkeys(words(question)) if w not in self.vec.vocabulary_ and w not in easy and not w.isdigit()
                and not any(re.search(p, w, re.I) for p in SAME_THING)]

    def search(self, question, how_many=2):
        scores = (self.vec.transform([add_words(question)]) @ self.table.T).toarray()[0]
        scores = np.array([s * (0.6 if self.docs[p["doc"]]["old"] else 1) for s, p in zip(scores, self.parts)])
        found = []
        for i in np.argsort(-scores):
            if scores[i] < MIN_SCORE or len(found) == how_many:
                break
            if self.parts[i]["doc"] not in [f["doc"] for f in found]:
                found.append({**self.parts[i], "score": float(scores[i]), **{k: self.docs[self.parts[i]["doc"]][k]
                              for k in ("title", "updated", "owner", "old", "internal", "body")}})
        return found

    def answer(self, question, how_many=2, recent=""):
        """Search, but come back empty if the question is about something the docs never mention."""
        return [] if self.new_topics(question) else self.search(question, how_many)

    def suggest(self, comment, how_many=2):
        """For comments like "our site went down". There's no question to answer, just a doc that might help."""
        return Docs.answer(self, comment, how_many)


def with_context(lines, i):
    """'Is that included?' means nothing alone, so add what the customer said just before."""
    pieces = re.split(r"(?<=[.?!])\s+", lines[i]["text"])
    asked = [p for p in pieces if p.endswith("?")]
    # "Honestly?" on its own says nothing, so use the whole line
    text = asked[-1] if asked and len(asked[-1].split()) > 2 else lines[i]["text"]
    filler = {"work", "take", "time", "still", "true", "yeah", "right", "correct"}
    topic = [w for w in words(text) if w not in {stem(x) for x in EVERYDAY} | filler]
    names_something = re.search(r"\s[A-Z][a-z]+", text)  # like "Okta"
    if re.search(r"\b(that|it|those)\b", text, re.I) and len(topic) <= 1 and not names_something:
        before = [l["text"] for l in lines[:i] if l["speaker"] == "Customer"][-1:]
        same_line = pieces[:pieces.index(text)] if text in pieces else []
        return " ".join((same_line or before) + [text])
    return text


def just_said(lines, i, how_many=4):
    """The last few lines of the call, so the AI knows what "this" and "it" mean."""
    return "\n".join(f"{l['speaker']}: {l['text']}" for l in lines[max(0, i - how_many + 1):i + 1])


def handle_line(lines, i, docs, shown):
    """Runs both steps for one line. `shown` is the set of doc parts already on screen."""
    line = lines[i]
    kind, reason = needs_help(line["speaker"], line["text"])
    out = {"line": i, "kind": kind, "reason": reason, "query": "", "recent": "", "hints": [], "note": ""}
    if not kind:
        return out
    if kind == "stall":
        asked = [k for k in range(i) if needs_help(lines[k]["speaker"], lines[k]["text"])[0] == "search"]
        if not asked:
            return out
        out["query"], out["recent"] = with_context(lines, asked[-1]), just_said(lines, asked[-1])
        was_question = "question" in needs_help(lines[asked[-1]]["speaker"], lines[asked[-1]]["text"])[1]
        out["hints"] = docs.answer(out["query"], 3, out["recent"]) if was_question else docs.suggest(out["query"], 3)
        if not out["hints"]:
            out["note"] = "Still nothing in the docs. Tell them you'll follow up after the call."
        return out
    out["query"], out["recent"] = with_context(lines, i), just_said(lines, i)
    hints = docs.answer(out["query"], 2, out["recent"]) if "question" in reason else docs.suggest(out["query"])
    if not hints and "question" not in reason:
        out["note"] = "Nothing useful in the docs for this"
        return out
    if not hints:
        out["note"] = "Not in the docs. Don't guess. Say you'll check and follow up."
        return out
    # A question always gets its best doc, even if it came up before. Otherwise an old doc can take its place.
    new = [h for n, h in enumerate(hints) if (n == 0 and "question" in reason)
           or ((h["doc"], h["part"], h.get("ai")) not in shown and (hints[0]["old"] or not h["old"]))]
    if not new:
        out["note"] = "Already on screen"
    out["hints"] = new
    shown.update((h["doc"], h["part"], h.get("ai")) for h in new)
    return out


# ---------- after the call ----------

def the_question(text):
    """Just the question part of a line, or the whole line if there isn't one."""
    asked = [p for p in re.split(r"(?<=[.?!])\s+", text) if p.endswith("?")]
    return asked[-1] if asked else text


def who_to_ask(question, docs):
    """Whoever owns the closest doc. If nothing is close, say so."""
    close = docs.search(question, how_many=1)
    if close and close[0]["score"] >= 0.2:
        return f"{close[0]['owner']} (they own \"{close[0]['title']}\")"
    return "Not sure. Start with your manager."


def after_call(lines, history, docs):
    """Splits the call into things nobody could answer and things worth double-checking."""
    open_questions, to_check = [], []
    for i, r in enumerate(history):
        if r["kind"] != "search":
            continue
        text = lines[i]["text"]
        stalled = i + 1 < len(history) and history[i + 1]["kind"] == "stall"
        # "Honestly?" on its own isn't a question anyone needs answered
        asked = "?" in text and len(the_question(text).split()) > 2
        if r["note"].startswith("Not in"):
            if "?" in text and not asked:
                continue
            open_questions.append({"said": text, "ask": who_to_ask(r["query"], docs)})
        elif r["hints"]:
            best = (history[i + 1]["hints"] or r["hints"])[0] if stalled else r["hints"][0]
            to_check.append({"said": text, "doc": best, "stalled": stalled, "question": asked})
    return open_questions, to_check


def recap_email(open_questions, to_check):
    """A starting point. Leaves gaps for the rep, and never names internal or old docs."""
    out = ["Hi [name],", "", "Thanks for your time today. Here's a quick recap."]
    asked = [c for c in to_check if c["question"]]
    if asked:
        out += ["", "What you asked about:"]
        for c in asked:
            # only fill in answers that come from docs a customer is allowed to see
            safe = c["doc"].get("ai") and not c["doc"]["internal"] and not c["doc"]["old"]
            out += [f"- {c['said']} {c['doc']['ai'] if safe else '[your answer]'}"]
    if open_questions:
        out += ["", "What I'm still checking on:"] + [f"- {o['said']}" for o in open_questions]
    share = list(dict.fromkeys(c["doc"]["title"] for c in to_check if not c["doc"]["internal"] and not c["doc"]["old"]))
    if share:
        out += ["", "I can also send you:"] + [f"- {t}" for t in share]
    return "\n".join(out + ["", "Next step: [date and time]", "", "[your name]"])
