from dataclasses import replace

import pytest

from errlineup.models import Site

BIND = Site(
    file="net/server.py",
    line=42,
    function="Server.bind",
    kind="raise",
    label="ValueError",
    message="invalid port <value>",
    conditions=("`self.ready`", "`port > 65535`"),
    trigger="`port > 65535`",
    builtin=True,
    tested=("port",),
    mentioned=("port",),
)


@pytest.mark.milestone("P1.1")
def test_fingerprint_survives_line_moves():
    assert replace(BIND, line=900).fingerprint == BIND.fingerprint


@pytest.mark.milestone("P1.1")
@pytest.mark.parametrize(
    "change",
    [
        {"message": "port <value> is out of range"},
        {"trigger": "`port > 1024`"},
        {"function": "Server.rebind"},
        {"file": "net/other.py"},
        {"label": "TypeError"},
    ],
)
def test_fingerprint_changes_with_anything_that_matters(change):
    assert replace(BIND, **change).fingerprint != BIND.fingerprint


@pytest.mark.milestone("P1.2")
def test_same_words_and_same_condition_are_one_cause():
    read = replace(BIND, function="File.read", message="closed", trigger="`self.closed`")
    write = replace(read, function="File.write")
    assert read.same_cause(write)
    assert write.same_cause(read)


@pytest.mark.milestone("P1.2")
def test_same_words_with_another_condition_are_two_causes():
    assert not BIND.same_cause(replace(BIND, trigger="`port < 0`"))


@pytest.mark.milestone("P1.2")
def test_log_line_before_a_raise_is_one_cause():
    log = replace(BIND, kind="log", label="ERROR", message="bad port")
    assert log.same_cause(BIND)


@pytest.mark.milestone("P1.2")
def test_same_check_with_different_words_elsewhere_is_two_causes():
    port = replace(BIND, function="set_port", message="port is required", trigger="`value is None`")
    host = replace(port, function="set_host", message="host is required")
    assert not port.same_cause(host)


@pytest.mark.milestone("P1.3")
def test_statement_is_what_a_reader_sees():
    assert BIND.statement == "ValueError: invalid port <value>"
    assert replace(BIND, message=None).statement == "ValueError"
    log = replace(BIND, kind="log", label="ERROR", message="payment failed")
    assert log.statement == "ERROR payment failed"


@pytest.mark.milestone("P1.3")
def test_card_says_where_and_when_but_not_the_message_or_file():
    assert BIND.card == "In `Server.bind`, when `self.ready` and `port > 65535`"
    assert "invalid" not in BIND.card
    assert "server.py" not in BIND.card
    assert replace(BIND, conditions=()).card == "In `Server.bind`, with no condition"
    assert replace(BIND, function="", conditions=()).card.startswith("While the module is loading")


def test_silent_means_generic_type_and_no_text():
    assert replace(BIND, message=None).silent
    assert replace(BIND, message="").silent
    assert not BIND.silent
    assert not replace(BIND, message=None, builtin=False, label="OutOfStock").silent
    assert not replace(BIND, message=None, dynamic=True).silent


def test_to_dict_carries_the_derived_fields():
    data = BIND.to_dict()
    assert data["statement"] == BIND.statement
    assert data["card"] == BIND.card
    assert data["fingerprint"] == BIND.fingerprint
    assert data["line"] == 42
