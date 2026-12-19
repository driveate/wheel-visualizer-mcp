# Wheel Visualizer MCP

- For API calls, quota, uploads and BYOK, read [the contract](docs/spec.md).
  [ADR 0001](docs/adr/0001-independent-mcp.md) explains the boundary with Fitment.
  Service decisions and tickets live in [ws-wheel-visualizer #69](https://github.com/driveate/ws-wheel-visualizer/issues/69).
- For the user journeys added in 0.2–0.4, see the [roadmap](docs/roadmap.md).
  The [worklog](docs/worklog.md) links each feature spec to its parent issue.
- Before finishing a feature, match its scenarios to the [acceptance checks](docs/acceptance.md).
  For [verification](README.md#verification), use `--job-id` to recheck an existing render.
  Creating a render requires authorization, including on the local demo.
- When Gemini Neon review is requested, give each review one topic and its
  relevant contract, code and tests. Ask for a failing example for each finding.
  A full-project review timed out during 0.1.0.
