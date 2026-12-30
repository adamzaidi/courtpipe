# Spec: how district judges describe the plausibility standard

**Status: draft, awaiting Adam's approval.** No real data has been collected or analyzed under this spec. Code in `analysis/semantic/` runs only on made-up test examples. Every bar below is set before any real opinion is read, and changing one after real data is seen requires a dated amendment at the bottom of this file, written before the affected step is run.

## Question

In federal district court rulings on Rule 12(b)(6) motions, how do judges describe the Twombly/Iqbal plausibility standard? Does the wording vary by circuit, year, or outcome?

This track is **descriptive, not predictive**. It groups passages by wording and reports how those groups are distributed. It does not predict any ruling and does not say why wording differs.

## Separation from the prediction tracks

- Ruling text, and anything derived from it here (passages, embeddings, clusters, the outcome tag), must never become a feature, label, or filter in any prediction track. That covers `analysis/mtd/`, `analysis/appeal/`, `analysis/idb_*.py`, and `analysis/model.py`.
- The code lives only in `analysis/semantic/`. The dependency runs one way: `analysis/semantic/` may import the shared helpers `analysis/district_circuit.py` and `analysis/pred_metrics.py`, and nothing else from `analysis/`.
- `tests/test_semantic_isolation.py` fails if any prediction-track file, `etl/`, or `kaggle/` imports or names `analysis.semantic`, and if `analysis/semantic/` imports a prediction track.
- The MTD and appeal pipelines are not changed by this track.

## Data

### Source

Written district court opinions in CourtListener's opinion archive. A candidate opinion must:

1. come from a federal district court that maps to one of the 12 regional circuits (`ca1` to `ca11`, `cadc`) in `analysis/district_circuit.py`;
2. have a filing date from 2016-01-01 to 2023-12-31;
3. have text in CourtListener;
4. cite Twombly or Iqbal, by name or by U.S. Reports cite (550 U.S. 544, 556 U.S. 662);
5. rule on a motion to dismiss under Rule 12(b)(6) or for failure to state a claim.

Rules 4 and 5 are screened with the regexes in `analysis/semantic/extract.py` (`cites_plausibility`, `rules_on_12b6`). The screen is coarse on purpose. The hand check below decides whether what passes is right.

The candidate list will come from CourtListener opinion search, one query per filing year (`candidate_search_params` in `analysis/semantic/sample.py`). That function only builds parameters. No code in this track calls the network. How the candidates and their text are fetched (REST search with the existing client, or a bulk snapshot) is left for Adam to decide when he sets up data access. Whatever is fetched lives under the gitignored `data/semantic/`.

### Pilot sample

- **Size:** 300 opinions.
- **Strata:** circuit by filing year, 12 circuits times 8 years, 96 cells.
- **Seed:** `20261230` (`SAMPLE_SEED`).
- **One opinion per docket.** If a docket has several eligible opinions (for example, a ruling on the original complaint and a later one on an amended complaint), one is chosen at random with the seed before the draw. The others are counted as `extra_opinion_same_docket`.
- **Allocation:** equal across cells. 300 / 96 gives 3 per cell, and the 12 extra draws go to 12 cells chosen with the seed. If a cell has fewer eligible opinions than its target, all of them are taken and the shortfall is refilled one draw at a time from cells with spare opinions, chosen with the seed. If the whole pool is smaller than 300, the sample is smaller and the gap is recorded as `unfilled`.
- **Code:** `draw_pilot` in `analysis/semantic/sample.py`.

Equal allocation means small circuits and slow years are over-represented relative to their share of all opinions. Comparisons are of wording within groups, not of national totals, so no reweighting is applied in the pilot. Per-cell sampling fractions are recorded so a weighted version can be added later by amendment.

### What the sample leaves out, recorded

The leave-out record (`SampleResult.leave_out`) is aggregate counts only and is published with the result:

- candidates excluded by reason, in the order applied: `not_district_court`, `unknown_circuit`, `outside_years`, `no_text`, `no_plausibility_cite`, `not_12b6_ruling`, `extra_opinion_same_docket`;
- eligible, drawn, shortfall, and refilled counts for every circuit-year cell;
- eligible opinions not drawn, and any `unfilled` gap.

### Gaps the sample cannot measure

These are stated in the write-up as limits, not estimated:

