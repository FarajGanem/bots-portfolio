import pytest

from support_bot.knowledge import KnowledgeBase, Section, load_sections


def test_splits_documents_by_heading(knowledge):
    section = knowledge.by_id["returns#return-window"]
    assert section.label == "Returns and refunds > Return window"
    assert section.text.startswith("You can return unused items within 30 days")


def test_text_before_the_first_heading_is_kept(tmp_path):
    (tmp_path / "faq.md").write_text("# FAQ\nHello there.\n\n## Hours\nNine to five.\n")
    assert [(s.id, s.text) for s in load_sections(tmp_path)] == [
        ("faq#faq", "Hello there."),
        ("faq#hours", "Nine to five."),
    ]


def test_empty_folder_is_an_error(tmp_path):
    with pytest.raises(ValueError, match="No Markdown content"):
        load_sections(tmp_path)


def test_repeated_heading_is_an_error(tmp_path):
    (tmp_path / "a.md").write_text("## Hours\nOne.\n\n## Hours\nTwo.\n")
    with pytest.raises(ValueError, match="a#hours"):
        load_sections(tmp_path)


def test_search_matches_word_forms(knowledge):
    assert knowledge.search("cancelled orders")[0].section.id == (
        "orders-and-payment#changing-or-cancelling-an-order"
    )


@pytest.mark.parametrize("question", ["", "???", "the of and", "zxcvb"])
def test_search_without_useful_words_finds_nothing(knowledge, question):
    assert knowledge.search(question) == []


def test_synonyms_connect_customer_words_to_document_words():
    sections = [Section("a#a", "A", "Furniture", "Big things."), Section("b#b", "B", "Lamps", "x")]
    assert KnowledgeBase(sections).search("sofas") == []
    found = KnowledgeBase(sections, {"sofa": "furniture"}).search("sofas")
    assert found[0].section.id == "a#a"
