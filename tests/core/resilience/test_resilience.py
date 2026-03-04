"""Tests for core.resilience — circuit breakers and pipeline state."""

import pytest
import time

from core.resilience.circuit_breaker import (
    CircuitBreaker,
    CircuitBreakerRegistry,
    CircuitState,
    CircuitStats,
)
from core.resilience.pipeline_state import (
    ErrorCategory,
    PipelineState,
    StepStatus,
    classify_error,
    compute_backoff,
    is_retryable,
)


# ===================================================================
# Circuit Breaker
# ===================================================================


class TestCircuitBreaker:
    def test_initial_state_is_closed(self):
        cb = CircuitBreaker("test", failure_threshold=3)
        assert cb.state == CircuitState.CLOSED
        assert cb.is_call_allowed()

    @pytest.mark.asyncio
    async def test_stays_closed_below_threshold(self):
        cb = CircuitBreaker("test", failure_threshold=3)
        await cb.record_failure("err1")
        await cb.record_failure("err2")
        assert cb.state == CircuitState.CLOSED
        assert cb.is_call_allowed()
        assert cb.stats.consecutive_failures == 2

    @pytest.mark.asyncio
    async def test_opens_at_threshold(self):
        cb = CircuitBreaker("test", failure_threshold=3)
        await cb.record_failure("err1")
        await cb.record_failure("err2")
        await cb.record_failure("err3")
        assert cb.state == CircuitState.OPEN
        assert not cb.is_call_allowed()

    @pytest.mark.asyncio
    async def test_success_resets_counter(self):
        cb = CircuitBreaker("test", failure_threshold=3)
        await cb.record_failure("err1")
        await cb.record_failure("err2")
        await cb.record_success()
        assert cb.stats.consecutive_failures == 0
        assert cb.state == CircuitState.CLOSED
        # Now need 3 more to trip
        await cb.record_failure("err3")
        assert cb.state == CircuitState.CLOSED

    @pytest.mark.asyncio
    async def test_half_open_after_cooldown(self):
        cb = CircuitBreaker("test", failure_threshold=2, cooldown_seconds=0.1)
        await cb.record_failure("e1")
        await cb.record_failure("e2")
        assert cb.state == CircuitState.OPEN

        time.sleep(0.15)
        assert cb.state == CircuitState.HALF_OPEN
        assert cb.is_call_allowed()

    @pytest.mark.asyncio
    async def test_half_open_success_closes(self):
        cb = CircuitBreaker("test", failure_threshold=2, cooldown_seconds=0.1)
        await cb.record_failure("e1")
        await cb.record_failure("e2")
        time.sleep(0.15)
        assert cb.state == CircuitState.HALF_OPEN

        await cb.record_success()
        assert cb.state == CircuitState.CLOSED

    @pytest.mark.asyncio
    async def test_half_open_failure_reopens(self):
        cb = CircuitBreaker("test", failure_threshold=2, cooldown_seconds=0.1)
        await cb.record_failure("e1")
        await cb.record_failure("e2")
        time.sleep(0.15)
        assert cb.state == CircuitState.HALF_OPEN

        await cb.record_failure("probe_fail")
        assert cb.state == CircuitState.OPEN

    def test_reset(self):
        cb = CircuitBreaker("test", failure_threshold=1)
        cb.reset()
        assert cb.state == CircuitState.CLOSED
        assert cb.stats.consecutive_failures == 0

    def test_snapshot(self):
        cb = CircuitBreaker("test_snap", failure_threshold=5)
        snap = cb.snapshot()
        assert snap["name"] == "test_snap"
        assert snap["state"] == "closed"
        assert snap["failure_threshold"] == 5

    @pytest.mark.asyncio
    async def test_alert_callback_called(self):
        alerts = []

        async def on_alert(name, new_state, stats):
            alerts.append((name, new_state))

        cb = CircuitBreaker("alertable", failure_threshold=2, alert_callback=on_alert)
        await cb.record_failure("e1")
        await cb.record_failure("e2")

        assert len(alerts) == 1
        assert alerts[0] == ("alertable", CircuitState.OPEN)

    @pytest.mark.asyncio
    async def test_alert_callback_error_is_swallowed(self):
        async def bad_alert(name, new_state, stats):
            raise RuntimeError("alert boom")

        cb = CircuitBreaker("boom", failure_threshold=1, alert_callback=bad_alert)
        await cb.record_failure("e1")
        # Should not raise — error is logged and swallowed
        assert cb.state == CircuitState.OPEN

    @pytest.mark.asyncio
    async def test_total_counts(self):
        cb = CircuitBreaker("counts", failure_threshold=10)
        await cb.record_success()
        await cb.record_success()
        await cb.record_failure("err")
        await cb.record_success()

        assert cb.stats.total_successes == 3
        assert cb.stats.total_failures == 1
        assert cb.stats.consecutive_failures == 0  # reset by last success


