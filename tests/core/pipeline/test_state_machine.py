import pytest


def test_can_transition_from_reviewing_to_needs_revision():
    from core.pipeline.state_machine import RunStatus, can_transition

    assert can_transition(RunStatus.REVIEWING, RunStatus.NEEDS_REVISION) is True


@pytest.mark.parametrize(
    ("current_status", "next_status"),
    [
        ("planned", "planning"),
        ("planning", "queued_for_generation"),
        ("queued_for_generation", "generating"),
        ("generating", "queued_for_edit"),
        ("queued_for_edit", "editing"),
        ("editing", "queued_for_review"),
        ("queued_for_review", "reviewing"),
        ("reviewing", "needs_revision"),
        ("needs_revision", "queued_for_generation"),
        ("reviewing", "queued_for_upload"),
        ("queued_for_upload", "uploading"),
        ("uploading", "published"),
        ("uploading", "failed"),
        ("reviewing", "failed"),
    ],
)
def test_valid_transitions_are_allowed(current_status, next_status):
    from core.pipeline.state_machine import RunStatus, can_transition

    assert can_transition(RunStatus(current_status), RunStatus(next_status)) is True


@pytest.mark.parametrize(
    ("current_status", "next_status"),
    [
        ("published", "generating"),
        ("failed", "uploading"),
        ("planned", "published"),
        ("queued_for_edit", "queued_for_generation"),
    ],
)
def test_invalid_transitions_are_rejected(current_status, next_status):
    from core.pipeline.state_machine import RunStatus, can_transition

    assert can_transition(RunStatus(current_status), RunStatus(next_status)) is False
