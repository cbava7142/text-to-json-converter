import asyncio

import httpx

from text_to_json_converter.api import create_app


def asgi_request(app, method, path, **kwargs):
    async def send():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(send())


def test_api_accepts_post_convert_and_returns_json():
    response = asgi_request(
        create_app(),
        "POST",
        "/convert",
        json={"text": "name: Ada\ncode: 0012"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["json"] == {"name": "Ada", "code": "0012"}
    assert payload["schema"]["properties"]["code"] == {"type": "string"}
    assert payload["ambiguities"][0]["key"] == "code"


def test_api_maps_optional_target_keys_and_ui_has_requested_controls():
    response = asgi_request(
        create_app(),
        "POST",
        "/convert",
        json={"text": "Ada Lovelace, 36", "target_keys": ["name", "age"]},
    )

    assert response.status_code == 200
    assert response.json()["json"] == {"name": "Ada Lovelace", "age": 36}

    page = asgi_request(create_app(), "GET", "/").text
    assert "color-scheme: dark" in page
    assert "target-keys" in page
    assert "Copy JSON" in page
    assert "Download JSON" in page


def test_api_validates_against_supplied_schema():
    response = asgi_request(
        create_app(),
        "POST",
        "/convert",
        json={
            "text": "age: 36",
            "schema": {
                "type": "object",
                "properties": {"age": {"type": "string", "maxLength": 1}},
            },
        },
    )

    assert response.status_code == 422
    assert "age" in response.json()["detail"]


def test_ui_is_served():
    response = asgi_request(create_app(), "GET", "/")

    assert response.status_code == 200
    assert "Text to JSON Converter" in response.text
