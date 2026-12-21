#!/usr/bin/env python3
"""Run one command with a hard time limit that really stops it.   robot-timeout.py SECONDS OUTFILE ERRFILE CWD COMMAND...
The command gets its own process group; on timeout the whole group is killed (the command AND everything it started), so nothing is left
running as an orphan. Exit code: the command's own, or 124 on timeout (like coreutils timeout)."""
import os, signal, subprocess, sys

os.environ.update(GHOST_FEEDBACK="0", GHOST_FEEDBACK_TEST="1")


def run(seconds, out, err, cwd, cmd):
    with open(out, "w") as o, open(err, "w") as e:
        p = subprocess.Popen(cmd, stdout=o, stderr=e, cwd=cwd, stdin=subprocess.DEVNULL, start_new_session=True)
        try:
            return p.wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            for sig in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(p.pid, sig)
                except ProcessLookupError:
                    break
                try:
                    p.wait(timeout=5)
                    break
                except subprocess.TimeoutExpired:
                    continue
            return 124


if __name__ == "__main__":
    if len(sys.argv) < 6:
        print("usage: robot-timeout.py SECONDS OUTFILE ERRFILE CWD COMMAND...", file=sys.stderr)
        sys.exit(2)
    sys.exit(run(float(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5:]))
