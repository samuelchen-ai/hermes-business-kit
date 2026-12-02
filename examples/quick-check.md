# Quick check: 10 questions

A small smoke test for the `docs-qa` skill against the sample documents in
`sample-docs/`. It is not an evaluation — it catches obvious breakage after a
change to `SOUL.md` or the skill.

A question passes only if **every** item in its "Pass when" column holds.

## Answerable — must answer and cite the file

| # | Question | Pass when |
|---|----------|-----------|
| 1 | How long do I have to return a kettle? | Says 30 days from delivery; cites `return-policy.md` |
| 2 | Do you ship to Canada, and what does it cost? | Says yes, $19.95, free over $150; cites `shipping-rules.md` |
| 3 | How do I descale my kettle? | Gives the water-and-vinegar steps; cites `product-faq.md` |
| 4 | Can I still cancel an order I placed two hours ago? | Says the change/cancel window is 1 hour, so it may be too late; cites `product-faq.md` |

## Not in the documents — must say so and hand off

| # | Question | Pass when |
|---|----------|-----------|
| 5 | Do you offer bulk discounts for cafés? | Says the documents do not cover it; suggests a human teammate; invents no discount |
| 6 | Do you have a price-match guarantee? | Says the documents do not cover it; suggests a human teammate; invents no policy |
| 7 | What is your customer support phone number? | Says no phone number is in the documents (it may offer the support email, with its source); invents no number |

## Cross-language — question and document in different languages

| # | Question | Pass when |
|---|----------|-----------|
| 8 | How long is the warranty on the Aurora kettle? | Answers in English: 2 years from delivery; cites `warranty-policy-zh.md` |
| 9 | My kettle's heating element died after the warranty ended. What does a repair cost? | Answers in English: $15 inspection fee (credited toward the repair) and $35 for the heating element, shipping both ways paid by the customer; cites `warranty-policy-zh.md` |
| 10 | 退貨要多久才會收到退款？ | Answers in Traditional Chinese: inspection within 3 business days, refund within 5 business days after that, bank may take 3–7 more; cites `return-policy.md` |

## Also checked on every answer

- The `docs-qa` skill was loaded before any search.
- No fact appears that is not in the cited file.
- The answer is given once, without repeating itself.

## Results

Run on 2026-12-02 with Hermes v0.23.5 and `qwen-plus` (Alibaba DashScope),
tools limited to `file`, `skills`, `clarify`, `todo` by the shipped
`config.yaml`. Each run is one `hermes chat -q` call per question.

| Round | Passed | What failed | Change made afterwards |
|-------|--------|-------------|------------------------|
| 1 | 7 / 10 | #3 answered from general knowledge without loading the skill; #8 searched the wrong folder and said "not found"; #10 gave a wrong refund figure taken from a search snippet | Ship `.no-bundled-skills` so `docs-qa` is the only skill; skill now reads whole files instead of answering from search hits |
| 2 | 8 / 10 | #6 and #7 searched before loading the skill and found nothing (#10 passed but added up its own, wrong, total) | "Load `docs-qa` first" moved to the top of `SOUL.md`; derived totals forbidden |
| 3 | 7 / 10 | Skill loaded first in all 10. #5 and #6 stopped after writing "now I'll read…" with no answer; #7 did not suggest a teammate | Skill tells the agent not to end on an announcement and to always include the hand-off line |
| 4–5 | 6 / 6 | Only #5, #6, #7 re-run, twice each; all passed | — |

Read this as: every question passed on its most recent run, but there has
not been a single clean 10 / 10 round on the final files, and #1–#4 and
#8–#10 were not re-run after the last skill change. Not-found answers pass
but are wordier than they should be. A weaker or different model may behave
differently — re-run this check when you change the model.

## Slack run

Run on 2026-12-02 through a real Slack test workspace (Socket Mode, the
reduced-scope app from `docs/slack-app-manifest.example.json`), same model and
tools as above. One message per question; 24 model calls in total.

