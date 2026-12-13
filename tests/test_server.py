import asyncio

import httpx

from jenkins_mcp import server
from jenkins_mcp.jenkins_client import JenkinsClient, JenkinsConfig

LOG = "Checkout done\nCompiling\nerror: cannot find symbol Foo\nBuild step failed\nFinished: FAILURE\n"


def handler(req: httpx.Request) -> httpx.Response:
    if req.url.path.endswith("/consoleText"):
        return httpx.Response(200, text=LOG)
    if req.url.path == "/job/api/lastBuild/api/json":
        return httpx.Response(200, json={"number": 3, "result": "FAILURE", "duration": 4000,
                                         "timestamp": 1, "url": "http://jenkins.test/job/api/3/"})
    return httpx.Response(404)


def test_tools_are_registered():
    names = {t.name for t in asyncio.run(server.mcp.list_tools())}
    assert names == {"list_jobs", "get_build", "recent_builds", "get_console_log",
                     "get_failure_summary", "trigger_build"}


def test_failure_summary_through_mcp(monkeypatch):
    fake = JenkinsClient(JenkinsConfig(url="http://jenkins.test", user="u", token="t"),
                         transport=httpx.MockTransport(handler))
    monkeypatch.setattr(server, "client", lambda: fake)

    result = asyncio.run(server.mcp.call_tool("get_failure_summary", {"job": "api"}))
    text = str(result)
    assert "cannot find symbol Foo" in text
    assert "FAILURE" in text


def test_jenkins_errors_reach_the_model_as_readable_text(monkeypatch):
    fake = JenkinsClient(JenkinsConfig(url="http://jenkins.test", user="u", token="t"),
                         transport=httpx.MockTransport(lambda req: httpx.Response(401)))
    monkeypatch.setattr(server, "client", lambda: fake)

    try:
        asyncio.run(server.mcp.call_tool("list_jobs", {}))
    except Exception as exc:  # the SDK raises ToolError with our message
        assert "credentials" in str(exc)
    else:
        raise AssertionError("expected an error")
