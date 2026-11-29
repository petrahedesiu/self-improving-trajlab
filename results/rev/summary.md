# Lessons experiment: lessons-main-rev

Model anthropic/claude-sonnet-5-5, agent claude-code, k=4, 5 task(s) with results.

## Per scenario (tasks with a complete result)

| scenario | tasks | pass@1 | pass@k | mean attempts-to-pass (k+1 = never) | mean cost/task | mean agent steps/task |
|---|---|---|---|---|---|---|
| B lessons | 5 | 0.20 | 0.60 | 3.20 | $2.62 | 112 |
| C lessons+same-task | 5 | 0.60 | 0.80 | 2.00 | $1.10 | 54 |

## Early vs late tasks (first 2 vs last 3)

| scenario | attempts-to-pass early | late | pass@1 early | late |
|---|---|---|---|---|
| B | 4.00 | 2.67 | 0.00 | 0.33 |
| C | 1.50 | 2.33 | 0.50 | 0.67 |

## Paired against the baseline (attempts-to-pass, scenario minus A)

| scenario | pairs | better than A | worse than A | mean difference | sign test p |
|---|---|---|---|---|---|

## Per task (attempts to first pass; '-' = never within k)

| # | task | A | S | P | B | C | D |
|---|---|---|---|---|---|---|---|
| 1 | shadow-relay |  |  |  | 3 | 1 |  |
| 2 | interleaved-vigenere |  |  |  | - | 2 |  |
| 3 | uefi-bootkit |  |  |  | 1 | 1 |  |
| 4 | foodstuff-beta-activity |  |  |  | - | - |  |
| 5 | vpp-loss-divergence |  |  |  | 2 | 1 |  |

## Lessons bank

| after task | bank bullets |
|---|---|
| 1 | 3 |
| 2 | 6 |
| 3 | 8 |
| 4 | 9 |
| 5 | 10 |

Total spend $20.04 (trials + extractor). Attempts with errors: 0. Attempts where the API key was found in output: 0.
