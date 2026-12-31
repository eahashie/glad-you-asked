# Glad You Asked

**[Try the demo](https://glad-you-asked.streamlit.app)** (if it's asleep, click the button to wake it up and give it a minute)

![The side panel during a call](screenshot.png)

Glad You Asked helps sales reps answer customer questions while they're still on the call.

This is a demo to show the idea, not a finished product. I'm still testing and improving it. Right now it plays typed-out sales calls instead of live ones, and the company and customers are fictional.

If you only have a minute, pick Juniper Lane and press Play.

## Why I built this

I work in corporate and pre-sales, and I've lost count of how many times we've had to circle back to a client because nobody on the call had the answer. It happens on internal calls too, and on projects I've taken on.

Someone asks a question, we say "we'll get back to you on that," and then the chasing starts. You message a colleague, dig through internal docs, and send another email or book another call, all to answer one question. Sometimes that takes hours. Sometimes it takes days, depending on who replies and whether you can even find the doc. Meanwhile the deal just sits there.

So I wanted to see what it would look like to put an AI transcriber together with a RAG and have the answer come up during the call.

## What it does

It follows the call and mostly stays quiet. When the customer asks something, brings up something important, or the rep stalls ("give me a second, let me check"), it looks for the answer and puts up a button. Click it and you get one line, plus the doc it came from. If the answer isn't in the docs, it tells you that.

Once the call ends, you get notes only you can see, with what you still owe the customer, who to ask, and what to double-check. It'll start a recap email too, if you want one.

## Choices I made

- **No scripts.** I don't think reps should be reading lines off a screen. It gives you the answer and the doc, and you say it your own way.

- **You have to click.** I didn't want things popping up while someone's mid-sentence. I did make one exception. If the rep stalls, it opens by itself, because at that point they need it. You can turn that off. There's also a "Get an answer" button for when the app misses a question, which it does.

- **It doesn't search the whole time.** Most of a call is just people talking, so searching nonstop would be a waste.

- **Follow-ups wait.** If something isn't in the docs, it shows who to ask, so the rep can tell the client who they'll check with. Everything else waits until the call is over. People already have enough going on while they're talking to a client.

- **I'd rather it say nothing than be wrong.** If it isn't sure, it says "not in the docs" and adds the question to your follow-ups. You can always get back to someone. Taking back a wrong price is a lot harder.

## How it works

I created a fictional cloud hosting company called Northbay Cloud and gave it 24 internal docs and 5 sales calls. Three of the docs are out of date on purpose, because that's how company docs are. Then I made two versions of the app.

- **Version 1** matches the words in the question to the words in the docs. It's as basic as it sounds.

- **Version 2** uses AI. It searches by meaning, finds the sections that fit best, reads the docs they came from, and writes one sentence from them. This is called RAG. I learned more about it during my master's at Georgetown and built a similar one.

## How I tested it

I asked each version 15 questions it hadn't seen. Eleven were in the docs and four weren't. A right answer got 1 point, staying quiet got 0, and a wrong answer lost 3. That's harsh on purpose. One wrong price or promise can undo a few good answers, but if the app stays quiet, the worst that happens is you follow up later.

|                                  | **Right** | **Stayed quiet when it had the answer** | **Wrong** | **Points** |
|----------------------------------|-----------|-----------------------------------------|-----------|------------|
| Version 1, word search           | 9         | 4                                       | 2         | 3          |
| Version 2, basic instructions    | 14        | 1                                       | 0         | 14         |
| Version 2, detailed instructions | 13        | 2                                       | 0         | 13         |

I expected the detailed instructions to win, and they didn't. The basic ones got one more right. I still use the detailed ones in the app, because I ran this test three times while I was fixing things and they never gave a wrong answer. The basic ones did in the first two.

What helped the most was changing what the AI gets to read. At first it only read a few sections, so it would find the right doc and still miss the answer. On one call, the customer asked what they'd pay a month on the Growth plan with 800 GB of backups, and it said $48. That's only the backup. It left out the $1,800 plan. Once I let it read the whole doc, it said $1,848.

The wrong answer that bugs me the most came from an early run, because nothing in it was false. I asked how far back you can restore a database, and the AI said one was restored to 4 minutes before the mistake. That did happen, in a story about one customer. The actual policy is any minute in the last 7 days, and you need the backup add-on. If a rep read that answer out on a call, the client would hear a promise nobody made.

This is a small test with fictional questions, and I kept using the same 15 while I fixed things, so the scores are probably a little generous. It's also not a perfect comparison. Version 1 only had to find the right doc, while version 2 had to write the right answer, and a second AI did that grading.

I read through the grades myself and they're mostly fair. A couple of answers got the full point when I'd call them half answers. Both AI versions now get the 7 days right, but neither one mentions that you need the backup add-on. I also caught a mistake of my own. I had "do you have an office in London?" marked as not in the docs, but the docs do list the offices, so I fixed that one by hand.

I also checked if it knows when to speak up. On my first four calls it caught 28 out of 28, which sounds great until you remember I used those same calls to write the rules. On a new, messier call it caught 8 out of 10.

## What it still needs to work for real

1.  **Live audio.** It would have to turn speech into text and know who's talking. I took the punctuation out of my calls to see what a rough transcript might do to it, and it went from catching 36 out of 38 moments to 21. So this is a bigger job than just plugging in a microphone.

2.  **A better way to decide when to speak up.** Right now it follows fixed rules, so if someone doesn't ask a clear question, it can miss it. I'd want AI to make that call.

3.  **Permission.** Customers need to know the call is being transcribed.

4.  **Someone keeping the docs up to date.** It can only be as right as the docs are. Somebody has to own that.

5.  **Access rules.** Some docs are internal only, and right now all it does is show a warning. That isn't enough for a real company, and every company will have its own policy.

## What I learned

Figuring out when the app should speak up was the hardest part, and it still isn't right. People don't always ask a clear question. On my messier call, the customer said her site "just dies" when a lot of people show up, and the app sat there because she didn't technically ask anything. The funny part is that this is the one piece that doesn't use AI, and it's probably the piece that needs it most.

The docs matter as much as the AI. At one point the app gave the 2025 price list even though there was a 2026 one. That was a bug and it's fixed now, but it showed me how easily this could go wrong. If a company's docs are out of date, the answers will be too.

I'd still tell a sales team to try something like this. Nobody should spend days chasing one answer that was sitting in a doc the whole time. I'd just tell them to clean up their docs first.

## Run it yourself

```
pip install -r requirements.txt
streamlit run app.py
```

That runs version 1. For version 2, get a Gemini key from https://aistudio.google.com, then:

```
export GEMINI_API_KEY=your-key
python ai.py
streamlit run app.py
```

`python score_ai.py` runs the test above. On Streamlit's site, put the key under Settings, then Secrets. Never put it in the code.

- `app.py` is the screen
- `helper.py` decides when to speak up and does the word search
- `ai.py` is the AI version
- `docs/`, `calls/` and `test/` have the fictional data
- `ai_saved/` has the AI answers for the calls, so the demo doesn't have to ask again every time

## Disclaimer

Northbay Cloud, its customers, the calls and the prices are all fictional. Nothing here comes from my employer, and I didn't use data from my MSBA courses. I used Claude to help write the data and the code.
