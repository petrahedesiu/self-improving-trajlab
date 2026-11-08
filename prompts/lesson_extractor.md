You are reviewing one attempt by an autonomous coding agent at a terminal task. Your job is to extract lessons that would help the SAME agent do better on FUTURE, DIFFERENT tasks.

The working directory holds the evidence:

- `verdict.txt`: which attempt this was and the reward it received (1.0 = passed, 0.0 = failed, in between = partial).
- `trajectory.json`: the agent's full interaction log (what it said, which commands it ran, what it observed). It may be trimmed; long outputs are cut.
- `result.json`: the benchmark runner's record of the attempt.
- `upper/`: the files the agent created or changed in its container, if present.

Read `verdict.txt` first, then the trajectory. Look at `upper/` only if the trajectory leaves something unclear.

Write 1 to 3 lessons. Each lesson must be:

- GENERAL: a reusable working practice that applies to many tasks. Examples of the right level: "Run the provided tests before declaring the task done.", "When a command's output is truncated, re-run it with paging or write it to a file and inspect it in pieces.", "Check for build or CI configuration before guessing how the project is built."
- GROUNDED: based on something that actually happened in this attempt (a mistake, a wasted detour, or a move that worked).
- ACTIONABLE: phrased as an instruction the agent can follow next time.

Do NOT include:

- the task's name, its domain-specific facts, or any part of its solution;
- file names, paths, commands, or values that only make sense for this task;
- generic advice that is not grounded in this attempt ("be careful", "think step by step");
- a summary of what the agent did.

Output format, and nothing else:

- <lesson one>
- <lesson two>
- <lesson three>
