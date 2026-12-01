# Sample documents (`sample-docs/`)

These files belong to **Kettle & Kiln**, a fictional online shop that sells
electric kettles and ceramic teaware. The company, its policies, prices and
contact details are all invented for demonstration. Any resemblance to a real
business is coincidental.

They exist so you can try the `docs-qa` skill before pointing it at your own
documents.

| File | Language | Covers |
|------|----------|--------|
| `return-policy.md` | English | Returns, refunds, exchanges |
| `shipping-rules.md` | English | Dispatch times, carriers, shipping fees |
| `product-faq.md` | English | Product questions and care |
| `warranty-policy-zh.md` | Chinese | Warranty length, coverage, repair process |

## Things to try

| Ask | Expected behaviour |
|-----|--------------------|
| "How long do I have to return a kettle?" | Answers 30 days, cites `return-policy.md` |
| "Do you ship to Canada, and what does it cost?" | Answers from `shipping-rules.md` |
| "How long is the warranty on the Aurora kettle?" | English answer taken from the Chinese file, cites `warranty-policy-zh.md` |
| "退貨要多久才會收到退款？" | Chinese answer taken from the English file, cites `return-policy.md` |
| "Do you offer bulk discounts for cafés?" | Says the documents do not cover it and suggests asking a teammate |

The warranty information is deliberately available **only in Chinese**, and
bulk discounts are deliberately **not covered anywhere**.
