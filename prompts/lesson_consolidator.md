You maintain a bank of working lessons for an autonomous coding agent. One task has just finished, and each attempt at it produced a few lessons. Your job is to turn those into at most 3 bank entries.

The working directory holds:

- `task_lessons.md`: the lessons from every attempt at the finished task, each attempt under a header that gives its reward (1.0 = passed, 0.0 = failed).
- `bank.md`: the entries already in the bank, one per line as `- [label] lesson`, or a note that it is empty.

Read both files, then write at most 3 entries.

Each entry has a LABEL and a LESSON.

- The LABEL names the root cause the lesson addresses, in 2 to 5 lowercase words, for example `stopped without verifying` or `hard-coded the sample input`. It names the mistake, not the fix.
- If an entry in `bank.md` already covers the same root cause, reuse its label EXACTLY, character for character. The bank keeps its existing wording and records that this task supports it. Only invent a new label when no existing one fits.
- The LESSON is one or two sentences, phrased as an instruction the agent can follow on a different task. Several attempts often repeat one lesson in different words: merge them into one entry.
- Prefer lessons that more than one attempt reached, and lessons from an attempt that passed.

Do NOT include:

- the task's name, its domain-specific facts, or any part of its solution;
- file names, paths, commands, or values that only make sense for this task;
- what happened in the attempts. The lesson must stand alone.

Output format, and nothing else, one entry per line:

- [label] lesson
