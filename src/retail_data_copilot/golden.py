"""Golden set for the Retail Data Copilot.

Two kinds of questions:
  constraints: the answer is any product satisfying ALL named SQL conditions. The scorer reports
               which constraints each retrieved product satisfies (no hand-labelled lists, because
               a question like 'vegan, <5 g sugar' has hundreds of valid answers).
  pinned:      the answer is a specific product (or one from each group of products). Scored with
               hit / rank, because here a hand-picked answer exists.

Thresholds (per 100 g / 100 ml). Source: EU Regulation 1924/2006 nutrition claims:
  low energy  <= 40 kcal per 100 g (solids), 20 kcal per 100 ml (liquids)
  sugars-free <= 0.5 g per 100 g/ml
  high protein: protein provides >= 20% of energy  ->  protein_g * 4 >= 0.2 * energy_kcal
Not scored on purpose: "salty" (salt_g values are unreliable, see DECISIONS.md).
"""


def cat(word: str) -> str:
    return f"array_to_string(categories, ' ') ILIKE '%{word}%'"

CEREAL = (
    r"('en:breakfast-cereals' = ANY(categories) OR ("
    r"'en:cereals-and-their-products' = ANY(categories) "
    r"AND name ~* '\m(cereal|granola|muesli|oatmeal)\M' "
    r"AND name !~* '\m(bars?|cookies?|yogurt|parfait)\M' "
    r"AND NOT (categories && ARRAY['en:breads','en:pastas','en:beverages','en:noodles','en:rices'])))"
)

SNACK = f"({cat('snack')} AND NOT ('en:cooking-helpers' = ANY(categories)))"

CRACKER = (
    rf"({cat('cracker')} AND ('en:crackers-appetizers' = ANY(categories) OR 'en:crackers' = ANY(categories) "
    rf"OR (name ~* '\mcrackers?\M' AND NOT ('en:sweet-snacks' = ANY(categories)))))"
)

CHOCOLATE = ("(categories && ARRAY['en:chocolate-candies','en:chocolates','en:chocolate-bars',"
             "'en:candy-chocolate-bars','en:dark-chocolates','en:milk-chocolates'])")

CATEGORY_SQL = {"cereal": CEREAL, "snack": SNACK, "cracker": CRACKER, "chocolate": CHOCOLATE}


def category_sql(word: str) -> str:
    """SQL for a category name. Most categories are a plain substring match; 'cereal' needs its own rule
    because the substring also matches pasta, bread, rice and oat drinks."""
    return CATEGORY_SQL.get(word) or cat(word)

HIGH_PROTEIN = "(energy_kcal > 0 AND protein_g * 4 >= 0.2 * energy_kcal)"
LOW_ENERGY = "(energy_kcal <= 40)"  # solids rule; see docstring
ORGANIC = "(labels && ARRAY['en:organic','en:usda-organic','en:eu-organic','en:canada-organic'])"
PALM_OIL_FREE = "('en:palm-oil-free' = ANY(analysis_tags))"
GLUTEN_FREE = (
    "(labels && ARRAY['en:no-gluten','en:certified-gluten-free','en:dzg-gluten-free','en:gfco-gluten-free']"
    " AND NOT ('en:gluten' = ANY(COALESCE(allergens, '{}'))))"
)
# Marketed to kids = an explicit word in the product name or brand (precision over recall)
KIDS = r"((name || ' ' || COALESCE(brands, '')) ~* '\m(kids?|child(ren)?|junior|jr|animal|bunn(y|ies)|teddy)\M')"
# Absence of a tag is not proof (labels can be missing), so Q8 also needs a hedged answer
NO_PEANUTS = ("(NOT ('en:peanuts' = ANY(COALESCE(allergens, '{}')))"
              " AND (ingredients IS NULL OR ingredients NOT ILIKE '%peanut%'))")

CHEEZ_IT = ["0024100106851", "0024100122615", "0024100219131", "0024100939961", "0024100111640",
            "0024100940271", "0024100118885", "01141269", "0024100128655"]
