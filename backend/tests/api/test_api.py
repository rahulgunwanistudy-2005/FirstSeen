import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from firstseen.api.app import create_app
from firstseen.config import Settings
from tests.factories import eml

HERO = "26-0418"


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    db = tmp_path_factory.mktemp("db") / "api.db"
    settings = Settings(
        database_url=f"sqlite:///{db}",
        gemini_api_key="",
        replay_only=True,
        seed_demo=True,
        cors_origins="http://localhost:3000",
    )
    with TestClient(create_app(settings)) as c:
        yield c


def wait(client: TestClient, job_id: str) -> dict[str, Any]:
    for _ in range(100):
        job: dict[str, Any] = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in {"done", "failed"}:
            return job
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def test_health(client: TestClient) -> None:
    body = client.get("/health").json()
    assert body["status"] == "ok" and body["models"] == "replay"


def test_demo_files_seeded_with_verdicts(client: TestClient) -> None:
    files = {f["file_id"]: f["status"] for f in client.get("/api/files").json()}
    assert files[HERO] == "hold"
    assert files["26-0440"] == "clear"
    assert files["26-0452"] == "review"


def test_hero_verdict_traces_the_new_number(client: TestClient) -> None:
    analysis = client.get(f"/api/files/{HERO}").json()["analysis"]
    first = analysis["verdict"]["findings"][0]
    assert first["display"] == "(832) 555-0199"
    assert "Call me on my cell 832-555-0199" in first["quote"]
    assert first["on_file"]["display"] == "(281) 555-0110"
    assert analysis["ledger"]["chain_ok"] is True
    assert analysis["warnings"] == []


def test_release_is_refused_while_held(client: TestClient) -> None:
    response = client.post(f"/api/files/{HERO}/release", json={"by": "maya@example"})
    assert response.status_code == 409
    assert response.json()["status"] == "hold"


def test_verification_through_a_new_number_is_rejected(client: TestClient) -> None:
    job = client.post(
        f"/api/files/{HERO}/verifications",
        json={
            "kind": "phone",
            "value": "832-555-0199",
            "verified_via": "832-555-0199",
            "by": "maya@cedarlinetitle.example",
        },
    ).json()["job_id"]
    assert wait(client, job)["status"] == "done"
    analysis = client.get(f"/api/files/{HERO}").json()["analysis"]
    assert analysis["verdict"]["status"] == "hold"
    assert analysis["ledger"]["events"][-1]["type"] == "verification_rejected"


def test_review_queue_and_resolution(client: TestClient) -> None:
    queue = client.get("/api/review-queue").json()
    item = next(i for i in queue if i["file_id"] == "26-0452")
    assert item["confidence"] is not None and item["confidence"] < 0.8
    job = client.post(
        "/api/files/26-0452/reviews",
        json={
            "key": item["key"],
            "payment_contact": False,
            "by": "maya@cedarlinetitle.example",
            "note": "Seller's office assistant; not a payment contact.",
        },
    ).json()["job_id"]
    wait(client, job)
    assert client.get("/api/files/26-0452").json()["analysis"]["verdict"]["status"] == "clear"
    assert (
        client.post("/api/files/26-0452/release", json={"by": "maya@example"}).json()["released"]
        is True
    )


def test_upload_is_idempotent_and_new_mail_reanalyses(client: TestClient) -> None:
    raw = eml(
        "Please call 346-555-0181 to confirm my new account 99887766551.",
        sender="Desmond Okafor <desmond.okafor@brightinbox.example>",
        day=20,
        message_id="<upload-test@example>",
    )
    first = client.post(
        "/api/files/26-0440/messages", files=[("files", ("new.eml", raw, "message/rfc822"))]
    ).json()
    again = client.post(
        "/api/files/26-0440/messages", files=[("files", ("new.eml", raw, "message/rfc822"))]
    ).json()
    assert (first["added"], again["added"], again["duplicates"]) == (1, 0, 1)
    wait(client, again["job_id"])
    analysis = client.get("/api/files/26-0440").json()["analysis"]
    assert analysis["verdict"]["status"] == "hold"
    assert analysis["ledger"]["history"] in {"appended", "unchanged"}


def test_bad_mail_is_a_422(client: TestClient) -> None:
    response = client.post(
        "/api/files/26-0440/messages",
        files=[("files", ("x.eml", b"no headers here", "message/rfc822"))],
    )
    assert response.status_code == 422


def test_packet_and_audit(client: TestClient) -> None:
    pdf = client.get(f"/api/files/{HERO}/packet.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    audit = client.get(f"/api/files/{HERO}/audit.json").json()
    assert any(row["action"] == "release_blocked" for row in audit["audit_log"])


def test_unknown_file_is_404(client: TestClient) -> None:
    assert client.get("/api/files/nope").status_code == 404


def test_create_file_validates(client: TestClient) -> None:
    bad = client.post("/api/files", json={"file_id": "bad id!", "property_address": "x"})
    assert bad.status_code == 422
    ok = client.post(
        "/api/files",
        json={
            "file_id": "26-9001",
            "property_address": "1 Test Rd",
            "officer": "maya@example",
            "internal_domains": ["cedarlinetitle.example"],
            "anchors": [
                {
                    "kind": "phone",
                    "value": "(713) 555-0142",
                    "party": "title_company",
                    "party_name": "Cedarline",
                }
            ],
        },
    )
    assert ok.status_code == 201


def test_demo_cache_file_is_bundled() -> None:
    path = Path(__file__).parents[2] / "src/firstseen/demo/data/model_cache.jsonl"
    assert path.exists() and path.stat().st_size > 0
