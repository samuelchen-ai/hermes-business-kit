# Slack setup

Connect the assistant to Slack so people can ask it questions in a DM or by
@mentioning it in a channel.

> **Status: partly verified** (2026-12-02, Hermes v0.23.5, macOS, a fresh
> free test workspace, `qwen-plus`).
>
> - Verified: creating the app from the reduced-scope manifest (9 bot scopes),
>   Socket Mode connection, replies in a 1:1 DM, and a reply to an @mention in
>   a channel after inviting the bot.
> - Not yet verified: `allowed_channels` blocking other channels, whether
>   `channel_skill_bindings` preloads the skill (the model still loaded it
>   itself), `unauthorized_dm_behavior` with a second user, private channels,
>   and `hermes gateway install` as a background service.
> - Answer quality over Slack: 4 of 6 test questions passed. See
>   [`examples/quick-check.md`](../examples/quick-check.md#slack-run).

## How it connects

Hermes uses Slack **Socket Mode**: the assistant opens an outbound WebSocket
to Slack. You do not need a public URL, an open inbound port, or a reverse
proxy. It works behind a firewall.

You will end up with two tokens and one allowlist:

| Value | Looks like | Where it comes from |
|-------|-----------|---------------------|
| Bot token | `xoxb-…` | Step 3, after installing the app |
| App-level token | `xapp-…` | Step 2, Socket Mode |
| Allowed users | `U01ABC2DEF3,…` | Step 4, Slack member IDs |

Treat both tokens like passwords. They go in the profile's `.env` file and
nowhere else — not in `config.yaml`, not in chat, not in git.

## Before you start

- The kit is installed (`hermes profile install … --alias`) and answers
  questions in the terminal: `hermes -p <profile> chat`.
- You are an admin of the Slack workspace, or can ask one to approve an app.
- For a first try, use a **test workspace**, not your company's live one.

The examples below use `hermes-business-kit` as the profile name. Replace it
if you installed under a different name.

## Step 1 — Create the Slack app

You have two options. Pick one.

### Option A — reduced-scope manifest (recommended for this kit)

This kit only needs to read messages addressed to it and reply with text. The
manifest in [`slack-app-manifest.example.json`](slack-app-manifest.example.json)
asks for 9 bot scopes instead of the 17 in Hermes' default manifest.

1. Open <https://api.slack.com/apps> → **Create New App** → **From an app
   manifest**.
2. Pick your workspace.
3. Paste the contents of `slack-app-manifest.example.json`, review, and click
   **Create**.

What the reduced manifest leaves out, and what you lose:

| Left out | Effect |
|----------|--------|
| `files:read`, `files:write` | The assistant cannot read uploaded files or send attachments. It answers from the documents folder on the server, so it does not need them. |
| `mpim:history`, `mpim:read`, `message.mpim` | It does not respond in group DMs. 1:1 DMs and channels work. |
| `reactions:read`, reaction events | Emoji reactions cannot trigger or approve anything. |
| `commands` and the slash commands | No `/model`, `/new`, etc. in Slack. Manage the assistant from the server instead. |
| `channels:read`, `groups:read` | It cannot list channels. It only sees channels it has been invited to. |

### Option B — Hermes' default manifest

If you want every Hermes feature in Slack (slash commands, file handling,
group DMs), generate the full manifest and paste that instead:

```bash
hermes -p hermes-business-kit slack manifest --agent-view --write
```

The command prints where it saved the file and what to do next.

## Step 2 — Create the app-level token (Socket Mode)

1. In the app's sidebar: **Settings → Socket Mode**. It should already be on
   (the manifest enables it).
2. **Settings → Basic Information → App-Level Tokens → Generate Token and
   Scopes**.
3. Name it `hermes-socket`, add the `connections:write` scope, click
   **Generate**.
4. Copy the token that starts with `xapp-`.

## Step 3 — Install the app and get the bot token

1. **Settings → Install App → Install to Workspace**.
2. Review the permissions and click **Allow**.
3. Copy the **Bot User OAuth Token** that starts with `xoxb-`.

If you change scopes or events later, Slack requires you to reinstall the
app before the change takes effect.

## Step 4 — Decide who may talk to the assistant

Hermes denies everyone by default. You list the people who are allowed, by
Slack **member ID** (not name):

1. In Slack, click a person's name → **View full profile** → **⋮** →
   **Copy member ID**. It looks like `U01ABC2DEF3`.
2. Collect the IDs of everyone who should be able to use the assistant. Start
   with just your own.

## Step 5 — Give the tokens to Hermes

Put the values in the profile's own `.env` file. Run these yourself, in your
own terminal, pasting each value when you type the command:

```bash
hermes -p hermes-business-kit config set SLACK_BOT_TOKEN xoxb-your-bot-token
```

```bash
hermes -p hermes-business-kit config set SLACK_APP_TOKEN xapp-your-app-token
```

```bash
hermes -p hermes-business-kit config set SLACK_ALLOWED_USERS U01ABC2DEF3
```

Several users are comma-separated: `U01ABC2DEF3,U04XYZ5GHI6`.

The file is `~/.hermes/profiles/hermes-business-kit/.env`. Check that only
you can read it:

```bash
chmod 600 ~/.hermes/profiles/hermes-business-kit/.env
```

## Step 6 — Recommended Slack settings

Add this block to the profile's `config.yaml`
(`~/.hermes/profiles/hermes-business-kit/config.yaml`). Replace the channel
IDs with your own (channel name → **View channel details** → bottom of the
**About** tab).

```yaml
slack:
  # Only answer in these channels. 1:1 DMs from allowed users always work.
  allowed_channels:
    - "C0123456789"          # #ask-the-docs

  # Always load docs-qa when a conversation starts in these channels, instead
  # of leaving it to the model to decide.
  channel_skill_bindings:
    - id: "C0123456789"
      skill: docs-qa

  # People not on the allowlist who DM the bot are ignored, not offered a
  # pairing code.
  unauthorized_dm_behavior: "ignore"
```

Why each setting is there:

- **`allowed_channels`** — the bot may get invited to many channels; it should
  only speak where you intend.
- **`channel_skill_bindings`** — in testing, the model sometimes searched
  before loading the `docs-qa` skill and then reported "not found". Binding
  the skill to the channel removes that decision from the model.
- **`unauthorized_dm_behavior: ignore`** — the default (`pair`) replies to
  strangers with a pairing code. For a company assistant, silence is safer.

The shipped `config.yaml` already limits Slack to the `file`, `skills`,
`clarify` and `todo` tools.

## Step 7 — Start the gateway

Hermes runs **one gateway per machine**, started from the default profile. It
serves every installed profile, each with its own tokens and allowlist, so you
do not start a gateway for this profile specifically. (On Hermes v0.23.5,
`hermes -p hermes-business-kit gateway run` refuses with "does not get a
gateway of its own".)

Run it in the foreground first, so you can see errors:

```bash
hermes gateway run -v
```

A working start prints these lines:

```
[Slack] Authenticated as @business_assistant in workspace <your workspace>
[Slack] Socket Mode connected (1 workspace(s))
✓ slack connected (profile: hermes-business-kit)
```

With the reduced manifest you will also see one warning that group DMs will
not work because `mpim:history` is missing. That is expected (see Step 1).

Once it works, stop it (Ctrl+C) and install it as a background service:

```bash
hermes gateway install
```

After changing this profile's Slack settings or tokens, reconnect just this
profile without touching the others:

```bash
hermes -p hermes-business-kit gateway restart
```

## Step 8 — Invite the bot and try it

The bot does not join channels by itself. In each channel where it should
answer:

```
/invite @Business Assistant
```

Then try both ways of asking:

- **DM:** open a direct message with the bot and ask
  `How long do I have to return a kettle?` — no @mention needed.
- **Channel:** `@Business Assistant do you ship to Canada?` — it replies in a
  thread. Follow-up replies in that thread do not need another @mention.

With the bundled sample documents you should get an answer ending in a
`Source:` line. Then ask something the documents do not cover
(`Do you offer bulk discounts?`) and check that it says so and suggests a
teammate.

## Troubleshooting

| Symptom | Likely cause |
|---------|--------------|
| No reply at all | Your member ID is not in `SLACK_ALLOWED_USERS`, or the gateway is not running |
| Works in DM, silent in channels | Bot not invited to the channel; channel not in `allowed_channels`; or you did not @mention it |
| "Sending messages to this app has been turned off" | **App Home → Messages Tab** is off |
| `invalid_auth` / `not_authed` in the gateway log | A token is wrong or was regenerated; set it again |
| `missing_scope` in the gateway log | A feature needs a scope the reduced manifest leaves out; add it in **OAuth & Permissions** and reinstall the app |
| Says "not found" for something the documents answer | `docs-qa` was not loaded; add the channel to `channel_skill_bindings` and start a new conversation |

## Security checklist

- [ ] Tokens are only in the profile's `.env`, with permissions `600`.
- [ ] `SLACK_ALLOWED_USERS` lists specific people. `GATEWAY_ALLOW_ALL_USERS`
      is not set.
- [ ] `allowed_channels` lists the channels the bot is meant for.
- [ ] The Slack app has only the scopes it needs (Option A).
- [ ] No inbound port was opened for this — Socket Mode is outbound only.
- [ ] You know how to revoke: **Slack app settings → Install App → Revoke
      Tokens**, or delete the app.