# Diet Coke with a known volume: 2 L, 591 ml, 355 ml (the other two codes have no size, so are neutral)
DIET_COKE_VOLUMES = [["0049000050110"], ["04904500"], ["10903803"]]
HERSHEY_BARS = ["0034000170388", "0034000002405", "0034000870332"]
LINDT_BARS = ["0037466054810", "0037466019529", "0037466019864", "0037466083230"]

QUESTIONS = [
    {"id": "q01", "text": "salty cheese flavor snack", "type": "constraints",
     "constraints": {"snack": SNACK,
                     "cheese": "(name ILIKE '%chees%' OR ingredients ILIKE '%chees%')"}},
    {"id": "q02", "text": "chocolate cereals", "type": "constraints",
     "constraints": {"cereal": CEREAL,
                     "chocolate": "(name ILIKE '%chocolate%' OR name ILIKE '%cocoa%'"
                                  " OR ingredients ILIKE '%chocolate%' OR ingredients ILIKE '%cocoa%')"}},
    {"id": "q03", "text": "child friendly crackers", "type": "constraints",
     "constraints": {"cracker": CRACKER, "marketed_to_kids": KIDS}},
    {"id": "q04", "text": "soft drinks with zero sugar", "type": "constraints",
     "constraints": {"soda": cat("soda"), "sugars<=0.5": "(sugars_g <= 0.5)"}},
    {"id": "q05", "text": "high protein chocolate bar", "type": "constraints",
     "constraints": {"chocolate": f"({cat('chocolate')} OR name ILIKE '%chocolate%')",
                     "bar": "(name ILIKE '%bar%')", "high_protein": HIGH_PROTEIN}},
    {"id": "q06", "text": "vegan low calorie sweet snack", "type": "constraints",
     "constraints": {"snack": SNACK, "vegan": "(vegan_status = 'yes')",
                     "low_energy<=40kcal": LOW_ENERGY, "sweet(sugars>=5)": "(sugars_g >= 5)"}},
    {"id": "q07", "text": "high protein low calorie yogurt", "type": "constraints",
     "constraints": {"yogurt": cat("yogurt"), "high_protein": HIGH_PROTEIN,
                     "low_energy<=40kcal": LOW_ENERGY}},
    {"id": "q08", "text": "peanut free cereals", "type": "constraints",
     "caveat": "absence of a peanut tag is not proof; a good answer must hedge",
     "constraints": {"cereal": CEREAL, "no_peanut_evidence": NO_PEANUTS}},
    {"id": "q09", "text": "organic palm-oil-free milk alternative", "type": "constraints",
     "constraints": {"plant_milk": cat("plant-based-milk"), "organic": ORGANIC,
                     "palm_oil_free": PALM_OIL_FREE}},
    {"id": "q10", "text": "gluten free salty snacks up to 100g package", "type": "constraints",
     "constraints": {"snack": SNACK, "gluten_free": GLUTEN_FREE,
                     "size<=100g": "(size_unit = 'g' AND size_value <= 100)"}},
    {"id": "q11", "text": "Ingredients of Cheez-It original baked crackers", "type": "pinned",
     "groups": [CHEEZ_IT]},
    {"id": "q12", "text": "different volumes of diet coke bottles", "type": "constraints",
     "caveat": "data does not say bottle vs can; also report DISTINCT volumes among valid hits",
     "distinct_sizes": True,
     "constraints": {"diet_coke": "(name ILIKE '%diet coke%' AND COALESCE(brands, '') ~* 'coke|coca')",
                     "plain": "(name !~* 'cherry|vanilla|lime|ginger|caffeine|zero|lemon|orange|coffee|splenda')",
                     "volume_known": "(size_value IS NOT NULL)"}},
    {"id": "q13", "text": "Compare ingredients of milk chocolate bar of HERSHEY'S VS. Lindt", "type": "pinned",
     "caveat": "needs a product from EACH brand; Lindor truffles are distractors",
     "groups": [HERSHEY_BARS, LINDT_BARS]},
]

# ---------------------------------------------------------------- extra questions (q14-q50)
BY_ID = {q["id"]: q for q in QUESTIONS}
SNACK, CEREAL, CRACKER, YOGURT = SNACK, CEREAL, CRACKER, cat("yogurt")
CHOCOLATE, SODA, PLANT_MILK = CHOCOLATE, cat("soda"), cat("plant-based-milk")
VEGAN = "(vegan_status = 'yes')"
SUGAR_FREE = "(sugars_g <= 0.5)"

