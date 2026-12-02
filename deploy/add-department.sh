#!/bin/sh
# Add one department as its own Hermes profile inside the running container.
#
#   ./add-department.sh support
#   ./add-department.sh sales
#
# Each department gets its own assistant: its own Slack app and tokens, its own
# documents folder, its own allowlist of people, its own sessions and logs.
# One gateway process serves all of them; nothing is shared between profiles
# except the server.
set -eu

NAME="${1:-}"
REPO="${HBK_REPO:-github.com/samuelchen-ai/hermes-business-kit}"

case "$NAME" in
  ""|*[!a-z0-9-]*) echo "usage: $0 <name>   (lowercase letters, digits, dashes)" >&2; exit 2 ;;
esac

cd "$(dirname "$0")"

echo "==> Installing the kit as profile '$NAME'"
docker compose exec hermes hermes profile install "$REPO" --name "$NAME" --yes

echo "==> Creating the documents folder"
mkdir -p "data/profiles/$NAME/local/docs"
docker compose exec hermes hermes -p "$NAME" config set skills.config.docs_qa.docs_path "/opt/data/profiles/$NAME/local/docs"

cat <<NEXT

Profile '$NAME' is installed. Still to do, by hand:

  1. Put this department's documents in   data/profiles/$NAME/local/docs/
  2. Create a Slack app for it (docs/slack-setup.md) - one app per department.
  3. Add its secrets to                   data/profiles/$NAME/.env
       SLACK_BOT_TOKEN=xoxb-...
       SLACK_APP_TOKEN=xapp-...
       SLACK_ALLOWED_USERS=U...,U...
       <your model provider key>
     then:  chmod 600 data/profiles/$NAME/.env
  4. Choose the model:
       docker compose exec hermes hermes -p $NAME config set model.provider <provider>
       docker compose exec hermes hermes -p $NAME config set model.default <model>
  5. Connect it:
       docker compose exec hermes hermes -p $NAME gateway restart
NEXT
