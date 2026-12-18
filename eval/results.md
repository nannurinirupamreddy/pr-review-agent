# Evaluation results (gemini-2.5-flash)

| Metric | Value |
|---|---|
| Labeled cases | 16 |
| Labeled issues | 13 |
| Comments kept after guardrails | 13 |
| True positives | 13 |
| Precision | 1.000 |
| Recall | 1.000 |
| F1 | 1.000 |
| Clean diffs wrongly flagged | 0 of 3 |
| Draft comments dropped by guardrails | 0 |
| Average seconds per file | 5.85 |

| Case | Expected | Kept | Matched |
|---|---|---|---|
| py-sql-injection | 1 | 1 | 1 |
| py-mutable-default | 1 | 1 | 1 |
| py-swallowed-exception | 1 | 1 | 1 |
| js-missing-await | 1 | 1 | 1 |
| py-off-by-one | 1 | 1 | 1 |
| py-hardcoded-secret | 1 | 1 | 1 |
| py-n-plus-one | 1 | 1 | 1 |
| py-divide-by-zero | 1 | 1 | 1 |
| py-is-string-compare | 1 | 1 | 1 |
| java-resource-leak | 1 | 1 | 1 |
| js-eval-user-input | 1 | 1 | 1 |
| py-none-check | 1 | 1 | 1 |
| py-quadratic-dedupe | 1 | 1 | 1 |
| clean-docstring | 0 | 0 | 0 |
| clean-test | 0 | 0 | 0 |
| clean-refactor | 0 | 0 | 0 |
