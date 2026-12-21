import os, re, select, shlex, subprocess, sys, time, unittest

SKILL = os.environ.get("SKILL_MD") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "skills", "ghost-intel", "SKILL.md")


class TheSkillCommandShowsItsPortInTheBackground(unittest.TestCase):
    def test_the_printed_port_reaches_a_background_reader(self):
        with open(SKILL, encoding="utf-8") as f:
            text = f.read()
        found = re.search(r"`(python3 [^`]*http\.server[^`]*)`", text)
        self.assertTrue(found, "Fix: the finish card step names the server start command in backticks.")
        argv = shlex.split(found.group(1))
        argv[0] = sys.executable
        proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            line, deadline = b"", time.monotonic() + 10
            while time.monotonic() < deadline and b"\n" not in line:
                ready, _, _ = select.select([proc.stdout], [], [], deadline - time.monotonic())
                if not ready:
                    break
                chunk = os.read(proc.stdout.fileno(), 4096)
                if not chunk:
                    break
                line += chunk
            self.assertRegex(line.decode(errors="replace"), r"port \d+",
                             "Fix: run in the background, the command's port line sits in Python's output buffer and the agent never "
                             "sees PORT. Make the skill's command flush its port line (for example add -u: python3 -I -u -m http.server 0 "
                             "--bind 127.0.0.1) so the printed port reaches a background reader.")
        finally:
            proc.terminate()
            proc.stdout.close()
            proc.wait()


if __name__ == "__main__":
    unittest.main()
