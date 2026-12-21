import re

_NUM = r"\d+(?:[.,]\d+)?"
_UNIT = r"fl\.?\s*oz|floz|ml|cl|kg|lbs?|pounds?|lit(?:er|re)s?|grams?|ounces?|oz|l|g"
_PATTERN = re.compile(rf"({_NUM})\s*({_UNIT})\b")


def _num(s: str) -> float:
    if re.fullmatch(r"\d{1,3}(,\d{3})+", s):  # 1,020 -> thousands separator
        return float(s.replace(",", ""))
    return float(s.replace(",", "."))  # 1,13 -> decimal comma


def _convert(value: float, unit: str):
    """Return (value in g or ml, 'g' or 'ml', is_metric)."""
    u = re.sub(r"[\s.]", "", unit)
    if u == "floz":
        return value * 29.5735, "ml", False
    if u == "ml":
        return value, "ml", True
    if u == "cl":
        return value * 10, "ml", True
    if u.startswith("lit") or u == "l":
        return value * 1000, "ml", True
    if u == "kg":
        return value * 1000, "g", True
    if u.startswith("gram") or u == "g":
        return value, "g", True
    if u.startswith("ounce") or u == "oz":
        return value * 28.3495, "g", False
    return value * 453.592, "g", False  # lb(s), pound(s)


def parse_size(text):
    """Parse a free-text package size. Returns (value, 'g' or 'ml') or None.

    Pack counts are ignored (the per-unit size is returned); if metric and
    imperial values both appear, the first metric one wins.
    """
    if not text:
        return None
    found = []
    for num, unit in _PATTERN.findall(text.lower()):
        value, norm_unit, metric = _convert(_num(num), unit)
        found.append((metric, round(value, 1), norm_unit))
    if not found:
        return None
    candidates = [f for f in found if f[0]] or found
    return candidates[0][1], candidates[0][2]