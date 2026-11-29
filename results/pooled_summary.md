# Pooled analysis (task = unit)

| run | k | model | scenarios | tasks |
|---|---|---|---|---|
| lessons-main-rep1 | 4 | anthropic/claude-sonnet-5-5 | A,S,P | 5 |
| lessons-main-rep2 | 4 | anthropic/claude-sonnet-5-5 | A,S,P | 5 |
| lessons-main-fwd | 4 | anthropic/claude-sonnet-5-5 | B,C | 5 |
| lessons-main-rev | 4 | anthropic/claude-sonnet-5-5 | B,C | 5 |

## Per scenario

| scenario | tasks | pass@1 | attempts to pass | retry pass | total cost | cost per solved | read the file | file size |
|---|---|---|---|---|---|---|---|---|
| A baseline | 5 | 0.60 | 2.10 | 0.50 (n=3) | $26.11 | $3.26 | n/a | - |
| S static advice | 5 | 0.30 | 2.90 | 0.62 (n=4) | $41.12 | $5.87 | 25/25 | 937 B |
| P prebuilt bank | 5 | 0.30 | 2.80 | 0.62 (n=4) | $29.52 | $4.92 | 24/24 | 9416 B |
| B lessons | 5 | 0.40 | 2.60 | 0.62 (n=4) | $19.91 | $2.84 | 23/23 | 1960 B |
| C lessons+same-task | 5 | 0.50 | 2.10 | 0.83 (n=3) | $18.46 | $2.05 | 20/20 | 2648 B |

Cost counts the agent, the lesson extractor and bank consolidation. 'Read the file' counts attempts with a tool call that names the lessons file.

## Paired differences (per task, first scenario minus second)

| comparison | metric | tasks | mean difference | 95% interval | higher / lower | sign-flip p |
|---|---|---|---|---|---|---|
| S - A | first-attempt pass rate | 5 | -0.30 | -0.50 to -0.10 | 0 / 3 | 0.250 |
| S - A | attempts to pass (k+1 = never) | 5 | +0.80 | +0.00 to +1.60 | 3 / 1 | 0.250 |
| S - A | pass on a retry, given attempt 1 failed | 3 | +0.00 | +0.00 to +0.00 | 0 / 0 | n/a |
| P - A | first-attempt pass rate | 5 | -0.30 | -0.90 to +0.40 | 1 / 3 | 0.625 |
| P - A | attempts to pass (k+1 = never) | 5 | +0.70 | -1.30 to +2.20 | 3 / 1 | 0.625 |
| P - A | pass on a retry, given attempt 1 failed | 2 | +0.00 | n/a (under 3 tasks) | 0 / 0 | n/a |
| P - S | first-attempt pass rate | 5 | +0.00 | -0.60 to +0.60 | 2 / 2 | 1.000 |
| P - S | attempts to pass (k+1 = never) | 5 | -0.10 | -1.60 to +1.50 | 2 / 2 | 1.000 |
| P - S | pass on a retry, given attempt 1 failed | 3 | +0.00 | +0.00 to +0.00 | 0 / 0 | n/a |
| B - A | first-attempt pass rate | 5 | -0.20 | -0.40 to +0.00 | 0 / 2 | 0.500 |
| B - A | attempts to pass (k+1 = never) | 5 | +0.50 | -0.10 to +1.30 | 3 / 1 | 0.500 |
| B - A | pass on a retry, given attempt 1 failed | 3 | +0.00 | +0.00 to +0.00 | 0 / 0 | n/a |
| B - S | first-attempt pass rate | 5 | +0.10 | -0.20 to +0.40 | 2 / 1 | 1.000 |
| B - S | attempts to pass (k+1 = never) | 5 | -0.30 | -0.80 to +0.20 | 1 / 2 | 0.500 |
| B - S | pass on a retry, given attempt 1 failed | 3 | +0.00 | +0.00 to +0.00 | 0 / 0 | n/a |
| C - B | first-attempt pass rate | 5 | +0.10 | +0.00 to +0.30 | 1 / 0 | 1.000 |
| C - B | attempts to pass (k+1 = never) | 5 | -0.50 | -1.10 to +0.10 | 1 / 3 | 0.375 |
| C - B | pass on a retry, given attempt 1 failed | 3 | +0.33 | +0.00 to +0.50 | 2 / 0 | 0.500 |

Intervals are bootstrap percentiles over tasks. For pass rates a positive difference is better; for attempts to pass a negative one is.

## B minus baseline by position in the chain (attempts to pass)

| position | chains | mean difference |
|---|---|---|
| 1 | 2 | +0.75 |
| 2 | 2 | +1.50 |
| 3 | 2 | +0.00 |
| 4 | 2 | +0.00 |
| 5 | 2 | +0.25 |

## C minus baseline by position in the chain (attempts to pass)

| position | chains | mean difference |
|---|---|---|
| 1 | 2 | +0.75 |
| 2 | 2 | -0.50 |
| 3 | 2 | +0.00 |
| 4 | 2 | +0.00 |
| 5 | 2 | -0.25 |

