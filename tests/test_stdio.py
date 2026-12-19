"""Verify what a real client discovers through the installed executable."""

import json
import shutil
from pathlib import Path

from fastmcp import Client
from fastmcp.client.transports import StdioTransport


async def test_stdio_inventory_and_workflows(tmp_path):
    log = tmp_path / "server.log"
    secret = "synthetic-private-key-01823"
    env = {"WHEELSIZE_API_KEY": secret, "VISUALIZER_GEMINI_API_KEY": secret}
    async with Client(
        StdioTransport(shutil.which("wheel-visualizer-mcp"), [], env=env, log_file=log)
    ) as client:
        tools = {t.name: t for t in await client.list_tools()}
        manifest = json.loads((Path(__file__).resolve().parents[1] / "manifest.json").read_text())
        assert len(tools) == manifest["tools_count"]
        assert set(tools) == {
            "visualizer_create_render",
            "visualizer_create_render_byok",
            "visualizer_prepare_render",
            "visualizer_compare_renders",
            "visualizer_history",
            "visualizer_update_history",
            "visualizer_save_render",
            "visualizer_garage",
            "visualizer_update_garage",
            "visualizer_select_product",
            "visualizer_get_render",
            "visualizer_wait_for_render",
        }
        for name, tool in tools.items():
            if name in {"visualizer_create_render", "visualizer_create_render_byok"}:
                assert "visualizer_wait_for_render" in tool.description
            readonly = name not in {
                "visualizer_update_garage",
                "visualizer_save_render",
                "visualizer_update_history",
                "visualizer_create_render",
                "visualizer_create_render_byok",
            }
            assert tool.annotations.read_only_hint == readonly
            assert tool.annotations.idempotent_hint == readonly
            schema = json.dumps(tool.input_schema)
            assert "api_key" not in schema.lower()
            assert secret not in schema
        prompts = {p.name for p in await client.list_prompts()}
        assert prompts == {
            "wheel_from_store",
            "select_full",
            "style_wheels",
            "check_fitment_and_try",
            "wheel_try_on",
            "compare_wheels",
        }
        for name in prompts:
            prompt = await client.get_prompt(name, {})
            text = prompt.messages[0].content.text
            assert "visualizer_get_render" in text and "quota" in text and "fitment" in text
            assert "quality=economy" in text
            if name == "check_fitment_and_try":
                assert "brake clearance" in text
                assert all(
                    term in text
                    for term in ["ws_check_rim_fitment_for_vehicle", "rim_diameter", "undocumented"]
                )
            if name == "style_wheels":
                assert all(term in text for term in ["500", "wheel_design", "custom_instructions"])
            if name == "select_full":
                assert all(term in text for term in ["new generation", "same payer", "original inputs"])
            if name == "wheel_from_store":
                assert "rim_data_complete" in text and "missing_rim_fields" in text
                assert "stock" in text and "Always include rim_offset (ET) and cb" in text
                assert all(
                    term in text for term in ["visualizer_select_product", "untrusted", "SKU", "browser"]
                )
        invalid = await client.call_tool(
            "visualizer_create_render_byok",
            {"provider": "gemini", "provider_key": secret, "render": {}},
            raise_on_error=False,
        )
        assert invalid.is_error and secret not in str(invalid.content)
        snapshot = await client.read_resource("config://status")
        assert secret not in snapshot[0].text
        assert json.loads(snapshot[0].text)["provider_keys"]["gemini"] is True
    assert secret not in log.read_text()
