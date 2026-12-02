# Deploying on your own server

A step-by-step setup for one small Linux server (2 GB RAM is the target). At
the end you have the assistant running in Docker, answering in Slack, with no
inbound ports open and no way to reach the internet except through an
allowlist.

> **Status: not yet verified.** These files follow the official Hermes
> documentation for Docker, network egress isolation, Managed Scope, secrets
> and gateway monitoring (Hermes v0.23.5). They pass syntax checks, but the
> stack has **not yet been started on a real server**. Memory figures below
> are the limits that are configured, not measurements. This note will be
> replaced with the test results once a deployment has been run.

## What you get

| Layer | What it does | File |
|-------|--------------|------|
| Container | Hermes runs as a non-root user under a supervisor that restarts it on a crash | `docker-compose.yml` |
| No direct internet | Hermes sits on an internal-only Docker network | `docker-compose.yml` |
| Egress allowlist | A proxy lets HTTPS through to the listed hosts only | `config/squid-allowlist.conf` |
| No inbound ports | Slack uses Socket Mode, an outbound connection. Nothing is published for Hermes | `docker-compose.yml` |
| Pinned policy | Approval rules, secret redaction and the tool list are fixed by the administrator and mounted read-only | `managed/config.yaml` |
| One assistant per department | Separate profile, Slack app, documents, people and logs for each | `add-department.sh` |
| Secrets | A `.env` readable only by the service user, or Bitwarden Secrets Manager | [Secrets](#7-secrets) |
| Monitoring (optional) | Up/down, platform health and memory pressure in Grafana | `monitoring/` |

```
                        your server
 ┌──────────────────────────────────────────────────────────────┐
 │  network "internal" (no route to the internet)               │
 │   ┌─────────┐        ┌──────────────┐                        │
 │   │ hermes  │───────▶│ egress-proxy │──┐                     │
 │   └─────────┘        └──────────────┘  │                     │
 │        │ health metrics (optional)     │ network "egress"    │
 │        ▼                               ▼                     │
 │   collector ▶ prometheus ▶ grafana   allowlisted hosts only: │
 │                            127.0.0.1  Slack, your model      │
 │                            :3000      provider, GitHub       │
 └──────────────────────────────────────────────────────────────┘
   inbound from the internet: SSH only
```

## Before you start

- A server with 2 GB RAM, 1–2 vCPUs and 20 GB disk, running Ubuntu 24.04 (or
  another recent Linux). Check the price with your provider first.
- SSH access. Use a real SSH client, not the provider's browser console: those
  consoles can corrupt pasted characters such as `:` and `@`.
- A model provider API key, and a Slack workspace where you can create an app.

Commands below are run on the server unless a step says otherwise.

## 1. Lock down the server

Only SSH needs to be reachable from outside.

```bash
sudo apt update && sudo apt -y upgrade
sudo apt -y install ufw
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow OpenSSH
sudo ufw enable
sudo ufw status
```

Docker publishes ports by writing its own firewall rules, which `ufw` does not
filter. This setup publishes exactly one port, Grafana, and binds it to
`127.0.0.1`, so it is not reachable from outside either way.

Recommended: turn off SSH password logins (`PasswordAuthentication no` in
`/etc/ssh/sshd_config`) once your key works.

## 2. Install Docker

Follow Docker's own instructions for your distribution
(<https://docs.docker.com/engine/install/>), then let your user run it:

```bash
sudo usermod -aG docker "$USER"
```

Log out and back in, and check:

```bash
docker compose version
```

## 3. Get the files

```bash
git clone https://github.com/samuelchen-ai/hermes-business-kit.git
cd hermes-business-kit/deploy
mkdir -p data secrets
cp compose.env.example .env
```

Set the user ids in `.env` to your own (`id -u` and `id -g` print them):

```bash
sed -i "s/^HERMES_UID=.*/HERMES_UID=$(id -u)/; s/^HERMES_GID=.*/HERMES_GID=$(id -g)/" .env
```

`.env` here holds no secrets, only the image tag, user ids and limits. For a
production pin, replace `HERMES_IMAGE_TAG=latest` with a version tag.

## 4. Choose what the assistant may reach

Open `config/squid-allowlist.conf`. It allows Slack, one model provider and
GitHub. Keep the block for your provider and delete the others.

Then look at `managed/config.yaml`. It pins, for every profile on the server:

- approvals are always manual, and unattended runs cannot approve themselves;
- secrets are redacted from output and logs;
- in Slack the assistant has four tools (`file`, `skills`, `clarify`, `todo`)
  and no terminal, code execution, web or browser.

This folder is mounted read-only into the container. To change policy you
edit the file on the server and restart; it cannot be changed from a chat.

## 5. Start it

```bash
docker compose up -d
docker compose ps
docker compose logs --tail 30 hermes
```

Both `hermes` and `hermes-egress-proxy` should be `running`.

## 6. Add an assistant

Each department gets its own profile. For a single assistant, run this once:

```bash
./add-department.sh support
```

It installs the kit as a profile called `support`, creates
`data/profiles/support/local/docs/` for that department's documents, and
prints what is left to do. For a second team, run it again with another name
(`./add-department.sh sales`) and give that profile its **own** Slack app:
one bot token can only be used by one profile.

What stays separate per profile: Slack tokens and model key, the list of
allowed people, the documents folder, conversation history, logs, and the
access-request policy and audit log. What is shared: the server, the gateway
process, and the pinned policy from step 4.

## 7. Secrets

Pick one.

### Option A — a private `.env` per profile

Create the Slack app first ([`docs/slack-setup.md`](../docs/slack-setup.md),
steps 1–4), then put the values in the profile's own file:

```bash
nano data/profiles/support/.env
```

```
SLACK_BOT_TOKEN=xoxb-...
SLACK_APP_TOKEN=xapp-...
SLACK_ALLOWED_USERS=U01ABC2DEF3
OPENROUTER_API_KEY=...
```

```bash
chmod 600 data/profiles/support/.env
```

Typing the values in an editor keeps them out of your shell history.

### Option B — Bitwarden Secrets Manager

Keys live in Bitwarden; the server holds one access token. Rotating a key is
then one change in Bitwarden, picked up at the next restart.

1. In Bitwarden Secrets Manager, create a project, add the secrets with the
   variable names above as their names, create a machine account with read
   access to the project, and generate an access token.
2. Uncomment the Bitwarden lines in `config/squid-allowlist.conf` and run
   `docker compose restart egress-proxy`.
3. Run the wizard inside the container; it asks for the token with hidden
   input:

   ```bash
   docker compose exec hermes hermes -p support secrets bitwarden setup
   docker compose exec hermes hermes -p support secrets bitwarden status
   ```

To share one Bitwarden project across departments, name the secrets with the
profile as a suffix (`SLACK_BOT_TOKEN_SUPPORT`, `SLACK_BOT_TOKEN_SALES`).
Hermes maps them to the plain name for the matching profile.

1Password works the same way through `hermes secrets onepassword`; see the
[Hermes secrets documentation](https://hermes-agent.nousresearch.com/docs/user-guide/secrets).

## 8. Choose the model and connect Slack

```bash
docker compose exec hermes hermes -p support config set model.provider openrouter
docker compose exec hermes hermes -p support config set model.default <provider/model>
docker compose exec hermes hermes -p support gateway restart
docker compose logs --tail 20 hermes
```

The model needs a context window of at least 64K tokens and reliable tool
calling. A working start shows `✓ slack connected (profile: support)`.

Then follow steps 6 and 8 of [`docs/slack-setup.md`](../docs/slack-setup.md):
restrict the assistant to its channels, invite it, and ask it a question.
Where that guide says `hermes -p hermes-business-kit …`, use
`docker compose exec hermes hermes -p support …` here.

## 9. Check the isolation

Run these after any change to the network or the allowlist.

```bash
# 1. No direct internet from Hermes. Expected: "OK: blocked"
docker compose exec hermes sh -c \
  'curl -s --noproxy "*" --max-time 5 https://example.com >/dev/null && echo "FAIL: direct egress works" || echo "OK: blocked"'

# 2. A host that is not on the allowlist is refused by the proxy. Expected: "OK: denied"
docker compose exec hermes sh -c \
  'curl -s --max-time 5 https://example.com >/dev/null && echo "FAIL: not denied" || echo "OK: denied"'

# 3. An allowlisted host works through the proxy. Expected: "OK: allowed"
docker compose exec hermes sh -c \
  'curl -s -o /dev/null --max-time 10 https://slack.com/api/api.test && echo "OK: allowed" || echo "FAIL"'

# 4. Policy is pinned. Expected: a refusal naming /etc/hermes/config.yaml
docker compose exec hermes hermes -p support config set approvals.mode auto

# 5. Nothing is listening for the outside world. Expected: only sshd, and 127.0.0.1:3000 if monitoring is on
sudo ss -tlnp
```

The proxy log shows every allowed and denied request:

```bash
docker compose logs --tail 50 egress-proxy
```

Limits to know about:

- The allowlist filters by host name. It does not inspect what is sent to an
  allowed host.
- Containers on the internal network can still resolve DNS names.
- The assistant in this kit has no terminal, so it cannot run `curl` itself.
  The network layer is a second barrier in case that ever changes.

## 10. Monitoring (optional)

Adds an OpenTelemetry Collector, Prometheus and Grafana. Budget roughly
another 500 MB of RAM for the three; on a 2 GB server watch `docker stats`
after turning it on.

```bash
openssl rand -base64 24 > secrets/grafana_admin_password.txt
chmod 600 secrets/grafana_admin_password.txt
docker compose --profile monitoring up -d
```

Grafana listens on the server's `127.0.0.1` only. From your own computer:

```bash
ssh -L 3000:127.0.0.1:3000 <user>@<server>
```

Then open <http://localhost:3000>, sign in as `admin` with the password from
`secrets/grafana_admin_password.txt`, and open **Dashboards → Hermes →
Hermes gateway health**.

What is exported is health only: gateway up or down, whether each chat
platform is connected, active work counts, memory pressure and how the
previous process ended. No prompts, messages, tool arguments or user names
leave the gateway. `monitoring/alerts.yml` holds matching alert rules; they
are evaluated but not delivered anywhere until you add Alertmanager or
Grafana alerting.

To run without monitoring, do nothing: the gateway carries on when the
collector is absent.

## 11. Updating

```bash
cd hermes-business-kit && git pull          # these deployment files
cd deploy
docker compose pull                         # new Hermes image
docker compose up -d
docker compose exec hermes hermes profile update support --yes   # the kit itself
```

Hermes migrates its config on start and writes timestamped backups next to
`config.yaml` and `.env` first. A profile update keeps that profile's `.env`,
`config.yaml` and everything under `local/` (documents, access-request policy
and audit log).

## 12. Backups

Everything worth keeping is under `deploy/data/`. Stop the stack so the
session database is not being written, then archive it:

```bash
docker compose stop hermes
sudo tar czf ~/hermes-backup-$(date +%F).tar.gz data managed config .env
docker compose start hermes
```

The archive contains your secrets. Store it encrypted.

## Memory budget

Configured limits, not measurements:

| Container | Limit |
|-----------|-------|
| `hermes` | 1200 MB |
| `egress-proxy` | 192 MB |
| `otel-collector` (optional) | 160 MB |
| `prometheus` (optional) | 256 MB |
| `grafana` (optional) | 256 MB |

Measured usage will be added here after the first real deployment.

## Troubleshooting

| Symptom | Likely cause |
|---------|--------------|
| `hermes` keeps restarting | `docker compose logs hermes`; often wrong `HERMES_UID`/`HERMES_GID`, so it cannot write `data/` |
| "Permission denied" under `data/` | `sudo chown -R $(id -u):$(id -g) data` |
| Slack never connects | `.slack.com` missing from the allowlist, or a token is wrong |
| Model calls fail with a connection error | Your provider's host is not in the allowlist. The proxy log shows the denied host |
| `profile install` fails | GitHub lines commented out in the allowlist |
| Grafana shows "no data" | Monitoring containers not started, or the gateway was not restarted after they came up |
