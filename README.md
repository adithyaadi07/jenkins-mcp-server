# jenkins-mcp-server

An [MCP](https://modelcontextprotocol.io) server that lets AI assistants such as Claude Desktop
inspect Jenkins: list jobs, check builds, read console logs and get a short summary of why a build failed.

## Problem

When a CI build fails, most of the time goes into opening Jenkins, finding the build and scrolling a
long console log to the few lines that matter. An AI assistant could do that triage, but it has no
safe, structured way to reach Jenkins. This server gives it one.

## How it works

```
MCP client (Claude Desktop, an agent, ...)
        │  MCP over stdio
        ▼
jenkins-mcp-server  ── tools ──►  Jenkins REST API (/api/json, /consoleText, /build)
```

| Tool | What it does |
|---|---|
| `list_jobs` | Top-level jobs with status colour and last build |
| `get_build` | Result, duration and URL of a build (latest by default) |
| `recent_builds` | Last N builds of a job (max 50) |
| `get_console_log` | Last N lines of a build log (max 2,000) |
| `get_failure_summary` | Build info plus only the error-looking lines, with 2 lines of context each, capped at 80 lines |
| `trigger_build` | Queues a build, with optional parameters. **Off by default** |

Design choices:
- **Read-only by default.** `trigger_build` refuses to run unless `JENKINS_ALLOW_TRIGGER=true` is set.
- **Small outputs.** Logs are tailed and filtered so they fit in an LLM context window.
- **Folder support.** Job names like `team/service-build` map to Jenkins' `/job/team/job/service-build`.
- **Credentials from environment variables only**, using a Jenkins API token, not a password.

## Run it

Requires Python 3.10+ and a Jenkins API token (Jenkins → your user → Security → API Token).

```bash
git clone https://github.com/adithyaadi07/jenkins-mcp-server.git
cd jenkins-mcp-server
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env   # fill in your values; .env is git-ignored
```

### Use with Claude Desktop

Add this to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "jenkins": {
      "command": "/full/path/to/.venv/bin/jenkins-mcp-server",
      "env": {
        "JENKINS_URL": "https://jenkins.example.com",
        "JENKINS_USER": "your-user",
        "JENKINS_TOKEN": "your-api-token"
      }
    }
  }
}
```

Then ask, for example: *"Why did the last build of `payments-api` fail?"*

### Tests

```bash
pytest        # 13 tests; Jenkins is mocked, no server needed
ruff check .
```

## Results

- 13 automated tests cover URL building for folders, field mapping, auth and 404 errors,
  the trigger safety switch, error-line extraction and calling the tools through the MCP layer.
- Checked end to end over stdio with the official MCP Python client: all six tools are listed and
  callable, and connection errors come back as readable messages.
- CI runs lint and tests on every push (GitHub Actions).

<!-- TODO: add a screenshot or GIF of Claude Desktop answering a question about a real failed build. -->

## What I learned

- How MCP separates tool definitions (names, typed arguments, docstrings) from transport, and how much
  a clear docstring changes how well the model picks the right tool.
- Jenkins' `tree` query parameter keeps API responses small; without it `/api/json` can be very large.
- For AI tools, safe defaults matter: write actions should be opt-in, and outputs should be trimmed
  before they reach the model.

## Next steps

- Pipeline stage view (`wfapi`) so failures can be tied to a stage
- Streamable HTTP transport and a container image for shared deployments
- A small evaluation set of real failure logs to measure how often the summary contains the root cause

## License

MIT
