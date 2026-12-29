from datetime import timedelta

from sqlalchemy import text

from agentflow import database, store


def test_only_one_worker_can_claim_a_run():
    run_id = store.create_run("Goal")
    assert store.claim_run(run_id)
    assert not store.claim_run(run_id)


def test_a_running_run_can_be_retried_only_once_it_is_stuck():
    run_id = store.create_run("Goal")
    store.claim_run(run_id)
    assert not store.get_run(run_id).can_retry
    assert not store.requeue_run(run_id)

    long_ago = database.now() - database.STALE_AFTER - timedelta(minutes=1)
    with database.open_session() as session, session.begin():
        session.get(database.Run, run_id).updated_at = long_ago
    assert store.get_run(run_id).can_retry
    assert store.requeue_run(run_id)


def test_a_database_from_an_older_version_still_opens():
    with database.engine().begin() as connection:
        connection.execute(text("DROP TABLE runs"))
        connection.execute(
            text(
                "CREATE TABLE runs (id VARCHAR(36) PRIMARY KEY, goal TEXT, status VARCHAR(20), "
                "question TEXT, draft TEXT, reply JSON, answer TEXT, error TEXT, "
                "created_at DATETIME, updated_at DATETIME)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO runs VALUES ('old', 'Goal', 'done', '', '', NULL, 'Answer', '', "
                "'2026-12-27 10:00:00', '2026-12-27 10:00:00')"
            )
        )
    store.init_db()
    store.init_db()  # nothing left to change the second time
    run = store.get_run("old")
    assert (run.answer, run.workspace_id, run.plan, run.step) == ("Answer", "", None, 0)
    assert (run.ai_calls, run.cost) == (0, 0)
