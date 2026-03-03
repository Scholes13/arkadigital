"""WebSocket connection manager with channel-based pub/sub."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import WebSocket

from apps.api.src.websocket.events import VALID_CHANNELS


class ConnectionManager:
    """Manages WebSocket connections and channel subscriptions.

    Clients connect and then send JSON messages to subscribe/unsubscribe
    to channels.  The manager tracks which connections are subscribed to
    which channels and can broadcast messages to all subscribers of a
    given channel.
    """

    def __init__(self) -> None:
        # connection_id -> WebSocket
        self.active_connections: dict[str, WebSocket] = {}
        # channel -> set of connection_ids
        self.channel_subscribers: dict[str, set[str]] = {
            ch: set() for ch in VALID_CHANNELS
        }
        # connection_id -> set of channels
        self._connection_channels: dict[str, set[str]] = {}

    async def connect(self, websocket: WebSocket) -> str:
        """Accept the WebSocket and register the connection.

        Returns a unique connection id.
        """
        await websocket.accept()
        conn_id = str(uuid.uuid4())
        self.active_connections[conn_id] = websocket
        self._connection_channels[conn_id] = set()
        return conn_id

    def disconnect(self, conn_id: str) -> None:
        """Remove a connection and all its channel subscriptions."""
        channels = self._connection_channels.pop(conn_id, set())
        for ch in channels:
            self.channel_subscribers[ch].discard(conn_id)
        self.active_connections.pop(conn_id, None)

    def subscribe(self, conn_id: str, channel: str) -> bool:
        """Subscribe a connection to a channel.

        Returns True on success, False if the channel is invalid.
        """
        if channel not in VALID_CHANNELS:
            return False
        self.channel_subscribers[channel].add(conn_id)
        self._connection_channels[conn_id].add(channel)
        return True

    def unsubscribe(self, conn_id: str, channel: str) -> bool:
        """Unsubscribe a connection from a channel.

        Returns True on success, False if the channel is invalid.
        """
        if channel not in VALID_CHANNELS:
            return False
        self.channel_subscribers[channel].discard(conn_id)
        self._connection_channels[conn_id].discard(channel)
        return True

    async def broadcast(self, channel: str, data: Any) -> int:
        """Send *data* to every subscriber of *channel*.

        Returns the number of connections the message was sent to.
        """
        if channel not in VALID_CHANNELS:
            return 0

        message = {"type": "event", "channel": channel, "data": data}
        sent = 0
        dead: list[str] = []
        for conn_id in list(self.channel_subscribers[channel]):
            ws = self.active_connections.get(conn_id)
            if ws is None:
                dead.append(conn_id)
                continue
            try:
                await ws.send_json(message)
                sent += 1
            except Exception:
                dead.append(conn_id)

        # Clean up dead connections
        for conn_id in dead:
            self.disconnect(conn_id)

        return sent

    async def handle_message(self, conn_id: str, message: dict) -> dict:
        """Process an incoming JSON message and return a response dict."""
        msg_type = message.get("type")

        if msg_type == "subscribe":
            channel = message.get("channel", "")
            if self.subscribe(conn_id, channel):
                return {"type": "subscribed", "channel": channel}
            return {
                "type": "error",
                "message": f"Invalid channel: {channel}",
            }

        if msg_type == "unsubscribe":
            channel = message.get("channel", "")
            if self.unsubscribe(conn_id, channel):
                return {"type": "unsubscribed", "channel": channel}
            return {
                "type": "error",
                "message": f"Invalid channel: {channel}",
            }

        if msg_type == "broadcast":
            channel = message.get("channel", "")
            data = message.get("data", {})
            count = await self.broadcast(channel, data)
            return {"type": "broadcast_sent", "channel": channel, "count": count}

        return {"type": "error", "message": f"Unknown message type: {msg_type}"}