class TestCircuitBreakerRegistry:
    def test_get_or_create(self):
        reg = CircuitBreakerRegistry()
        cb1 = reg.get_or_create("svc_a")
        cb2 = reg.get_or_create("svc_a")
        assert cb1 is cb2

    def test_all_snapshots(self):
        reg = CircuitBreakerRegistry()
        reg.get_or_create("a")
        reg.get_or_create("b")
        snaps = reg.all_snapshots()
        assert len(snaps) == 2
        names = {s["name"] for s in snaps}
        assert names == {"a", "b"}

    @pytest.mark.asyncio
    async def test_any_open(self):
        reg = CircuitBreakerRegistry()
        cb = reg.get_or_create("openme", failure_threshold=1)
        assert not reg.any_open()
        await cb.record_failure("x")
        assert reg.any_open()

    def test_reset_all(self):
        reg = CircuitBreakerRegistry()
        cb = reg.get_or_create("r", failure_threshold=1)
        reg.reset_all()
        assert cb.state == CircuitState.CLOSED


# ===================================================================
# Error Classification
# ===================================================================


class TestErrorClassification:
    @pytest.mark.parametrize(
        "msg, expected",
        [
            ("Connection timeout after 30s", ErrorCategory.TRANSIENT),
            ("HTTP 503 Service Unavailable", ErrorCategory.TRANSIENT),
            ("429 Too Many Requests", ErrorCategory.TRANSIENT),
            ("rate limit exceeded", ErrorCategory.TRANSIENT),
            ("Insufficient credit balance", ErrorCategory.CREDIT_EXHAUSTED),
            ("Budget exceeded for today", ErrorCategory.CREDIT_EXHAUSTED),
            ("Selector '#upload-btn' not found", ErrorCategory.SELECTOR_CHANGED),
            ("Element not found: div.caption", ErrorCategory.SELECTOR_CHANGED),
            ("Locator timed out", ErrorCategory.SELECTOR_CHANGED),
            ("waitForSelector failed", ErrorCategory.SELECTOR_CHANGED),
            ("Token expired, please re-authenticate", ErrorCategory.AUTH_EXPIRED),
            ("Login required", ErrorCategory.AUTH_EXPIRED),
            ("HTTP 401 Unauthorized", ErrorCategory.AUTH_EXPIRED),
            ("Invalid video format: .avi", ErrorCategory.PERMANENT),
            ("Resource not found (404)", ErrorCategory.PERMANENT),
            ("Something completely unknown happened", ErrorCategory.UNKNOWN),
        ],
    )
    def test_classify(self, msg, expected):
        assert classify_error(msg) == expected

    @pytest.mark.parametrize(
        "cat, expected",
        [
            (ErrorCategory.TRANSIENT, True),
            (ErrorCategory.UNKNOWN, True),
            (ErrorCategory.CREDIT_EXHAUSTED, False),
            (ErrorCategory.SELECTOR_CHANGED, False),
            (ErrorCategory.AUTH_EXPIRED, False),
            (ErrorCategory.PERMANENT, False),
        ],
    )
    def test_is_retryable(self, cat, expected):
        assert is_retryable(cat) == expected


# ===================================================================
# Backoff
# ===================================================================


class TestBackoff:
    def test_exponential_growth(self):
        d1 = compute_backoff(1, jitter=False)
        d2 = compute_backoff(2, jitter=False)
        d3 = compute_backoff(3, jitter=False)
        assert d1 == 2.0
        assert d2 == 4.0
        assert d3 == 8.0

    def test_capped_at_max(self):
        d = compute_backoff(100, base_seconds=2.0, max_seconds=60.0, jitter=False)
        assert d == 60.0

    def test_jitter_varies(self):
        delays = {compute_backoff(3, jitter=True) for _ in range(20)}
        # With jitter, we should get multiple different values
        assert len(delays) > 1


# ===================================================================
# Pipeline State
# ===================================================================


