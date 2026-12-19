# Wheel Visualizer MCP · Base contract

A standalone Python 3.12+ FastMCP stdio server named wheel-visualizer-mcp.
Use only the three public Wheel Size Visualizer v2 operations. No dependency
on a Django checkout, Fitment MCP, TiresVote MCP, database service or local worker.
The original 0.1 journey still works without persistent storage. From 0.3 an
operator may enable a [local SQLite library](specs/local-library.md) with
`VISUALIZER_DATA_DIR`. See the [roadmap](roadmap.md) for extensions to this contract.

## Customer journey

1. Given a wheel image, provide either a car photo or catalog make, model and
   exactly one of year or generation. Use Wheel Fitment slugs, optionally
   body, region and modification. Color and angle are catalog-only. Allow
   free-text custom instructions up to 500 characters and explicit quality.
   Default to Economy. Support public HTTP(S) links and optional local
   JPEG, PNG or WebP files confined to a directory selected by the operator.
2. After the user requests a render, select one explicit operation.
   `visualizer_create_render` calls POST /v2/visualizer/renders/.
   `visualizer_create_render_byok` calls POST /v2/visualizer/byok/renders/
   with an explicit provider (openai or gemini) and optional provider_model.
   Only this operation sends X-Provider-API-Key. Read keys from environment,
   never from tool arguments. Never switch billing modes automatically.
3. Both creates require a caller-saved Idempotency-Key. A POST costs quota
   even on a 200 reuse. Submit once, never auto-retry or follow redirects.
   Preserve a usable recovery path after a lost reply. Force a new render
   only on explicit request with a fresh key and force_regenerate.
4. `visualizer_get_render` calls GET /v2/visualizer/renders/{public_id}/
   once, with the shared application key. Show status, failure or validation
   reason, billing, model, estimate, availability and temporary JPEG URL
   where present. Distinguish succeeded from available. No fitment verdicts.
5. Include guided try-on and comparison prompts. Document setup, costs,
   independent use and optional cooperation with wheel-size-mcp.
   As in TiresVote, config://status reports key presence and enabled local
   features without disclosing paths or credentials. It performs no API operation.
   Ship source and wheel builds with metadata. Publication is a separate step.

## Acceptance

- Exercise discovery, prompts and calls through the registered MCP interface
  with an offline HTTP boundary. Assert routes, headers, JSON/multipart,
  known statuses, idempotency, key isolation and no hidden paid requests.
- Check installed executable via stdio. Keep network tests explicitly opt-in.
  Verify a real Economy job and JPEG on a non-production environment when
  available. Exclude credentials and signed result links from evidence.
- Review with Gemini Neon, resolve findings and record verification.
