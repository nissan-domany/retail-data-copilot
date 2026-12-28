from retail_data_copilot.cards import card_for_llm


def test_tagged_allergens_listed_and_markup_removed():
    card = 'Ingredients: <span class="allergen">oats</span>, sugar, <span class="allergen">walnuts</span>, <span class="allergen">oats</span>. NOVA group: 4.'
    out = card_for_llm(card)
    assert "<" not in out
    assert out.endswith("Allergens tagged in the ingredient list: oats, walnuts.")


def test_no_tags_says_none():
    out = card_for_llm("Ingredients: walnuts, raisins. NOVA group: 4.")
    assert out.endswith("Allergens tagged in the ingredient list: none.")