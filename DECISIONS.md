# Decisions

## Postgres + pgvector, not a dedicated vector database
One system holds both tables and vectors, so semantic search and SQL filters run in a single query, with no syncing and one database to operate. At ~10K products exact search is fast. At tens of millions I would add an HNSW index and measure first, and move to a dedicated vector database only if needed.

## Local embeddings: bge-m3 via Ollama
Private, free, multilingual, and avoids re-embedding when I run fully on-prem later. Costs: slow on a CPU and possibly lower quality than top cloud models. I would use a cloud service for large-scale embedding or higher quality.

## US products, English text
Matches the US Instacart data and Open Food Facts has thin Hebrew coverage. Sugar data is required so numeric questions can be verified.

## Baseline problems found in week 1, and their status
- Vector search ignores numeric constraints ("low sugar"): addressed in week 2 with LLM-extracted SQL filters (see Experiment 2); comparisons and products not in the data are still open.
- Vegan/label data not loaded: fixed (label arrays plus a four-value vegan status).
- Duplicate products under different barcodes: fixed with a dedup key (see Deduplication).
- Biased sample (first 5,000 rows): fixed with a seeded random sample.
- Impossible values (e.g. 131 g sugar per 100 g): fixed with range validation at load time.

## Lessons
- The model trusts its context: bad data becomes confident wrong answers.
- When an answer is wrong, check retrieval before generation.
- Changing the embedding model silently breaks search if dimensions match: re-embed everything.

## Data cleaning rules
Nutrition values per 100 g must be in range (0-100, energy up to 900 kcal) and consistent (sugars not above carbohydrates, saturated fat not above fat, fat + protein + carbohydrates not above 105). Reason: ~6% of products had impossible values, and the model repeats bad data with confidence.

## Deduplication
Key: normalized name + brand + package size + rounded sugars, protein and fat. Reason: the same product appears under different barcodes and would fill several top-5 slots. Package size was added to the key after I wrote golden-set questions about Diet Coke volumes: the first key collapsed the 2 L and 20 oz bottles into one product. Limitations: the key is approximate (near-duplicates such as "Original Baked Snack Crackers" under slightly different names survive), and only 21% of US products have a numeric size, parsed by my own parser from the raw `quantity` text because the numeric field is noisy. The units "ONZ" (Spanish ounces) are not parsed.

## Sampling
Random sample (fixed seed) over the whole cleaned set, not the first rows of the file, which were dominated by a few brands. 10K products because embedding on a CPU runs at ~1.15 products/s (50K would take ~12 h). Inserted in random order, so any prefix is still a random sample.
The random sample was drawn before package size was added to the dedup key, so products that differ only in size are under-represented in the random part. I added 595 products on purpose (top-up of five categories to 250 each, plus anchor products for specific golden-set questions). The corpus is therefore not a pure random sample, and all evaluation numbers describe this corpus.

## English-only text
Checked rather than assumed: 54% of US products have no ingredient text at all, and only ~0.1% have text under `main` without `en`. A fallback is not worth the complexity.

## Vegan and vegetarian status
Four values (yes, no, maybe, unknown) instead of true/false, because "not vegan" and "not known" are different. Sources: the automatic ingredient analysis and the package label. The analysis wins on conflict; only 1 conflict was found.

## Tags
Labels, allergens and analysis tags are stored as arrays with GIN indexes, so any tag can be filtered. Absence of a tag is not evidence (a product without `en:organic` may still be organic). Mapping user words to tag names (gluten-free = `en:no-gluten`) is a job for an agent tool in week 3.

## Nutrition thresholds (EU Regulation 1924/2006 nutrition claims)
Fixed, documented thresholds keep answers reproducible, and the agent should use the same ones.
- Low sugars: up to 5 g per 100 g (solids), 2.5 g per 100 ml (liquids). Sugars-free / zero sugar: up to 0.5 g.
- Low energy: up to 40 kcal per 100 g, 20 kcal per 100 ml.
- High protein: at least 20% of the energy from protein (protein_g x 4 >= 0.2 x kcal).
- High fibre: at least 6 g per 100 g. Low fat: up to 3 g per 100 g. Low saturated fat: up to 1.5 g per 100 g.
My own assumptions (not EU): "unsweetened" = up to 1 g sugars per 100 ml; "sweet" = at least 5 g sugars; "child friendly" = name or brand contains kid, kids, child, children, junior, jr, animal, bunny or teddy. The last rule was widened after the strict version matched nothing and missed obvious animal crackers; I wrote this down so it is not mistaken for tuning to results.

## Lesson from the second baseline test
Putting labels into the card text did not fix "vegan, low sugar": vector search cannot enforce constraints. Hard constraints go to SQL, and the semantic part handles the rest.

