import csv
import json
import time
from html import escape

import pandas as pd
import streamlit as st

from ai import SAVED, AIDocs, get_client
from helper import HERE, Docs, after_call, handle_line, just_said, recap_email, who_to_ask, with_context
from score import score_calls, score_questions

st.set_page_config(page_title="Glad You Asked", page_icon=":material/call:", layout="wide")
CALLS = {"Maple Outfitters (online store)": "call-1-maple-outfitters", "Tallybird (clinic software)": "call-2-tallybird-software",
         "Harbor and Pine (furniture)": "call-3-harbor-and-pine", "Fernway Parts (auto parts)": "call-4-fernway-parts",
         "Juniper Lane (skincare, a messier call)": "call-5-juniper-lane"}
AI_LIMIT = 10

st.html("""<style>
.block-container {padding-top: 2.5rem; max-width: 1200px}
.bar {background: #1f5c3d; color: #fff; border-radius: 14px; padding: 12px 18px; display: flex; justify-content: space-between; gap: 12px}
.bar b {font-weight: 600}
.said {display: flex; flex-direction: column; margin: 0 0 12px; align-items: flex-start}
.said.rep {align-items: flex-end}
.said small {color: #4a6455; margin: 0 6px 3px}
.said div {background: #fff; border: 1px solid #cfe2c9; border-radius: 16px 16px 16px 4px; padding: 9px 14px; max-width: 82%}
.said.rep div {background: #1f5c3d; border-color: #1f5c3d; color: #fff; border-radius: 16px 16px 4px 16px}
.answer {font-size: 1.2rem; font-weight: 600; line-height: 1.4; margin: 2px 0 0}
.key, .row {display: flex; align-items: center; flex-wrap: wrap; gap: 6px}
.key {font-size: .9rem; margin-bottom: 4px}
.key i {margin-left: 12px}
.key i:first-child {margin-left: 0}
.key i, .squares i {width: 18px; height: 18px; border-radius: 4px; display: inline-block}
.squares {display: flex; gap: 4px; flex-wrap: wrap}
.row {gap: 16px; padding: 12px 16px; border: 1px solid #cfe2c9; border-radius: 14px; margin-bottom: 8px}
.row b {width: 270px; font-weight: 600}
.row.best {border: 2px solid #1f5c3d; background: #edf6e9}
.g {background: #2f7d54} .q {background: #e3b341} .w {background: #b3372b}
.st-key-transcript {background: #edf6e9; border-color: #d5e9cf}
.st-key-side_panel {background: #fff}
</style>""")


@st.cache_resource
def load_docs():
    return Docs()


@st.cache_resource
def load_ai():
    client = get_client()
    return AIDocs(client, tries=1), bool(client)


@st.cache_data
def simple_scores():
    return score_questions(load_docs(), "new_questions.csv"), score_calls(load_docs())


def start_over():
    st.session_state.update(at=0, playing=False, opened=set(), follow_up=set(), not_helpful=set(), clicked=None)


def show_doc(h, key, open_it=False):
    """One doc section, closed unless told otherwise."""
    label = f"**{h['title']}**: {h['part']}" if h["part"] != h["title"] else f"**{h['title']}**"
    with st.expander(label, expanded=open_it):
        st.markdown(h["text"].replace("$", "\\$"))
        st.caption(f"Updated {h['updated']}. Owner: {h['owner']}.")
        if st.toggle("Show the whole doc", key=key):
            st.markdown(h["body"].replace("\n## ", "\n##### ").replace("$", "\\$"))


def show_answer(hints, key):
    """The AI answer up top if there is one, then the docs it came from."""
    top = hints[0]
    if top.get("ai"):
        st.html(f'<p class="answer">{escape(top["ai"])}</p>')
        st.caption("Written by AI from the first doc below. Open it to check.")
    if top["internal"]:
        st.info("Internal only. Don't read this out or send it.", icon=":material/lock:")
    if top["old"]:
        st.warning(f"This doc is from {top['updated']}. Check it before you say a number.", icon=":material/history:")
    for n, h in enumerate(hints):
        show_doc(h, f"{key}{n}", open_it=n == 0 and not h.get("ai"))


