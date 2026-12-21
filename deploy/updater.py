"""The deploy container's control bot: four commands from his Telegram, and nothing else.

The runtime container answers on his channels. This one answers on Telegram alone, because it has
to keep working when the runtime is the thing that is broken - that is the whole reason it sits
outside the runtime and sees only docker and the repo. Every command runs one of the scripts beside
this file, one at a time (a deploy holds the lockfile, so a second command waits for the first).

The allowlist is his Telegram user id (`HERMES_DEPLOY_ADMIN_IDS`). With it empty nothing starts:
a control bot that answers anyone is a remote shell on his Mac.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

log = logging.getLogger("hermes-deploy")

HERE = Path(__file__).resolve().parent


def repo_dir() -> Path:
    """The repo the deploy scripts run from: ``HERMES_REPO_DIR`` when the container sets it.

    Resolved on every call, not at import: the environment belongs to the container, and a value
    captured at import is the launch environment's value for the life of the process.
    """
    raw = os.environ.get("HERMES_REPO_DIR")  # health: allow HX002 -- the updater runs outside the app and its whole interface is the container env it is started with; it deliberately never imports the app's config loader
    return Path(raw) if raw else HERE.parent

# What each command runs, relative to the repo. `bash` so a lost exec bit cannot disable a deploy.
COMMANDS: dict[str, list[str]] = {
    "updatedev": ["deploy/deploy.sh", "--latest", "--reason", "telegram /updatedev"],
    "update": ["deploy/update.sh", "--reason", "telegram /update"],
    "rollback": ["deploy/rollback.sh"],
    "status": ["deploy/deploy.sh", "status"],
}
REPLY_LIMIT = 3900


def parse_command(text: str) -> str | None:
    """The command a message asks for, or None.

    `/update@hermes_deploy_bot` and `/Update` both name `update`; anything else is not a command.
    """
    words = text.strip().split()
    if not words or not words[0].startswith("/"):
        return None
    name = words[0][1:].split("@", 1)[0].lower()
    return name if name in COMMANDS else None


def admin_ids(raw: str) -> frozenset[int]:
    """The allowlist, from a comma- or space-separated list. Unparseable entries are dropped."""
    ids = set()
    for part in raw.replace(",", " ").split():
        try:
            ids.add(int(part))
        except ValueError:
            log.warning(
                "ignoring a non-numeric id in HERMES_DEPLOY_ADMIN_IDS: %r", part
            )
    return frozenset(ids)


def allowed(user_id: object, allow: frozenset[int]) -> bool:
    """Whether this sender may run a deploy. No allowlist means nobody."""
    try:
        return int(user_id) in allow  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False


def chunks(text: str, limit: int = REPLY_LIMIT) -> list[str]:
    """Split a reply to the platform's message limit without cutting a line when it can avoid it."""
    if len(text) <= limit:
        return [text]
    out, rest = [], text
    while len(rest) > limit:
        cut = rest.rfind("\n", 0, limit)
        cut = cut if cut > limit // 2 else limit
        out.append(rest[:cut])
        rest = rest[cut:].lstrip("\n")
    out.append(rest)
    return out


class Telegram:
    """The two Bot API calls this needs. `HERMES_TELEGRAM_API` points it at a fake in tests."""

    def __init__(self, token: str, base: str | None = None) -> None:
        self.token = token
        self.base = (
            base
            or os.environ.get("HERMES_TELEGRAM_API")  # health: allow HX002 -- the updater runs outside the app and its whole interface is the container env it is started with; it deliberately never imports the app's config loader
            or "https://api.telegram.org"
        )

    def call(self, method: str, payload: dict, timeout: int = 30) -> dict:
        request = urllib.request.Request(
            f"{self.base}/bot{self.token}/{method}",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            return json.load(reply)

    def get_updates(self, offset: int, wait: int = 25) -> dict:
        return self.call(
            "getUpdates",
            {"offset": offset, "timeout": wait, "allowed_updates": ["message"]},
            timeout=wait + 15,
        )

    def send(self, chat_id: object, text: str) -> None:
        for part in chunks(text):
            self.call(
                "sendMessage",
                {"chat_id": chat_id, "text": part, "disable_web_page_preview": True},
            )


def run_command(
    name: str, repo: Path | None = None, timeout: int | None = None
) -> tuple[int, str]:
    """Run one deploy script and return (exit code, combined output)."""
    repo = repo or repo_dir()
    limit = timeout or int(
        os.environ.get("HERMES_DEPLOY_TIMEOUT", "1800")  # health: allow HX002 -- the updater runs outside the app and its whole interface is the container env it is started with; it deliberately never imports the app's config loader
    )
    try:
        done = subprocess.run(
            ["bash", *COMMANDS[name]],
            cwd=repo,
            capture_output=True,
            text=True,
            timeout=limit,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return 124, f"/{name} did not finish within {limit}s"
    return done.returncode, (done.stdout + done.stderr).strip()


def handle(
    message: dict, telegram: Telegram, allow: frozenset[int], runner=run_command
) -> bool:
    """Answer one Telegram message. Returns whether a command ran green."""
    sender = message.get("from") or {}
    chat_id = (message.get("chat") or {}).get("id")
    if not allowed(sender.get("id"), allow):
        log.warning(
            "refused a message from user %s (chat %s)", sender.get("id"), chat_id
        )
        return False
    name = parse_command(message.get("text") or "")
    if name is None:
        telegram.send(chat_id, "commands: " + " ".join("/" + c for c in COMMANDS))
        return True
    log.info("running /%s for %s", name, sender.get("id"))
    telegram.send(chat_id, f"running /{name}")
    code, output = runner(name)
    telegram.send(chat_id, f"/{name} exited {code}\n{output or '(no output)'}")
    return code == 0


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    token = os.environ.get(  # health: allow PS-P06 -- the updater runs outside the app and its whole interface is the container env it is started with; it deliberately never imports the app's config loader
        "TELEGRAM_CONTROL_TOKEN", ""
    ).strip()
    allow = admin_ids(
        os.environ.get("HERMES_DEPLOY_ADMIN_IDS", "")  # health: allow HX002 -- the updater runs outside the app and its whole interface is the container env it is started with; it deliberately never imports the app's config loader
    )
    if not token:
        log.error("TELEGRAM_CONTROL_TOKEN is not set; refusing to start")
        return 2
    if not allow:
        log.error(
            "HERMES_DEPLOY_ADMIN_IDS is empty; refusing to start (anyone could deploy)"
        )
        return 2
    telegram = Telegram(token)
    offset = 0
    while True:
        try:
            reply = telegram.get_updates(offset)
        except OSError:
            log.warning("getUpdates failed; retrying in 5s", exc_info=True)
            time.sleep(5)
            continue
        for update in reply.get("result") or []:
            offset = max(offset, int(update.get("update_id", 0)) + 1)
            if update.get("message"):
                handle(update["message"], telegram, allow)


if __name__ == "__main__":
    sys.exit(main())
