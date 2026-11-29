# Lessons experiment: lessons-main-rep1

Model anthropic/claude-sonnet-5-5, agent claude-code, k=4, 5 task(s) with results.

## Per scenario (tasks with a complete result)

| scenario | tasks | pass@1 | pass@k | mean attempts-to-pass (k+1 = never) | mean cost/task | mean agent steps/task |
|---|---|---|---|---|---|---|
| A baseline | 5 | 0.40 | 0.80 | 2.40 | $1.61 | n/a |
| S static advice | 4 | 0.25 | 0.75 | 3.00 | $7.43 | n/a |
| P prebuilt bank | 5 | 0.40 | 0.80 | 2.40 | $3.45 | n/a |

## Early vs late tasks (first 2 vs last 3)

| scenario | attempts-to-pass early | late | pass@1 early | late |
|---|---|---|---|---|
| A | 3.00 | 2.00 | 0.50 | 0.33 |
| S | 1.00 | 3.67 | 1.00 | 0.00 |
| P | 3.50 | 1.67 | 0.00 | 0.67 |

## Paired against the baseline (attempts-to-pass, scenario minus A)

| scenario | pairs | better than A | worse than A | mean difference | sign test p |
|---|---|---|---|---|---|
| S | 4 | 0 | 3 | +1.25 | 0.250 |
| P | 5 | 2 | 2 | +0.00 | 1.000 |

## Per task (attempts to first pass; '-' = never within k)

| # | task | A | S | P | B | C | D |
|---|---|---|---|---|---|---|---|
| 1 | vpp-loss-divergence | 1 | 1 | 2 |  |  |  |
| 2 | foodstuff-beta-activity | - | ?(4) | - |  |  |  |
| 3 | uefi-bootkit | 1 | 3 | 3 |  |  |  |
| 4 | interleaved-vigenere | 3 | - | 1 |  |  |  |
| 5 | shadow-relay | 2 | 3 | 1 |  |  |  |

Total spend $55.24 (trials + extractor). Attempts with errors: 1. Attempts where the API key was found in output: 0.
