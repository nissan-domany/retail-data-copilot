import pytest

from retail_data_copilot.sizes import parse_size

CASES = [
    ("12.4 oz", (351.5, "g")),
    ("1.5 oz, 42 g", (42.0, "g")),
    ("12.4 oz/351 g", (351.0, "g")),
    ("20 FL OZ", (591.5, "ml")),
    ("2 litres", (2000.0, "ml")),
    ("2 L", (2000.0, "ml")),
    ("20 fl. oz (591 mL)", (591.0, "ml")),
    ("8-pack 12 FL OZ (355 mL)", (355.0, "ml")),
    ("1.25 Liter (42.2 FL OZ)", (1250.0, "ml")),
    ("40 oz / 1,13 kg", (1130.0, "g")),
    ("534.0g", (534.0, "g")),
    ("3oz", (85.0, "g")),
    ("10 ounces (283 grams)", (283.0, "g")),
    ("144 fl oz", (4258.6, "ml")),
    ("5", None),
    ("", None),
    (None, None),
]


@pytest.mark.parametrize("text, expected", CASES)
def test_parse_size(text, expected):
    assert parse_size(text) == pytest.approx(expected) if expected else parse_size(text) is None