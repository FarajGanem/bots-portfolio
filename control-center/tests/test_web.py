import re

import pytest
from fastapi.testclient import TestClient

from control_center.web import create_app

NAME = "fake-bot"


@pytest.fixture
def browser(center):
    with TestClient(create_app(center), base_url="http://127.0.0.1:8700") as client:
        center.refresh(NAME)
        yield client


def test_the_overview_shows_bots_and_what_waits(browser):
    page = browser.get("/").text
    assert "Fake bot" in page and "Needs setup" in page
    assert "Look at &lt;this&gt;" in page and "<this>" not in page


@pytest.mark.parametrize("path", ["/", f"/bots/{NAME}", "/claude", "/activity"])
def test_every_page_opens_with_a_strict_policy(browser, path):
    answer = browser.get(path)
    assert answer.status_code == 200
    assert "default-src 'self'" in answer.headers["content-security-policy"]
    # With "no-referrer", browsers send forms with the origin "null", which is refused.
    assert answer.headers["referrer-policy"] == "same-origin"
    # Inline scripts and styles would be blocked by that policy.
    assert " style=" not in answer.text and "onclick" not in answer.text


@pytest.mark.parametrize(
    "headers",
    [
        {"host": "evil.example:8700"},
        {"host": "127.0.0.1"},
        {"origin": "http://evil.example"},
        {"origin": "http://127.0.0.1:8000"},
        {"origin": "null"},
        {"sec-fetch-site": "cross-site"},
        {"sec-fetch-site": "same-site"},
    ],
)
def test_other_websites_cannot_give_orders(browser, center, headers):
    answer = browser.post(f"/bots/{NAME}/tasks/echo", data={"text": "x"}, headers=headers)
    assert answer.status_code == 403
    assert center.store.runs() == []


def test_a_foreign_host_name_cannot_even_read(browser):
    assert browser.get("/", headers={"host": "evil.example:8700"}).status_code == 403


def test_running_a_task_shows_the_result(browser):
    page = browser.post(f"/bots/{NAME}/tasks/echo", data={"text": "good morning"})
    assert re.search(r"/runs/\d+$", str(page.url).split("?")[0])
    assert "good morning" in page.text and "Done" in page.text


def test_uploading_files_and_downloading_the_result(browser):
    files = [("files", ("a.pdf", b"1")), ("files", ("b.pdf", b"2"))]
    page = browser.post(f"/bots/{NAME}/tasks/read", files=files)
    assert "Download list.txt" in page.text
    answer = browser.get(f"/bots/{NAME}/files/list.txt")
    assert answer.text == "a.pdf b.pdf"
    assert answer.headers["content-disposition"].startswith("attachment")


def test_mistakes_are_explained(browser):
    page = browser.post(f"/bots/{NAME}/tasks/echo", data={"text": ""})
    assert "Fill in: Text." in page.text
    page = browser.post(f"/bots/{NAME}/service/start")
    assert "Fill in first: Token." in page.text
    assert "There is no bot" in browser.get("/bots/nobody").text


def test_secrets_are_saved_but_never_shown(browser, center):
    page = browser.post(f"/bots/{NAME}/settings", data={"TOKEN": "my-secret", "MODEL": "big"})
    assert "Settings saved." in page.text
    assert "my-secret" not in page.text and 'value="big"' in page.text
    # Saving again with an empty secret keeps it. An empty normal setting returns to its default.
    browser.post(f"/bots/{NAME}/settings", data={"TOKEN": "", "MODEL": ""})
    assert center.settings.get(f"bot:{NAME}", "TOKEN") == "my-secret"
    assert center.settings.get(f"bot:{NAME}", "MODEL") == ""
    browser.post(f"/bots/{NAME}/settings", data={"clear:TOKEN": "on"})
    assert center.settings.get(f"bot:{NAME}", "TOKEN") == ""


def test_key_and_budgets(browser, center):
    form = {"api_key": "sk-real-key", "budget:total": "25", f"budget:{NAME}": "2.5"}
    page = browser.post("/claude", data=form)
    assert "sk-real-key" not in page.text
    assert center.budget() == 25 and center.budget(NAME) == 2.5
    assert not center.uses_claude(NAME)  # The box was not ticked.
    browser.post("/claude", data={"budget:total": "0", f"on:{NAME}": "on"})
    assert center.budget() == 0 and center.budget(NAME) is None
    assert center.uses_claude(NAME) and center.over_budget(NAME)
    for wrong in ("-1", "nan", "lots", "1e99"):
        browser.post("/claude", data={"budget:total": wrong})
        assert center.budget() == 0


def test_the_chart_and_table_show_usage(browser, center):
    center.store.add_usage(NAME, "claude-opus-5-6", 1200, 50, 5800)
    page = browser.get("/claude").text
    assert "1,200" in page and page.count("$0.0058") >= 3


def test_dismissing_an_item(browser):
    page = browser.post(f"/bots/{NAME}/dismiss", data={"item": "a", "from": "overview"})
    assert "Look at" not in page.text


def test_a_message_cannot_be_put_in_a_link(browser):
    assert "Pay now" not in browser.get("/?m=Pay now").text
