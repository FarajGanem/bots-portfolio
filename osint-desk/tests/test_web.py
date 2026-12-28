import time

import pytest
from fastapi.testclient import TestClient
from test_pipeline import make_desk

from osint_desk.web import create_app


@pytest.fixture
def client(tmp_path):
    app = create_app(make_desk, tmp_path, "offline")
    with TestClient(app, base_url="http://127.0.0.1") as found:
        yield found


def test_from_task_to_report(client):
    form = {"task": "What closed the port?", "days": "30", "language": "en"}
    answer = client.post("/tasks", data=form, follow_redirects=False)
    page = answer.headers["location"]
    assert answer.status_code == 303
    for _ in range(100):
        text = client.get(page).text
        if "<iframe" in text:
            break
        time.sleep(0.05)
    assert "Sources for Excel" in text
    report = client.get(f"{page}/report.html")
    assert "crane fell" in report.text
    assert "default-src 'none'" in report.headers["content-security-policy"]
    assert client.get(f"{page}/sources.csv").status_code == 200
    assert client.get(f"{page}/run.json").status_code == 404
    assert page in client.get("/").text


def test_requests_from_elsewhere_are_refused(client):
    form = {"task": "What closed the port?"}
    hostile = {"sec-fetch-site": "cross-site"}
    assert client.post("/tasks", data=form, headers=hostile).status_code == 403
    assert client.get("/", headers={"host": "evil.example"}).status_code == 400


def test_wrong_input(client):
    assert client.post("/tasks", data={"task": "x"}).status_code == 422
    assert client.post("/tasks", data={"task": "long enough", "days": "0"}).status_code == 422
    assert client.get("/reports/..%2f..%2fetc").status_code == 404
    assert client.get("/reports/none").status_code == 404
    assert client.get("/health").json() == {"status": "ok"}
