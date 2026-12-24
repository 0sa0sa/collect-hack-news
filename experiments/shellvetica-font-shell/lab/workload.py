"""The 10 commands both sides run. Each prints at most 2 lines, so in Shellvetica it fits the first screen
page (a longer output waits for an extra enter, which would make "one command = one line" untrue).
The files are Shellvetica's own (data/*.csv), copied out of the font by dumpfs.py for the real shell."""

COMMANDS = [
    "echo hello world",
    'echo hello world | cut -d " " -f 2',
    "echo shellvetica | tr a-z A-Z",
    "seq 5 7 | head -2",
    "grep 81 data/unsorted.csv",
    "grep -c 2 data/to-dedup.csv",
    "sort -n data/unsorted.csv | tail -2",
    "sort data/to-dedup.csv | uniq | wc -l",
    "cut -d , -f 3 data/finances.csv | tail -1",
    "wc -l data/unsorted.csv",
]

LENGTHS = [1, 5, 10, 20, 40]  # session lengths (commands = typed lines) for the timing and memory runs


def session(n: int) -> list[str]:
    """n commands: the 10 above, repeated in order."""
    return [COMMANDS[i % len(COMMANDS)] for i in range(n)]