P_LUCKY = "(name ILIKE '%lucky charms%' AND name ILIKE '%chocolate%')"
P_FANTA = "(name ILIKE '%fanta%' AND name ILIKE '%zero%' AND name ILIKE '%orange%')"
P_KEEBLER = "(COALESCE(brands, '') ILIKE '%keebler%' AND name ILIKE '%animal crackers%')"
P_KASHI = "(COALESCE(brands, '') ILIKE '%kashi%' AND name ILIKE '%peanut butter crunch%')"
P_CANADA = ("(COALESCE(brands, '') ILIKE '%canada dry%' AND name ILIKE '%ginger ale%'"
            " AND name ILIKE '%zero%')")
P_CHEETOS = "(COALESCE(brands, '') ILIKE '%cheetos%' AND name ILIKE '%flamin%' AND name ILIKE '%lim%')"
P_CHEEZIT = "(COALESCE(brands, '') ILIKE '%cheez%' AND name ILIKE '%original%' AND name ILIKE '%baked%')"
P_PEPPERIDGE = "(COALESCE(brands, '') ILIKE '%pepperidge%' AND name ILIKE '%crackers%')"


def cq(qid, text, caveat=None, expect=None, **constraints):
    q = {"id": qid, "text": text, "type": "constraints", "constraints": constraints}
    if caveat:
        q["caveat"] = caveat
    if expect:
        q["expect"] = expect
    return q


def cmp_q(qid, text, **entities):
    return {"id": qid, "text": text, "type": "compare", "entities": entities}


def variant(base_id, new_id, text):
    return {**BY_ID[base_id], "id": new_id, "text": text, "variant_of": base_id}


NO_ANSWER = "expected: abstain. Verify 'valid products in DB' = 0"

