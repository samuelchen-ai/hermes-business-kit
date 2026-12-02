# Deploying on your own server

A step-by-step setup for one small Linux server (2 GB RAM is the target). At
the end you have the assistant running in Docker, answering in Slack, with no
inbound ports open and no way to reach the internet except through an
allowlist.

> **Status: run once on a real server, with differences.** On 2026-12-02 the
> stack was started on an existing Ubuntu 22.04 cloud server (2 vCPU, 3.6 GB
> RAM) that was already running other services, located in mainland China.
> Containers, the egress allowlist, Managed Scope, the per-department
> profile, Slack through the proxy and the monitoring stack all worked; three
> mistakes in these files were found and fixed. See
> [What was tested](#what-was-tested).
>
> **Not verified:** a clean 2 GB server, the firewall step, installing the
> kit from GitHub inside the container, Bitwarden, the update and backup
> steps, and running for more than an hour.

## What you get

| Layer | What it does | File |
|-------|--------------|------|
| Container | Hermes runs as a non-root user under a supervisor that restarts it on a crash | `docker-compose.yml` |
| No direct internet | Hermes sits on an internal-only Docker network | `docker-compose.yml` |
| Egress allowlist | A proxy lets HTTPS through to the listed hosts only | `config/squid-allowlist.conf` |
| No inbound ports | Slack uses Socket Mode, an outbound connection. Nothing is published for Hermes | `docker-compose.yml` |
| Pinned policy | Approval rules, secret redaction and the tool list are fixed by the administrator and mounted read-only | `managed/config.yaml` |
| One assistant per department | Separate profile, Slack app, documents, people and logs for each | `add-department.sh` |
| Budgets, redaction, audit (optional) | A proxy in front of the model provider; departments never hold the provider key | [Control plane](#13-control-plane-optional) |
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
chmod 700 secrets
openssl rand -base64 24 | tr -d '\n' > secrets/grafana_admin_password.txt
chmod 644 secrets/grafana_admin_password.txt
docker compose --profile monitoring up -d
```

The file has to be readable by Grafana, which runs as its own user inside
the container; the `700` on the folder is what keeps other users on the
server out. If Grafana cannot read the file it starts anyway with the
default password `admin`, so check that the login below works with **your**
password and not with `admin`.

Then uncomment the `monitoring:` block at the bottom of
`managed/config.yaml` and restart Hermes so it starts exporting:

```bash
docker compose restart hermes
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

## 13. Control plane (optional)

The [control plane](../control-plane) is a small proxy between Hermes and
the model provider. It gives each department its own key and monthly budget,
masks emails and credentials before a prompt leaves, and writes an audit
line per model call. With it, the Hermes profiles no longer hold the real
provider key at all.

> **Wiring verified with placeholder keys; not yet used for real traffic in
> this stack.** On 2026-12-02 the image was built and the profile started on
> the same test server as the rest of this guide, with dummy keys:
>
> | Check | Result |
> |-------|--------|
> | Image build | Succeeded; the proxy's tests ran and passed inside the build. Image size 9.3 MB |
> | Hermes container to `http://control-plane:8787` | Reachable (`/healthz` answered) |
> | Request with no department key | 401 from the proxy |
> | Request with a department key | Forwarded; the **provider's own** "incorrect API key" error came back, so the route proxy → egress allowlist → provider works |
> | Direct internet from the control-plane container | Blocked |
> | Container user, published ports, config mount | uid 65532, none, read-only |
> | Audit log in the volume | Written, owned by the runtime user, mode 600 |
> | Memory | 5 MB |
>
> Not done here: a successful model call, a budget refusal, a Hermes profile
> answering through it, or the Grafana dashboard. Those were checked on one
> machine without Docker; see the [control plane README](../control-plane/README.md#what-was-tested-for-real).

1. Create the configuration and the keys:

   ```bash
   cp control-plane/config.example.json control-plane/config.json
   cp control-plane/control-plane.env.example secrets/control-plane.env
   chmod 600 secrets/control-plane.env
   openssl rand -hex 24      # run once per department, paste into the env file
   nano secrets/control-plane.env
   nano control-plane/config.json
   ```

   In `config.json` set the provider's `base_url`, the departments and
   budgets, the price of each model you use, and your own domain under
   `redaction.email_allow_domains` so the assistant can still quote your
   support address. The variable names in the env file must match
   `api_key_env` and `key_env` in the config.

2. Build and start it:

   ```bash
   docker compose --profile control-plane up -d --build
   docker compose logs --tail 5 control-plane
   ```

   The build runs the proxy's tests first and fails if they fail.

3. Point each profile at it. In `data/profiles/<name>/config.yaml`:

   ```yaml
   providers:
     control-plane:
       api: http://control-plane:8787/v1
       key_env: HBK_DEPARTMENT_KEY
       default_model: <provider/model>

   model:
     provider: control-plane
     default: <provider/model>
   ```

   In `data/profiles/<name>/.env`, add that department's key and **delete
   the real provider key**:

   ```
   HBK_DEPARTMENT_KEY=<the key generated for this department>
   ```

   Then `docker compose exec hermes hermes -p <name> gateway restart`.

4. Check it:

   ```bash
   docker compose exec hermes curl -s --noproxy "*" http://control-plane:8787/healthz
   docker compose exec hermes curl -s --noproxy "*" http://control-plane:8787/metrics | grep hbk_month
   docker run --rm -v hermes-business-kit_control-plane-data:/data alpine tail -3 /data/audit.jsonl
   ```

How it fits the isolation: the control plane sits on the internal network
like Hermes, with no direct route out. It reaches the provider through the
same egress proxy and allowlist, and it publishes no port. Hermes reaches it
by name; nothing outside the Docker network can. Its `/metrics` endpoint has
no authentication, which is acceptable only because of that.

With the monitoring profile also on, Prometheus scrapes it and Grafana gets a
second dashboard, "Hermes control plane: spend, budgets and redaction".

To change a budget, edit `control-plane/config.json` and run
`docker compose --profile control-plane restart control-plane`. Month-to-date
spend lives in the `control-plane-data` volume and survives restarts and
image rebuilds; `docker compose down -v` deletes it.

## Memory budget

Measured with `docker stats` on 2026-12-02, one profile connected to Slack.
Short readings from one session, not a long-run average.

| Container | Limit | Measured |
|-----------|-------|----------|
| `hermes` | 1200 MB | 324 MB idle; 409–437 MB with Slack connected and while answering |
| `egress-proxy` | 192 MB | 23–24 MB |
| `otel-collector` (optional) | 160 MB | 42–43 MB |
| `prometheus` (optional) | 256 MB | 26 MB (minutes of data; grows with retention) |
| `grafana` (optional) | 256 MB | 157 MB |

Totals: about **460 MB** for the assistant and the proxy, about **690 MB**
with monitoring on. That leaves room on a 2 GB server, but the test machine
had 3.6 GB, so "fits in 2 GB" is an inference from these numbers and not
something that was observed. Disk: the Hermes image is **4.7 GB**; with the
other images allow 7 GB.

## What was tested

One run on 2026-12-02, Hermes v0.23.5 image (`latest`), Docker 29.10,
Compose v5.8, `qwen-plus` through DashScope.

| Check | Result |
|-------|--------|
| `docker compose up -d` | Both containers running |
| Direct internet from Hermes | Blocked |
| Host not on the allowlist, through the proxy | Denied (403 in the proxy log) |
| Slack and the model provider, through the proxy | Allowed |
| Slack Socket Mode (a long-lived WebSocket) through the proxy | Connected and stayed up |
| Changing a pinned setting (`approvals.mode`) | Refused, naming `/etc/hermes/config.yaml`; the folder is read-only even for root in the container |
| Ports published for Hermes | None |
| `add-department.sh support` | Profile installed; terminal, web, browser and code execution disabled; `read-only` plugin enabled |
| Three questions in a Slack DM | All answered correctly with a `Source:` line (one answerable, one not in the documents, one English question from the Chinese file) |
| Monitoring stack | Collector receives metrics, Prometheus has `hermes_gateway_up` and the other series, Grafana shows the provisioned dashboard and loads the five alert rules |
| Grafana from outside the server | Not reachable (bound to 127.0.0.1) |
| Services already on the server | Unaffected |

The proxy also refused requests Hermes makes on its own that are not on the
list: the cloud metadata address `169.254.169.254` (where cloud credentials
are served), `models.dev` and the Hermes website. Nothing broke as a result.

Mistakes in these files that the run exposed, all fixed:

1. The monitoring export was pinned on in `managed/config.yaml`. Without the
   collector running, the gateway logged an export error every few seconds.
   It is now commented out and turned on only with the monitoring stack.
2. `monitoring/otel-collector.yaml` used an exporter option that current
   collector versions reject, so the collector restarted in a loop.
3. The Grafana password file was created with mode `600`. Grafana runs as a
   different user, could not read it, and **started with the default
   password `admin`**. The guide now sets permissions that work and tells
   you to check.

How the run differed from this guide:

- **Step 1 (firewall) was skipped**, because the server was already serving
  other things on other ports.
- **Images were pulled through a registry mirror**, because Docker Hub is not
  reachable from mainland China.
- **The kit was installed from a copy of the repository on the server**
  (`HBK_REPO=/opt/data/src/hermes-business-kit ./add-department.sh support`),
  because GitHub was not reachable either. The `github.com/…` install path
  inside the container is therefore untested.
- Secrets were entered with `hermes config set` over SSH, not by editing the
  `.env` file.

Things you will see that are harmless:

- `⚠ install out of sync (pnpm: not installed or outdated)` on every
  `hermes` command in the container. It comes from the image.
- `'skills.config.docs_qa.docs_path' is not a recognized config key` when
  `add-department.sh` sets the documents folder. The value is saved; whether
  the skill then reads documents from that folder was **not** checked in this
  run, which used the bundled sample documents.

## Troubleshooting

| Symptom | Likely cause |
|---------|--------------|
| `hermes` keeps restarting | `docker compose logs hermes`; often wrong `HERMES_UID`/`HERMES_GID`, so it cannot write `data/` |
| "Permission denied" under `data/` | `sudo chown -R $(id -u):$(id -g) data` |
| Slack never connects | `.slack.com` missing from the allowlist, or a token is wrong |
| Model calls fail with a connection error | Your provider's host is not in the allowlist. The proxy log shows the denied host |
| `profile install` fails | GitHub lines commented out in the allowlist |
| Grafana shows "no data" | Monitoring containers not started, or the gateway was not restarted after they came up |
