from core.queueing import should_fail_orphaned_job


def test_should_fail_orphaned_job_when_over_grace_and_orphaned() -> None:
    assert should_fail_orphaned_job(
        status="queued",
        age_seconds=30,
        grace_seconds=20,
        queue_health="orphaned",
    )


def test_should_not_fail_orphaned_job_before_grace() -> None:
    assert not should_fail_orphaned_job(
        status="queued",
        age_seconds=5,
        grace_seconds=20,
        queue_health="orphaned",
    )


def test_should_not_fail_orphaned_job_when_not_queued() -> None:
    assert not should_fail_orphaned_job(
        status="running",
        age_seconds=30,
        grace_seconds=20,
        queue_health="orphaned",
    )