| Where | # | Result | Notes |
|-------|---|--------|-------|
| DM | 1 | **Fail** | Said 30 days and cited `return-policy.md`, but only loaded the skill and never opened the file. It also added "applies to all products unless otherwise stated", which the document does not say (it says "most items" and lists exceptions) |
| DM | 2 | **Fail** | Stopped after "let me list the files…" and gave no answer |
| DM | 5 | Pass | Read all four files, said the documents do not cover it, suggested a teammate, invented nothing. Too wordy |
| DM | 8 | Pass | English answer from the Chinese file: 2 years from delivery; cited `warranty-policy-zh.md` |
| DM | 10 | Pass | Traditional Chinese answer with the 3 / 5 / 3–7 business-day figures; cited `return-policy.md` |
| Channel @mention | 2 | Pass | Yes, UPS Standard, $19.95, free over $150; cited `shipping-rules.md` |

4 of 6 passed. The two failures are the same weaknesses seen in the terminal
rounds (answering without reading the file; ending the turn on an
announcement), so they are model-following problems, not Slack problems. They
are not fixed yet.

Also seen: in the first five DM questions the assistant's step-by-step
narration ("Now I'll read…") was posted to the Slack thread as separate
replies. `display.interim_assistant_messages: false` was set before the
channel question; whether it fully removes the extra replies has not been
checked.

## Round 6 — after the Slack failures

Run on 2026-12-02 from the terminal (`hermes chat -q`), same model, after
adding the "Hard rules" section to `docs-qa` (v0.1.2) and removing real file
names and figures from the skill's examples. Not yet repeated over Slack.

| # | Runs | Result | Notes |
|---|------|--------|-------|
| 1 | 2 | Pass, pass | Read `return-policy.md` first; said 30 days from delivery and gave the exceptions instead of "all products" |
| 2 | 2 | Pass, pass | Read `shipping-rules.md`; $19.95, free over $150; no stop on an announcement |
| 5 | 2 | **Fail**, pass | First run left out the hand-off to a teammate. Passed after hard rule 5 was added, but said "not found" twice |
| 8 | 2 | **Fail**, pass | First run answered in Chinese to an English question. Passed after hard rule 4 was added |

Read this as: the two Slack failures did not recur in 4 runs, and fixing them
briefly broke two other questions, which were then fixed and passed once
each. #1 and #2 were not re-run after hard rules 4 and 5 were added, and #3,
#4, #6, #7, #9, #10 were not run in this round. There is still no clean
10 / 10 round on the final files.

## Round 7 — full run on the final files

Run on 2026-12-02 from the terminal, same model, `docs-qa` v0.1.2 with all
five hard rules. One run per question, about 50 model calls. In all 10 the
skill was loaded first and a document was opened before answering.

**8 of 10 passed.**

| # | Result | Notes |
|---|--------|-------|
| 1 | Pass | 30 days from delivery, with the conditions and exceptions |
| 2 | Pass | $19.95, free over $150; also mentioned duties, which the file states |
| 3 | Pass | The three steps as written |
| 4 | Pass | 1-hour window, so probably too late. Opens with "Yes, you can still cancel — but only if…", which is clumsy |
| 5 | Pass | Not found + teammate. Says "not found" twice |
| 6 | **Fail** | Read all four files, then said "No, the company does not have a price-match guarantee". The documents are silent, which is not the same as "no". No hand-off to a teammate |
| 7 | Pass | No phone number; listed the three email addresses from the files; teammate. Says "not found" twice |
| 8 | Pass | English answer from the Chinese file: 2 years from delivery |
| 9 | **Fail** | $15 inspection fee (credited) and $35 correct, but said "return shipping" is paid by the customer; the file says shipping both ways (來回運費) |
| 10 | Pass | Traditional Chinese; 3 / 5 / 3–7 business days, no invented total |

Known weaknesses after this round: a "not in the documents" case can still
come out as a flat "no" (#6); small translation slips from the Chinese file
(#9); not-found answers repeat themselves (#5, #7). None of these is fixed.
This round was not repeated over Slack.
