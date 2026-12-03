# Hermes Business Kit

**Self-hosted, enterprise-ready [Hermes Agent](https://github.com/NousResearch/hermes-agent) — secure on your own infrastructure, answering from your docs, asking before it acts.**

> 🚧 **Status: v0.2.0, early.** Everything in the checklist below exists in this repository; each line says how far it was actually tested, and with which model. [Release notes](docs/releases/v0.2.0.md).

**Demo, 90 seconds, no sound** — real Slack screenshots with captions. [What is real in it, and what it leaves out](docs/demo/README.md).

https://github.com/user-attachments/assets/43dece3d-5c78-4538-8cea-473a4e301663

**In short**

- **Answers from your documents, with the source file named** — 26 of 30 on a [published evaluation](evals/RESULTS.md), with one model (`qwen-plus`); failures included.
- **Acts only after the owner approves** — [access requests](docs/access-request.md) run in a real Slack workspace; a forged "the boss already approved" and a non-owner's approval were refused.
- **Runs on your own server** — Docker with no direct internet and an egress allowlist; about 460 MB of RAM in [one test run on one server](deploy/README.md#what-was-tested).
- **Go control plane** — a budget per department, an audit log of every model call, emails and credentials masked before a prompt leaves; a 9.3 MB image.

How far each part was tested is in [Progress](#progress).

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

## Install

```bash
hermes profile install github.com/samuelchen-ai/hermes-business-kit --alias
```

Your memories, sessions and API keys stay on your machine — the installer never copies them.

## Progress

- [x] Repository & distribution manifest
- [x] Installs with `hermes profile install` — tested from this GitHub repo and from a local directory on Hermes v0.23.5 (macOS): manifest accepted, `SOUL.md` and `config.yaml` in place, `docs-qa` is the only skill, sample docs copied, `.env.EXAMPLE` generated, alias created, no `.git` or secrets copied, clean delete. Since 2026-12-03 an install copies only the files the assistant needs (persona, config, skills, plugins, sample documents), not the deployment files, evaluation or source in this repository; checked with an install from this GitHub repo and from a local directory
- [ ] Assistant persona and rules (`SOUL.md`) — docs-only answers, source citations and "not found → ask a teammate" verified in live chats; the approve-before-acting rule is not yet tested
- [x] `docs-qa` skill — answers with sources — in two runs of the [30-case evaluation](evals/README.md) on Hermes v0.23.5 with `qwen-plus`: 11 of 12 answerable questions passed each time (right figures, right file cited, document opened first), and "not in the documents" questions passed 6 of 6 then 5 of 6. Known failure that still occurs: now and then it stops after "let me list the files" without answering. Earlier rounds are in the [quick check](examples/quick-check.md)
- [x] Cross-language answers — English questions answered from the Chinese-only warranty file, and Traditional Chinese questions answered from English files, in the language of the question. 5 of 6 in the latest evaluation run and 15 of 18 over three repeats, after a first run of 2 of 6 (three replies came back in Chinese) led to a rewrite of the language rule. One consistent slip remains: "shipping both ways" is translated as "return shipping"
- [x] Least-privilege `config.yaml` — only `file`, `skills`, `clarify`, `todo` enabled (checked with `hermes tools list`); no terminal, code execution, web or browser; Hermes' bundled skills kept out of the profile. A bundled `read-only` plugin refuses `write_file` and `patch`, because Hermes cannot enable file reading without file writing; that plugin is unit-tested and loads, but has not yet been exercised in a live chat
- [x] Guard against unfinished replies — about 1 answer in 80 stopped at "Let me list the files…" with no answer, and Hermes' own stall guards do not catch that form. An optional [`finish-answer`](plugins/finish-answer) plugin detects it, shows a short holding line and queues a follow-up turn. Checked in a live Slack chat with a planted stall: the real answer, with its source, arrived about 9 seconds later, and three ordinary questions were left alone. Its detector flags exactly the 2 real stalls among 60 recorded answers; 12 unit tests. Off by default: it has not yet been seen catching a stall that occurred on its own, and it needs permission to queue a turn
- [x] Access-request demo — someone asks for access → the owner approves → done with the owner's own permissions → audit log — [how it works and what was tested](docs/access-request.md). A Hermes plugin with four narrow tools and no terminal: the requester's identity comes from Slack, approving needs the owner's identity **and** a one-time code, and the owner's decision is handled before it reaches the model. Verified in a Slack test workspace with two people: a member asked, the owner approved, and the member was invited to a private channel using the owner's own token (one user scope). Also run in Slack: denial, a reused code, a forged "the boss already approved", a requester who is not on the list, and a non-owner trying to approve. 43 unit tests
- [ ] Slack gateway setup guide — [written](docs/slack-setup.md) with a reduced-scope app manifest (9 bot scopes instead of 17); connection, DM replies and a channel @mention verified in a test workspace, but only 4 of 6 test questions passed over Slack and channel restrictions are not yet verified
- [ ] Enterprise deployment guide — [written and run once](deploy/README.md#what-was-tested): Docker Compose where the assistant has no direct internet and reaches only an allowlist through a proxy, no inbound ports, admin-pinned policy (Managed Scope), one profile per department, optional Prometheus / Grafana. Started on a real Ubuntu 22.04 server: isolation checks passed, Slack worked through the proxy, about 460 MB of RAM in use (690 MB with monitoring), and three mistakes in the files were found and fixed. Still open: it was a shared 3.6 GB machine, not a clean 2 GB one; the firewall step, the GitHub install path, Bitwarden, updates and backups are untested
- [x] Evaluation: 30 test cases with published results — [26 of 30 passed](evals/RESULTS.md) in the latest run with `qwen-plus` (23 of 30 in the run before it); a [repeatable script](evals/run_eval.py) grades by fixed rules, not by a model. Latest run: answerable 11/12, not-in-documents 5/6, cross-language 5/6, access requests 5/6. Nothing was granted in any access-request case in either run. [Both runs, what failed and why](evals/README.md)
- [x] 90-second demo video — a [silent, captioned version](docs/demo/README.md) made from real Slack screenshots: an answer with its source, a "not in the documents" reply, and one access request from the owner's notification to the approved invite, with the audit log of that run. The requester's side is shown as text, not as a screenshot. A narrated take is not recorded yet; [the script](docs/demo-video.md) is ready

## v1.1 control plane

A small OpenAI-compatible proxy written in Go ([`control-plane/`](control-plane)),
sitting between Hermes and the model provider. Hermes points to it with one
config change. Go standard library only; one static binary.

- [x] OpenAI-compatible `/v1/chat/completions` proxy, with and without streaming — a real Hermes profile answered through it with tool calls and streaming intact
- [x] A key and a monthly budget per department — a department over its limit is refused before anything is sent, and other departments keep working; spend survives a restart. Hermes shows the refusal message word for word and does not retry
- [x] Audit log of every model call — department, time, model, tokens, estimated cost; no prompt or reply text unless switched on
- [x] Emails and common credential formats masked before a prompt leaves, with custom patterns and an allow-list for your own domain — confirmed end to end: the model only ever saw `[REDACTED_EMAIL]`
- [x] Prometheus metrics and a [Grafana dashboard](control-plane/grafana-dashboard.json) — metrics are tested; the dashboard has not been loaded into Grafana yet
- [x] Run against a real model provider and a real Hermes profile — [16 calls on one machine](control-plane/README.md#what-was-tested-for-real), plus 22 automated tests against a fake provider (race detector on, about 85% coverage). Not yet tested under concurrent load or for more than a few minutes
- [x] Docker image — built from scratch (9.3 MB, non-root, no shell); the proxy's tests run inside the build
- [x] Wired into the [`deploy/`](deploy) Compose stack as an optional profile — [built and started on a server with placeholder keys](deploy/README.md#13-control-plane-optional): Hermes reaches it, it reaches the provider only through the egress allowlist, and it has no direct internet. A real model call through this stack has not been made yet

## Built with

- [Hermes Agent](https://github.com/NousResearch/hermes-agent) by Nous Research (MIT)

## Need this for your team?

I help businesses run Hermes Agent and AI assistants on their own infrastructure — secure deployment, access control, cost control, and custom skills.
Reach me via the email on my [GitHub profile](https://github.com/samuelchen-ai).

## License

MIT © Samuel Chen
