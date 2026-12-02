# Control plane

A small proxy that sits between Hermes and your model provider. Hermes talks
to it exactly as it would talk to any OpenAI-compatible API; the proxy adds
the things a company needs before it lets several teams share one model
account.

```
Hermes profile "support" ─┐
                          ├─▶ control plane ─▶ model provider
Hermes profile "sales" ───┘     │
                                ├─ per-department key and monthly budget
                                ├─ emails and credentials removed from prompts
                                ├─ one audit line per call (no content)
                                └─ Prometheus metrics
```

> **Status: run locally against a real provider and a real Hermes profile;
> deployed once with placeholder keys only.** 22 automated tests pass with no API key and no network.
> On 2026-12-02 the built binary was put between a Hermes v0.23.5 profile
> and a real provider (DashScope, `qwen-plus`) for 16 calls; see
> [What was tested for real](#what-was-tested-for-real). The Docker image was
> built and its wiring checked in the Compose stack with dummy keys. The
> dashboard has not been loaded into Grafana, and the proxy has not run for
> longer than a few minutes or under concurrent load.

## What it does

| | |
|---|---|
| **OpenAI-compatible** | `POST /v1/chat/completions`, with and without streaming, and `GET /v1/models`. Streams are relayed chunk by chunk, unchanged |
| **A key per department** | Each team's Hermes profile has its own key. The proxy swaps it for the real provider key, so no team holds the provider key and it can be rotated in one place |
| **Monthly budgets** | Spend is tracked per department per calendar month (UTC) and kept on disk. When a department reaches its limit, further calls are refused with a clear message, before anything is sent to the provider. Other departments are unaffected |
| **Redaction** | Email addresses and common credential formats (API keys, Slack and GitHub tokens, AWS key ids, JWTs, private keys, pasted `Bearer` headers) are replaced with `[REDACTED_…]` in prompts before they leave. Your own patterns can be added. Can be switched off |
| **Audit log** | One JSON line per call: time, department, model, token counts, estimated cost, month-to-date spend, what was redacted, how long it took. **No prompt or reply text** unless you turn that on |
| **Metrics** | Prometheus text format at `/metrics`, and a Grafana dashboard in [`grafana-dashboard.json`](grafana-dashboard.json) |
| **No dependencies** | Go standard library only. One static binary |

## Quick start

Requires Go 1.22 or newer.

```bash
cd control-plane
go test ./...
go build -o control-plane .
cp config.example.json config.json
mkdir -p data
```

Edit `config.json`: the provider's base URL, the departments and their
budgets, and the price of each model you use. Keys are **not** written in
the file; it names the environment variables that hold them.

Generate a key for each department:

```bash
openssl rand -hex 24
```

Start it with the keys in the environment:

```bash
export OPENROUTER_API_KEY=...        # the real provider key
export HBK_KEY_SUPPORT=...           # generated above
export HBK_KEY_SALES=...
./control-plane -config config.json
```

`./control-plane -config config.json -check` validates the file and exits.

Try it:

```bash
curl -s http://127.0.0.1:8787/v1/chat/completions \
  -H "Authorization: Bearer $HBK_KEY_SUPPORT" -H "Content-Type: application/json" \
  -d '{"model":"<provider/model>","messages":[{"role":"user","content":"Say hi"}]}'
tail -1 data/audit.jsonl
curl -s http://127.0.0.1:8787/metrics | grep hbk_month
```

## Point Hermes at it

In the profile's `config.yaml`, declare the proxy as a provider and select
it. This follows the "custom provider" section of the
[Hermes configuration docs](https://hermes-agent.nousresearch.com/docs/user-guide/configuration):

```yaml
providers:
  control-plane:
    api: http://127.0.0.1:8787/v1
    key_env: HBK_DEPARTMENT_KEY
    default_model: <provider/model>

model:
  provider: control-plane
  default: <provider/model>
```

Put that department's key in the profile's `.env`, and remove the real
provider key from it. The profile no longer needs one:

```
HBK_DEPARTMENT_KEY=<the key generated for this department>
```

Then `hermes -p <profile> gateway restart`.

With the Docker deployment in [`../deploy`](../deploy), the proxy is an
optional Compose profile: see
[step 13 of the deployment guide](../deploy/README.md#13-control-plane-optional).
There it runs on the internal network, reaches the provider only through
the egress allowlist, and Hermes addresses it as
`http://control-plane:8787/v1`.

## What was tested for real

2026-12-02, on a Mac, the built binary in front of DashScope with `qwen-plus`,
and the kit's `docs-qa` profile pointed at it with the configuration above.
16 calls, 15 of them streaming.

| Check | Result |
|-------|--------|
| A plain request and a streaming request with `curl` | Both answered; the stream arrived complete, ending in `[DONE]` |
| Redaction, end to end | Asked the model to repeat a sentence containing an email address; it repeated `[REDACTED_EMAIL]`, so the address never reached it |
| Hermes through the proxy | The assistant loaded its skill, read documents with tool calls and answered correctly with a `Source:` line. Tool calling and streaming work unchanged |
| Token usage on streams | Reported by the provider on all 15 streams; nothing had to be estimated |
| Audit log | One line per call with tokens and cost; no question or answer text in the file |
| Budget refusal as seen in Hermes | Hermes showed the proxy's message word for word ("Department "eval" has used its monthly budget of $0.04…"), marked it not retryable and did not retry. One refused call, nothing sent to the provider |
| The profile's own provider key | Not used: the profile was configured with the department key only |

One real problem found and fixed: **redaction also applies to the documents
the assistant reads**, because tool results travel in the same request. The
sample return policy says "email returns@…", and through the proxy the
assistant answered "email [REDACTED_EMAIL]". `redaction.email_allow_domains`
was added for this; with the company's own domain listed, the support
address came through and a customer's address in the same question was still
masked.

The price used for `qwen-plus` in that run was a placeholder, so the dollar
figures were not checked against a real invoice.

## Configuration

| Field | Meaning |
|-------|---------|
| `listen` | Address to listen on. Default `127.0.0.1:8787`. Keep it off public interfaces: `/metrics` has no authentication |
| `upstream.base_url` | The provider's OpenAI-compatible API, including `/v1` |
| `upstream.api_key_env` | Environment variable holding the provider key |
| `departments[].name` | Lowercase name used in logs and metrics |
| `departments[].key_env` | Environment variable holding that department's key (at least 16 characters, unique, and not the provider key) |
| `departments[].monthly_budget_usd` | Limit per calendar month. `0` means no limit |
| `pricing.models` | Dollars per million input and output tokens, per model |
| `pricing.default` | Price used for any model not listed. Required, and must be positive, so an unlisted model is never free. Set it at least as high as your most expensive model |
| `redaction.enabled`, `.emails`, `.secrets` | Switches |
| `redaction.email_allow_domains` | Domains whose addresses are **not** masked, subdomains included. Put your own domain here: the documents the assistant reads pass through the proxy too, and without this it answers "email [REDACTED_EMAIL]" instead of your support address |
| `redaction.custom` | Your own patterns: `{"employee_id": "\\bEMP-\\d{6}\\b"}` becomes `[REDACTED_EMPLOYEE_ID]` |
| `audit.path` | Audit log file (JSON lines, mode 600) |
| `audit.log_content` | Also write the request messages, after redaction. Off by default |
| `state_file` | Where month-to-date spend is kept (mode 600) |
| `max_request_bytes` | Largest request body accepted. Default 10 MiB |

Unknown fields are rejected, so a misspelled option fails at startup rather
than being silently ignored.

## What a budget refusal looks like

HTTP 429, in the error shape OpenAI clients already handle:

```json
{"error": {"message": "Department \"sales\" has used its monthly budget of $20. Requests resume on the 1st of next month (UTC), or when an administrator raises the limit.",
           "type": "insufficient_quota", "code": "budget_exceeded", "param": null}}
```

To raise a limit, change `monthly_budget_usd` and restart. To reset spend
by hand, stop the proxy and edit `state_file`.

## An audit line

```json
{"ts":"2026-12-02T10:00:00Z","request_id":"hbk-3f9c2a1b7d4e5f60","department":"support",
 "model":"example/model-name","stream":true,"status":200,"outcome":"ok",
 "prompt_tokens":7058,"completion_tokens":212,"cost_usd":0.024354,
 "usage_estimated":false,"price_known":true,"month_spent_usd":3.18,"month_budget_usd":50,
 "redactions":{"email":1},"duration_ms":2610}
```

`outcome` is `ok`, `budget_exceeded`, `upstream_error` or `bad_request`.

## Limits you should know

- **Cost is an estimate.** It is token counts multiplied by the prices you
  entered. It does not know about provider discounts, cache pricing or
  minimum charges. Reconcile against the provider's invoice.
- **A budget can be exceeded by the calls already in flight.** The check
  runs before each call; a call that starts just under the limit completes
  and is counted afterwards. With many parallel calls the overshoot can be
  several calls' worth.
- **If the provider reports no token usage**, the proxy estimates at about
  four characters per token and marks the audit line `usage_estimated`. For
  streams it asks the provider to include usage; some providers ignore that.
- **Redaction is pattern matching.** It catches the formats listed above. It
  does not understand names, addresses, phone numbers or free-form secrets,
  and it does not look at what the model sends back.
- **Only chat completions.** Embeddings, images, audio and the Responses API
  are not proxied.
- **One process, one file.** Spend is kept in a local file. Do not run two
  copies against the same file.
- **`/metrics` and `/healthz` are unauthenticated.** Bind to localhost or a
  private network.

## Metrics

| Metric | Labels |
|--------|--------|
| `hbk_requests_total` | `department`, `model`, `outcome` |
| `hbk_tokens_total` | `department`, `model`, `kind` (`prompt` / `completion`) |
| `hbk_cost_usd_total` | `department`, `model` |
| `hbk_month_spend_usd`, `hbk_month_budget_usd` | `department` |
| `hbk_budget_rejections_total` | `department` |
| `hbk_redactions_total` | `department`, `kind` |
| `hbk_upstream_seconds_sum`, `hbk_upstream_seconds_count` | `department` |

Only models that have a price in the config get their own `model` label;
anything else is counted as `other`, so a caller cannot create unlimited
series by inventing model names.

To use the dashboard, add a scrape job for the proxy to Prometheus and import
`grafana-dashboard.json` into Grafana.

## Docker

```bash
docker build -t hbk-control-plane .
docker run -d --name control-plane \
  -p 127.0.0.1:8787:8787 \
  -v "$PWD/config.json:/config/config.json:ro" -v "$PWD/data:/data" \
  -e OPENROUTER_API_KEY -e HBK_KEY_SUPPORT -e HBK_KEY_SALES \
  hbk-control-plane
```

In the container set `"listen": "0.0.0.0:8787"` and use paths under `/data`
for `audit.path` and `state_file`. The image is built from scratch: it holds the binary, CA certificates and
nothing else, has no shell, and runs as uid 65532. A bind-mounted `data`
folder must be writable by that uid; a named volume is set up correctly by
the image. The build runs the tests first.

The image was built and started once, inside the Compose stack in
[`../deploy`](../deploy/README.md#13-control-plane-optional), with
placeholder keys: 9.3 MB, about 5 MB of memory. The standalone `docker run`
command above has not been tried.

## Tests

```bash
go test -race -cover ./...
```

22 tests, about 85% statement coverage. The integration tests start the proxy
and a fake provider in-process and check, among other things, that:

- the provider key replaces the department key and never reaches the client;
- an unknown or missing key is refused before anything is sent upstream;
- a department over budget is refused, the refusal never reaches the
  provider, and another department keeps working;
- spend survives a restart and resets when the month changes;
- emails and credentials are gone from what the provider receives;
- a stream arrives intact and its token usage is recorded;
- a provider error is passed through and not charged;
- the audit log contains no prompt text by default.
