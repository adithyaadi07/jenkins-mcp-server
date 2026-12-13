import httpx
import pytest

from jenkins_mcp.jenkins_client import (
    JenkinsClient,
    JenkinsConfig,
    JenkinsError,
    error_lines,
    job_path,
    tail,
)

BASE = "http://jenkins.test"


def make_client(handler, allow_trigger=False):
    cfg = JenkinsConfig(url=BASE, user="u", token="t", allow_trigger=allow_trigger)
    return JenkinsClient(cfg, transport=httpx.MockTransport(handler))


def test_job_path_handles_folders_and_spaces():
    assert job_path("build") == "/job/build"
    assert job_path("team/my service") == "/job/team/job/my%20service"
    with pytest.raises(JenkinsError):
        job_path("/")


def test_list_jobs_maps_fields():
    def handler(req):
        assert req.url.path == "/api/json"
        return httpx.Response(200, json={"jobs": [
            {"name": "api", "url": f"{BASE}/job/api/", "color": "red",
             "lastBuild": {"number": 7, "result": "FAILURE", "timestamp": 1}},
        ]})

    jobs = make_client(handler).list_jobs()
    assert jobs == [{"name": "api", "url": f"{BASE}/job/api/", "status": "red",
                     "last_build": {"number": 7, "result": "FAILURE", "timestamp": 1}}]


def test_get_build_reports_running_and_seconds():
    def handler(req):
        assert req.url.path == "/job/api/lastBuild/api/json"
        return httpx.Response(200, json={"number": 8, "result": None, "building": True,
                                         "duration": 12345, "timestamp": 2, "url": "x"})

    build = make_client(handler).get_build("api")
    assert build["result"] == "RUNNING"
    assert build["duration_s"] == 12.3


def test_auth_error_has_clear_message():
    client = make_client(lambda req: httpx.Response(401))
    with pytest.raises(JenkinsError, match="credentials"):
        client.list_jobs()


def test_missing_job_raises_not_found():
    client = make_client(lambda req: httpx.Response(404))
    with pytest.raises(JenkinsError, match="Not found"):
        client.console_log("nope")


def test_trigger_is_blocked_by_default():
    client = make_client(lambda req: httpx.Response(201))
    with pytest.raises(JenkinsError, match="disabled"):
        client.trigger_build("api")


def test_trigger_with_parameters_uses_build_with_parameters():
    seen = {}

    def handler(req):
        seen["path"] = req.url.path
        seen["params"] = dict(req.url.params)
        return httpx.Response(201, headers={"Location": f"{BASE}/queue/item/5/"})

    loc = make_client(handler, allow_trigger=True).trigger_build("api", {"BRANCH": "main"})
    assert seen == {"path": "/job/api/buildWithParameters", "params": {"BRANCH": "main"}}
    assert loc.endswith("/queue/item/5/")


def test_error_lines_keeps_context_and_skips_noise():
    log = "\n".join([
        "Started by user admin",
        "Running tests",
        "test_login PASSED",
        "test_payment FAILED",
        "AssertionError: expected 200, got 500",
        "Cleaning workspace",
        "Done",
    ])
    lines = error_lines(log, context=1)
    assert "Started by user admin" not in lines
    assert "test_payment FAILED" in lines
    assert "AssertionError: expected 200, got 500" in lines


def test_tail_returns_last_lines():
    assert tail("a\nb\nc", 2) == "b\nc"


def test_config_from_env_reports_missing(monkeypatch):
    for k in ("JENKINS_URL", "JENKINS_USER", "JENKINS_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(JenkinsError, match="JENKINS_URL"):
        JenkinsConfig.from_env()
