"""The store against a real database file on disk."""

import sqlite3
import threading

import pytest

from errlineup.store import Store, StoreError


@pytest.mark.milestone("P1.4")
def test_everything_survives_a_reopen(tmp_path):
    path = tmp_path / "results.db"
    with Store(path) as store:
        store.put_answer("k1", "ollama:x", "B")
        store.put_answer("k2", "ollama:x", None)
        store.save_run("/src", {"n": 1})
        store.save_run("/src", {"n": 2})
        store.save_run("/other", {"n": 3})
        store.add_play("abc", True)
        store.add_play("abc", False)
    with Store(path) as store:
        assert store.get_answer("k1") == (True, "B")
        assert store.get_answer("k2") == (True, None)
        assert store.get_answer("k3") == (False, None)
        assert store.latest_run("/src") == {"n": 2}
        assert store.latest_run("/nowhere") is None
        assert store.plays() == [("abc", True), ("abc", False)]


@pytest.mark.milestone("P1.4")
def test_many_threads_can_write(tmp_path):
    with Store(tmp_path / "results.db") as store:
        def work(n):
            for i in range(50):
                store.put_answer(f"{n}-{i}", "w", "A")

        threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        assert all(store.get_answer(f"{n}-{i}") == (True, "A") for n in range(8) for i in range(50))


@pytest.mark.milestone("P1.4")
def test_new_folder_is_kept_out_of_git_and_an_existing_one_is_left_alone(tmp_path):
    Store(tmp_path / ".errlineup" / "results.db").close()
    assert (tmp_path / ".errlineup" / ".gitignore").read_text() == "*\n"
    Store(tmp_path / "results.db").close()
    assert not (tmp_path / ".gitignore").exists()
    Store(tmp_path / "a" / "deep" / "place" / "results.db").close()
    assert (tmp_path / "a" / "deep" / "place" / "results.db").is_file()


@pytest.mark.milestone("P1.5")
def test_newer_database_is_refused_and_left_untouched(tmp_path):
    path = tmp_path / "results.db"
    db = sqlite3.connect(path)
    db.execute("PRAGMA user_version = 99")
    db.close()
    with pytest.raises(StoreError, match=r"newer errlineup \(format 99, this version reads 1\)"):
        Store(path)
    assert sqlite3.connect(path).execute("PRAGMA user_version").fetchone() == (99,)


@pytest.mark.milestone("P1.5")
def test_a_file_that_is_not_a_database_is_refused_and_left_untouched(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_text("shopping list\n" * 200)
    with pytest.raises(StoreError, match=r"can't open the results database .*notes\.txt"):
        Store(path)
    assert path.read_text().startswith("shopping list")


@pytest.mark.milestone("P1.5")
def test_a_folder_that_cannot_be_created_is_a_clear_error(tmp_path):
    (tmp_path / "file").write_text("")
    with pytest.raises(StoreError, match="can't create"):
        Store(tmp_path / "file" / "sub" / "results.db")
