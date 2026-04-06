import asyncio


def test_run_async_reuses_background_loop_across_calls():
    from shared.async_runtime import run_async

    async def identify_loop() -> int:
        await asyncio.sleep(0)
        return id(asyncio.get_running_loop())

    first = run_async(identify_loop())
    second = run_async(identify_loop())

    assert first == second


def test_run_async_returns_coroutine_result():
    from shared.async_runtime import run_async

    async def compute() -> dict[str, int]:
        await asyncio.sleep(0)
        return {"value": 7}

    assert run_async(compute()) == {"value": 7}
