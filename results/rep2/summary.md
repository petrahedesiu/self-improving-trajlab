# Lessons experiment: lessons-main-rep2

Model anthropic/claude-sonnet-5-5, agent claude-code, k=4, 5 task(s) with results.

## Per scenario (tasks with a complete result)

| scenario | tasks | pass@1 | pass@k | mean attempts-to-pass (k+1 = never) | mean cost/task | mean agent steps/task |
|---|---|---|---|---|---|---|
| A baseline | 5 | 0.80 | 0.80 | 1.80 | $3.62 | n/a |
| S static advice | 5 | 0.40 | 0.80 | 2.40 | $2.24 | n/a |
| P prebuilt bank | 4 | 0.25 | 0.50 | 3.25 | $1.69 | n/a |

## Early vs late tasks (first 2 vs last 3)

| scenario | attempts-to-pass early | late | pass@1 early | late |
|---|---|---|---|---|
| A | 1.00 | 2.33 | 1.00 | 0.67 |
| S | 3.00 | 2.00 | 0.50 | 0.33 |
| P | 5.00 | 1.50 | 0.00 | 0.50 |

## Paired against the baseline (attempts-to-pass, scenario minus A)

| scenario | pairs | better than A | worse than A | mean difference | sign test p |
|---|---|---|---|---|---|
| S | 5 | 1 | 2 | +0.60 | 1.000 |
| P | 4 | 1 | 3 | +1.25 | 0.625 |

## Per task (attempts to first pass; '-' = never within k)

| # | task | A | S | P | B | C | D |
|---|---|---|---|---|---|---|---|
| 1 | vpp-loss-divergence | 1 | 1 | - |  |  |  |
| 2 | foodstuff-beta-activity | 1 | - | - |  |  |  |
| 3 | uefi-bootkit | 1 | 1 | ?(4) |  |  |  |
| 4 | interleaved-vigenere | - | 2 | 1 |  |  |  |
| 5 | shadow-relay | 1 | 3 | 2 |  |  |  |

Total spend $41.52 (trials + extractor). Attempts with errors: 2. Attempts where the API key was found in output: 1.
