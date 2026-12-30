"""Structured filters. The LLM only produces this JSON; this code, not the LLM, writes the SQL.

Everything is whitelisted: field names, operators and categories are fixed lists, and numbers go
in as query parameters, so a bad or malicious model output cannot change the query.
Predicate definitions are shared with the golden set (golden.py), so the evaluation of the
extractor measures the extraction, not the definitions.
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from retail_data_copilot.golden import GLUTEN_FREE, NO_PEANUTS, ORGANIC, PALM_OIL_FREE, VEGAN, cat, HIGH_PROTEIN, category_sql

Category = Literal["snack", "cereal", "cracker", "yogurt", "chocolate", "soda", "plant-based-milk"]
NumericField = Literal["energy_kcal", "sugars_g", "protein_g", "fat_g", "sat_fat_g", "fiber_g", "carbs_g"]


class NumericFilter(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: NumericField
    op: Literal["<", "<=", ">", ">="]
    value: float


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid")  # unknown keys from the model are errors, not ignored
    category: Category | None = None
    numeric: list[NumericFilter] = Field(default_factory=list)
    nutriscore: list[Literal["a", "b", "c", "d", "e"]] = Field(default_factory=list)
    vegan: bool = False
    vegetarian: bool = False
    organic: bool = False
    gluten_free: bool = False
    palm_oil_free: bool = False
    peanut_free: bool = False
    high_protein: bool | None = None
    kosher: bool = False
    non_gmo: bool = False
    no_artificial_flavors: bool = False
    no_preservatives: bool = False
    unsupported: list[str] = Field(default_factory=list)  # recognized but cannot be filtered; never used in SQL
    max_size_g: float | None = None

def has_label(*tags: str) -> str:
    arr = ", ".join(f"'{t}'" for t in tags)  # tags are constants written here, never user input
    return f"(labels && ARRAY[{arr}])"

FLAG_SQL = {
    "vegan": VEGAN,
    "vegetarian": "(vegetarian_status = 'yes')",
    "organic": ORGANIC,
    "gluten_free": GLUTEN_FREE,
    "palm_oil_free": PALM_OIL_FREE,
    "peanut_free": NO_PEANUTS,
    "high_protein": HIGH_PROTEIN,
    "kosher": has_label("en:kosher", "en:orthodox-union-kosher"),
    "non_gmo": has_label("en:no-gmos", "en:non-gmo-project"),
    "no_artificial_flavors": has_label("en:no-artificial-flavors"),
    "no_preservatives": has_label("en:no-preservatives"),
}

FLAG_MEANING = {
    "vegan": "vegan according to the ingredient analysis or the label",
    "vegetarian": "vegetarian according to the ingredient analysis or the label",
    "organic": "carries an organic label (unlabeled products may also be organic)",
    "gluten_free": "carries a gluten-free label and has no gluten allergen tag",
    "kosher": "carries a kosher label (unlabeled products may also be kosher)",
    "non_gmo": "carries a non-GMO label",
    "palm_oil_free": "the ingredient analysis found no palm oil",
    "peanut_free": "no peanut allergen tag and no 'peanut' in the ingredient text; NOT a guarantee, "
                   "because allergen and ingredient data are often missing",
    "no_artificial_flavors": "carries a no-artificial-flavors label",
    "no_preservatives": "carries a no-preservatives label",
    "high_protein": "at least 20% of the energy comes from protein",
}
ALLERGEN_FLAGS = {"peanut_free", "gluten_free"}
ALLERGEN_CAVEAT = ("Allergen information is often incomplete. 'Free of X' here means X is not listed, "
                   "which is not a guarantee. If you have an allergy or celiac disease, check the package.")
import re  # if not already imported

NOT_APPLIED_CAVEAT = ("These requirements were not applied as filters, so the search did not guarantee "
                      "them: {items}. Check each product yourself.")
_ALLERGY_WORDS = re.compile(
    r"\b(allerg\w*|nuts?|peanuts?|gluten|lactose|dairy|milk|eggs?|soy|sesame|shellfish|fish|wheat|celiac)\b", re.I)


def caveats_for(applied: dict, unsupported: list[str]) -> list[str]:
    out = []
    if unsupported:
        out.append(NOT_APPLIED_CAVEAT.format(items="; ".join(unsupported)))
    if ALLERGEN_FLAGS & set(applied) or any(_ALLERGY_WORDS.search(u) for u in unsupported):
        out.append(ALLERGEN_CAVEAT)
    return out

def esc(sql: str) -> str:
    return sql.replace("%", "%%")  # a literal % in a query that also has parameters


def to_sql(f: Filters) -> tuple[str, list]:
    """Return (WHERE fragment, parameters). The placeholders appear in the same order as the parameters."""
    parts, params = [], []
    if f.category:
        parts.append(esc(category_sql(f.category)))
    for n in f.numeric:
        parts.append(f"({n.field} {n.op} %s)")
        params.append(n.value)
    if f.nutriscore:
        parts.append("(nutriscore_grade = ANY(%s))")
        params.append(f.nutriscore)
    for flag, sql in FLAG_SQL.items():
        if getattr(f, flag):
            parts.append(esc(sql))
    if f.max_size_g is not None:
        parts.append("(size_unit = 'g' AND size_value <= %s)")
        params.append(f.max_size_g)
    return (" AND ".join(parts) if parts else "TRUE"), params