import pytest

from errlineup.witness import OllamaWitness, OpenAIWitness, WitnessError, is_local, read_letter

m = pytest.mark.milestone


@m("P3.5")
@pytest.mark.parametrize(
    "reply",
    ['{"choice": "B"}', ' {"choice":"b"} \n', "B", "b", "(B)", "B.", '"B"', "```json\n{\"choice\": \"B\"}\n```",
     '<think>maybe A? no.</think>{"choice": "B"}', '{"why": "it fits", "choice": "B"}'],
)
def test_clear_answers(reply):
    assert read_letter(reply) == "B"


@m("P3.5")
@pytest.mark.parametrize(
    "reply",
    ["", " ", "E", "AB", "A or B", "The answer is B", "Because of this I pick B", '{"choice": "E"}', '{"choice": ""}',
     '{"choice": null}', '{"answer": "B"}', '{"choice": "A"} {"choice": "B"}', "<think>B", None, 5, ["B"], "ß"],
)
def test_anything_else_is_no_answer(reply):
    assert read_letter(reply) is None


@m("P3.8")
@pytest.mark.parametrize(
    "url", ["http://localhost:11434", "http://127.0.0.1:1", "http://127.8.9.1", "http://[::1]:80", "https://LOCALHOST"]
)
def test_this_machine(url):
    assert is_local(url)
    OllamaWitness("x", url)


@m("P3.8")
@pytest.mark.parametrize(
    "url",
    ["http://example.com", "http://192.168.1.5:11434", "http://0.0.0.0:11434", "http://localhost.example.com",
     "http://127.0.0.1.example.com", "http://localhost@example.com", "http://ollama:11434", "http://[fe80::1]"],
)
@pytest.mark.parametrize("kind", [OllamaWitness, OpenAIWitness])
def test_other_machines_need_permission(url, kind):
    with pytest.raises(WitnessError, match="isn't this machine"):
        kind("x", url)
    kind("x", url, allow_remote=True)


@m("P3.8")
@pytest.mark.parametrize("url", ["localhost:11434", "file:///etc/passwd", "ftp://localhost", "", "http://"])
def test_not_a_web_address(url):
    with pytest.raises(WitnessError, match="isn't a web address"):
        OllamaWitness("x", url, allow_remote=True)