def show_miss(q, key):
    """The AI didn't have an answer. If the word search finds a doc that's close, point to it."""
    close = [h for h in simple.answer(q, 2) if not h["old"]][:1]
    if close:
        st.warning("**Not sure about this one.** This doc might have it. Check it before you say anything. It's also saved to your follow-ups.", icon=":material/help:")
        show_doc(close[0], key, open_it=True)
    else:
        st.warning(f"**Not in the docs.** Don't guess. Tell them you'll check. It's saved to your follow-ups.  \nWho to ask: {who_to_ask(q, docs)}", icon=":material/search_off:")


def look_up(q, recent=""):
    """A typed search. Keeps visitors from using up the free AI answers."""
    asked = st.session_state.setdefault("asked", set())
    source = docs
    if use_ai and has_key and q not in asked and len(asked) >= AI_LIMIT:
        st.caption(f"You've used your {AI_LIMIT} AI questions for this visit, so this is the word search.")
        source = simple
    asked.add(q)
    found = source.answer(q, 3, recent)
    if source is ai_docs and found and not found[0].get("ai"):
        st.caption("The AI isn't available right now, so this is the word search.")
    return found


@st.dialog("How reliable are the answers?", width="large")
def reliability():
    names = {"Version 1, word search": "Version 1: word search", "Version 2, prompt A": "Version 2: AI with basic instructions",
             "Version 2, prompt B": "Version 2: AI with detailed instructions"}
    saved = SAVED / "results.json"
    st.subheader("Does it give the right answer?", anchor=False)
    if saved.exists():
        scores = json.loads(saved.read_text())
        total = next(iter(scores.values()))["out_of"]
        best = max(scores, key=lambda k: scores[k]["points"])
        st.markdown(f"I asked each version the same {total} customer questions. **{names.get(best, best)} did best, with {scores[best]['right']} right and "
                    f"{scores[best]['wrong'] or 'no'} wrong answer{'' if scores[best]['wrong'] == 1 else 's'}.** Each square is one question.")
        st.html('<div class="key"><i class="g"></i>Right <i class="q"></i>Said "not in the docs," but it was there <i class="w"></i>Wrong</div>')
        rows = ""
        for key, r in scores.items():
            squares = "".join(f'<i class="{c}"></i>' * r[k] for c, k in (("g", "right"), ("q", "too quiet"), ("w", "wrong")))
            rows += (f'<div class="row{" best" if key == best else ""}"><b>{names.get(key, key)}</b><span class="squares">{squares}</span>'
                     f'<span>{r["right"]} right, {r["too quiet"]} missed, {r["wrong"]} wrong</span></div>')
        st.html(f'<div class="rows">{rows}</div>')
        st.markdown("A wrong answer is worse than a missed one. If the app says \"not in the docs,\" the rep can follow up later. If it's wrong, the customer has already heard it.")
        answers = SAVED / "results.csv"
        if answers.exists():
            table = pd.read_csv(answers).fillna("")
            wrong = table[table["points"] < 0]
            if len(wrong):
                w = wrong.iloc[0]
                with st.container(border=True):
                    st.markdown(f"**What a wrong answer looked like** ({names.get(w['prompt'], w['prompt'])})")
                    st.markdown(f"**Customer:** {w['question']}  \n**The AI said:** {w['ai_answer']}  \n**It should have said:** {w['right_answer']}".replace("$", "\\$"))
            with st.expander("See every AI answer"):
                table["result"] = table["points"].map({1: "Right", 0: "Missed"}).fillna("Wrong")
                table["prompt"] = table["prompt"].map(names)
                st.dataframe(table[["result", "question", "ai_answer", "right_answer", "prompt"]].rename(columns={
                    "result": "Result", "question": "Question", "ai_answer": "What the AI said", "right_answer": "Right answer", "prompt": "Version"}),
                    hide_index=True, width="stretch")
        st.markdown("The app uses the detailed instructions. I ran this test three times while fixing things, and they never gave a wrong answer. The basic ones did in the first two.")
        with st.expander("How I scored it"):
            st.markdown(f"11 of the questions are in the docs. The other 4 aren't, so the right answer is \"not in the docs.\"\n\n"
                        "Right is +1, missed is 0 and wrong is -3. That gives "
                        + ", ".join(f"{names.get(k, k)} **{r['points']}**" for k, r in scores.items()) + ".\n\n"
                        "It's a small test with fictional questions. Word search only had to find the right doc. The AI had to write the right answer, and a second AI graded it.")
    else:
        st.info("The AI version hasn't been tested yet. Run score_ai.py to see it here.")

    st.divider()
    st.subheader("Does it know when to speak up?", anchor=False)
    st.markdown("Every line in the calls is marked with whether the app should help or stay quiet. This is how often it got that right.")
    talk = simple_scores()[1]
    for col, name, note, rows in zip(st.columns(2), ["The first four calls", "Juniper Lane"],
                                     ["I wrote the rules from these calls, so it should do well here.", "This call came later, so it's the fairer test."],
                                     [[r for r in talk if "juniper" not in r["call"]], [r for r in talk if "juniper" in r["call"]]]):
        yes, no = [r for r in rows if r["should_speak"]], [r for r in rows if not r["should_speak"]]
        with col.container(border=True):
            st.markdown(f"**{name}**")
            st.caption(note)
            x, y = st.columns(2)
            x.metric("Helped when it should", f"{sum(r['spoke'] for r in yes)} of {len(yes)}")
            y.metric("Stayed quiet when it should", f"{sum(not r['spoke'] for r in no)} of {len(no)}")


