"""Guided workflows for the host agent. Retrieving a prompt has no side effects."""

from fastmcp import FastMCP

WORKFLOW = """Use the chosen wheel image and car photo or catalog details. Ask only for missing inputs.
Use Wheel Size for fitment checks separately. A generated image cannot establish fitment.
Clarify ambiguous choices or payer. Each accepted POST consumes quota, even on reuse.
Default to quality=economy unless the user explicitly asks for Full.
An explicit render count authorizes exactly that many attempts. Never add an extra variant.
Before submission summarize vehicle, wheel, finish, quality, request count and payer.
Save a fresh non-secret attempt ID before each visualizer_create_render. For explicit BYOK use
visualizer_create_render_byok instead. Never retry automatically. Use visualizer_wait_for_render to wait,
or visualizer_get_render for one status check. If waiting takes too long,
give the user the job ID. Share the temporary JPEG link only with the requesting user.
Explain failures and expired results without creating replacements."""


FITMENT = """If the user asks for compatibility, use Wheel Size MCP when connected.
Collect make, model, year, market and trim. Resolve slugs with ws_list_generations and
ws_list_modifications. Check the exact variant using ws_check_rim_fitment_for_vehicle
with bolt_pattern, rim_diameter and rim_width. Include year, region, rim_offset (ET)
and cb when known. Never infer dimensions from a photo. Compare the returned trims with
the requested car. Report a matching documented fit, an undocumented combination (empty
result), or missing data. Catalog matches do not verify brake clearance, load rating
or mounting hardware. Identify unverified parameters. Without Fitment, offer an
illustration only. Do not start a render for a compatibility question alone. """


def register_prompts(mcp: FastMCP):
    @mcp.prompt()
    def wheel_try_on() -> str:
        """Guide a single wheel try-on using a photo or a catalog car."""
        return "Help me preview one wheel design. " + WORKFLOW

    @mcp.prompt()
    def compare_wheels() -> str:
        """Compare requested wheel designs on the same car."""
        return (
            "Help me compare wheel designs. Agree on the exact number of requests first. "
            "Use the same car photo if possible, or hold vehicle slugs, angle, color and quality fixed. "
            "Keep each tile’s original inputs, styling and payer in this conversation. "
            "Call visualizer_compare_renders for up to three "
            "available jobs. Preserve tile numbers, label each design and compare visible "
            "differences. Catalog scenes can vary between images. " + WORKFLOW
        )

    @mcp.prompt()
    def check_fitment_and_try() -> str:
        """Check documented rim fitment and optionally try the chosen wheel."""
        return FITMENT + WORKFLOW

    @mcp.prompt()
    def style_wheels() -> str:
        """Adjust finish, apparent size, suspension, stance or background in the user's language."""
        return (
            "Start with the selected design. Preserve the spokes, hub and original finish unless "
            "a different finish was requested. Offer editable examples such as satin bronze, a larger "
            "apparent rim, sidewalls flush with both arches, a slight drop, or a night street. "
            "Keep free text in the user's language. Merge changes into custom_instructions, up to 500 "
            "characters. Resolve conflicts with the user and show the final text. Color of the car and "
            "camera angle are separate catalog options. For a photo, request a different source view. "
            "Never infer actual ET, clearances, product availability or a precise size from pixels. "
            "On wheel_design rejection preserve geometry or request another wheel photo. On "
            "vehicle_change request another car input. Remove requested lettering on text_or_logo. "
            "Each alternative is a separate generation. " + WORKFLOW
        )

    @mcp.prompt()
    def select_full() -> str:
        """Take one chosen Economy option into a separately requested Full render."""
        return (
            "Resolve the chosen number using the comparison tiles, excluding Original. Show the label. "
            "A Full request is a new generation and may look different. It consumes another request. "
            "Do not upscale the Economy JPEG or use it as a source. Recover the original inputs, styling, "
            "provider and model from this conversation. An ID alone is insufficient. Ask for any missing "
            "sources before submitting. Use visualizer_prepare_render to check the files. Wait for an "
            "explicit request for this Full option. Keep the same payer unless explicitly changed. "
            "Submit exactly one request with quality=full and a fresh attempt ID. Omit force_regenerate "
            "unless the user specifically requests a fresh copy of a matching Full job. " + WORKFLOW
        )
