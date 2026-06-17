"""
title: Rocket.Chat Fetch
description: Fetch a Rocket.Chat message by its ID, including its full thread (parent message plus all replies) when the message is part of one.
"""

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


def _get_message(headers: dict, msg_id: str) -> dict | str:
    try:
        resp = requests.get(
            f"{ROCKETCHAT_URL}/api/v1/chat.getMessage",
            headers=headers,
            params={"msgId": msg_id},
            timeout=15,
        )
    except requests.RequestException as e:
        return f"Error contacting Rocket.Chat: {e}"

    if resp.status_code == 404:
        return f"Message not found: {msg_id}"
    if resp.status_code in (401, 403):
        return f"Access denied for message: {msg_id}"
    if not resp.ok:
        return f"Error fetching message {msg_id}: HTTP {resp.status_code}"

    body = resp.json()
    if not body.get("success"):
        return f"Rocket.Chat error: {body.get('error', body)}"

    message = body.get("message") or {}
    if not message:
        return f"No message returned for id {msg_id}."
    return message


def _get_thread_replies(headers: dict, tmid: str) -> list | str:
    try:
        resp = requests.get(
            f"{ROCKETCHAT_URL}/api/v1/chat.getThreadMessages",
            headers=headers,
            params={"tmid": tmid, "count": 100},
            timeout=15,
        )
    except requests.RequestException as e:
        return f"Error fetching thread {tmid}: {e}"

    if not resp.ok:
        return f"Error fetching thread {tmid}: HTTP {resp.status_code}"

    body = resp.json()
    if not body.get("success"):
        return f"Rocket.Chat error fetching thread: {body.get('error', body)}"

    messages = body.get("messages") or []
    messages.sort(key=lambda m: m.get("ts", ""))
    return messages


def _format_message(message: dict, prefix: str = "") -> list[str]:
    user = message.get("u") or {}
    lines = [
        f"{prefix}Message ID: {message.get('_id', '')}",
        f"{prefix}Author: {user.get('username', 'unknown')} ({user.get('name', '')})",
        f"{prefix}Timestamp: {message.get('ts', '')}",
    ]
    if message.get("editedAt"):
        edited_by = (message.get("editedBy") or {}).get("username", "")
        lines.append(f"{prefix}Edited at: {message['editedAt']} by {edited_by}")

    lines.append("")
    body = message.get("msg", "") or ""
    if prefix:
        body = "\n".join(f"{prefix}{ln}" for ln in body.splitlines()) or prefix
    lines.append(body)

    attachments = message.get("attachments") or []
    if attachments:
        lines.append("")
        lines.append(f"{prefix}Attachments:")
        for att in attachments:
            title = att.get("title") or att.get("description") or ""
            url = att.get("title_link") or att.get("image_url") or ""
            lines.append(f"{prefix}- {title} {url}".rstrip())

    reactions = message.get("reactions") or {}
    if reactions:
        lines.append("")
        lines.append(f"{prefix}Reactions:")
        for emoji, info in reactions.items():
            usernames = ", ".join((info or {}).get("usernames", []))
            lines.append(f"{prefix}- {emoji}: {usernames}")

    return lines


class Tools:
    def __init__(self):
        pass

    def fetch_rocketchat_message(
        self,
        message_id: str = Field(
            ...,
            description="Rocket.Chat message ID (the message '_id' field) to fetch.",
        ),
    ) -> str:
        """
        Fetch a Rocket.Chat message by its ID. If the message belongs to a
        thread (either as the root or as a reply), the full thread is returned:
        the parent message followed by all replies in chronological order, so
        the model has the surrounding conversational context.
        """
        msg_id = (message_id or "").strip()
        if not msg_id:
            return "Error: no message ID provided."

        try:
            headers = _login()
        except requests.RequestException as e:
            return f"Error authenticating against Rocket.Chat: {e}"

        message = _get_message(headers, msg_id)
        if isinstance(message, str):
            return message

        tmid = message.get("tmid")
        is_thread_root = bool(message.get("tcount"))

        if tmid:
            parent = _get_message(headers, tmid)
            if isinstance(parent, str):
                return parent
            root = parent
        else:
            root = message

        replies: list = []
        if tmid or is_thread_root:
            fetched = _get_thread_replies(headers, root.get("_id", ""))
            if isinstance(fetched, str):
                return fetched
            replies = fetched

        lines = [f"Room ID: {root.get('rid', '')}"]
        if replies:
            lines.append(f"Thread with {len(replies)} repl{'y' if len(replies) == 1 else 'ies'}")
        lines.append("")
        lines.append("--- Thread root ---" if replies else "--- Message ---")
        lines.extend(_format_message(root))

        for i, reply in enumerate(replies, start=1):
            marker = " (requested)" if reply.get("_id") == msg_id else ""
            lines.append("")
            lines.append(f"--- Reply {i}{marker} ---")
            lines.extend(_format_message(reply))

        return "\n".join(lines)
