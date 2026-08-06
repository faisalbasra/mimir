#!/usr/bin/env python3
"""Standalone Telegram bot token + user ID verification (stdlib only)."""

import json
import sys
import urllib.error
import urllib.parse
import urllib.request

BOT_TOKEN = "8976560088:AAEr8MFthtfY43KmR3AzeXIDheET05PFg20"
USER_ID    = "7128841993"

API = f"https://api.telegram.org/bot{BOT_TOKEN}"


def tg(method: str, payload: dict | None = None) -> dict:
    url = f"{API}/{method}"
    body = json.dumps(payload).encode() if payload else None
    headers = {"Content-Type": "application/json"} if body else {}
    req = urllib.request.Request(url, data=body, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read())
    except Exception as exc:
        return {"ok": False, "description": str(exc)}


def main():
    # 1. Validate token
    print("1. Checking bot token via getMe...")
    data = tg("getMe")
    if not data.get("ok"):
        print(f"   FAIL: {data.get('description', 'unknown error')}")
        sys.exit(1)
    bot = data["result"]
    print(f"   OK — bot: @{bot.get('username')} (id={bot.get('id')})")

    # 2. Send test message
    print(f"2. Sending test message to user_id={USER_ID}...")
    data = tg("sendMessage", {"chat_id": USER_ID, "text": "Mimir connectivity test ✓"})
    if data.get("ok"):
        print("   OK — message delivered!")
    else:
        desc = data.get("description", "unknown error")
        print(f"   FAIL: {desc}")
        if "chat not found" in desc.lower() or "forbidden" in desc.lower():
            print("   HINT: Open Telegram, find your bot, and send it /start first.")
        sys.exit(1)


main()
