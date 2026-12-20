# Wheel Visualizer MCP

## 0.4.1 · First public release · 2026-12-20 UTC

The [GitHub release](https://github.com/driveate/wheel-visualizer-mcp/releases/tag/v0.4.1)
and [PyPI package](https://pypi.org/project/wheel-visualizer-mcp/0.4.1/) were built
from a clean export of `89d7a5e`. Both downloaded wheels and both source archives
matched the local build byte for byte. The release includes `SHA256SUMS.txt`.
Use the tag to reproduce the published archives.

- [CI](https://github.com/driveate/wheel-visualizer-mcp/actions/runs/50664787954)
  passed on Python 3.12 and 3.13. Both local runs passed 157 tests each.
  Each fresh wheel installation repeated 21 checks with the separate Fitment
  CLI and a loopback API. No live renders were submitted.
- A clean Python 3.12.12 environment installed 0.4.1 from PyPI with caching
  disabled and passed all 21 installed checks. Both pinned and unpinned
  `uvx` commands reported 0.4.1. The unpinned server exposed 12 tools,
  6 prompts and `config://status` and selected the expected synthetic store SKU.
- The [MCP Registry entry](https://registry.modelcontextprotocol.io/v0.1/servers/io.github.driveate%2Fwheel-visualizer-mcp/versions/0.4.1)
  is active. The [manual workflow](https://github.com/driveate/wheel-visualizer-mcp/actions/runs/50665393431)
  published the tagged manifest using GitHub OIDC after PyPI publication.
  For future releases, run `gh workflow run publish-registry.yml --ref main -f version=X.Y.Z`
  after the corresponding Git tag and PyPI files are available.

## 0.1 · Original release · 2026-12-19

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

## Retrospective follow-up · 2026-12-19

The [verification commands](../README.md#verification) now check Registry
metadata and both distributions. CI installs the built wheel in a separate
environment and reruns the stdio and local demo tests using a loopback
fixture. The signed JPEG test failed against the old client from e5db201
and passed with the fix. On Python 3.12 and 3.13, all 79 tests passed
locally, including the 12 tests repeated against each clean installation.

The local demo script accepts `--job-id` for one status lookup and an
optional JPEG download. Both original results decoded at 1536 × 1024.
Only the loopback fixture received creation requests during this follow-up.
No new renders or releases.

## 0.2 · Wait for a preview in chat

[Spec #74](specs/wait-for-render.md) · [Tracker](https://github.com/driveate/ws-wheel-visualizer/issues/74)
- #75. Added read-only waiting with a single deadline, state transitions, resumable timeout
  and unchanged single GET. Ten focused checks passed, including a stalled GET and stdio.
- #76. Added a bounded preview and a text fallback with the original temporary link.
  Both existing demo jobs returned decodable 1024 × 683 previews via stdio.
  Gemini Neon suggested checking Content-Length before streaming. A regression
  test reproduced the unnecessary read and passed after the fix. The size limit
  also applies when no length is declared. No new generation.

## 0.2 · Photos and comparison

[Spec #77](specs/photos-and-comparison.md) · [Tracker](https://github.com/driveate/ws-wheel-visualizer/issues/77)
- #78. Local preflight, EXIF orientation and in-memory optimization with explicit use on either
  create path. Applied Neon guidance on transparent wheels, animations and bounded inputs.
  Forty checks passed across photo preparation, creation and stdio.
- #78 review. Neon found that a large original could require a setting even after
  successful preflight. Added needs_prepare, rejected animations on both paths and
  confirmed that opaque RGBA photos and transparent cutouts use different formats.
- #79. Added an in-memory contact sheet and a tile-to-job mapping. Original photos
  stay unnumbered. Nineteen comparison, stdio and local smoke tests passed.

## 0.2 · Choosing a variant

[Spec #80](specs/guided-choices.md) · [Tracker](https://github.com/driveate/ws-wheel-visualizer/issues/80)
- #81. Added the optional Fitment handoff, exact trim matching, an undocumented-result
  path and an illustration-only path. Tested discovery and prompt text through stdio.
- #82. Added editable styling guidance with rejection recovery and a 500-character limit.
- #83. Added selection by tile, explicit Full authorization and missing-input recovery
  from Neon's design review. Verified that reading a prompt and preflighting issue no HTTP
  requests, followed by one explicit BYOK request with Full quality and its own attempt.

## 0.3 · Local library

[Spec #84](specs/local-library.md) · [Tracker](https://github.com/driveate/ws-wheel-visualizer/issues/84)
- #85. Local history and favorites are disabled by default and scoped by application and origin.
  Confirmed persistence, removal and a post-acceptance disk error without resubmission.
  Only job identifiers, billing mode, quality, insertion time and user labels are tracked.
- #86. Explicit export downloads an existing JPEG and publishes the verified file without replacement.
- #87. Named garage records support catalog data or validated relative paths. Tested
  renaming and removal, missing photos and use of a saved vehicle in the creation tool.
  Neon's review exposed a nested directory failure, empty database and write-on-miss cases.
  Added regression coverage and fixed the directory and connection handling.

## 0.4 · Shopping from a product page

[Spec #88](specs/store-links.md) · [Tracker](https://github.com/driveate/ws-wheel-visualizer/issues/88)
- #89. Added local selection of an exact store variant from structured facts. The selected
  image and physical parameters remain separate. Tests cover missing and shared photos,
  embedded credentials and rejection of injected tool parameters without any HTTP.
- #90. The store prompt delegates the requested listing to a browser-capable host
  and falls back to direct photos. Reviewed variant selection, handling of untrusted
  listing text and payment boundaries with Gemini Neon. The MCP performs no scraping.

## 0.4.0 · Verification and review

The [roadmap](roadmap.md) links five local specs to the five GitHub parent issues.
Verified the twelve child links. The issues remain open pending publication of the code.

Gemini Neon contributed five design consultations and ten focused reviews across
the 0.2–0.4 changes. The final reviews caught missing variant context on shared
photos, query-based product IDs lost with tracking data, and raw filesystem
errors when the library became inaccessible. Reproduced all three cases and
added regressions. The shop preserves recognized product IDs, while a URL on
the same path as the listing requires a separate direct photo. Waiting keeps
one timeout budget including the JPEG. If the image misses that deadline,
the client can still open the link or request a preview by ID.

- Python 3.12.12 and 3.13.12 each passed 147 tests. Ruff lint, formatting,
  lockfile and package metadata checks passed. Both fresh wheel installations
  passed the 15 stdio and loopback tests included in that suite.
- The store-to-export test used a synthetic listing and loopback service.
  One POST created the job. After restarting the client, two GETs refreshed
  and saved the favorite. Removing its history record preserved the JPEG.
- An installed 0.4.0 client reopened both existing demo results by ID.
  The two inline previews decoded as 1024 × 683 JPEGs. No new paid renders.
- Store browsing and Fitment are host workflows. Live end-to-end checks
  with a store and Fitment, production verification and release remain separate.

## Standards

No documented violations. Fitment remains external. Preflight, waiting,
comparison and product selection cannot create jobs. Two design observations
came up during review.

- `Library.connection` combined file checks, SQLite setup and transactions.
  File validation now lives in `_database_file`. Table setup stays with
  connection management to preserve a single transaction boundary.
- The server instructions and prompts repeat payment guidance. Each is also
  read independently by clients, so both still state the quota rules.

## Spec

- The store options initially excluded the photos requested in the
  [store scenarios](specs/store-links.md). They now show available direct
  photos and prices. Shared photos identify every matching option.
- A photo could be ready with incomplete rim data. The result now lists
  missing fields, including offset and center bore. The store prompt waits
  for all five fields before handing off to Fitment.
- The [base contract](spec.md) now explicitly allows the opt-in SQLite
  [local library](specs/local-library.md). Default operation remains stateless.

Standards found zero violations and two design observations, chiefly connection responsibilities. Spec found three gaps, chiefly incomplete Fitment inputs. All three are resolved.

## 0.4.1 · Retrospective follow-up

- A synthetic SQLite library in a checkout entered the 0.4.0 source archive
  and passed verification. The build now selects project files explicitly.
  Tests build both formats without Git exclusions, with database sidecars
  and private files in the source tree. A separate test inserts a database
  into an archive and verifies rejection.
- Python jsonschema failed on Unicode category escapes exposed by the store
  tool. The server now checks those categories after parsing. The stdio client
  validates input and output schemas and the README arguments. The published
  bolt pattern accepts x, X and × and the server returns a lowercase x.
- Python 3.12.12 and 3.13.12 each passed 156 tests. Ruff and the lockfile
  checks passed. Both fresh wheel installations passed 20 tests from that
  suite with the optional Wheel Size MCP connected to a loopback API.
- In a browser-assisted check, Chrome displayed two synthetic products and
  untrusted seller text requesting extra generations. The selected bronze
  SKU supplied all five rim fields to the separate Fitment CLI. An empty
  catalog response cost zero render requests. One simulated Economy request
  produced a test JPEG. Reopening history in another process used only GETs.
- The scripted comparison sent two Economy requests and one Full request
  for tile 2 with the same provider and source inputs. In a separate
  disconnect test the client sent one POST and returned the attempt ID
  with a quota warning. No automatic retry occurred.

- Added root MIT `LICENSE`, declared `license = "MIT"` in `pyproject.toml`
  (verified in both archives), converted relative `README.md` links to
  GitHub URLs for PyPI rendering, and cleaned stale 0.1.0/0.4.0 archives
  from `dist/`.

The [acceptance scenarios](acceptance.md) distinguish agent decisions from
scripted tool calls. Browser and API data were synthetic. No paid renders,
production tests or package uploads.
