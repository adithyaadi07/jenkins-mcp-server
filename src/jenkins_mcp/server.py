"""MCP server exposing read-mostly Jenkins tools to AI assistants and agents."""

from __future__ import annotations

from functools import lru_cache

from mcp.server.mcpserver import MCPServer

from .jenkins_client import JenkinsClient, JenkinsConfig, error_lines, tail

mcp = MCPServer(
    name="jenkins",
    instructions=(
        "Tools for inspecting Jenkins jobs and builds. Job names can include folders, "
        "e.g. 'team/service-build'. Use get_failure_summary before reading full logs."
    ),
)


@lru_cache(maxsize=1)
def client() -> JenkinsClient:
    return JenkinsClient(JenkinsConfig.from_env())


@mcp.tool()
def list_jobs() -> list[dict]:
    """List top-level Jenkins jobs with their status colour and last build."""
    return client().list_jobs()


@mcp.tool()
def get_build(job: str, number: int | None = None) -> dict:
    """Get result, duration and URL of one build. Omit number for the latest build."""
    return client().get_build(job, number if number is not None else "lastBuild")


@mcp.tool()
def recent_builds(job: str, limit: int = 10) -> list[dict]:
    """List the most recent builds of a job (newest first), up to `limit` (max 50)."""
    return client().recent_builds(job, min(max(limit, 1), 50))


@mcp.tool()
def get_console_log(job: str, number: int | None = None, last_lines: int = 200) -> str:
    """Return the last `last_lines` lines (max 2000) of a build's console output."""
    log = client().console_log(job, number if number is not None else "lastBuild")
    return tail(log, min(max(last_lines, 1), 2000))


@mcp.tool()
def get_failure_summary(job: str, number: int | None = None) -> dict:
    """Return build info plus only the log lines that look like errors, with context.

    Much shorter than the full log, so it fits easily in an LLM prompt.
    """
    c = client()
    ref = number if number is not None else "lastBuild"
    build = c.get_build(job, ref)
    lines = error_lines(c.console_log(job, ref))
    return {"build": build, "error_lines": lines, "error_line_count": len(lines)}


@mcp.tool()
def trigger_build(job: str, parameters: dict[str, str] | None = None) -> str:
    """Queue a new build. Disabled unless JENKINS_ALLOW_TRIGGER=true is set on the server."""
    location = client().trigger_build(job, parameters)
    return f"Build queued for {job}. Queue item: {location or 'unknown'}"


def main() -> None:
    mcp.run()  # stdio transport, which is what MCP clients such as Claude Desktop use


if __name__ == "__main__":
    main()
