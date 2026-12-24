import pytest

from errlineup.config import Config, ConfigError, load

m = pytest.mark.milestone


def write(folder, text):
    (folder / "pyproject.toml").write_text(text)
    return folder


@m("P4.4")
def test_no_file_or_no_table_means_defaults(tmp_path):
    assert load(tmp_path) == Config()
    assert load(write(tmp_path, '[project]\nname = "x"\n')) == Config()


@m("P4.4")
def test_every_setting_is_read_from_the_nearest_file(tmp_path):
    write(tmp_path, """
        [tool.errlineup]
        exclude = ["legacy/"]
        logs = false
        strict = true
        baseline = "ci/accepted.json"
        api = "openai"
        model = "m"
        url = "http://127.0.0.1:9"
    """)
    deep = tmp_path / "src" / "pkg"
    deep.mkdir(parents=True)
    (deep / "a.py").write_text("")
    expected = Config(exclude=["legacy/"], logs=False, strict=True, baseline=str(tmp_path / "ci/accepted.json"),
                      api="openai", model="m", url="http://127.0.0.1:9")
    assert load(deep) == load(deep / "a.py") == expected
    write(deep, "[tool.errlineup]\n")
    assert load(deep) == Config(), "the nearer file wins"


@m("P4.4")
@pytest.mark.parametrize(
    ("line", "says"),
    [
        ("modle = 'x'", "unknown setting 'modle'"),
        ("allow_remote = true", "unknown setting 'allow_remote'"),
        ("exclude = 'legacy'", "exclude must be a list of patterns, got 'legacy'"),
        ("exclude = [1]", "exclude must be a list of patterns"),
        ("logs = 'no'", "logs must be true or false, got 'no'"),
        ("strict = 1", "strict must be true or false"),
        ("api = 'bedrock'", "api must be ollama or openai"),
        ("model = 5", "model must be text, got 5"),
        ("url = ", "can't read"),
    ],
)
def test_a_bad_setting_is_named(tmp_path, line, says):
    write(tmp_path, f"[tool.errlineup]\n{line}\n")
    with pytest.raises(ConfigError, match=says):
        load(tmp_path)


@m("P4.4")
def test_a_table_that_is_not_a_table(tmp_path):
    with pytest.raises(ConfigError, match="must be a table"):
        load(write(tmp_path, "[tool]\nerrlineup = 3\n"))
