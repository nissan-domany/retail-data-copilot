import pytest
from pydantic import ValidationError

from retail_data_copilot.filters import Filters, to_sql, caveats_for, ALLERGEN_CAVEAT


def test_empty_filters_match_everything():
    assert to_sql(Filters()) == ("TRUE", [])


def test_numeric_values_are_parameters_not_text():
    f = Filters(category="cereal", numeric=[{"field": "sugars_g", "op": "<", "value": 5}])
    sql, params = to_sql(f)
    assert "(sugars_g < %s)" in sql
    assert params == [5.0]


def test_parameter_order_matches_placeholders():
    f = Filters(numeric=[{"field": "protein_g", "op": ">=", "value": 10}], gluten_free=True, max_size_g=100)
    sql, params = to_sql(f)
    assert sql.index("protein_g") < sql.index("size_value")
    assert params == [10.0, 100.0]


def test_literal_percent_signs_are_escaped():
    sql, _ = to_sql(Filters(peanut_free=True))
    assert "%%peanut%%" in sql


@pytest.mark.parametrize("bad", [
    {"numeric": [{"field": "salt_g", "op": "<", "value": 1}]},                      # field not allowed
    {"numeric": [{"field": "sugars_g", "op": "; DROP TABLE products", "value": 1}]},  # operator not allowed
    {"category": "pizza"},                                                           # unknown category
    {"unknown_key": True},                                                           # extra key
])
def test_invalid_model_output_is_rejected(bad):
    with pytest.raises(ValidationError):
        Filters.model_validate(bad)

def test_high_protein_flag_uses_the_energy_rule():
    sql, _ = to_sql(Filters(high_protein=True))
    assert "protein_g * 4 >= 0.2 * energy_kcal" in sql

def test_label_flags_match_all_tag_variants():
    sql, _ = to_sql(Filters(kosher=True))
    assert "en:kosher" in sql and "en:orthodox-union-kosher" in sql

def test_unsupported_is_never_used_in_sql():
    assert to_sql(Filters(unsupported=["halal"])) == ("TRUE", [])

def test_nutriscore_is_a_parameter_list():
    sql, params = to_sql(Filters(nutriscore=["a", "b"]))
    assert "nutriscore_grade = ANY(%s)" in sql
    assert params == [["a", "b"]]


def test_caveats_unsupported_allergen():
    out = caveats_for({}, ["nut free"])
    assert any("not applied" in c for c in out)
    assert ALLERGEN_CAVEAT in out


def test_caveats_allergen_flag_only():
    assert caveats_for({"peanut_free": True}, []) == [ALLERGEN_CAVEAT]


def test_caveats_none():
    assert caveats_for({"vegan": True}, []) == []

def test_cereal_category_is_not_a_substring_match():
    where, _ = to_sql(Filters(category="cereal"))
    assert "en:breakfast-cereals" in where
    assert "ILIKE '%cereal%'" not in where

def test_snack_category_excludes_cooking_helpers():
    where, _ = to_sql(Filters(category="snack"))
    assert "en:cooking-helpers" in where

def test_cracker_category_excludes_cookies_by_tag():
    where, _ = to_sql(Filters(category="cracker"))
    assert "en:crackers-appetizers" in where

def test_chocolate_category_is_chocolate_confectionery():
    where, _ = to_sql(Filters(category="chocolate"))
    assert "en:chocolate-candies" in where