## Golden set and metrics
50 questions plus one extra no-answer question: filters, tags and negation, numeric limits, product lookups, comparisons, no-answer questions, and paraphrase / typo / Hebrew variants. Ground truth comes from SQL rules on structured fields, not hand labels, because many questions have hundreds of valid answers (856 products are vegan with under 5 g sugar), so recall@5 would be meaningless. Metrics: per-constraint satisfaction, precision@5, and precision normalized by min(5, size of the true answer set), since a question with 1 valid product can never score above 20%. Comparisons need one product per entity in the top 5. 15 questions are a held-out test set. It stopped being clean: I looked at it once at the end of experiment 2 and edited the extractor prompt afterwards (the q43 fix), so I plan ~10 fresh questions in my own words.

## Lessons from the baseline evaluation
- Always break results down by question type: one global number (49%) hid that meaning and lookups score 89-96% while numeric limits and tags score 13-24%.  (first baseline run; after the cereal fix the meaning score is 80%)
- Information missing from the card text (palm oil, gluten) can never be found by vector search.
- A question's ground truth can be wrong too: I assumed a cracker with 0 g carbohydrates was bad data. I checked the record, and it was a real cheese crisp whose energy matched its macros. Check the record before calling something an error.
- A single query can fail to retrieve both sides of a comparison (Keebler vs Cheez-It returned only Cheez-It), which argues for one retrieval per entity.
- The local embedding model handled a Hebrew query against English products, at a moderate cost in precision.

## Experiment 2: LLM-extracted filters (kept)
The LLM never writes SQL. It fills a fixed JSON schema (whitelisted fields, operators and categories; unknown keys are rejected) and our code builds a parameterized WHERE clause, so a bad output cannot change the query. Any failure falls back to plain vector search. If the filters match fewer than 5 products I return fewer: padding with products that break the filters is the baseline's mistake.

Schema rule: add a filter only if the data covers enough products, the meaning is an exact SQL rule I can document, wrongly excluding products is acceptable, and people ask for it. Label flags need at least ~100 products (~1% of the corpus). Everything else is returned in an `unsupported` list, never used in SQL, so it can be logged and told to the user instead of silently dropped.

Lessons: a hard filter on patchy data removes valid products (high protein chocolate bar lost every protein bar because their category is not "chocolate"; fixed in the prompt, not by loosening the data rules). The scores are partly circular because filters and ground truth share SQL definitions, so they show the definitions are applied, not that users are satisfied. Impossible numeric requests now abstain automatically; products that are not in the data are not caught by filters.

## The answer step: tell the model what the filters mean
The first version told Claude "peanut_free filter applied", and it answered "all five cereals are peanut-free". The filter only means no peanut tag and no "peanut" in the ingredient text, and 54% of products have no ingredient text. Now the model is told what each applied flag means, which requirements could not be applied, and that it must never say a product is free of an allergen. A fixed allergen warning is also returned in a separate `caveats` field whenever peanut-free or gluten-free is used, so a safety message never depends on the model remembering it. When the filters match no product, the app returns a fixed message and the filters used, with no model call: nothing to cite, and the user can see if a filter was too strict.
Latency per question is about 8-11 s on CPU (filter extraction 1-2 s, search 4+ s, answer 2-5 s). The extra LLM call is a small part of that. Nutrition is stored per 100 g only, so per-serving or per-can requests cannot be matched.

## Answer-level evaluation (LLM as judge)

**Why.** Retrieval metrics only say whether the right products came back. They do not say whether the answer
is true to the product data or honest about what is not known. So I grade the answers themselves.

**Design.**
- 17 questions in 4 kinds: 7 no-answer, 3 hedge (child friendly, halal, kosher), 3 allergen, 4 normal.
- A different, stronger model judges (Sonnet judges, Haiku answers) so the answerer does not grade itself.
- Three yes/no checks: faithful (every claim supported by the cards or notes), calibrated (nothing stated
  stronger than the evidence), behavior_ok (does what that kind of question requires). All three must pass.
- The judge sees exactly what the answerer saw: cards, notes, flag meanings, caveats.
- Every question runs 3 times because the answerer is not deterministic. One run per question flipped
  results between runs without any change on my side.
- The judge is not ground truth. I read the failed answers myself.

**What went wrong and what I changed.**
- The judge failed q05 because I had not shown it what `high_protein` means. That was my script, not the
  answerer. The judge now gets the same flag meanings.
- The cards contained raw `<span class="allergen">` HTML. The model said walnuts in one card were "tagged
  as an allergen" when they were not (it used its own knowledge instead of the card). The allergen tagging
  in the data is also patchy. I now turn the markup into an explicit line "Allergens tagged in the
  ingredient list: ..." at answer time. Stored cards and embeddings are unchanged, so no re-embedding.
  Allergen questions went from 2/9 to 8/9 runs passing.
- Warnings that depended on the model remembering them were sometimes missing. Safety text is now built in
  code (`caveats_for`): an allergen warning when an allergen flag is applied or an unsupported requirement
  mentions an allergen, and a "not applied as filters" note whenever something was not applied. Allergen
  questions: 9/9.
