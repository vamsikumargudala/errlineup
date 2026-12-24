"""The adapters against a server that speaks real HTTP."""

import pytest
from fake_ai import FakeAI

from errlineup.controls import questions
from errlineup.lineup import LETTERS
from errlineup.witness import OllamaWitness, OpenAIWitness, WitnessError

m = pytest.mark.milestone
QUESTION = questions()[1]


@m("P3.7")
def test_ollama_round_trip():
    with FakeAI() as ai:
        witness = OllamaWitness("tiny", ai.url)
        assert witness.identity == "ollama:tiny:latest@abcdef012345"
        assert [witness.pick(q) for q in questions()] == [q.answer for q in questions()]
        path, _, body = ai.requests[-1]
        assert [p for p, _, _ in ai.requests].count("/api/tags") == 1, "the model is looked up once"
    assert path == "/api/chat"
    assert body["stream"] is False
    assert body["options"]["temperature"] == 0
    assert body["format"]["properties"]["choice"]["enum"] == list(LETTERS)
    assert body["messages"][1]["content"] == questions()[-1].text


@m("P3.7")
def test_openai_round_trip(monkeypatch):
    monkeypatch.setenv("ERRLINEUP_API_KEY", "k-123")
    with FakeAI() as ai:
        witness = OpenAIWitness("tiny", ai.url + "/v1/")
        assert witness.identity == f"openai:tiny@{ai.url}"
        assert witness.pick(QUESTION) == QUESTION.answer
        path, headers, body = ai.requests[-1]
    assert path == "/v1/chat/completions"
    assert headers["Authorization"] == "Bearer k-123"
    assert body["response_format"]["json_schema"]["schema"]["additionalProperties"] is False


@m("P3.7")
def test_the_api_key_is_never_sent_to_ollama(monkeypatch):
    monkeypatch.setenv("ERRLINEUP_API_KEY", "k-123")
    with FakeAI() as ai:
        OllamaWitness("tiny", ai.url).pick(QUESTION)
        assert "Authorization" not in ai.requests[-1][1]


@m("P3.7")
def test_thinking_is_switched_off_and_another_refusal_is_final():
    with FakeAI() as ai:
        OllamaWitness("tiny", ai.url).pick(QUESTION)
        assert ai.requests[-1][2]["think"] is False
        ai.trouble = "refuse"
        before = len(ai.requests)
        with pytest.raises(WitnessError, match="bad request"):
            OllamaWitness("tiny", ai.url).pick(QUESTION)
        assert len(ai.requests) == before + 1


@m("P3.7")
def test_models_without_a_thinking_switch_are_asked_again_without_it():
    with FakeAI(trouble="no think") as ai:
        witness = OllamaWitness("tiny", ai.url)
        assert witness.pick(QUESTION) == QUESTION.answer
        assert witness.pick(QUESTION) == QUESTION.answer
        assert ["think" in b for _, _, b in ai.requests] == [True, False, False]


@m("P3.7")
def test_servers_without_structured_replies_are_asked_again_without_them():
    with FakeAI(trouble="no schema") as ai:
        witness = OpenAIWitness("tiny", ai.url)
        assert witness.pick(QUESTION) == QUESTION.answer
        assert witness.pick(QUESTION) == QUESTION.answer
        assert ["response_format" in b for _, _, b in ai.requests] == [True, False, False]
        assert all(b["temperature"] == 0 for _, _, b in ai.requests), "only what was refused is left out"


@m("P3.7")
def test_models_that_take_no_temperature_are_asked_without_it():
    with FakeAI(trouble="picky") as ai:
        witness = OpenAIWitness("tiny", ai.url)
        assert witness.pick(QUESTION) == QUESTION.answer
        assert witness.pick(QUESTION) == QUESTION.answer
        sent = [body.keys() & {"temperature", "seed", "response_format"} for _, _, body in ai.requests]
    everything, no_temperature = {"temperature", "seed", "response_format"}, {"seed", "response_format"}
    assert sent == [everything, no_temperature, {"response_format"}, {"response_format"}]


@m("P3.7")
def test_thinking_is_switched_off_in_both_ways_that_servers_know():
    with FakeAI() as ai:
        OpenAIWitness("tiny", ai.url).pick(QUESTION)
        body = ai.requests[-1][2]
    assert body["reasoning_effort"] == "none"
    assert body["chat_template_kwargs"] == {"enable_thinking": False}


@m("P3.7")
def test_a_server_that_does_not_say_what_it_dislikes_gets_fewer_options_each_time():
    with FakeAI(trouble="tight-lipped") as ai:
        witness = OpenAIWitness("tiny", ai.url)
        assert witness.pick(QUESTION) == QUESTION.answer
        assert witness.pick(QUESTION) == QUESTION.answer
        extras = [len(body.keys() - {"model", "messages"}) for _, _, body in ai.requests]
    assert extras == [5, 4, 3, 2, 1, 0, 0], "what works is remembered"


@m("P3.7")
@pytest.mark.parametrize("kind", [OllamaWitness, OpenAIWitness])
@pytest.mark.parametrize(
    ("trouble", "says"),
    [
        ("crash", r"answered HTTP 500: .*out of memory"),
        ("refuse", r"answered HTTP 400: .*bad request"),
        ("html", "isn't JSON"),
        ("list", "sent a list where an object belongs"),
        ("huge", "more than 1000000 bytes"),
        ("hang up", "lost the connection|can't reach"),
        ("slow", "no answer within 0.3 seconds"),
    ],
)
def test_every_failure_is_a_clear_error(kind, trouble, says):
    with FakeAI(trouble=trouble) as ai, pytest.raises(WitnessError, match=says):
        kind("tiny", ai.url, timeout=0.3).pick(QUESTION)


@m("P3.7")
@pytest.mark.parametrize("kind", [OllamaWitness, OpenAIWitness])
def test_an_empty_reply_is_no_answer(kind):
    with FakeAI(trouble="empty") as ai:
        assert kind("tiny", ai.url).pick(QUESTION) is None


@m("P3.7")
def test_missing_model_and_missing_server():
    with FakeAI() as ai, pytest.raises(WitnessError, match="ollama pull other"):
        _ = OllamaWitness("other", ai.url).identity
    with pytest.raises(WitnessError, match=r"can't reach Ollama at .* `ollama serve`"):
        _ = OllamaWitness("tiny", ai.url).identity


@m("P3.8")
def test_a_redirect_to_another_host_is_not_followed():
    with FakeAI(trouble="redirect") as ai, pytest.raises(WitnessError, match="answered HTTP 302"):
        _ = OllamaWitness("tiny", ai.url).identity


@m("P3.8")
def test_a_proxy_in_the_environment_is_bypassed_for_this_machine(monkeypatch):
    for name in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)
    with FakeAI() as ai:
        assert OllamaWitness("tiny", ai.url).pick(QUESTION) == QUESTION.answer
