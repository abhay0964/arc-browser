"""Tests for SQLite storage and TTL cache."""

from pathlib import Path

from arc.storage.db import ArcStorage


def test_storage_lifecycle(tmp_path: Path):
    db = ArcStorage(db_path=tmp_path / "test_arc.db")
    assert db.health_check() is True

    job_id = db.create_job("test topic", depth="deep")
    assert db.get_job(job_id)["status"] == "running"

    db.save_sources(
        job_id,
        [
            {
                "url": "https://example.com/a",
                "normalized_url": "https://example.com/a",
                "title": "Example A",
                "provider": "brave",
                "relevance_score": 0.9,
            }
        ],
    )
    sources = db.get_sources(job_id)
    assert len(sources) == 1
    assert sources[0]["title"] == "Example A"

    db.save_research_result(job_id, {"research_id": job_id, "query": "test topic", "summary": "ok"})
    db.update_job(job_id, status="completed", summary="ok")
    assert db.get_job(job_id)["status"] == "completed"
    assert db.get_research_result(job_id)["summary"] == "ok"


def test_storage_cache_ttl_and_clear(tmp_path: Path):
    db = ArcStorage(db_path=tmp_path / "cache_test.db")
    db.cache_set("k1", {"v": 1}, namespace="search", ttl_seconds=60)
    assert db.cache_get("k1", namespace="search") == {"v": 1}

    db.cache_set("expired", {"v": 2}, namespace="search", ttl_seconds=-1)
    assert db.cache_get("expired", namespace="search") is None

    stats = db.cache_stats()
    assert stats["cache_entries"] == 1
    cleared = db.clear_cache()
    assert cleared["cache_entries_deleted"] == 1
