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
