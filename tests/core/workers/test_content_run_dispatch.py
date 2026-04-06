from core.workers.content_run_dispatch import task_name_for_stage


def test_task_name_for_stage_maps_each_queue_stage():
    assert task_name_for_stage("queued_for_generation") == "core.workers.videogen_worker.generate_content_run_video"
    assert task_name_for_stage("queued_for_edit") == "core.workers.videogen_worker.edit_content_run_video"
    assert task_name_for_stage("queued_for_review") == "core.workers.analytics_worker.review_content_run_video"
    assert task_name_for_stage("queued_for_upload") == "core.workers.publish_worker.upload_content_run_to_youtube"


def test_task_name_for_stage_rejects_unknown_stage():
    import pytest

    with pytest.raises(KeyError):
        task_name_for_stage("queued_for_magic")
