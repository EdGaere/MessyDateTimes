# Step 4: three repeated runs of the API models on the silver tier

Percent of occurrences (occurrence-weighted, as Tables wild_parsing, wild_silent and wild_error_classes); mean, min and max over the three new runs.

| Model (prompt) | Score | Stored | Run 1 | Run 2 | Run 3 | Mean | Min | Max |
|---|---|---|---|---|---|---|---|---|
| Claude Haiku 5.5 (direct1_full) | parsing | 99.40 | 99.62 | 99.31 | 98.88 | 99.27 | 98.88 | 99.62 |
| Claude Haiku 5.5 (direct1_full) | abstention | 99.51 | 99.48 | 99.47 | 99.43 | 99.46 | 99.43 | 99.48 |
| Claude Haiku 5.5 (direct1_full) | both | 99.41 | 99.60 | 99.33 | 98.97 | 99.30 | 98.97 | 99.60 |
| GPT-5.4 mini (direct2_full) | parsing | 99.65 | 99.62 | 99.59 | 99.65 | 99.62 | 99.59 | 99.65 |
| GPT-5.4 mini (direct2_full) | abstention | 96.00 | 97.71 | 84.27 | 82.68 | 88.22 | 82.68 | 97.71 |
| GPT-5.4 mini (direct2_full) | both | 99.07 | 99.31 | 97.15 | 96.95 | 97.81 | 96.95 | 99.31 |
| GPT-5.4 nano (direct2_full) | parsing | 99.11 | -- | 98.81 | -- | 98.81 | 98.81 | 98.81 |
| GPT-5.4 nano (direct2_full) | abstention | 68.51 | -- | 80.95 | -- | 80.95 | 80.95 | 80.95 |
| GPT-5.4 nano (direct2_full) | both | 94.25 | -- | 95.97 | -- | 95.97 | 95.97 | 95.97 |
