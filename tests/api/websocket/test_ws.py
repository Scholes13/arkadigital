"""Tests for WebSocket manager with channel-based pub/sub."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from apps.api.src.main import app, ws_manager
from apps.api.src.websocket.manager import ConnectionManager
from apps.api.src.websocket.events import (
    VALID_CHANNELS,
    JobEvent,
    CreditEvent,
    AnalyticsEvent,
    AlertEvent,
)


class TestEventSchemas:
    """Test Pydantic event schemas."""

    def test_job_event(self):
        event = JobEvent(job_id="j1", status="running", type="video", progress=50.0)
        assert event.job_id == "j1"
        assert event.status == "running"
        assert event.type == "video"
        assert event.progress == 50.0

    def test_credit_event(self):
        event = CreditEvent(
            account_id="a1", provider="openai", balance=100.5, unit="usd"
        )
        assert event.account_id == "a1"
        assert event.provider == "openai"
        assert event.balance == 100.5
        assert event.unit == "usd"

    def test_analytics_event(self):
        event = AnalyticsEvent(metric_type="views", data={"count": 42})
        assert event.metric_type == "views"
        assert event.data == {"count": 42}

    def test_alert_event(self):
        event = AlertEvent(level="error", message="disk full", source="worker-1")
        assert event.level == "error"
        assert event.message == "disk full"
        assert event.source == "worker-1"

    def test_alert_event_invalid_level(self):
        with pytest.raises(ValueError):
            AlertEvent(level="critical", message="bad", source="x")

    def test_valid_channels(self):
        assert VALID_CHANNELS == {"jobs", "credits", "analytics", "alerts"}


class TestConnectionManager:
    """Unit tests for ConnectionManager."""

    def test_manager_initial_state(self):
        mgr = ConnectionManager()
        assert mgr.active_connections == {}
        for ch in VALID_CHANNELS:
            assert ch in mgr.channel_subscribers

    def test_channel_subscribers_empty_initially(self):
        mgr = ConnectionManager()
        for ch in VALID_CHANNELS:
            assert len(mgr.channel_subscribers[ch]) == 0


class TestWebSocketEndpoint:
    """Integration tests using FastAPI TestClient."""

    def test_websocket_connects(self):
        client = TestClient(app)
        with client.websocket_connect("/ws") as ws:
            # Connection established - just verify no error
            pass

    def test_subscribe_to_channel(self):
        client = TestClient(app)
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "subscribe", "channel": "jobs"})
            resp = ws.receive_json()
            assert resp["type"] == "subscribed"
            assert resp["channel"] == "jobs"

    def test_unsubscribe_from_channel(self):
        client = TestClient(app)
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "subscribe", "channel": "jobs"})
            ws.receive_json()  # consume subscribed ack

            ws.send_json({"type": "unsubscribe", "channel": "jobs"})
            resp = ws.receive_json()
            assert resp["type"] == "unsubscribed"
            assert resp["channel"] == "jobs"

    def test_invalid_channel_rejected(self):
        client = TestClient(app)
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "subscribe", "channel": "invalid_channel"})
            resp = ws.receive_json()
            assert resp["type"] == "error"
            assert "invalid" in resp["message"].lower() or "channel" in resp["message"].lower()

    def test_multiple_channel_subscriptions(self):
        client = TestClient(app)
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "subscribe", "channel": "jobs"})
            resp1 = ws.receive_json()
            assert resp1["type"] == "subscribed"
            assert resp1["channel"] == "jobs"

            ws.send_json({"type": "subscribe", "channel": "alerts"})
            resp2 = ws.receive_json()
            assert resp2["type"] == "subscribed"
            assert resp2["channel"] == "alerts"

    def test_broadcast_to_subscriber(self):
        """Test that server-side broadcast reaches subscribed clients."""
        client = TestClient(app)
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "subscribe", "channel": "jobs"})
            ws.receive_json()  # consume subscribed ack

            # Server-side broadcast via manager
            loop = asyncio.new_event_loop()
            count = loop.run_until_complete(
                ws_manager.broadcast("jobs", {"job_id": "j1", "status": "done"})
            )
            assert count == 1

            resp = ws.receive_json()
            assert resp["type"] == "event"
            assert resp["channel"] == "jobs"
            assert resp["data"]["job_id"] == "j1"

    def test_broadcast_not_received_if_unsubscribed(self):
        """After unsubscribing, server-side broadcasts should not arrive."""
        client = TestClient(app)
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "subscribe", "channel": "credits"})
            ws.receive_json()
            ws.send_json({"type": "unsubscribe", "channel": "credits"})
            ws.receive_json()

            loop = asyncio.new_event_loop()
            count = loop.run_until_complete(
                ws_manager.broadcast("credits", {"balance": 0})
            )
            assert count == 0

    def test_client_cannot_broadcast(self):
        """Clients should not be able to trigger broadcasts."""
        client = TestClient(app)
        with client.websocket_connect("/ws") as ws:
            ws.send_json({
                "type": "broadcast",
                "channel": "jobs",
                "data": {"job_id": "j1"},
            })
            resp = ws.receive_json()
            assert resp["type"] == "error"

    def test_unknown_message_type(self):
        client = TestClient(app)
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "unknown_action"})
            resp = ws.receive_json()
            assert resp["type"] == "error"
