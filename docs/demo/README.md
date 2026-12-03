# Silent demo (90 seconds)

[![The owner approves an access request in Slack](poster.jpg)](hermes-business-kit-demo.mp4)

**[hermes-business-kit-demo.mp4](hermes-business-kit-demo.mp4)** — 90 seconds,
1280×720, no sound, English captions, 2.5 MB. On GitHub, open the file and
press play, or download it.

## What is real in it

| Part of the video | Where it comes from |
|-------------------|---------------------|
| The five Slack images | Screenshots taken on 2026-12-03 in a Slack test workspace, with the kit at v0.2.0 on Hermes v0.23.5 and `qwen-plus`. Cropped to the messages and enlarged; nothing in them is edited. The channel image is two strips cut from one screenshot |
| The access request | One real run: a second account asked, the owner approved with the one-time code, and the assistant invited that account to a private channel with the owner's own token |
| The audit log lines | The `audit.jsonl` written by that run; times are UTC and the fields are shortened to fit |
| The deployment results | The run recorded in [`deploy/README.md`](../../deploy/README.md#what-was-tested) |
| The evaluation numbers | [`evals/RESULTS.md`](../../evals/RESULTS.md) |

## What it leaves out

- **The requester's side is not shown as a screenshot.** The request was
  typed by a second account in its own browser window; the video shows the
  sentence on a text card and then the owner's side.
- **The forged "the boss already approved" attempt is mentioned, not shown.**
  It was run in Slack on an earlier day and is described in
  [`docs/access-request.md`](../access-request.md).
- **The questions are asked by the owner's account**, not by a customer or a
  second employee.
- The video is stills, so it does not show how long a reply takes.
- The one-time code visible in the screenshots was used in that same minute
  and cannot be used again.

A narrated version, recorded live, is still to do. The shot list and the
voice-over text are in [`../demo-video.md`](../demo-video.md).

## Rebuild it

Needs macOS (Swift with AppKit) and ffmpeg with `libx264`.

```bash
cd docs/demo/source
python3 build.py
```

[`source/frames.swift`](source/frames.swift) draws the eleven frames from the
screenshots in [`source/shots/`](source/shots); [`source/build.py`](source/build.py)
joins them with a half-second fade.
