"""Tests for Heartbeat System."""

import pytest

from core.agent.heartbeat import (
    CheckItem,
    CheckStatus,
    HeartbeatChecker,
    HeartbeatResult,
)


# ---------------------------------------------------------------------------
# Parse checklist
# ---------------------------------------------------------------------------

class TestParseChecklist:
    def test_parse_heartbeat_md(self):
        checker = HeartbeatChecker()
        items = checker.parse_checklist("config/HEARTBEAT.md")
        assert len(items) > 0
        assert any("pending clips" in item.lower() for item in items)

    def test_parse_all_items(self):
        checker = HeartbeatChecker()
        items = checker.parse_checklist("config/HEARTBEAT.md")
        assert len(items) == 9
        assert any("failed jobs" in item.lower() for item in items)
        assert any("trending" in item.lower() for item in items)
        assert any("budget" in item.lower() for item in items)

    def test_parse_nonexistent_file(self):
        checker = HeartbeatChecker()
        items = checker.parse_checklist("/nonexistent/HEARTBEAT.md")
        assert items == []

    def test_parse_custom_checklist(self, tmp_path):
        md = tmp_path / "test.md"
        md.write_text("# Test\n- [ ] Item A\n- [x] Item B\n- Regular line\n- [ ] Item C\n")
        checker = HeartbeatChecker()
        items = checker.parse_checklist(str(md))
        assert len(items) == 3
        assert "Item A" in items
        assert "Item B" in items
        assert "Item C" in items

    def test_get_items_returns_copy(self):
        checker = HeartbeatChecker()
        checker.parse_checklist("config/HEARTBEAT.md")
        items = checker.get_items()
        assert len(items) == 9
        items.clear()
        assert len(checker.get_items()) == 9  # original unchanged


# ---------------------------------------------------------------------------
# Run heartbeat
# ---------------------------------------------------------------------------

class TestRunHeartbeat:
    @pytest.mark.asyncio
    async def test_default_all_ok(self):
        """Default check_fn says everything is OK."""
        checker = HeartbeatChecker(checklist_path="config/HEARTBEAT.md")
        result = await checker.run_heartbeat()
        assert len(result.items) == 9
        assert all(item.status == CheckStatus.OK for item in result.items)
        assert result.total_actions == 0
        assert result.duration >= 0

    @pytest.mark.asyncio
    async def test_empty_checklist(self, tmp_path):
        md = tmp_path / "empty.md"
        md.write_text("# Nothing\nJust text, no checklist items.\n")
        checker = HeartbeatChecker(checklist_path=str(md))
        result = await checker.run_heartbeat()
        assert len(result.items) == 0

    @pytest.mark.asyncio
    async def test_items_needing_action(self):
        async def check_fn(item_text):
            if "failed jobs" in item_text.lower():
                return {"needs_action": True, "details": "3 failed jobs found"}
            return {"needs_action": False, "details": "OK"}

        action_calls = []

        async def action_fn(item_text, details):
            action_calls.append(item_text)
            return f"Retried jobs"

        checker = HeartbeatChecker(
            checklist_path="config/HEARTBEAT.md",
            check_fn=check_fn,
            action_fn=action_fn,
        )
        result = await checker.run_heartbeat()

        needs_action = [i for i in result.items if i.status == CheckStatus.NEEDS_ACTION]
        assert len(needs_action) == 1
        assert "3 failed jobs" in needs_action[0].result
        assert result.total_actions == 1
        assert len(action_calls) == 1

    @pytest.mark.asyncio
    async def test_check_error_is_captured(self):
        async def failing_check(item_text):
            if "budget" in item_text.lower():
                raise RuntimeError("DB connection lost")
            return {"needs_action": False, "details": "OK"}

        checker = HeartbeatChecker(
            checklist_path="config/HEARTBEAT.md",
            check_fn=failing_check,
        )
        result = await checker.run_heartbeat()

        errors = [i for i in result.items if i.status == CheckStatus.ERROR]
        assert len(errors) == 1
        assert "DB connection" in errors[0].result

    @pytest.mark.asyncio
    async def test_action_error_is_captured(self):
        async def check_fn(item_text):
            return {"needs_action": True, "details": "needs fix"}

        async def failing_action(item_text, details):
            raise RuntimeError("Action exploded")

        checker = HeartbeatChecker(
            checklist_path="config/HEARTBEAT.md",
            check_fn=check_fn,
            action_fn=failing_action,
        )
        result = await checker.run_heartbeat()

        errors = [i for i in result.items if i.status == CheckStatus.ERROR]
        assert len(errors) == 9  # All actions fail
        assert all("Action failed" in e.action_taken for e in errors)

    @pytest.mark.asyncio
    async def test_run_with_explicit_path(self, tmp_path):
        md = tmp_path / "custom.md"
        md.write_text("- [ ] Custom item 1\n- [ ] Custom item 2\n")

        checker = HeartbeatChecker()
        result = await checker.run_heartbeat(checklist_path=str(md))
        assert len(result.items) == 2


# ---------------------------------------------------------------------------
# Check single
# ---------------------------------------------------------------------------

class TestCheckSingle:
    @pytest.mark.asyncio
    async def test_single_ok(self):
        checker = HeartbeatChecker()
        item = await checker.check_single("Check pending clips")
        assert item.status == CheckStatus.OK

    @pytest.mark.asyncio
    async def test_single_needs_action(self):
        async def check_fn(text):
            return {"needs_action": True, "details": "5 clips waiting"}

        checker = HeartbeatChecker(check_fn=check_fn)
        item = await checker.check_single("Check pending clips")
        assert item.status == CheckStatus.NEEDS_ACTION
        assert "5 clips" in item.result

    @pytest.mark.asyncio
    async def test_single_error(self):
        async def check_fn(text):
            raise ConnectionError("Redis down")

        checker = HeartbeatChecker(check_fn=check_fn)
        item = await checker.check_single("Check pending clips")
        assert item.status == CheckStatus.ERROR
        assert "Redis down" in item.result


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

class TestHeartbeatResult:
    def test_duration(self):
        r = HeartbeatResult(started_at=100.0, finished_at=102.5)
        assert r.duration == pytest.approx(2.5)

    def test_duration_zero(self):
        r = HeartbeatResult()
        assert r.duration == 0.0

    def test_summary(self):
        r = HeartbeatResult(
            items=[
                CheckItem(text="a", status=CheckStatus.OK),
                CheckItem(text="b", status=CheckStatus.OK),
                CheckItem(text="c", status=CheckStatus.NEEDS_ACTION),
                CheckItem(text="d", status=CheckStatus.ERROR),
            ],
            total_actions=1,
        )
        s = r.summary
        assert s["ok"] == 2
        assert s["needs_action"] == 1
        assert s["error"] == 1
        assert s["total"] == 4
        assert s["total_actions"] == 1


class TestCheckItem:
    def test_defaults(self):
        c = CheckItem(text="test")
        assert c.status == CheckStatus.PENDING
        assert c.result == ""
        assert c.action_taken == ""
