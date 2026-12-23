"""Run with: pytest tests/test_xl8.py (needs flask, waitress, requests, pandas)"""
import os, runpy, sys, types
import pytest
import waitress

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UTILS = ["general", "web_lib", "backend_utils", "pandas_utils", "align_utils",
         "arabic_lib", "qa_utils", "classification_utils", "ai_utils"]


@pytest.fixture
def load(monkeypatch, tmp_path):
    """Load xl8.py with empty code_utils, which live in another repository."""
    for name in ["code_utils"] + ["code_utils." + u for u in UTILS]:
        monkeypatch.setitem(sys.modules, name, types.ModuleType(name))
    monkeypatch.setenv("XL8_LOG_FILE", str(tmp_path / "logs" / "error.log"))
    monkeypatch.delenv("XL8_HOST", raising=False)
    served = []
    monkeypatch.setattr(waitress, "serve", lambda app, **kw: served.append(kw))

    def _load(run_name="xl8"):
        module = runpy.run_path(os.path.join(ROOT, "xl8.py"), run_name=run_name)
        return module["app"], served
    yield _load
    import logging
    for name in ("xl8", "__main__"):
        logger = logging.getLogger(name)
        for handler in list(logger.handlers):
            logger.removeHandler(handler)
            handler.close()


def test_crash_is_generic_for_visitor_and_logged(load, tmp_path):
    app, _ = load()

    @app.route("/boom")
    def boom():
        raise RuntimeError("secret-detail")

    res = app.test_client().get("/boom")
    assert res.get_json(force=True) == {"error_code": 500, "error_string": "Internal Server Error"}
    log = (tmp_path / "logs" / "error.log").read_text()
    assert "Traceback" in log and "secret-detail" in log and "/boom" in log


def test_not_found_has_no_trace(load):
    app, _ = load()
    res = app.test_client().get("/nope")
    assert res.get_json(force=True) == {"error_code": 404, "error_string": "Not Found"}


def test_unwritable_log_does_not_stop_the_app(load, monkeypatch, tmp_path):
    (tmp_path / "file").write_text("")
    monkeypatch.setenv("XL8_LOG_FILE", str(tmp_path / "file" / "error.log"))
    app, _ = load()
    assert app.test_client().get("/").status_code == 200


@pytest.mark.parametrize("env,expected", [(None, "127.0.0.1"), ("", "127.0.0.1"), ("0.0.0.0", "0.0.0.0")])
def test_host(load, monkeypatch, env, expected):
    if env is not None:
        monkeypatch.setenv("XL8_HOST", env)
    _, served = load("__main__")
    assert [kw["host"] for kw in served] == [expected]


def test_import_does_not_serve(load):
    _, served = load()
    assert served == []
