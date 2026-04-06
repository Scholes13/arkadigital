# Restoration Salvage Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Salvage the unique restoration timelapse feature slice from `codex/restoration-timelapse-engine-clean` into the current stable consolidation branch without reintroducing stale pipeline regressions.

**Architecture:** Restore only the restoration-specific agent, schema, scorer, CLI, and tests. Keep the current branch as the base, rely on the already-restored `FlowShortRunner` contract, and make any compatibility fixes in place rather than merging the old branch wholesale.

**Tech Stack:** Python, pytest, dataclasses, Flow-backed short runner, existing agent infrastructure

---

### Task 1: Restore the restoration feature slice

**Files:**
- Create: `core/agent/restoration_timelapse_agent.py`
- Create: `core/agent/restoration_timelapse_library.py`
- Create: `core/agent/restoration_timelapse_schema.py`
- Create: `core/agent/restoration_timelapse_scorer.py`
- Create: `scripts/run_restoration_timelapse_agent.py`
- Create: `tests/core/agent/test_restoration_timelapse_agent.py`
- Create: `tests/core/agent/test_restoration_timelapse_scorer.py`
- Create: `tests/core/agent/test_run_restoration_timelapse_agent.py`

- [x] **Step 1: Restore the restoration files from the source branch**
- [x] **Step 2: Run restoration tests to find compatibility failures**
- [x] **Step 3: Fix only the compatibility issues needed against the current branch**
- [x] **Step 4: Re-run restoration tests until green**

### Task 2: Verify the integrated agent lane

**Files:**
- Modify: `core/agent/__init__.py` if exports are needed
- Modify: `docs/exec_plans.md`

- [x] **Step 1: Run focused agent tests covering the restored restoration slice and existing educational runner path**
- [x] **Step 2: Run `pytest tests/core/agent -q`**
- [x] **Step 3: Record verification and any residual risk in `docs/exec_plans.md`**
