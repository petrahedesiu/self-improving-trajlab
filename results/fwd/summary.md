# Lessons experiment: lessons-main-fwd

Model anthropic/claude-sonnet-5-5, agent claude-code, k=4, 5 task(s) with results.

## Per scenario (tasks with a complete result)

| scenario | tasks | pass@1 | pass@k | mean attempts-to-pass (k+1 = never) | mean cost/task | mean agent steps/task |
|---|---|---|---|---|---|---|
| B lessons | 5 | 0.60 | 0.80 | 2.00 | $1.04 | 59 |
| C lessons+same-task | 5 | 0.40 | 1.00 | 2.20 | $2.36 | 107 |

## Early vs late tasks (first 2 vs last 3)

| scenario | attempts-to-pass early | late | pass@1 early | late |
|---|---|---|---|---|
| B | 3.00 | 1.33 | 0.50 | 0.67 |
| C | 3.50 | 1.33 | 0.00 | 0.67 |

## Paired against the baseline (attempts-to-pass, scenario minus A)

| scenario | pairs | better than A | worse than A | mean difference | sign test p |
|---|---|---|---|---|---|

## Per task (attempts to first pass; '-' = never within k)

| # | task | A | S | P | B | C | D |
|---|---|---|---|---|---|---|---|
| 1 | vpp-loss-divergence |  |  |  | 1 | 3 |  |
| 2 | foodstuff-beta-activity |  |  |  | - | 4 |  |
| 3 | uefi-bootkit |  |  |  | 1 | 1 |  |
| 4 | interleaved-vigenere |  |  |  | 2 | 2 |  |
| 5 | shadow-relay |  |  |  | 1 | 1 |  |

## Lessons bank

| after task | bank bullets |
|---|---|
| 1 | 3 |
| 2 | 6 |
| 3 | 8 |
| 4 | 10 |
| 5 | 13 |

Total spend $18.18 (trials + extractor). Attempts with errors: 0. Attempts where the API key was found in output: 0.
