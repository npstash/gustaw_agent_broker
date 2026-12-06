"""The language of the replies: one mechanism in the broker for all agents."""
from __future__ import annotations

from gustaw_agent_broker_service.language import ReplyLanguages, detector

POLISH = "Zmieniłem konfigurację i testy przechodzą bez błędów."
ENGLISH = "I changed the configuration and the tests pass."


def fixed(answers: dict[str, str | None]) -> ReplyLanguages:
    return ReplyLanguages(lambda text: answers.get(text), "en", 4)


def test_first_reply_and_short_replies_keep_the_current_language() -> None:
    languages = fixed({POLISH: "pl", "OK": "pl", "Tak.": "pl"})
    assert languages.language("claude", "s1", "c1", "OK") == "en"              # short: the default
    assert languages.language("claude", "s1", "c2", POLISH) == "pl"
    assert languages.language("claude", "s1", "c3", "Tak.") == "pl"            # short: the current language
    assert languages.language("claude", "s1", "c4", ENGLISH) == "pl"           # below the threshold: kept
    assert languages.language("claude", "s2", "c5", "OK") == "en"              # each session has its own


def test_replay_gets_the_same_language() -> None:
    languages = fixed({POLISH: "pl", ENGLISH: "en"})
    assert languages.language("claude", "s1", "c1", POLISH) == "pl"
    assert languages.language("claude", "s1", "c1", POLISH) == "pl"
    assert languages.language("claude", "s1", "c2", ENGLISH) == "en"


def test_slash_command_reply_is_en_and_keeps_the_current_language() -> None:
    languages = fixed({POLISH: "pl", "Model zmieniony na opus i gotowe.": "pl"})
    assert languages.language("claude", "s1", "c1", POLISH) == "pl"
    languages.note_command("claude", "s1", "c2", "/model opus")
    assert languages.language("claude", "s1", "c2", "Model zmieniony na opus i gotowe.") == "en"
    assert languages.language("claude", "s1", "c3", "Dobrze.") == "pl"


def test_forget_resets_the_session() -> None:
    languages = fixed({POLISH: "pl"})
    languages.language("claude", "s1", "c1", POLISH)
    languages.forget("claude", "s1")
    assert languages.language("claude", "s1", "c2", "OK") == "en"


def test_real_detector() -> None:
    detect = detector(("en", "pl"), 0.70)
    assert detect(POLISH) == "pl" and detect(ENGLISH) == "en" and detect("  ") is None
