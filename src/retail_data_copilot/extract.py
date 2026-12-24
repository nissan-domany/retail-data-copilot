"""Question -> Filters, using Claude with a tool whose input schema is the Filters schema.

If anything goes wrong (API error, no tool call, output that fails validation) we return empty
filters, so the search falls back to plain vector search: this step can never do worse than the baseline.
"""
import logging
import os

import anthropic
from dotenv import load_dotenv
from pydantic import ValidationError

from retail_data_copilot.filters import Filters

load_dotenv()
log = logging.getLogger(__name__)
MODEL = os.getenv("LLM_MODEL", "claude-haiku-5-5")

SYSTEM = """You turn a shopper's question about grocery products into search filters. Always call set_filters exactly once (with no arguments set if the question implies no filters).

Rules:
- Set a filter only if the question states or clearly implies it. When unsure, leave it out: a missing filter costs little, a wrong one removes the right product.
- All numeric values are per 100 g (or per 100 ml). Use the numbers the user gives. For vague words use these definitions:
  sugar free / zero sugar -> sugars_g <= 0.5; low sugar -> sugars_g <= 5; unsweetened -> sugars_g <= 1;
  low fat -> fat_g <= 3; low saturated fat -> sat_fat_g <= 1.5; high fiber -> fiber_g >= 6;
  low calorie / low energy -> energy_kcal <= 40. "High protein" -> the high_protein flag.
- category: set it only when the question names the product type itself (cereal, crackers, yogurt, soda, snack, chocolate, plant milk). If the type is something else (a bar, a cake, a cookie, a drink) and a listed word is only a flavor, leave category unset: many products have a missing or too-general category, so a category filter would remove valid products. (Soft or fizzy drinks -> soda; milk alternative or dairy-free milk -> plant-based-milk.)
- nutriscore: the allowed grades, e.g. "nutri-score A" -> ["a"], "A or B" -> ["a", "b"]. "Healthy" is not a grade: leave it empty.
- Flags: vegan, vegetarian, organic, gluten_free, kosher, non_gmo, palm_oil_free, peanut_free, no_artificial_flavors, no_preservatives. "Up to 100g package" -> max_size_g = 100.
- unsupported: short phrases for hard requirements you recognize but cannot express with the filters above (a certification, diet, ingredient exclusion or number we do not have, e.g. "halal", "child friendly"). Never put tastes, flavors, brands or product names there.
- Never filter on taste, flavor, brand, product names or vague qualities (salty, crunchy, cheese flavor, child friendly): the semantic search handles those.
- The question may be in any language, such as Hebrew; extract the same filters.
- Every hard requirement in the question must end up either as a filter or in unsupported. Never drop one silently.
- If you cannot tell what a requirement means (no clear direction such as "with 100 calories", or a per-serving amount you cannot convert), put it in unsupported instead of guessing."""

TOOL = {
    "name": "set_filters",
    "description": "Set the structured filters for the product search.",
    "input_schema": Filters.model_json_schema(),
}


def extract_filters(question: str) -> Filters:
    try:
        client = anthropic.Anthropic()
        msg = client.messages.create(
            model=MODEL, max_tokens=1000, system=SYSTEM, tools=[TOOL],
            messages=[{"role": "user", "content": question}],
        )
        call = next(b for b in msg.content if b.type == "tool_use")
        return Filters.model_validate(call.input)
    except (ValidationError, StopIteration, anthropic.APIError) as e:
        log.warning("filter extraction failed for %r: %s", question, e)
        return Filters()