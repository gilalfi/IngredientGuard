import io
import json

import pytest

from ingredientguard.errors import InputError, NetworkError
from ingredientguard.product_input import fetch_barcode, product_from_json, text_from_markdown, validate_barcode


def test_off_api_shape():
    text, info = product_from_json({"product": {"product_name": "X", "ingredients_text_en": "oats",
                                                "categories_tags": ["en:breakfast-cereals"], "code": "123"}})
    assert text == "oats" and info.name == "X" and info.category == "breakfast cereal" and info.barcode == "123"


def test_ingredient_list_shapes():
    assert product_from_json({"ingredients": ["oats", "salt"]})[0] == "oats, salt"
    assert product_from_json({"ingredients": [{"text": "oats"}, {"text": "salt"}]})[0] == "oats, salt"
    with pytest.raises(InputError):
        product_from_json({"name": "no ingredients"})
    with pytest.raises(InputError):
        product_from_json(["not", "an", "object"])


def test_markdown_extraction_variants():
    assert text_from_markdown("# Bar\n```ingredients\noats, honey\n```\n") == "oats, honey"
    assert text_from_markdown("Intro\n**Ingredients:** oats, salt\n") == "oats, salt"
    assert text_from_markdown("## Ingredients\n\noats, raisins\n\n## Other") == "oats, raisins"
    with pytest.raises(InputError):
        text_from_markdown("# Nothing here")


def test_barcode_validation():
    assert validate_barcode("0 0000 00000017") == "0000000000017"
    assert validate_barcode("12345678") == "12345678"
    with pytest.raises(InputError):
        validate_barcode("12ab")


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_fetch_barcode_with_stub_opener():
    payload = {"status": 1, "product": {"product_name": "Stub", "ingredients_text": "oats, salt"}}
    text, info = fetch_barcode("12345678", opener=lambda req, timeout: _Resp(json.dumps(payload).encode()))
    assert text == "oats, salt" and info.barcode == "12345678"


def test_fetch_barcode_not_found_and_offline():
    with pytest.raises(InputError):
        fetch_barcode("12345678", opener=lambda req, timeout: _Resp(b'{"status": 0}'))

    def offline(req, timeout):
        raise OSError("network unreachable")

    with pytest.raises(NetworkError):
        fetch_barcode("12345678", opener=offline)
