"""Retry only transient transport failures when publishing a scheduled update."""
import os
import re
import subprocess
import sys
import time

DELAYS = (15, 30, 60)
TRANSIENT = re.compile(
    r"failed to connect to|could not connect to server|could not resolve (?:host|proxy)|"
    r"connection (?:reset|timed out|refused)|operation timed out|"
    r"remote end hung up unexpectedly|unexpected disconnect|"
    r"(?:returned error: |HTTP(?:/\d(?:\.\d)?)? )(?:408|429|500|502|503|504)\b",
    re.IGNORECASE,
)
PERMANENT = re.compile(
    r"\[rejected\]|\[remote rejected\]|non-fast-forward|authentication failed|"
    r"permission denied|protected branch|repository not found|returned error: (?:401|403)\b",
    re.IGNORECASE,
)


def push():
    for attempt in range(len(DELAYS) + 1):
        result = subprocess.run(
            ["git", "push", "origin", "HEAD:main"],
            env={**os.environ, "LC_ALL": "C", "GIT_TERMINAL_PROMPT": "0"},
            stderr=subprocess.PIPE, text=True, errors="replace",
        )
        sys.stderr.write(result.stderr)
        if result.returncode == 0:
            return 0
        if (attempt == len(DELAYS) or PERMANENT.search(result.stderr)
                or not TRANSIENT.search(result.stderr)):
            return result.returncode
        delay = DELAYS[attempt]
        print(f"::warning::Git push transport failure. Retrying in {delay}s "
              f"({attempt + 1}/{len(DELAYS)}).", flush=True)
        time.sleep(delay)


if __name__ == "__main__":
    sys.exit(push())
