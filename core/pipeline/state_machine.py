from __future__ import annotations

from enum import Enum


class RunStatus(str, Enum):
    PLANNED = "planned"
    PLANNING = "planning"
    QUEUED_FOR_GENERATION = "queued_for_generation"
    GENERATING = "generating"
    QUEUED_FOR_EDIT = "queued_for_edit"
    EDITING = "editing"
    QUEUED_FOR_REVIEW = "queued_for_review"
    REVIEWING = "reviewing"
    NEEDS_REVISION = "needs_revision"
    QUEUED_FOR_UPLOAD = "queued_for_upload"
    UPLOADING = "uploading"
    PUBLISHED = "published"
    FAILED = "failed"
    ABANDONED = "abandoned"


_ALLOWED_TRANSITIONS: dict[RunStatus, set[RunStatus]] = {
    RunStatus.PLANNED: {RunStatus.PLANNING, RunStatus.FAILED, RunStatus.ABANDONED},
    RunStatus.PLANNING: {RunStatus.QUEUED_FOR_GENERATION, RunStatus.FAILED, RunStatus.ABANDONED},
    RunStatus.QUEUED_FOR_GENERATION: {RunStatus.GENERATING, RunStatus.FAILED},
    RunStatus.GENERATING: {RunStatus.QUEUED_FOR_EDIT, RunStatus.FAILED},
    RunStatus.QUEUED_FOR_EDIT: {RunStatus.EDITING, RunStatus.FAILED},
    RunStatus.EDITING: {RunStatus.QUEUED_FOR_REVIEW, RunStatus.FAILED},
    RunStatus.QUEUED_FOR_REVIEW: {RunStatus.REVIEWING, RunStatus.FAILED},
    RunStatus.REVIEWING: {
        RunStatus.NEEDS_REVISION,
        RunStatus.QUEUED_FOR_UPLOAD,
        RunStatus.FAILED,
    },
    RunStatus.NEEDS_REVISION: {
        RunStatus.QUEUED_FOR_GENERATION,
        RunStatus.FAILED,
        RunStatus.ABANDONED,
    },
    RunStatus.QUEUED_FOR_UPLOAD: {RunStatus.UPLOADING, RunStatus.FAILED},
    RunStatus.UPLOADING: {RunStatus.PUBLISHED, RunStatus.FAILED},
    RunStatus.PUBLISHED: set(),
    RunStatus.FAILED: set(),
    RunStatus.ABANDONED: set(),
}


def can_transition(current_status: RunStatus, next_status: RunStatus) -> bool:
    return next_status in _ALLOWED_TRANSITIONS[current_status]
