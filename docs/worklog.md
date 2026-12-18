# Wheel Visualizer MCP 0.1 · 2026-12-19

Tracking issue driveate/ws-wheel-visualizer#69. The API contract and
non-production examples were checked against the service code. Gemini
Neon High proposed explicit upload confinement, one-shot failure tests and
key isolation. Treat gateway errors as potentially quota-consuming.

- #70 · 013cbfe. Added package and status lookup. Twelve registered-tool
  tests passed, including expired results, rejection, redaction and HTTP
  redirects. Next, implement the two creation paths and check stdio.
- #71 · URL, mixed and local uploads now use the Included POST. The local
  demo identity fetches a CSRF cookie on loopback only. All 36 tests
  passed. Local stdio submitted one Economy photo request.