- Many 12(b)(6) rulings are oral, are short docket-text orders, or are never sent to CourtListener. Only written opinions in the archive can be sampled. Coverage differs by court and year.
- Rulings that apply the standard without citing Twombly or Iqbal are out by rule 4.
- Opinions that rule on several motions are in, and the passage is whichever standard statement scores highest.
- Federal Circuit and territorial courts with no mapping in `analysis/district_circuit.py` are out.

## Method

### Step 1: extract the standard passage

`extract_standard_passage` in `analysis/semantic/extract.py`:

1. Split the opinion into paragraphs on blank lines.
2. A paragraph qualifies if it cites Twombly or Iqbal and contains at least 2 of the standard phrases listed in `STANDARD_PHRASES` (for example "plausib", "on its face", "sufficient factual matter", "threadbare recitals", "accept as true", "survive a motion to dismiss").
3. The qualifying paragraph with the most distinct phrase hits is the passage. Ties go to the earliest paragraph.
4. If that paragraph ends with a colon (a lead-in to a block quote), the next paragraph is joined to it.
5. If no paragraph qualifies, the opinion has no passage and the reason is recorded (`no_cite` or `no_standard_paragraph`). Opinions with no passage stay in the leave-out record and in the hand-check draw.

Flags on each passage:

- **Quote flag (`quote_heavy`):** at least 50% of the passage's characters are inside quotation marks. These passages mostly repeat Supreme Court language.
- **Boilerplate flag:** the passage is a near-duplicate of a passage from another sampled opinion. Near-duplicate means a Jaccard similarity of at least 0.80 on 5-word shingles, joined transitively into groups (`near_duplicate_groups` in `confounds.py`). Shared quotations alone rarely reach 0.80 over a whole passage, so this flag targets copied paragraphs.
- **Long flag:** over 400 words.

Before embedding, reporter cites and "Id." cites are replaced with `[CITE]` and whitespace is collapsed (`normalize_passage`), so clusters do not form around pin cites.

### Outcome tag

The comparison by outcome needs a disposition. `tag_outcome` in `analysis/semantic/outcome.py` reads the last quarter of the opinion and returns `granted`, `granted_in_part`, `denied`, `not_merits` (moot or converted under Rule 12(d)), or `unclear`. Only the first three enter the outcome comparison. This tag reads the ruling. That is allowed here because the track is descriptive, and it is the reason the isolation test exists.

### Step 2: embed passages

- **Model:** `BAAI/bge-small-en-v1.5` (about 33M parameters, 384 dimensions, 512-token input limit, MIT license). It is small enough to run on a laptop CPU, and its 512-token limit fits most standard passages.
- **Library:** `sentence-transformers==3.0.1`, with `transformers==4.41.2` and `torch>=2.2,<2.5`, in the optional `semantic` extra (`pip install -e ".[semantic]"`). The default install does not include them, so the Kaggle MTD fetch is unaffected. The NumPy <2 pin stays.
- **Version pin:** the Hugging Face commit hash goes in `MODEL_REVISION` in `analysis/semantic/embed.py`. It is `None` now, and the embedder refuses to run until it is set. Adam sets it when he first places the weights locally under `data/semantic/model/`, and commits it before any real passage is embedded. The run also records a SHA-256 fingerprint of the local weight files.
- **Offline:** the embedder loads only from a local directory with `HF_HUB_OFFLINE=1`. This code never downloads weights.
- Vectors are L2-normalized. Passages longer than 512 tokens are truncated by the model, and the count is reported.

### Step 3: cluster, and the TF-IDF baseline

- **Algorithm:** k-means on the normalized vectors.
- **Choosing k:** the k from 2 to 8 with the highest silhouette score, fit with seed `20261230` and 10 initializations. Ties go to the smaller k.
- **Final labels:** that k, refit on all passages with the same seed.
- **Baseline:** word 1-2 gram TF-IDF (`min_df=2`, sublinear term frequency), reduced to 100 dimensions with truncated SVD, normalized, then clustered with the same procedure and its own k (`tfidf_vectors` in `embed.py`).
- **Comparison:** adjusted Rand index (ARI) between the embedding clusters and the baseline clusters, plus each method's silhouette scores and stability. If the ARI is at least 0.80, the write-up says the embedding clusters largely match word overlap.
- **Primary method:** the embedding clusters, decided now. The baseline is reported alongside and is not promoted if the primary fails a check.

