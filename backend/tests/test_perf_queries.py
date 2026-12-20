"""
Query-count regression tests ensuring list endpoints do not exhibit N+1 queries.
"""
from __future__ import annotations

from sqlalchemy import event

from app.db.database import engine as app_engine


def _count_queries(fn):
    queries = []

    def listener(conn, cursor, statement, parameters, context, executemany):
        queries.append(statement)

    event.listen(app_engine, "before_cursor_execute", listener)
    try:
        result = fn()
    finally:
        event.remove(app_engine, "before_cursor_execute", listener)
    return result, len(queries)


def test_list_notes_avoids_n_plus_one(client):
    p = client.post("/api/v1/patients/", json={"name": "Perf Patient"}).json()
    for i in range(25):
        client.post(
            "/api/v1/notes/",
            json={
                "patient_id": p["id"],
                "raw_text": f"Patient has Hypertension and takes Lisinopril 10mg daily visit {i}.",
            },
        )

    resp, query_count = _count_queries(lambda: client.get("/api/v1/notes/?per_page=50"))
    assert resp.status_code == 200
    assert resp.json()["total"] == 25
    # COUNT + SELECT notes + batched latest ExtractionJob subquery (<= 4 queries)
    assert query_count <= 4, f"Expected <=4 SQL queries, got {query_count}"


def test_list_patients_avoids_n_plus_one(client):
    for i in range(25):
        p = client.post("/api/v1/patients/", json={"name": f"Patient {i}"}).json()
        client.post(
            "/api/v1/notes/",
            json={
                "patient_id": p["id"],
                "raw_text": f"Routine clinic evaluation note for patient {i}.",
            },
        )

    resp, query_count = _count_queries(lambda: client.get("/api/v1/patients/?per_page=50"))
    assert resp.status_code == 200
    assert resp.json()["total"] == 25
    # COUNT + SELECT patients + batched note counts (<= 4 queries)
    assert query_count <= 4, f"Expected <=4 SQL queries, got {query_count}"


def test_patient_notes_avoids_n_plus_one(client):
    p = client.post("/api/v1/patients/", json={"name": "History Patient"}).json()
    for i in range(20):
        client.post(
            "/api/v1/notes/",
            json={
                "patient_id": p["id"],
                "raw_text": f"Follow-up history clinical note entry number {i}.",
            },
        )

    resp, query_count = _count_queries(
        lambda: client.get(f"/api/v1/patients/{p['id']}/notes?per_page=50")
    )
    assert resp.status_code == 200
    assert resp.json()["total"] == 20
    # patient lookup + COUNT + SELECT notes + batched latest ExtractionJob (<= 5 queries)
    assert query_count <= 5, f"Expected <=5 SQL queries, got {query_count}"
