"""Turn a stored card into the plain text the answering model (and the judge) sees."""
import re

_ALLERGEN = re.compile(r'<span class="allergen">(.*?)</span>', re.I | re.S)
_ANY_TAG = re.compile(r"<[^>]+>")


def card_for_llm(card: str) -> str:
    tagged = []
    for m in _ALLERGEN.findall(card):
        name = m.strip().lower()
        if name and name not in tagged:
            tagged.append(name)
    text = _ANY_TAG.sub("", card)
    return f"{text} Allergens tagged in the ingredient list: {', '.join(tagged) if tagged else 'none'}."