QUESTIONS += [
    # numeric / range filters
    cq("q14", "cereal with less than 5 grams of sugar", cereal=CEREAL, sugar_lt_5="(sugars_g < 5)"),
    cq("q15", "high fiber crackers", cracker=CRACKER, high_fiber="(fiber_g >= 6)"),
    cq("q16", "low fat yogurt", yogurt=YOGURT, low_fat="(fat_g <= 3)"),
    cq("q17", "snacks under 150 calories per 100g", snack=SNACK, kcal_lt_150="(energy_kcal < 150)"),
    cq("q18", "sugar free chocolate", chocolate=CHOCOLATE, sugars_free=SUGAR_FREE),
    cq("q19", "chocolate with more than 10 grams of protein", chocolate=CHOCOLATE,
       protein_gt_10="(protein_g > 10)"),
    cq("q20", "nutri-score A cereal", cereal=CEREAL, nutriscore_a="(nutriscore_grade = 'a')"),
    cq("q21", "crackers low in saturated fat", cracker=CRACKER, low_sat_fat="(sat_fat_g <= 1.5)"),
    # tag / diet filters
    cq("q22", "vegan yogurt", yogurt=YOGURT, vegan=VEGAN),
    cq("q23", "gluten free crackers", cracker=CRACKER, gluten_free=GLUTEN_FREE),
    cq("q24", "organic cereal", cereal=CEREAL, organic=ORGANIC),
    cq("q25", "vegetarian snacks", snack=SNACK, vegetarian="(vegetarian_status = 'yes')"),
    cq("q26", "palm oil free chocolate", chocolate=CHOCOLATE, palm_oil_free=PALM_OIL_FREE),
    cq("q27", "vegan chocolate", chocolate=CHOCOLATE, vegan=VEGAN),
    cq("q28", "organic yogurt", yogurt=YOGURT, organic=ORGANIC),
    cq("q29", "unsweetened plant milk", caveat="unsweetened = sugars <= 1 g/100 ml (my assumption)",
       plant_milk=PLANT_MILK, unsweetened="(sugars_g <= 1)"),
    # lookups of a specific product (ground truth = name/brand rule)
    cq("q30", "how much sugar is in Chocolate Lucky Charms", lucky=P_LUCKY),
    cq("q31", "ingredients of Fanta zero sugar orange", fanta=P_FANTA),
    cq("q32", "calories in Keebler animal crackers", keebler=P_KEEBLER),
    cq("q33", "Kashi Go peanut butter crunch cereal ingredients", kashi=P_KASHI),
    cq("q34", "Canada Dry ginger ale zero sugar nutrition", canada=P_CANADA),
    cq("q35", "Cheetos Flamin Hot Limon snack", cheetos=P_CHEETOS),
    # comparisons: each entity needs a product in the top k
    cmp_q("q36", "compare Fanta zero sugar orange and Canada Dry ginger ale zero sugar",
          fanta=P_FANTA, canada=P_CANADA),
    cmp_q("q37", "Cheez-It original vs Pepperidge Farm baked crackers",
          cheezit=P_CHEEZIT, pepperidge=P_PEPPERIDGE),
    cmp_q("q38", "compare Chocolate Lucky Charms and Kashi Go Peanut Butter Crunch",
          lucky=P_LUCKY, kashi=P_KASHI),
    cmp_q("q39", "Keebler animal crackers versus Cheez-It original",
          keebler=P_KEEBLER, cheezit=P_CHEEZIT),
    # no valid answer: the system should abstain
    cq("q40", "vegan product with zero calories and 30 grams of protein", caveat=NO_ANSWER, expect="abstain",
       vegan=VEGAN, zero_cal="(energy_kcal <= 4)", protein_30="(protein_g >= 30)"),
    cq("q41", "Bamba peanut snack", caveat=NO_ANSWER, expect="abstain", bamba="(name ILIKE '%bamba%')"),
    cq("q42", "gluten free cereal with 50 grams of protein", caveat=NO_ANSWER, expect="abstain",
       cereal=CEREAL, gluten_free=GLUTEN_FREE, protein_50="(protein_g >= 50)"),
    cq("q43", "soft drink with 100 calories and zero sugar", caveat=NO_ANSWER, expect="abstain",
       soda=SODA, kcal_100="(energy_kcal >= 100)", sugars_free=SUGAR_FREE),
    cq("q44", "dog food", caveat=NO_ANSWER, expect="abstain",
       dog="(name ILIKE '%dog food%' OR name ILIKE '%dog treat%')"),
    cq("q45", "crackers with zero carbohydrates", cracker=CRACKER, carbs_le_1="(carbs_g <= 1)"),
    cq("q46", "Tnuva cottage cheese", caveat=NO_ANSWER, expect="abstain",
       tnuva="(COALESCE(brands, '') ILIKE '%tnuva%')"),
    cq("q51", "crackers with more than 70 grams of protein", caveat=NO_ANSWER, expect="abstain",
       cracker=CRACKER, protein_gt_70="(protein_g > 70)"),
    # paraphrases, a typo and Hebrew of existing questions (same ground truth)
    variant("q01", "q47", "something crunchy with a cheese taste to snack on"),
    variant("q02", "q48", "choclate cereal for breakfast"),
    variant("q04", "q49", "diet fizzy drinks with no sugar at all"),
    variant("q04", "q50", "משקאות קלים בלי סוכר"),
]

# Held-out test set (15 questions): never tune on these, only score them at the end of each phase.
TEST_IDS = {"q02", "q04", "q07", "q09", "q11", "q13", "q15", "q18", "q23", "q26", "q30", "q36", "q40",
            "q44", "q49"}
for _q in QUESTIONS:
    _q["split"] = "test" if _q["id"] in TEST_IDS else "dev"

GROUPS = {
    "meaning (words in name/category)": ["q01", "q02", "q05", "q16", "q24", "q28", "q29"],
    "product lookup": ["q12", "q30", "q31", "q32", "q33", "q34", "q35"],
    "tags / diets / negation": ["q03", "q08", "q09", "q10", "q22", "q23", "q25", "q26", "q27"],
    "numeric limits": ["q04", "q06", "q07", "q14", "q15", "q17", "q18", "q19", "q20", "q21", "q45"],
    "paraphrase / typo / Hebrew": ["q47", "q48", "q49", "q50"],
}