Clusters are described only by aggregate terms: for each cluster, the 10 one-to-three word terms whose share of passages in the cluster most exceeds their share overall, limited to terms used in at least 5 opinions by at least 3 distinct judges. No example passages are published.

### Step 4: compare clusters by circuit, year, and outcome

`compare_factor` in `analysis/semantic/compare.py`, run separately for circuit, filing year, and outcome:

- For each group value with at least 10 passages: the share of its passages in each cluster, with a 95% percentile bootstrap interval. Groups under 10 are suppressed and counted.
- The bootstrap resamples judges, not passages (2,000 draws, seed `20261230`), so several opinions by one judge move together. The grouping key is the opaque key described under Privacy.
- One summary per factor: Cramér's V between cluster and factor, with a bootstrap interval, and the 95th percentile of V under 2,000 row-level permutations of the factor. Because V is never negative, a factor is described as associated with cluster membership only if the observed V is above that permutation value.
- The outcome comparison drops `not_merits` and `unclear`, and runs only if the outcome tag passes its hand check (Check 1b).

Rules for the write-up:

- Associations only. No causal wording ("because", "leads to", "drives", "causes"). Wording is described as more or less common in a group.
- All groups and all three factors are reported, including those with no difference. No cell is singled out after the fact as a finding. There is no multiple-comparison correction, so the write-up says that many intervals were computed and some will exclude chance levels by chance alone.
- Fixture or test output is never quoted as a result.

## Checks, set before any real data is analyzed

The checks run in order. `run_track` in `analysis/semantic/report.py` enforces the order and the stopping rules.

### Check 1: hand check of 50 extracted passages

- Draw 50 opinions at random from the 300-opinion pilot sample, seed `20261231` (`draw_audit_rows`). Opinions where no passage was found are included.
- The sheet holds opinion ids and passage text, so it is written only under `data/semantic/` and never committed.
- A row is **right** if the extracted passage is the paragraph where the opinion states the Rule 12(b)(6) plausibility standard and it contains that statement in full, or, for an opinion with no passage, the opinion really has no such statement. A passage about another standard (Rule 9(b), Rule 12(b)(1), summary judgment) is wrong. A blank or unjudgeable row counts as wrong.
- **Bar:** at least 45 of 50 right. If fewer, stop. The extractor is fixed, the change is recorded as an amendment, and a fresh 50 are drawn with the next seed.
- The quote flag is also marked on the same rows and reported, but it is not part of the bar.
- `score_audit` in `audit.py` applies the bar and reports a 95% Wilson interval.

### Check 1b: outcome tag on the same 50 rows

- The checker also marks whether `outcome_auto` matches the opinion's disposition.
- **Bar:** at least 45 of 50 right. If fewer, the circuit and year comparisons still run and the outcome comparison is skipped and reported as skipped.

### Check 2: seed stability

- Five seeds: `20261230` to `20261234`. Each seed draws a 90% subsample, fits k-means with one initialization at the chosen k, and labels all passages.
- Compare all 10 pairs of labelings with ARI.
- **Bar:** mean pairwise ARI at least **0.80** and the worst pair at least **0.70**.
- If the embedding clusters fail, stop. The published result is "no stable clusters", with the stability numbers and the baseline's numbers. No circuit, year, or outcome comparison is run on unstable clusters.

Why these numbers: an ARI of 0.80 means most pairs of passages are grouped the same way under different starts and subsamples, and requiring the worst pair to clear 0.70 stops one good run from hiding a bad one. They are design choices, not measured values for this corpus.

### Check 3: copied boilerplate

- Passages in a near-duplicate group of 2 or more are boilerplate. The rest are singletons.
- Refit k-means at the same k on the singletons only, with each of the 5 stability seeds, and compare with the original labels on those passages.
- **Pass:** mean ARI at least 0.70.
- **Inconclusive** (treated as not passed) if under half the passages are singletons, or there are no more than 5 singletons per cluster.
- Also reported: the overall boilerplate share, the boilerplate share in each cluster, and the number of near-duplicate groups.

### Check 4: same judge

