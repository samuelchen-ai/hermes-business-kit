# Hermes Business Kit

**Deploy [Hermes Agent](https://github.com/NousResearch/hermes-agent) for your business — on Slack, answering from your own docs, asking before it acts.**

> 🚧 **Status: early development (v0.1).** This README describes what the kit is being built to do. The checklist below shows what actually works today.

---

## The problem

Small teams lose hours answering the same questions ("What's our refund policy?", "How do I configure X?") and copy-pasting between docs and chat. Generic AI chatbots help, but businesses worry about two things:

1. **Wrong answers** — the bot makes things up.
2. **Unsafe actions** — the bot sends a message or changes data without anyone checking.

## What this kit does

A ready-to-install [Hermes profile distribution](https://hermes-agent.nousresearch.com/docs/user-guide/profile-distributions) that turns Hermes Agent into a business assistant:

- 📚 **Answers from your own documents — with sources.** Every answer cites the file it came from.
- 🙅 **Says "I don't know" instead of guessing**, and hands the question to a human.
- ✋ **Asks for approval before acting.** Drafts messages or changes; nothing is sent until a person confirms.
- 💬 **Lives in Slack** (Feishu / Lark also supported by Hermes).
- 🌏 **Bilingual-ready** — ask in English, answer from Chinese documents (and vice versa).
- 🔒 **Secure self-hosting guide** for a VPS or Docker.

## Install (once v0.1 is released)

```bash
hermes profile install github.com/samuelchen-ai/hermes-business-kit --alias
```

Your memories, sessions and API keys stay on your machine — the installer never copies them.

## Progress

- [x] Repository & distribution manifest
- [x] Installs with `hermes profile install` — tested from a local directory on Hermes v0.23.5 (macOS): manifest accepted, `SOUL.md` in place, `docs-qa` listed as enabled, sample docs copied, alias created, clean delete
- [ ] Assistant persona and rules (`SOUL.md`) — written and installs; behaviour not yet verified in a live chat
- [ ] `docs-qa` skill — answers with sources — written and detected by Hermes; answers not yet verified with a model
- [ ] Cross-language answers (English question, Chinese document) — [sample docs](examples/README.md) ready; not yet verified
- [ ] `draft-and-approve` skill — human approval before actions
- [ ] Slack gateway setup guide
- [ ] Secure VPS / Docker deployment guide
- [ ] Evaluation: 30 test questions with published results
- [ ] 90-second demo video

## Built with

- [Hermes Agent](https://github.com/NousResearch/hermes-agent) by Nous Research (MIT)

## Need this for your team?

I help businesses deploy Hermes Agent and AI assistants on their own infrastructure — setup, custom skills, and secure hosting.
Reach me via the email on my [GitHub profile](https://github.com/samuelchen-ai).

## License

MIT © Samuel Chen
