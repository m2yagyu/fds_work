import pytest

from fds_analysis.config import load_config


def test_settings_from_fds(tmp_path):
    (tmp_path / "abc.fds").write_text("&HEAD CHID='abc', TITLE='Room fire' /\n&TAIL /\n")
    cfg = load_config(tmp_path)
    assert (cfg.chid, cfg.name, cfg.t_avg) == ("abc", "Room fire", None)
    assert cfg.output_dir == tmp_path.resolve() / "figures"


def test_name_falls_back_to_chid(tmp_path):
    (tmp_path / "abc.fds").write_text("&HEAD CHID='abc' /\n")
    assert load_config(tmp_path).name == "abc"


def test_arguments_override(tmp_path, monkeypatch):
    (tmp_path / "a.fds").write_text("&HEAD CHID='a', TITLE='A' /\n")
    (tmp_path / "b.fds").write_text("&HEAD CHID='b', TITLE='B' /\n")
    with pytest.raises(ValueError, match="several runs"):
        load_config(tmp_path)
    monkeypatch.chdir(tmp_path)
    cfg = load_config(tmp_path, chid="b", t_avg=(1, 2), output_dir="out")
    assert (cfg.chid, cfg.name, cfg.t_avg) == ("b", "B", (1.0, 2.0))
    assert cfg.output_dir == (tmp_path / "out").resolve()      # relative to the current dir
    assert load_config(tmp_path, chid="b", name="given").name == "given"


def test_errors(tmp_path):
    with pytest.raises(ValueError, match="no .fds or .smv"):
        load_config(tmp_path)
    with pytest.raises(ValueError, match="not found"):
        load_config(tmp_path / "missing")