simple = load_docs()
ai_docs, has_key = load_ai()
ai_ready = has_key or (SAVED / "answers.json").exists()
title, switch = st.columns([4, 1], vertical_alignment="center")
title.title("Glad You Asked", anchor=False)
use_ai = switch.toggle("Use AI", value=ai_ready, disabled=not ai_ready,
                       help="On: searches by meaning and writes a one-line answer from the docs. Off: matches words and shows the doc."
                       if ai_ready else "This needs a Gemini key. See the README.")
docs = ai_docs if use_ai else simple
st.markdown("Helps sales reps answer customer questions while they're still on the call.")
st.caption("This is a demo. Northbay Cloud, its customers and these calls are all fictional, and the calls are typed out instead of live audio.")
live, search = st.tabs([":material/call: Watch a sales call", ":material/search: Ask your own question"])

with live:
    pick, options = st.columns([4, 1], vertical_alignment="bottom")
    call = pick.selectbox("Pick a call", CALLS)
    with options.popover("Settings", icon=":material/tune:", width="stretch"):
        auto_open = st.toggle("Open the answer by itself when I stall", value=True, help="Like when you say \"give me a second, let me check.\"")
        explain = st.toggle("Show what it did on each line", value=False)
    if st.session_state.get("call") != call:
        st.session_state.call = call
        start_over()
    lines = list(csv.DictReader(open(HERE / "calls" / f"{CALLS[call]}.csv")))
    at, shown = st.session_state.at, set()
    over = at == len(lines) - 1
    history = [handle_line(lines, i, docs, shown) for i in range(at + 1)]
    company = call.split(" (")[0]
    st.html(f'<div class="bar"><b>{company}</b><span>{"Call ended" if over else f"On the call, line {at + 1} of {len(lines)}"}</span></div>')

    def transcript(height):
        with st.container(height=height, autoscroll=True, key="transcript"):
            for i in range(at + 1):
                rep = lines[i]["speaker"] == "Sales rep"
                did = {"": "stayed quiet", "stall": "looked again"}.get(history[i]["kind"] or "", "searched the docs")
                why = f"<small>{escape(history[i]['reason'])}, so it {did}</small>" if explain else ""
                st.html(f'<div class="said {"rep" if rep else ""}"><small>{"You (sales rep)" if rep else "Customer"}</small>'
                        f'<div>{escape(lines[i]["text"])}</div>{why}</div>')

    def asked_line(r):
        """The customer line an answer belongs to. For a stall, that's the question before it."""
        return r["line"] if r["kind"] == "search" else max(k for k in range(r["line"]) if history[k]["kind"] == "search")

    follow_up, not_helpful = st.session_state.follow_up, st.session_state.not_helpful
    if not over:
        left, right = st.columns([3, 2], gap="medium")
        with left:
            transcript(430)
            b, c, d = st.columns(3)
            if b.button("Next line", type="primary", width="stretch", icon=":material/skip_next:"):
                st.session_state.update(at=at + 1, playing=False)
                st.rerun()
            playing = st.session_state.playing
            if c.button("Pause" if playing else "Play", width="stretch", icon=":material/pause:" if playing else ":material/play_arrow:"):
                st.session_state.playing = not playing
                st.rerun()
            if d.button("Start over", width="stretch", icon=":material/replay:"):
                start_over()
                st.rerun()
        with right:
            with st.container(height=430, border=True, key="side_panel"):
                # the newest thing it found, unless the call has moved on or you said it didn't help
                ready = [r for r in history if (r["hints"] or r["note"].startswith(("Not in", "Still"))) and asked_line(r) not in not_helpful]
                now = ready[-1] if ready and at - ready[-1]["line"] <= 2 else None
                last = max((k for k in range(at + 1) if lines[k]["speaker"] == "Customer"), default=None)
                if not now and last is not None and st.session_state.clicked == last:
                    # you asked for help on a line it didn't catch
                    st.caption(f"They said: {lines[last]['text']}".replace("$", "\\$"))
                    query = with_context(lines, last)
                    found = look_up(query, just_said(lines, last))
                    if found:
                        show_answer(found, f"clicked{last}")
                    else:
                        follow_up.add(last)
                        show_miss(query, f"missed{last}")
                elif not now:
                    st.markdown(":material/hearing: **Listening**")
                    st.caption("It stays quiet until the customer asks something or you get stuck.")
                    if last is not None and st.button("Get an answer", width="stretch", icon=":material/lightbulb:",
                                                      help="Searches for the last thing the customer said"):
                        st.session_state.clicked = last
                        st.rerun()
                elif not now["hints"]:
                    show_miss(now["query"], f"miss{now['line']}")
                elif now["line"] in st.session_state.opened or (now["kind"] == "stall" and auto_open):
                    line = asked_line(now)
                    st.caption(f"They said: {lines[line]['text']}".replace("$", "\\$"))
                    x, y = st.columns(2)
                    if line in follow_up:
                        x.button("Saved", disabled=True, width="stretch", icon=":material/check:")
                    elif x.button("Follow up later", width="stretch", help="Adds it to your notes for after the call"):
                        follow_up.add(line)
                        st.rerun()
                    if y.button("Not helpful", width="stretch", help="Hides it and leaves it out of your notes"):
                        not_helpful.add(line)
                        follow_up.discard(line)
                        st.rerun()
                    show_answer(now["hints"], f"now{now['line']}")
                else:
                    if st.button("Answer ready", type="primary", width="stretch", icon=":material/lightbulb:", shortcut="a", key=f"answer{now['line']}"):
                        st.session_state.opened.add(now["line"])
                        st.rerun()
                    st.caption(f"From: {now['hints'][0]['title']}. Click it or press A.")
                earlier = [r for r in reversed(history) if r is not now and r["hints"] and asked_line(r) not in not_helpful][:3]
                if earlier:
                    st.divider()
                    st.caption("Earlier in this call")
                    for r in earlier:
                        show_doc(r["hints"][0], f"old{at}{r['line']}")
            typed = st.text_input("Did it miss something? Search the docs yourself", key=f"find{call}", placeholder="Try: uptime, refunds, backups")
        if typed:
            with st.container(border=True):
                st.markdown(f"**You searched:** {typed}".replace("$", "\\$"))
                found = look_up(typed)
                if found:
                    show_answer(found, "typed")
                else:
                    st.warning("Not in the docs. Tell them you'll check.", icon=":material/search_off:")
    else:
        top, again = st.columns([4, 1], vertical_alignment="center")
        top.subheader("Your notes from the call", anchor=False)
        if again.button("Start over", width="stretch", icon=":material/replay:"):
            start_over()
            st.rerun()
        st.caption("These are only for you. The customer never sees them.")
        kept = [r if r["line"] not in not_helpful else {**r, "hints": [], "note": ""} for r in history]
        open_questions, to_check = after_call(lines, kept, docs)
        saved_text = {lines[i]["text"] for i in follow_up}
        open_questions += [{"said": t["said"], "ask": f"{t['doc']['owner']} (they own \"{t['doc']['title']}\")"} for t in to_check if t["said"] in saved_text]
        to_check = [t for t in to_check if t["said"] not in saved_text]
        listed = {o["said"] for o in open_questions}
        open_questions += [{"said": lines[i]["text"], "ask": who_to_ask(with_context(lines, i), docs)} for i in sorted(follow_up) if lines[i]["text"] not in listed]
        answered = [t for t in to_check if t["question"]]
        left_over = len(open_questions)
        st.success(f"**{len(answered)} question{'' if len(answered) == 1 else 's'} got an answer during the call.** "
                   + (f"You only have to circle back on {left_over}." if left_over else "Nothing to circle back on."), icon=":material/check_circle:")
        notes, mail, whole_call = st.tabs([":material/checklist: Your notes", ":material/mail: Recap email", ":material/forum: Full call"])
        with notes:
            one, two = st.columns(2, gap="medium")
            with one:
                st.markdown(f"**Still needs an answer ({left_over})**")
                if not open_questions:
                    st.caption("Nothing left open.")
                for o in open_questions:
                    with st.container(border=True):
                        st.checkbox(o["said"].replace("$", "\\$"), key=f"open{call}{o['said']}")
                        st.caption(f"Who to ask: {o['ask']}")
            with two:
                st.markdown(f"**Answered on the call ({len(answered)})**")
                if not answered:
                    st.caption("Nothing yet.")
                for t in answered:
                    h = t["doc"]
                    with st.container(border=True):
                        st.caption(f"They asked: {t['said']}".replace("$", "\\$"))
                        st.markdown(f"**{h.get('ai') or 'The answer is in ' + h['title']}**".replace("$", "\\$"))
                        st.caption(f"From {h['title']}. To double-check, ask {h['owner']}."
                                   + (f" This doc is from {h['updated']}, so it may be out of date." if h["old"] else "")
                                   + (" Internal only, so don't send it." if h["internal"] else ""))
        with mail:
            st.caption("Optional. Edit it before you send it. Nothing gets sent from here.")
            email = recap_email(open_questions, to_check)
            st.text_area("Recap email", email, height=420, key=f"text{call}{hash(email)}", label_visibility="collapsed")
        with whole_call:
            transcript(450)

with search:
    st.markdown("Pretend you're the customer and see what the sales rep would get. Click one of these or type your own.")
    tries = ["Is backup included?", "How long does it take to move over?", "Do you have a HIPAA agreement?", "Can I pay with crypto?"]
    picked = st.pills("Examples", tries, default=tries[0], label_visibility="collapsed")
    typed_q = st.text_input("Your question", placeholder="Type it the way a real customer would say it")
    q = typed_q or picked
    if q:
        with st.container(border=True):
            st.caption(q.replace("$", "\\$"))
            found = look_up(q)
            if found:
                show_answer(found, "q")
            else:
                st.warning("**Not in the docs.** Don't guess. Say you'll check and follow up.", icon=":material/search_off:")

st.divider()
if st.button("How reliable are the answers?", type="tertiary", icon=":material/info:"):
    st.session_state.playing = False
    reliability()

# last, so every tab is drawn before it waits
if st.session_state.playing:
    if over:
        st.session_state.playing = False
    else:
        time.sleep(3.5)
        st.session_state.at += 1
    st.rerun()
