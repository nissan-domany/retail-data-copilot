from retail_data_copilot.extract import extract_filters

QUESTIONS = [
    "cereal with less than 5 grams of sugar",
    "peanut free cereals",
    "gluten free salty snacks up to 100g package",
    "high protein low calorie yogurt",
    "organic palm-oil-free milk alternative",
    "child friendly crackers",
    "how much sugar is in Chocolate Lucky Charms",
    "משקאות קלים בלי סוכר",
    "kosher crackers",
    "non gmo organic cereal",
    "halal snacks",
    "high protein chocolate bar",
    "nutri-score A cereal",
    "palm oil free chocolate"
]
for q in QUESTIONS:
    print(q)
    print("  ", extract_filters(q).model_dump(exclude_defaults=True))