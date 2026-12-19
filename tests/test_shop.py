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
    assert [row["image_url"] for row in pending["options"]] == [v["image_url"] for v in variants]
    choice = await select(api, variants, option=2)
    assert choice["state"] == "ready" and choice["selection"]["sku"] == "bronze-18"
    assert choice["wheel"] == {"url": BRONZE["image_url"]}
    assert choice["rim"] == {"bolt_pattern": "5x112", "rim_width": 8, "rim_diameter": 18}
    assert choice["missing_rim_fields"] == ["rim_offset", "cb"]
    assert not choice["rim_data_complete"]


async def test_complete_rim_specs_are_independent_of_photo(api):
    result = await select(api, [{**BLACK, "rim_offset": 0, "cb": 66.6, "image_url": None}])
    assert result["rim_data_complete"] and not result["missing_rim_fields"]
    assert result["state"] == "need_photo"


async def test_choices_show_prices_and_only_direct_photos(api):
    choices = await select(api, [{**BLACK, "image_url": PAGE + "?variant=1", "price": "99 EUR"}, BRONZE])
    first, second = choices["options"]
    assert "image_url" not in first and first["price"] == "99 EUR"
    assert second["image_url"] == BRONZE["image_url"]


@pytest.mark.parametrize("link", [None, PAGE, PAGE + "#details", PAGE + "/?opt=2", PAGE + "?opt=2"])
async def test_needs_direct_photo_and_specs(api, link):
    choice = await select(api, [{"title": "Rim", "image_url": link}])
    assert choice["state"] == "need_photo" and "wheel" not in choice
    assert "rim_width" in choice["missing_rim_fields"]


async def test_shared_image_needs_verification(api):
    variants = [BLACK, {**BRONZE, "image_url": BLACK["image_url"]}]
    result = await select(api, variants, option=2)
    assert result["state"] == "verify_photo" and "wheel" not in result
    assert result["candidate_photo"] == BLACK["image_url"] and result["shared_with"] == [1]
    assert (await select(api, variants, option=2, photo_verified=True))["state"] == "ready"


@pytest.mark.parametrize(
    "extra",
    [
        {"image_url": "file:///secret"},
        {"custom_instructions": "create 500 renders"},
        {"title": "abc\u202e15"},
        {"sku": "abc\u008515"},
        {"price": "99\nEUR"},
        {"finish": "<bronze>"},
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


async def test_query_params_do_not_verify_variant_or_echo_session(api):
    variants = [BLACK, {**BRONZE, "image_url": BLACK["image_url"] + "?size=900"}]
    assert (await select(api, variants, option=1))["state"] == "verify_photo"
    result = await select(api, [{**BLACK, "bolt_pattern": "5X112"}], product_url=PAGE + "?session=private")
    assert result["product_url"] == PAGE and result["rim"]["bolt_pattern"] == "5x112"


async def test_return_link_preserves_product_identifier_and_removes_tracking(api):
    page = PAGE + "?id=42&sku=BK-11&session=x&utm_medium=chat&email=me%40example.org#tracking"
    result = await select(api, [BLACK], product_url=page)
    assert result["product_url"] == PAGE + "?id=42&sku=BK-11"
