import asyncio

import pytest

from core.agent import bootstrap as bootstrap_module


@pytest.fixture(autouse=True)
def reset_bootstrap_state():
    previous = bootstrap_module._system
    bootstrap_module._system = None
    try:
        yield
    finally:
        bootstrap_module._system = previous


class TestBootstrapAgentSystem:
    @pytest.mark.asyncio
    async def test_bootstrap_returns_cached_system(self):
        first = await bootstrap_module.bootstrap_agent_system(agent_id="test_agent")
        second = await bootstrap_module.bootstrap_agent_system(agent_id="test_agent")

        assert first is second
        assert first.memory.agent_id == "test_agent"
        assert first.orchestrator is not None
        assert first.orchestrator._brain is first.brain
        assert first.heartbeat is not None

    @pytest.mark.asyncio
    async def test_get_agent_system_raises_before_bootstrap(self):
        with pytest.raises(RuntimeError):
            bootstrap_module.get_agent_system()

    @pytest.mark.asyncio
    async def test_bootstrap_llm_adapter_returns_orchestrator_shape(self, monkeypatch):
        system = await bootstrap_module.bootstrap_agent_system(agent_id="adapter_test")

        async def fake_complete_multi_turn(messages, task_type="general", model=None):
            return bootstrap_module.BrainResponse(
                content=f"task_type={task_type}",
                model="fake-model",
                task_type=task_type,
                tool_calls=[{"id": "1", "name": "tool_a", "arguments": "{}"}],
            )

        monkeypatch.setattr(system.brain, "complete_multi_turn", fake_complete_multi_turn)
        payload = await system.llm_adapter(
            [{"role": "user", "content": "plan this"}],
            None,
        )

        assert payload["content"] == "task_type=decision_making"
        assert payload["tool_calls"][0]["name"] == "tool_a"

    @pytest.mark.asyncio
    async def test_bootstrap_concurrent_calls_share_singleton(self):
        systems = await asyncio.gather(
            bootstrap_module.bootstrap_agent_system(agent_id="race_test"),
            bootstrap_module.bootstrap_agent_system(agent_id="race_test"),
            bootstrap_module.bootstrap_agent_system(agent_id="race_test"),
        )

        assert systems[0] is systems[1] is systems[2]


class TestHeartbeatSummary:
    @pytest.mark.asyncio
    async def test_run_runtime_heartbeat_returns_summary_dict(self, monkeypatch):
        system = await bootstrap_module.bootstrap_agent_system(agent_id="hb_test")

        class DummyResult:
            summary = {"ok": 3, "needs_action": 1, "total": 4, "total_actions": 1}

        async def fake_run():
            return DummyResult()

        monkeypatch.setattr(system.heartbeat, "run_heartbeat", fake_run)

        result = await bootstrap_module.run_runtime_heartbeat()
        assert result["ok"] == 3
        assert result["items_checked"] == 4
        assert result["actions_taken"] == 1


class TestWorkerBootstrapHook:
    def test_bootstrap_agent_runtime_for_worker_uses_asyncio_run(self, monkeypatch):
        calls = []

        async def fake_bootstrap():
            calls.append("bootstrapped")
            return object()

        monkeypatch.setattr(bootstrap_module, "bootstrap_agent_system", fake_bootstrap)

        def fake_asyncio_run(coro):
            calls.append("asyncio.run")
            coro.close()

        monkeypatch.setattr(asyncio, "run", fake_asyncio_run)

        bootstrap_module.bootstrap_agent_runtime_for_worker()

        assert calls == ["asyncio.run"]

    @pytest.mark.asyncio
    async def test_bootstrap_agent_runtime_for_worker_with_running_loop_schedules_task(self, monkeypatch):
        calls = []

        async def fake_bootstrap():
            calls.append("bootstrapped")
            return object()

        monkeypatch.setattr(bootstrap_module, "bootstrap_agent_system", fake_bootstrap)

        bootstrap_module.bootstrap_agent_runtime_for_worker()
        await asyncio.sleep(0)

        assert calls == ["bootstrapped"]
