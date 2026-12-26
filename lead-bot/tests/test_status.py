from conftest import make_lead

from lead_bot.office import LeadOffice
from lead_bot.reader import OfflineReader
from lead_bot.status import summary
from lead_bot.store import Store

HOT = "We need desks for 60 people in March. Our budget is 80,000. Can someone call me this week?"


def test_a_missing_database_is_not_created(tmp_path):
    path = tmp_path / "none.db"
    assert summary(path, "offline")["attention"] == []
    assert not path.exists()


def test_hot_leads_wait_until_they_are_answered(tmp_path, settings):
    path = tmp_path / "leads.db"
    store = Store(path)
    store.add(make_lead(id="1", message=HOT))
    store.add(
        make_lead(
            id="2",
            email="job@mail.example",
            message="Please find my CV attached. I would like to apply for a job.",
        )
    )
    LeadOffice(settings, OfflineReader(settings), store).process_waiting()
    found = summary(path, "offline")
    assert found["counts"][0] == {"label": "hot", "value": 1}
    [item] = found["attention"]
    assert item["title"] == "Hot lead: Helen Moss, Brightmill"
    assert item["page"] == "/leads/1"
    store.finish(1, "Answered")
    store.close()
    found = summary(path, "offline")
    assert found["attention"] == [] and found["counts"][2]["value"] == 1
