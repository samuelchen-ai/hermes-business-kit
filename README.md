# Hermes Business Kit

**Self-hosted, enterprise-ready [Hermes Agent](https://github.com/NousResearch/hermes-agent) — secure on your own infrastructure, answering from your docs, asking before it acts.**

> 🚧 **Status: early development (v0.1).** This README describes what the kit is being built to do. The checklist below shows what actually works today.

---

## The problem

Small teams lose hours answering the same questions ("What's our refund policy?", "How do I configure X?") and copy-pasting between docs and chat. Generic AI chatbots help, but businesses worry about three things:

1. **Wrong answers** — the bot makes things up.
2. **Unsafe actions** — the bot sends a message or changes data without anyone checking.
3. **Losing control of data and cost** — company documents and API spend leave the company's hands.

## What this kit does

A ready-to-install [Hermes profile distribution](https://hermes-agent.nousresearch.com/docs/user-guide/profile-distributions) that turns Hermes Agent into a business assistant your company runs on its own infrastructure:

- 📚 **Answers from your own documents — with sources.** Every answer cites the file it came from.
- 🙅 **Says "I don't know" instead of guessing**, and hands the question to a human.
- ✋ **Asks for approval before acting.** Drafts messages or changes; nothing is sent until a person confirms.
- 🧑‍💼 **Acts on your behalf — safely.** Uses your own permissions (e.g. granting document access), but every sensitive action waits for your approval and is logged. Requests from other people can never trigger it on their own.
- 💬 **Lives in Slack** (Feishu / Lark also supported by Hermes).
- 🌏 **Bilingual-ready** — ask in English, answer from Chinese documents (and vice versa).
- 🔒 **Enterprise-grade self-hosting** — Docker deployment, network egress allowlist, secrets management, admin-locked settings (Managed Scope), one profile per department, health monitoring.

## Install (once v0.1 is released)

```bash
hermes profile install github.com/samuelchen-ai/hermes-business-kit --alias
```

Your memories, sessions and API keys stay on your machine — the installer never copies them.

## Progress

- [x] Repository & distribution manifest
- [x] Installs with `hermes profile install` — tested from this GitHub repo and from a local directory on Hermes v0.23.5 (macOS): manifest accepted, `SOUL.md` and `config.yaml` in place, `docs-qa` is the only skill, sample docs copied, `.env.EXAMPLE` generated, alias created, no `.git` or secrets copied, clean delete
- [ ] Assistant persona and rules (`SOUL.md`) — docs-only answers, source citations and "not found → ask a teammate" verified in live chats; the approve-before-acting rule is not yet tested
- [x] `docs-qa` skill — answers with sources — verified with a 10-question [quick check](examples/quick-check.md) on Hermes v0.23.5 with `qwen-plus`: 8 of 10 passed on the latest full run and it also answers over Slack; one "not in the documents" question was answered with a flat "no" and one translated detail was wrong (every round, including failures, is recorded in that file; it is a smoke test, not an evaluation)
- [x] Cross-language answers — English questions answered from the Chinese-only warranty file, and a Traditional Chinese question answered from an English file, each with the source cited; in the latest run one of three had a translation slip ("return shipping" for "shipping both ways")
- [x] Least-privilege `config.yaml` — only `file`, `skills`, `clarify`, `todo` enabled (checked with `hermes tools list`); no terminal, code execution, web or browser; Hermes' bundled skills kept out of the profile
- [x] Access-request demo — someone asks for access → the owner approves → done with the owner's own permissions → audit log — [how it works and what was tested](docs/access-request.md). A Hermes plugin with four narrow tools and no terminal: the requester's identity comes from Slack, approving needs the owner's identity **and** a one-time code, and the owner's decision is handled before it reaches the model. Verified in a Slack test workspace with two people: a member asked, the owner approved, and the member was invited to a private channel using the owner's own token (one user scope). Also run in Slack: denial, a reused code, a forged "the boss already approved". Covered by the 40 unit tests but not yet shown in Slack: a requester who is not on the list, a non-owner trying to approve. Feishu version not started
- [ ] Slack gateway setup guide — [written](docs/slack-setup.md) with a reduced-scope app manifest (9 bot scopes instead of 17); connection, DM replies and a channel @mention verified in a test workspace, but only 4 of 6 test questions passed over Slack and channel restrictions are not yet verified
- [ ] Enterprise deployment guide — Docker on a 2 GB VPS, egress allowlist, secrets management, Managed Scope, per-department profiles, Prometheus / Grafana monitoring
- [ ] Evaluation: 30 test questions with published results
- [ ] 90-second demo video

## Roadmap: v1.1 control plane

A small OpenAI-compatible proxy written in Go, sitting between Hermes and model providers. Hermes points to it with one config change.

- Per-department budget limits — requests over budget are blocked
- Audit log of every model call — who, when, cost
- Sensitive data (emails, keys) masked before anything leaves for a cloud model
- Usage dashboard

## Built with

- [Hermes Agent](https://github.com/NousResearch/hermes-agent) by Nous Research (MIT)

## Need this for your team?

I help businesses run Hermes Agent and AI assistants on their own infrastructure — secure deployment, access control, cost control, and custom skills.
Reach me via the email on my [GitHub profile](https://github.com/samuelchen-ai).

## License

MIT © Samuel Chen
