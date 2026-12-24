"""The scanner and the findings together, on a small project with planted problems."""

import pytest

from errlineup.findings import find
from errlineup.scanner import scan


@pytest.mark.milestone("P2.8")
def test_finds_the_planted_problems_and_nothing_else(shop):
    result = scan(shop)
    assert result.problems == []
    found = [(f.code, [s.location for s in f.sites]) for f in find(result.sites)]
    assert found == [
        ("twin", ["shop/cart.py:21", "shop/cart.py:39"]),
        ("withheld", ["shop/cart.py:21"]),
        ("silent", ["shop/cart.py:34"]),
        ("withheld", ["shop/cart.py:43"]),
        ("twin", ["shop/cart.py:49", "shop/checkout.py:31"]),
        ("withheld", ["shop/checkout.py:25"]),
    ]


@pytest.mark.milestone("P2.8")
@pytest.mark.milestone("P2.2")
def test_reads_messages_across_files(shop):
    statements = {s.statement for s in scan(shop).sites}
    assert "OutOfStock: only <value> of <value> left, <value> were ordered" in statements
    assert "PaymentDeclined: the bank declined the card" in statements
    assert "ValueError: a cart can hold 50 different products, remove one first" in statements


@pytest.mark.milestone("P2.8")
def test_the_same_scan_gives_the_same_result(shop):
    assert scan(shop).sites == scan(shop).sites


@pytest.mark.milestone("P2.7")
def test_broken_files_are_reported_and_the_rest_is_scanned(tmp_path):
    (tmp_path / "good.py").write_text('raise ValueError("x")\n')
    (tmp_path / "broken.py").write_text("def oops(:\n")
    (tmp_path / "nulls.py").write_bytes(b"x = 1\0\n")
    (tmp_path / "encoding.py").write_bytes(b"# coding: utf-8\nx = '\xff\xfe'\n")
    (tmp_path / "deep.py").write_text("x = " + "(" * 5000 + ")" * 5000)
    (tmp_path / "long.py").write_text("x = " + "+".join(["y"] * 20000) + "\nif x + " + "+".join(["y"] * 20000)
                                      + ':\n    raise ValueError("long")\n')
    result = scan(tmp_path)
    assert "good.py" in {s.file for s in result.sites}
    assert {"broken.py", "nulls.py", "encoding.py", "deep.py"} <= {p.file for p in result.problems}
    assert all(p.reason for p in result.problems)
    broken = next(p for p in result.problems if p.file == "broken.py")
    assert broken.line == 1
    assert "syntax error" in broken.reason


@pytest.mark.milestone("P2.7")
def test_a_missing_folder_is_a_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="no such file or folder"):
        scan(tmp_path / "nowhere")


@pytest.mark.milestone("P2.7")
def test_odd_but_valid_files_are_fine(tmp_path):
    (tmp_path / "empty.py").write_text("")
    (tmp_path / "bom.py").write_bytes(b"\xef\xbb\xbfraise ValueError('x')\n")
    (tmp_path / "latin.py").write_bytes("# coding: latin-1\nraise ValueError('café fermé')\n".encode("latin-1"))
    result = scan(tmp_path)
    assert result.problems == []
    assert [s.statement for s in result.sites] == ["ValueError: x", "ValueError: café fermé"]
