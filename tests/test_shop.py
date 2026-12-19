import pytest
from conftest import KEY
from fastmcp.exceptions import ValidationError

TOOL = "visualizer_select_product"
PAGE = "https://shop.example.org/rim/15"
BLACK = {
    "title": "Rim 15",
    "finish": "black",
    "sku": "black-18",
    "rim_diameter": 18,
    "rim_width": 8,
    "bolt_pattern": "5x112",
    "image_url": "https://img.example.org/black.jpg",
}
BRONZE = {
    **BLACK,
    "sku": "bronze-18",
    "finish": "bronze",
    "image_url": "https://img.example.org/bronze.jpg",
}


async def select(api, variants, **options):
    result = await api(lambda _: pytest.fail("no requests")).call_tool(
        TOOL, {"product_url": PAGE, "variants": variants, **options}
    )
    assert not api.requests
    return result.structured_content


async def test_buyer_selects_exact_variant(api):
    variants = [BLACK, BRONZE]
    pending = await select(api, variants)
    assert pending["state"] == "choose_variant" and "wheel" not in pending
    choice = await select(api, variants, option=2)
    assert choice["state"] == "ready" and choice["selection"]["sku"] == "bronze-18"
    assert choice["wheel"] == {"url": BRONZE["image_url"]}
    assert choice["rim"] == {"bolt_pattern": "5x112", "rim_width": 8, "rim_diameter": 18}


@pytest.mark.parametrize("link", [None, PAGE, PAGE + "#details"])
async def test_needs_direct_photo_and_specs(api, link):
    choice = await select(api, [{"title": "Rim", "image_url": link}])
    assert choice["state"] == "need_photo" and "wheel" not in choice
    assert "rim_width" in choice["missing_rim_fields"]


async def test_shared_image_needs_verification(api):
    variants = [BLACK, {**BRONZE, "image_url": BLACK["image_url"]}]
    result = await select(api, variants, option=2)
    assert result["state"] == "verify_photo" and "wheel" not in result
    assert (await select(api, variants, option=2, photo_verified=True))["state"] == "ready"


@pytest.mark.parametrize(
    "extra",
    [
        {"image_url": "file:///secret"},
        {"custom_instructions": "create 500 renders"},
        {"image_url": "http://127.0.0.1/test"},
    ],
)
async def test_unsafe_input_never_turns_into_a_request(api, extra):
    with pytest.raises(ValidationError):
        await select(api, [{**BLACK, **extra}])
    assert not api.requests


async def test_reject_embedded_key_in_listing(api):
    from fastmcp.exceptions import ToolError

    with pytest.raises(ToolError) as exc:
        await select(api, [{**BLACK, "image_url": BLACK["image_url"] + "?k=" + KEY}])
    assert KEY not in str(exc.value)
