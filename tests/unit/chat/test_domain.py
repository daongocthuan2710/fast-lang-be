from fastlang.modules.chat.domain import TITLE_LENGTH, HistoryMessage, select_history, title_from


def user(content: str) -> HistoryMessage:
    return HistoryMessage("user", content)


def tutor(content: str) -> HistoryMessage:
    return HistoryMessage("assistant", content)


def test_title_is_the_first_message_on_one_line():
    assert title_from("  Task 2\n\nlà gì? ") == "Task 2 là gì?"


def test_long_title_is_cut_at_a_word():
    title = title_from("word " * 30)
    assert title.endswith("word…")
    assert len(title) <= TITLE_LENGTH + 1
    assert title_from("x" * 100) == "x" * TITLE_LENGTH + "…"


def test_history_keeps_the_newest_messages_that_fit():
    messages = [user("a" * 5), tutor("b" * 5), user("c" * 5), tutor("d" * 5), user("e" * 5)]
    assert select_history(messages, 15, len) == messages[2:]


def test_history_never_starts_with_an_answer():
    messages = [user("a" * 5), tutor("b" * 5), user("c" * 5)]
    assert select_history(messages, 10, len) == messages[2:]


def test_history_keeps_the_last_message_even_if_it_is_too_long():
    assert select_history([user("a"), user("b" * 50)], 10, len) == [user("b" * 50)]


def test_history_skips_empty_answers():
    assert select_history([user("a"), tutor(""), user("b")], 10, len) == [user("a"), user("b")]
