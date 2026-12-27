from datetime import timedelta

from agentflow import store


def test_only_one_worker_can_claim_a_run():
    run_id = store.create_run("Goal")
    assert store.claim_run(run_id)
    assert not store.claim_run(run_id)


def test_a_running_run_can_be_retried_only_once_it_is_stuck():
    run_id = store.create_run("Goal")
    store.claim_run(run_id)
    assert not store.get_run(run_id).can_retry
    assert not store.requeue_run(run_id)

    long_ago = store._now() - store.STALE_AFTER - timedelta(minutes=1)
    with store.Session(store._engine()) as session, session.begin():
        session.get(store.Run, run_id).updated_at = long_ago
    assert store.get_run(run_id).can_retry
    assert store.requeue_run(run_id)
