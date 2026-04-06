# Agentic Docs

This directory holds durable agent guidance for restoration timelapse work in Arka. Keep longer behavioral rules here instead of expanding `AGENTS.md`.

## Files
- `restoration-timelapse-playbook.md`
  End-to-end workflow rules for the parent `restorasi` niche and its three launch subniches.
- `restoration-prompt-grammar.md`
  Prompt grammar, beat-sheet structure, and timelapse/audio constraints for Flow generation.
- `restoration-subniche-scoring.md`
  Ranking rules for `active`, `reduced`, and `dormant` restoration subniches.
- `restoration-editing-guardrails.md`
  Editing and timing rules that prevent random cuts and preserve one coherent restoration arc.

## Relationship To Other Docs
- `../architecture.md`
  Source of truth for repository structure and ownership boundaries.
- `../coding_standards.json`
  Source of truth for review gates and completion rules.
- `../exec_plans.md`
  Source of truth for active work, risks, and verification expectations.
- `../../AGENTS.md`
  Lightweight entry point before an agent dives into durable repo-local guidance.

## Operating Rule
- Keep these docs platform-neutral so they remain valid across different harnesses.
- Prefer explicit markdown playbooks over conversational memory for restoration workflow rules.
- When Flow behavior or account-learning behavior changes, update these docs in the same change set.
