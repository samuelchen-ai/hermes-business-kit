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
