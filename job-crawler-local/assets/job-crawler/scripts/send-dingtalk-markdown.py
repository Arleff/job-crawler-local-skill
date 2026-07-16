"""Send a markdown message to a DingTalk custom robot webhook."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.parse
import urllib.request


def signed_url(webhook: str, secret: str) -> str:
    if not secret:
        return webhook

    timestamp = str(round(time.time() * 1000))
    string_to_sign = f"{timestamp}\n{secret}".encode("utf-8")
    digest = hmac.new(secret.encode("utf-8"), string_to_sign, hashlib.sha256).digest()
    sign = urllib.parse.quote_plus(base64.b64encode(digest))
    separator = "&" if "?" in webhook else "?"
    return f"{webhook}{separator}timestamp={timestamp}&sign={sign}"


def main() -> int:
    if len(sys.argv) < 3:
        print("usage: send-dingtalk-markdown.py <title> <text>", file=sys.stderr)
        return 2

    webhook = os.environ.get("DINGTALK_ROBOT_WEBHOOK", "")
    if not webhook:
        print("DINGTALK_ROBOT_WEBHOOK is not set", file=sys.stderr)
        return 2

    title = sys.argv[1]
    text = sys.argv[2]
    url = signed_url(webhook, os.environ.get("DINGTALK_ROBOT_SECRET", ""))
    payload = {
        "msgtype": "markdown",
        "markdown": {
            "title": title,
            "text": text,
        },
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        body = response.read().decode("utf-8")

    print(f"DingTalk robot response: {body}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