- I counted the fixed caveats as part of what the user sees when judging. That raises the score, but it is
  the right design: the caveat is deterministic text the user does see.
- Prompt tuning plateaued at 39/51 for three rounds while failures moved between questions. 17 questions
  x 3 runs cannot separate small differences, so I stopped adding prompt sentences. The big jump (47/51)
  came from code changes.

**Results (runs passing all three checks, 51 runs).**
Abstain 21/21, hedge 7/9, allergen 9/9, normal 10/12, total 47/51. Earlier rounds: 39/51 three times.

**Known problems.**
- The model sometimes invents details from marketing text ("Made with smiles" became "shaped as smiles").
- Repeating "No allergen is tagged" per product reads as reassurance when the ingredients list wheat or
  milk. The data's allergen tags are incomplete.
- q14 "cereal with less than 5 g sugar" returned bagels and buns. Fixed in the category audit below; these answers have not been re-run since.
- Sample is small and the judge is an LLM.

**Lessons.**
1. Check a failed verdict by hand before deciding who is wrong (the judge or the answerer).
2. If the model gets less information than the judge, or the judge less than the model, the score is wrong.
3. Safety-relevant text belongs in code, not in a prompt.
4. A diagnosis is a guess until it is measured (I guessed max_tokens was too low; it was already 2000).


## The "cereal" category definition

**Symptom.** "cereal with less than 5 g sugar" returned bagels, pretzel sub buns and an oat drink.

**Cause.** The `cereal` category was a substring match over all category text, so it matched
`cereals-and-potatoes`, `cereal-grains`, `cereal-based-drinks` and more. Of the 513 products in
`cereals-and-their-products`: 143 pasta, 73 bread, 54 seeds, 44 rice, 23 noodles, 22 plant drinks.
Only 63 products carry `en:breakfast-cereals`.

**Why my retrieval metric did not catch it.** The ground truth used the same predicate as the filter, so it
scored the bagels as correct. I found it by reading the answers, not through the metric.

**Decision.** Narrowing to `en:breakfast-cereals` alone would lose real cereals (Peace Cereal and Bear
Naked carry only the broad tag). The rule is now: tagged breakfast-cereals, OR (in cereals-and-their-products
AND the name says cereal, granola, muesli or oatmeal AND the name is not a bar, cookie, yogurt or parfait
AND the category is not bread, pasta, beverage, noodles or rice). 150 products. I checked it with random
samples of what it adds and of the tagged group. The same rule is used by the filter and by the golden set.

**Result after the cereal fix only (all 50 questions, same ground truth for both).** Baseline vs filters: meaning 80% vs 97%,
product lookup 96% vs 100%, tags/diets/negation 24% vs 91%, numeric limits 13% vs 94%,
paraphrase/typo/Hebrew 55% vs 95%. 26 questions improved, 0 got worse.

**Open.** q48 "choclate cereal for breakfast" returns one non-chocolate cereal. My explanation (not verified): the typo embeds worse and the smaller pool changed the ranking.

**Lesson.** When the filter and the ground truth share one definition, a wrong definition looks like a
correct result. Definitions need to be checked against real data samples, not only against each other.

## Category audit

After the cereal problem I checked every other category the extractor can use, one at a time: how many
products the substring matches, which category tags they carry, and random samples of what a proposed rule
keeps and drops. The rules are used by both the filters and the golden set.

| Category | Substring matches | Decision |
|---|---|---|
| cereal | 513 | rewritten: 150 products |
| snack | 2,637 | kept broad (sweets, chips, nuts); excluded cake/baking/dessert mixes (`cooking-helpers`, ~50) |
| cracker | 257 | tagged crackers plus 3 by name: 114 products; 143 were cookies, wafers and shortbread |
| chocolate | 266 | chocolate confectionery tags only: 225; dropped cookies, chocolate milk, cocoa mix (also Reese's and baking chips, accepted) |
| yogurt | 250 | no change (246 tagged yogurts) |
| soda | 254 | no change (all tagged sodas) |
| plant-based-milk | 250 | no change; canned coconut milk counts because the data cannot separate it from carton milk |

Final retrieval result (all 50 questions, same ground truth in both columns), vector search only vs with
filters: meaning 80% vs 97%, lookup 96% vs 100%, tags/diets/negation 33% vs 100%, numeric limits 13% vs 94%,
paraphrase/typo/Hebrew 55% vs 95%. 26 questions improved, 0 got worse.

What I noticed: the audit had three different outcomes (definition wrong, mostly fine with a small hole,
fine), and only samples of real data told them apart. The one question that changed after the audit (q03,
20% to 100%) did not improve because the system understands "child friendly" (it is still unsupported);
the cracker pool just has fewer wrong candidates. Not verified.

Still below 100%: q05 (a flavor word is not a category), q06 ("sweet" is not a filter), q48 (typo).

## Heads-up
Instacart has no barcodes, so joining it to Open Food Facts needs name matching (decide in week 3).
