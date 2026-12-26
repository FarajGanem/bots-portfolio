import datetime as dt
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from conftest import DATA, make_lead
from fastapi.testclient import TestClient

from lead_bot.office import LeadOffice
from lead_bot.reader import OfflineReader
from lead_bot.store import Store
from lead_bot.web import MAX_BODY, create_app, sign

SECRET = "a-secret-for-tests"
HOT = make_lead(
    message="We need a new office design for 60 people in March. Budget €80,000. Please call me."
)


@pytest.fixture
def office(settings, store):
    return LeadOffice(settings, OfflineReader(settings), store)


@pytest.fixture
def client(office):
    with TestClient(create_app(office, SECRET), follow_redirects=False) as client:
        yield client


def post(client, body, secret=SECRET, age=0, **headers):
    if not isinstance(body, bytes):
        body = body.model_dump_json().encode()
    stamp = str(int(time.time()) - age)
    signed = {"X-Timestamp": stamp, "X-Signature": sign(secret, stamp, body)}
    return client.post("/leads", content=body, headers={**signed, **headers})


def test_lead_travels_from_form_to_inbox(client, store):
    assert post(client, HOT).status_code == 202
    page = client.get("/").text
    assert "Helen Moss, Brightmill" in page and "Hot" in page
    detail = client.get("/leads/1").text
    assert "Maya" in detail and "+30" in detail and "Budget of 80,000" in detail
    assert "Best regards,\nMaya" in detail

    assert client.post("/leads/1/done", data={"reply": "My own words"}).status_code == 303
    row = store.get(1)
    assert (row.status, row.reply) == ("done", "My own words")
    assert "Answered" in client.get("/").text


def test_same_lead_twice_is_saved_once(client, store):
    assert post(client, HOT).json() == {"status": "saved"}
    assert post(client, HOT).json() == {"status": "already saved"}
    assert len(store.all()) == 1


def test_unsigned_changed_or_old_requests_are_refused(client, store):
    assert client.post("/leads", content=HOT.model_dump_json()).status_code == 401
    assert post(client, HOT, secret="wrong").status_code == 401
    assert post(client, HOT, age=400).status_code == 401
    assert post(client, HOT, age=-400).status_code == 401
    assert post(client, HOT, **{"X-Signature": "é".encode("latin-1")}).status_code == 401
    assert post(client, HOT, **{"X-Timestamp": "soon"}).status_code == 401
    assert store.all() == []


@pytest.mark.parametrize(
    "body",
    [b"not json", b"[]", b'{"id": "1"}', make_lead().model_dump_json().encode()[:-1] + b',"x":1}'],
)
def test_malformed_leads_are_explained(client, body):
    response = post(client, body)
    assert response.status_code == 422
    assert response.json()["errors"]


def test_huge_request_is_refused(client):
    assert post(client, b"x" * (MAX_BODY + 1)).status_code == 413


def test_page_escapes_what_strangers_write(client):
    post(client, make_lead(name="<script>alert(1)</script>", message="</textarea><b>hi</b>"))
    assert "<script>alert" not in client.get("/").text
    assert "</textarea><b>" not in client.get("/leads/1").text


def test_password_protects_every_page(office):
    with TestClient(create_app(office, SECRET, "pass"), follow_redirects=False) as client:
        post(client, HOT)
        assert client.get("/").status_code == 401
        assert client.get("/leads/1").status_code == 401
        assert client.post("/leads/1/done").status_code == 401
        assert client.get("/", auth=("sales", "nope")).status_code == 401
        assert client.get("/", auth=("sales", "pass")).status_code == 200


def test_other_websites_cannot_submit_the_form(client, store):
    post(client, HOT)
    headers = {"Sec-Fetch-Site": "cross-site"}
    assert client.post("/leads/1/done", headers=headers).status_code == 403
    assert store.get(1).status == "open"


def test_missing_lead(client):
    assert client.get("/leads/99").status_code == 404
    assert client.post("/leads/99/done").status_code == 404


def test_late_hot_lead_is_marked(settings):
    clock = [dt.datetime(2026, 12, 1, 9, tzinfo=dt.UTC)]
    store = Store(clock=lambda: clock[0])
    store.add(HOT)
    with TestClient(create_app(LeadOffice(settings, OfflineReader(settings), store), SECRET)) as c:
        assert "late" not in c.get("/").text.split("<main>")[1]
        clock[0] += dt.timedelta(minutes=61)
        assert "61 min, late" in c.get("/").text


def test_waiting_leads_are_finished_after_a_restart(settings, tmp_path):
    first = Store(tmp_path / "leads.db")
    first.add(HOT)
    first.close()
    second = Store(tmp_path / "leads.db")
    with TestClient(create_app(LeadOffice(settings, OfflineReader(settings), second), SECRET)):
        assert second.get(1).status == "open"


def test_one_failing_lead_does_not_stop_the_others(settings, store):
    reader = OfflineReader(settings)
    normal = reader.read

    def read(lead, today):
        if lead.id == "bad":
            raise RuntimeError("boom")
        return normal(lead, today)

    reader.read = read
    store.add(make_lead(id="bad"))
    store.add(make_lead(id="good"))
    LeadOffice(settings, reader, store).process_waiting()
    assert [r.status for r in reversed(store.all())] == ["waiting", "open"]


def test_hot_leads_are_announced_and_a_failure_is_harmless(settings, store):
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200 if len(received) == 1 else 500)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    office = LeadOffice(settings, OfflineReader(settings), store, url)
    store.add(HOT.model_copy(update={"id": "a", "company": "<!channel>"}))
    store.add(make_lead(id="b"))
    store.add(HOT.model_copy(update={"id": "c"}))
    office.process_waiting()
    server.shutdown()
    assert len(received) == 2  # The lead that is not hot is not announced.
    assert "for Maya" in received[0]["text"] and "&lt;!channel&gt;" in received[0]["text"]
    assert store.get(3).status == "open"


def test_sample_leads_are_valid_and_shared_out(office, store):
    from lead_bot.models import LeadIn

    for lead in json.loads((DATA / "leads.json").read_text(encoding="utf-8")):
        store.add(LeadIn(**lead))
    office.process_waiting()
    owners = {r.decision.owner for r in store.all()}
    assert owners == {"Maya", "Jonas", "Priya", "Tom", "Sales manager"}