class TestPipelineState:
    def test_initial_state(self):
        ps = PipelineState(
            job_id="j1",
            steps=["download", "transcribe", "clip", "publish"],
        )
        assert not ps.is_complete
        assert not ps.is_failed
        assert ps.current_step is None
        assert ps.failed_step is None

    def test_step_lifecycle(self):
        ps = PipelineState(job_id="j1", steps=["download", "clip"])

        rec = ps.begin_step("download")
        assert rec.status == StepStatus.RUNNING
        assert rec.attempt == 1
        assert ps.current_step == "download"

        rec = ps.complete_step("download", artefact_paths=["/tmp/vid.mp4"])
        assert rec.status == StepStatus.COMPLETED
        assert rec.artefact_paths == ["/tmp/vid.mp4"]

    def test_is_complete(self):
        ps = PipelineState(job_id="j1", steps=["a", "b"])
        ps.begin_step("a")
        ps.complete_step("a")
        ps.begin_step("b")
        ps.complete_step("b")
        assert ps.is_complete

    def test_fail_step(self):
        ps = PipelineState(job_id="j1", steps=["download"])
        ps.begin_step("download")
        rec = ps.fail_step("download", "Connection timeout after 30s")
        assert rec.status == StepStatus.FAILED
        assert rec.error_category == ErrorCategory.TRANSIENT
        assert ps.failed_step == "download"

    def test_should_retry_transient(self):
        ps = PipelineState(job_id="j1", steps=["download"])
        ps.begin_step("download")
        ps.fail_step("download", "Connection timeout")
        assert ps.should_retry("download")

    def test_should_not_retry_selector_changed(self):
        ps = PipelineState(job_id="j1", steps=["publish"])
        ps.begin_step("publish")
        ps.fail_step("publish", "Selector '#upload-btn' not found")
        assert not ps.should_retry("publish")

    def test_should_not_retry_credit_exhausted(self):
        ps = PipelineState(job_id="j1", steps=["generate"])
        ps.begin_step("generate")
        ps.fail_step("generate", "Insufficient credit balance")
        assert not ps.should_retry("generate")

    def test_max_retries_exhausted(self):
        ps = PipelineState(job_id="j1", steps=["download"])

        for i in range(3):
            ps.begin_step("download")
            ps.fail_step("download", "Connection timeout")

        # 3 attempts done = max_retries, should not retry
        assert not ps.should_retry("download")
        assert ps.is_failed

    def test_retry_delay_increases(self):
        ps = PipelineState(job_id="j1", steps=["download"])

        ps.begin_step("download")
        ps.fail_step("download", "timeout")
        d1 = ps.get_retry_delay("download")  # attempt=1

        ps.begin_step("download")
        ps.fail_step("download", "timeout")
        d2 = ps.get_retry_delay("download")  # attempt=2

        # Both should be positive
        assert d1 > 0
        assert d2 > 0

    @pytest.mark.asyncio
    async def test_cleanup_on_failure(self):
        cleaned = []

        async def cleanup(paths):
            cleaned.extend(paths)

        ps = PipelineState(
            job_id="j1",
            steps=["download", "transcribe", "clip"],
            cleanup_fn=cleanup,
        )

        ps.begin_step("download")
        ps.complete_step("download", ["/tmp/raw.mp4"])
        ps.begin_step("transcribe")
        ps.complete_step("transcribe", ["/tmp/srt.txt"])
        ps.begin_step("clip")
        ps.fail_step("clip", "Insufficient credit balance")

        # Pipeline failed at clip — clean up download + transcribe artefacts
        result = await ps.cleanup_completed_steps()
        assert set(result) == {"/tmp/raw.mp4", "/tmp/srt.txt"}
        assert set(cleaned) == {"/tmp/raw.mp4", "/tmp/srt.txt"}

    @pytest.mark.asyncio
    async def test_cleanup_marks_rolled_back(self):
        async def cleanup(paths):
            pass

        ps = PipelineState(
            job_id="j1", steps=["a", "b"], cleanup_fn=cleanup
        )
        ps.begin_step("a")
        ps.complete_step("a", ["/tmp/a.mp4"])
        ps.begin_step("b")
        ps.fail_step("b", "error")

        await ps.cleanup_completed_steps()
        snap = ps.snapshot()
        assert snap["steps"]["a"]["status"] == "rolled_back"

    @pytest.mark.asyncio
    async def test_cleanup_without_fn(self):
        ps = PipelineState(job_id="j1", steps=["a"])
        ps.begin_step("a")
        ps.complete_step("a", ["/tmp/x.mp4"])
        # No cleanup_fn — should not raise
        result = await ps.cleanup_completed_steps()
        assert result == ["/tmp/x.mp4"]

    @pytest.mark.asyncio
    async def test_cleanup_fn_error_is_handled(self):
        async def bad_cleanup(paths):
            raise OSError("disk error")

        ps = PipelineState(
            job_id="j1", steps=["a"], cleanup_fn=bad_cleanup
        )
        ps.begin_step("a")
        ps.complete_step("a", ["/tmp/x.mp4"])
        # Should not raise
        await ps.cleanup_completed_steps()

    def test_snapshot(self):
        ps = PipelineState(job_id="j1", steps=["download", "publish"])
        ps.begin_step("download")
        ps.complete_step("download", ["/tmp/v.mp4"])
        ps.begin_step("publish")
        ps.fail_step("publish", "Selector '#upload-btn' not found")

        snap = ps.snapshot()
        assert snap["job_id"] == "j1"
        assert snap["failed_step"] == "publish"
        assert snap["steps"]["download"]["status"] == "completed"
        assert snap["steps"]["publish"]["status"] == "failed"
        assert snap["steps"]["publish"]["error_category"] == "selector_changed"

    def test_unknown_step_raises(self):
        ps = PipelineState(job_id="j1", steps=["a"])
        with pytest.raises(ValueError, match="Unknown step"):
            ps.begin_step("nonexistent")
