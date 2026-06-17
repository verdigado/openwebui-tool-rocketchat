"""
title: Rocket.Chat Search
description: Search messages globally across a Rocket.Chat server and return matching message IDs with metadata.
"""

import json
import os
import requests
from pydantic import Field

# Hard-coded Rocket.Chat base URL (no trailing slash).
ROCKETCHAT_URL = "https://chat.example.com"
# Credentials used to authenticate against Rocket.Chat. Leave empty to fall back
# to the ROCKETCHAT_USERNAME / ROCKETCHAT_PASSWORD environment variables.
ROCKETCHAT_USERNAME = ""
ROCKETCHAT_PASSWORD = ""


def _login() -> dict:
    user = ROCKETCHAT_USERNAME or os.getenv("ROCKETCHAT_USERNAME", "")
    password = ROCKETCHAT_PASSWORD or os.getenv("ROCKETCHAT_PASSWORD", "")
    response = requests.post(
        f"{ROCKETCHAT_URL}/api/v1/login",
        json={"user": user, "password": password},
        timeout=15,
    )
    response.raise_for_status()
    data = response.json().get("data") or {}
    return {
        "X-Auth-Token": data.get("authToken", ""),
        "X-User-Id": data.get("userId", ""),
    }


class Tools:
    def __init__(self):
        pass

    def search_rocketchat(
        self,
        query: str = Field(
            ..., description="Full-text query to search globally in Rocket.Chat messages."
        ),
    ) -> str:
        """
        Search messages globally across all Rocket.Chat rooms the configured
        user can access and return matching messages with their IDs, room ID,
        author, timestamp, and a snippet. The message IDs can be passed to the
        Rocket.Chat fetch tool to retrieve the full message.
        """
        try:
            headers = _login()
        except requests.RequestException as e:
            return f"Error authenticating against Rocket.Chat: {e}"

        method_name = "rocketchatSearch.search"
        payload = {
            "message": json.dumps(
                {"method": method_name, "params": [query, {}, {}]}
            )
        }

        try:
            resp = requests.post(
                f"{ROCKETCHAT_URL}/api/v1/method.call/{method_name}",
                headers=headers,
                json=payload,
                timeout=30,
            )
            resp.raise_for_status()
        except requests.RequestException as e:
            return f"Error contacting Rocket.Chat: {e}"

        raw = resp.json().get("message")
        if not raw:
            return f"Unexpected Rocket.Chat response for query: {query}"

        try:
            inner = json.loads(raw)
        except json.JSONDecodeError:
            return f"Could not parse Rocket.Chat response: {raw}"

        if "error" in inner:
            return f"Rocket.Chat error: {inner['error'].get('message', inner['error'])}"

        result = inner.get("result") or {}
        message_block = result.get("message") or {}
        docs = message_block.get("docs") or []

        if not docs:
            return f"No messages found for: {query}"

        lines = [f"Found {len(docs)} message(s) for '{query}':", ""]
        for d in docs:
            user = d.get("u") or {}
            snippet = (d.get("msg") or "").replace("\n", " ").strip()
            if len(snippet) > 300:
                snippet = snippet[:300] + "…"
            lines.append(
                f"- id={d.get('_id', '')} room={d.get('rid', '')} "
                f"user={user.get('username', 'unknown')} ts={d.get('ts', '')}"
            )
            if snippet:
                lines.append(f"  {snippet}")
        return "\n".join(lines)
