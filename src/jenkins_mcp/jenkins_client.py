"""Small, synchronous client for the parts of the Jenkins REST API this server needs."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from urllib.parse import quote

import httpx
from mcp.server.mcpserver.exceptions import ToolError

# Lines that usually explain why a build failed. Kept simple on purpose:
# the goal is to give an LLM a short, relevant slice of a long log.
ERROR_PATTERN = re.compile(
    r"(error|exception|traceback|failed|failure|fatal|cannot find|not found|exit code [1-9])",
    re.IGNORECASE,
)


class JenkinsError(ToolError):
    """Raised when Jenkins returns an error or cannot be reached.

    Subclassing ToolError means MCP clients see this message instead of a generic error.
    """


@dataclass(frozen=True)
class JenkinsConfig:
    url: str
    user: str
    token: str
    allow_trigger: bool = False
    timeout: float = 15.0

    @classmethod
    def from_env(cls) -> JenkinsConfig:
        missing = [k for k in ("JENKINS_URL", "JENKINS_USER", "JENKINS_TOKEN") if not os.environ.get(k)]
        if missing:
            raise JenkinsError(f"Missing environment variables: {', '.join(missing)}")
        return cls(
            url=os.environ["JENKINS_URL"].rstrip("/"),
            user=os.environ["JENKINS_USER"],
            token=os.environ["JENKINS_TOKEN"],
            allow_trigger=os.environ.get("JENKINS_ALLOW_TRIGGER", "false").lower() == "true",
        )


def job_path(name: str) -> str:
    """Turn 'folder/sub/job' into '/job/folder/job/sub/job/job' (Jenkins folder layout)."""
    parts = [p for p in name.strip("/").split("/") if p]
    if not parts:
        raise JenkinsError("Job name is empty")
    return "".join(f"/job/{quote(p, safe='')}" for p in parts)


class JenkinsClient:
    def __init__(self, config: JenkinsConfig, transport: httpx.BaseTransport | None = None):
        self.config = config
        self._http = httpx.Client(
            base_url=config.url,
            auth=(config.user, config.token),
            timeout=config.timeout,
            transport=transport,
        )

    def _get(self, path: str, params: dict | None = None) -> httpx.Response:
        try:
            resp = self._http.get(path, params=params)
        except httpx.HTTPError as exc:
            raise JenkinsError(f"Could not reach Jenkins: {exc}") from exc
        if resp.status_code == 404:
            raise JenkinsError(f"Not found: {path}")
        if resp.status_code in (401, 403):
            raise JenkinsError("Jenkins rejected the credentials (check JENKINS_USER / JENKINS_TOKEN)")
        if resp.is_error:
            raise JenkinsError(f"Jenkins returned HTTP {resp.status_code} for {path}")
        return resp

    def list_jobs(self) -> list[dict]:
        tree = "jobs[name,url,color,lastBuild[number,result,timestamp]]"
        data = self._get("/api/json", {"tree": tree}).json()
        return [
            {
                "name": j["name"],
                "url": j.get("url"),
                "status": j.get("color", "unknown"),
                "last_build": j.get("lastBuild"),
            }
            for j in data.get("jobs", [])
        ]

    def get_build(self, job: str, number: int | str = "lastBuild") -> dict:
        tree = "number,result,building,duration,timestamp,url"
        data = self._get(f"{job_path(job)}/{number}/api/json", {"tree": tree}).json()
        return {
            "number": data.get("number"),
            "result": data.get("result") or ("RUNNING" if data.get("building") else None),
            "duration_s": round((data.get("duration") or 0) / 1000, 1),
            "timestamp": data.get("timestamp"),
            "url": data.get("url"),
        }

    def recent_builds(self, job: str, limit: int = 10) -> list[dict]:
        tree = f"builds[number,result,building,duration,timestamp]{{0,{int(limit)}}}"
        data = self._get(f"{job_path(job)}/api/json", {"tree": tree}).json()
        return [
            {
                "number": b.get("number"),
                "result": b.get("result") or ("RUNNING" if b.get("building") else None),
                "duration_s": round((b.get("duration") or 0) / 1000, 1),
                "timestamp": b.get("timestamp"),
            }
            for b in data.get("builds", [])
        ]

    def console_log(self, job: str, number: int | str = "lastBuild") -> str:
        return self._get(f"{job_path(job)}/{number}/consoleText").text

    def trigger_build(self, job: str, parameters: dict[str, str] | None = None) -> str:
        if not self.config.allow_trigger:
            raise JenkinsError("Triggering builds is disabled. Set JENKINS_ALLOW_TRIGGER=true to enable it.")
        endpoint = "buildWithParameters" if parameters else "build"
        try:
            resp = self._http.post(f"{job_path(job)}/{endpoint}", params=parameters or None)
        except httpx.HTTPError as exc:
            raise JenkinsError(f"Could not reach Jenkins: {exc}") from exc
        if resp.status_code not in (200, 201):
            raise JenkinsError(f"Jenkins returned HTTP {resp.status_code} when triggering {job}")
        return resp.headers.get("Location", "")


def tail(text: str, lines: int) -> str:
    return "\n".join(text.splitlines()[-lines:])


def error_lines(text: str, context: int = 2, max_lines: int = 80) -> list[str]:
    """Return lines matching ERROR_PATTERN, each with a little surrounding context."""
    all_lines = text.splitlines()
    keep: set[int] = set()
    for i, line in enumerate(all_lines):
        if ERROR_PATTERN.search(line):
            keep.update(range(max(0, i - context), min(len(all_lines), i + context + 1)))
    return [all_lines[i] for i in sorted(keep)][:max_lines]
