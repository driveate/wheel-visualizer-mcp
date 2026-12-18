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
- #72 · 7901166. Explicit OpenAI or Gemini BYOK, environment-only provider
  keys, separate paid tools, no fallback. The 43 offline checks passed.
- #73 · The installed CLI produced two new Economy JPEGs through the local
  Docker Visualizer and its real OpenAI provider. The two-file photo case
  used Included, the catalog Audi Q8 and local WebP used OpenAI BYOK.
  Both files decoded at 1536 × 1024. The service reported generation
  estimates of USD 0.035470 and 0.026029 respectively. Gemini BYOK was
  exercised offline. No production or 3scale acceptance is implied.

## Review and handoff

The local CSRF bootstrap moved into the opt-in acceptance script. Only the
three public operations remain in the MCP client. Replaying the original
Included request on loopback after this change returned the original job
ID with reused=true. Both historical JPEGs were retrieved through GET.

Gemini Neon High and Medium reviewed the HTTP client after the broader
XHigh review timed out. A boundary test reproduced disclosure of a key
prefix in long upstream errors. Keys are now removed before shortening
messages. Tests also cover invalid IDs before dispatch and in replies,
unsafe download links, bad JSON, and credential-bearing redirects with
real loopback HTTP and a stdio client. Input validation no longer echoes
an accidentally supplied secret. HTTP 4xx responses retain the conservative
quota warning because a gateway may already have admitted the request.

Both Python 3.12 and 3.13 passed 66 tests. Ruff lint and formatting passed.
The registry manifest validated against its declared JSON schema. No live
checks against production, public package uploads or registry changes.

A clean wheel installation exposed a mismatch between the shortened
OpenAPI link example and the local storage format. The MCP now accepts
base64url padding and the final slash in signed object paths. A realistic
fixture reproduced the failure before the fix. Rebuilt, reinstalled outside
the checkout and confirmed tool and prompt discovery, then downloaded and
decoded both original JPEGs using refreshed links without new generation.