- Each opinion gets an opaque grouping key for its authoring judge (see Privacy). Opinions with no judge recorded each count as their own group.
- For each of the 5 stability seeds, keep one passage per key at random, refit at the same k, and compare with the original labels on the kept passages.
- **Pass:** mean ARI at least 0.70, and no cluster where a single key holds more than half its passages.
- **Inconclusive** (treated as not passed) if there are fewer than 5 distinct keys per cluster.
- Only aggregate numbers are output: the count of distinct keys, the count of clusters where one key holds over half, and the ARIs.

### What happens when Check 3 or Check 4 does not pass

The comparisons in Step 4 still run, and the result is still published, but the write-up must open by saying that the clusters may reflect copied boilerplate or the same judge, naming which check failed. The report carries this in `interpretation_limits`.

### Publishing

The result is published whatever it shows: a failed hand check, no stable clusters, clusters explained by boilerplate or judge, or clusters with no association to circuit, year, or outcome.

## Privacy

- No judge names, per-judge scores, per-judge rankings, or per-judge counts are output or committed.
- The same-judge check and the clustered bootstrap use an opaque key: an HMAC-SHA256 of the judge identifier with a random salt created inside each run and never saved (`opaque_key` in `confounds.py`). The key exists only in memory.
- `assert_aggregate_only` in `report.py` rejects any report containing judge fields, opinion or docket ids, case names, passage text, tokens, or any string over 200 characters.
- Groups under 10 passages are suppressed in every comparison.
- No case-level data in git: candidates, passages, embeddings, audit sheets, and model weights live under the gitignored `data/semantic/`.
- Tokens come from the environment as described in `CLAUDE.md`, are never printed or logged, and are not needed by any code in this track today.

## Seeds and thresholds

| Item | Value | Where |
| --- | --- | --- |
| Pilot sample seed | 20261230 | `sample.py` `SAMPLE_SEED` |
| Pilot size | 300 | `sample.py` `PILOT_SIZE` |
| Hand-check seed | 20261231 | `audit.py` `AUDIT_SEED` |
| Hand-check bar (passage, outcome) | 45 of 50 each | `audit.py` |
| Standard phrases per passage | at least 2 | `extract.py` `MIN_STANDARD_HITS` |
| Quote flag | 50% quoted characters | `extract.py` `QUOTE_HEAVY_SHARE` |
| Near-duplicate | Jaccard 0.80 on 5-word shingles | `confounds.py` |
| k range | 2 to 8 | `cluster.py` `K_RANGE` |
| Cluster seed | 20261230 | `cluster.py` `PRIMARY_SEED` |
| Stability seeds | 20261230 to 20261234 | `cluster.py` `STABILITY_SEEDS` |
| Stability bar | mean ARI 0.80, worst pair 0.70 | `cluster.py` |
| Boilerplate and judge check bar | mean ARI 0.70 | `confounds.py` `CONFOUND_ARI_MIN` |
| Bootstrap and permutation draws | 2,000, seed 20261230 | `compare.py` |
| Smallest reported group | 10 passages | `compare.py` `MIN_GROUP_N` |
| Embedding model | BAAI/bge-small-en-v1.5 at a pinned commit | `embed.py` |

## Results

[ADAM: findings]

Sample and leave-out record: [ADAM: findings]

Hand check: [ADAM: findings]

Stability, baseline comparison, boilerplate check, same-judge check: [ADAM: findings]

Comparisons by circuit, year, and outcome: [ADAM: findings]

## Open decisions for Adam

1. **Approve this spec** as written, or amend it before any data is collected.
2. **Data access:** REST opinion search with the existing rate-limited client, or the bulk snapshot. The MTD fetch on Kaggle uses the same CourtListener account, so a REST pull for this track must not run at the same time.
3. **Model commit hash:** set `MODEL_REVISION` in `embed.py` when the weights are first placed locally.
4. **Outcome hand check (Check 1b):** this spec adds a 45 of 50 bar for the outcome tag, which the original brief did not ask for. Keep, change, or drop it.
5. **Judge identifier:** which CourtListener field supplies the authoring judge for the opaque key (the opinion's author field or the docket's assigned judge), and what to do when it is missing. The current rule treats a missing judge as its own group, which makes Check 4 easier to pass when many are missing. The number missing will be reported.
6. **Reweighting:** the pilot is unweighted. Decide whether a weighted comparison is wanted before the full run.
7. **Full run:** whether to extend past the pilot of 300, and at what size, after the pilot result is in.

## Amendments

None yet. Amendments are dated and written before the step they affect is run.
