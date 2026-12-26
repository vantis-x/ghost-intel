"""The ONE place a model call is made. Tests replace `call` with a fake, so tests never touch the network.

Real path: the clean call (same flags as bench/membench.py `llm`: `claude -p`, no project files, none of the user's notes loaded,
cached on disk, retried). The picture path is the same call with only the Read tool turned on, pointed at a
temp folder that holds nothing but the option pictures.

Spend control: EVERY attempt (a retry is an attempt) counts against `call_cap`. The default cap is DEFAULT_CAP and
a bigger one has to be set on purpose (`llm.call_cap = N`, or a flag on the entry point).

Another model: set GHOST_LLM_CMD to one command line and it is run instead of `claude`. It is split like a shell line but run
WITHOUT a shell (no pipes, `;`, `$VAR` or `VAR=x` in front). The system text, a blank line and the prompt go in on stdin; the
answer is read from stdout. Pictures are not sent: a picture ask runs no command and fails, so ghost/see.py describes
the options from their code. Examples, checked against each tool's docs on 2026-12-07 (not run here):

  OpenAI Codex CLI   (https://learn.chatgpt.com/docs/non-interactive-mode
                      https://learn.chatgpt.com/docs/developer-commands?surface=cli)
    GHOST_LLM_CMD="codex exec --skip-git-repo-check --sandbox read-only --ephemeral -"

  Gemini CLI         (https://geminicli.com/docs/cli/headless/  https://geminicli.com/docs/cli/cli-reference/)
    GHOST_LLM_CMD="gemini --skip-trust"
    Only for Gemini Code Assist Standard or Enterprise licences and paid API keys since June 2026
    (https://developers.googleblog.com/an-important-update-transitioning-gemini-cli-to-antigravity-cli/).

  Ollama, local      (https://docs.ollama.com/cli  https://github.com/ollama/ollama/blob/main/cmd/cmd.go)
    GHOST_LLM_CMD="ollama run gemma4 --think=false --hidethinking"
"""
import contextlib, hashlib, json, os, re, shlex, subprocess, sys, tempfile, threading, time

from .state import private_dirs, private_file

MODEL = "claude-sonnet-5-6"
DEFAULT_CAP = 20
MAX_ATTEMPTS = 3
_SEM = threading.Semaphore(4)
_HURRY = threading.local()


@contextlib.contextmanager
def hurry(seconds=None):
    """Lane 35: inside this block (this thread only) a failed model call is tried again at once, with no wait between tries, and every
    call shares one deadline `seconds` from now (an inner block never moves it later): past it no call starts and a running one is
    stopped. For a guess or a learn someone waits on: a model that is down, out of usage or not answering costs seconds, not minutes."""
    old = (getattr(_HURRY, "on", False), getattr(_HURRY, "until", None))
    until = time.monotonic() + seconds if seconds else None
    if old[1] is not None:
        until = old[1] if until is None else min(until, old[1])
    _HURRY.on, _HURRY.until = True, until
    try:
        yield
    finally:
        _HURRY.on, _HURRY.until = old


def time_left():
    """Seconds left before this thread's deadline (hurry), or None when it has none."""
    until = getattr(_HURRY, "until", None) if getattr(_HURRY, "on", False) else None
    return None if until is None else until - time.monotonic()
_LOCK = threading.Lock()
_CLEAN = None
calls_made = 0              # real model runs this process has started (every attempt, cache hits do not count)
call_cap = DEFAULT_CAP      # the (cap+1)th real run raises instead of spending
_sleep = time.sleep
_warned_pictures = False


class CallCapReached(RuntimeError):
    pass


def _clean_dir():
    global _CLEAN
    if _CLEAN is None:
        _CLEAN = tempfile.mkdtemp(prefix="ghost-clean-")
    return _CLEAN


def _spend():
    global calls_made
    with _LOCK:
        if call_cap is not None and calls_made >= call_cap:
            raise CallCapReached("call cap of %d reached" % call_cap)
        calls_made += 1


def _run(cmd, prompt, cwd, env):
    """One real attempt. Replaced in tests."""
    left = time_left()
    p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=cwd, env=env,
                       timeout=420 if left is None else max(0.1, min(420, left)))     # a timeout kills the model process
    return p.returncode, p.stdout.strip(), (p.stderr or p.stdout or "")[-300:]


def _custom_cmd():
    """GHOST_LLM_CMD as (argument list, name safe to print), or (None, None) when unset or empty."""
    line = os.environ.get("GHOST_LLM_CMD", "")
    if not line.strip():
        return None, None
    try:
        words = shlex.split(line)
    except ValueError:                          # shlex's own message never holds the line, but say it our way
        raise RuntimeError("GHOST_LLM_CMD could not be read: check that every quote is closed, or unset it.") from None
    # `KEY=secret tool` needs a shell; without one the first word IS the secret, so only its name is ever printed
    # a whole line wrapped in quotes arrives as one word with the key inside it: stop at the first space
    parts = words[0].split()
    first = parts[0] if parts else ""
    name = first.split("=", 1)[0] + "=..." if "=" in first else first + (" ..." if len(parts) > 1 else "")
    return words, name


def _warn_pictures():
    global _warned_pictures
    with _LOCK:
        if not _warned_pictures:
            _warned_pictures = True
            print("GHOST_LLM_CMD is set: options are described from their code, not from pictures.", file=sys.stderr)


def real_call(system, prompt, cache_dir, tag, must_match, image_dir=None, validate=None, model=None):
    """Returns the model's reply text. A reply that does not match `must_match` or fails `validate` is retried and NEVER cached.
    model = another Claude model for this one call (lane 21d: the build writer, ghost/reflect.py); None = MODEL."""
    custom, name = _custom_cmd()
    model = model or MODEL
    keyed = "%s\n%s\n%s\n%s\n%s" % (model, tag, system, prompt, "picture" if image_dir else "text")
    if custom:
        if image_dir:       # the picture prompt holds only file names: any answer would be made up. see.py falls back to the code
            _warn_pictures()
            raise RuntimeError("GHOST_LLM_CMD is set: pictures cannot be sent to it.")
        keyed += "\ncmd:" + json.dumps(custom)      # every word: `tool run modelA` must not answer for `tool run modelB`
    key = hashlib.sha256(keyed.encode()).hexdigest()[:24]
    path = os.path.join(cache_dir, key + ".json")
    if os.path.exists(path):
        try:                                    # a reply cached by an older version may not pass today's shape check: do not trust it
            with open(path) as f:
                cached = json.load(f)["out"]
            if validate:
                validate(cached)
            if isinstance(cached, str):
                return cached
        except Exception:
            pass
    env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}
    tools = ["--tools", "Read", "--allowedTools", "Read"] if image_dir else ["--tools", ""]
    cmd = ["claude", "-p"] + tools + ["--model", model, "--no-session-persistence", "--setting-sources", "",
                                      "--strict-mcp-config", "--system-prompt", system]
    sent = prompt
    if custom:
        cmd, sent = custom, system + "\n\n" + prompt
    last, tries = "", 0
    for attempt in range(MAX_ATTEMPTS):
        left = time_left()
        if left is not None and left <= 0:
            last = last if last and last != "timeout" else "no answer in time"
            break
        tries += 1
        _spend()
        with _SEM:
            try:
                code, out, last = _run(cmd, sent, image_dir or _clean_dir(), env)
            except subprocess.TimeoutExpired:
                code, out, last = 1, "", "timeout"
            except OSError:
                if not custom:
                    raise
                raise RuntimeError('GHOST_LLM_CMD: could not run "%s". Install it or give its full path, or unset GHOST_LLM_CMD.'
                                   % name) from None
        if custom and last != "timeout":        # its stderr may echo a key: never repeat it
            last = ('"%s" exited with code %d. Run it by hand to see why, or fix or unset GHOST_LLM_CMD.' % (name, code) if code
                    else '"%s" gave an empty or unexpected reply. Check GHOST_LLM_CMD, or unset it.' % name)
        ok = code == 0 and bool(out) and re.search(must_match, out, re.S)
        if ok and validate:
            try:
                validate(out)
            except Exception as e:
                ok, last = False, "reply did not parse: %s" % e
                if custom:
                    last = " ".join(last.split())
        if ok:
            root = os.path.dirname(os.path.abspath(cache_dir))    # the state folder: neither the cache folder nor the file is a link
            private_dirs(cache_dir, root)
            tmp = path + ".%d.%d.tmp" % (os.getpid(), threading.get_ident())
            with private_file(tmp, root=root) as f:
                json.dump({"tag": tag, "out": out}, f)
            os.replace(tmp, path)
            return out
        if not getattr(_HURRY, "on", False):
            _sleep(4 * (attempt + 1))
    raise RuntimeError("model call failed %d time%s (%s): %s" % (tries, "" if tries == 1 else "s", tag, last))


# Every other module calls llm.call(...) at call time, so a test can do `llm.call = fake`.
call = real_call


def ask(system, prompt, state, tag, must_match=r"\S", image_dir=None, validate=None, model=None):
    """The only door the rest of the package uses. `state` supplies the cache folder. model = None: the default MODEL (and the call
    looks exactly as before, so a fake `call` without a model argument still works)."""
    if model:
        return call(system, prompt, state.cache_dir, tag, must_match, image_dir=image_dir, validate=validate, model=model)
    return call(system, prompt, state.cache_dir, tag, must_match, image_dir=image_dir, validate=validate)


def parse_json(text):
    """Pull the first JSON object or array out of a reply (the model may wrap it in words or a fence)."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.S)
    for opener, closer in (("{", "}"), ("[", "]")):
        i = t.find(opener)
        j = t.rfind(closer)
        if i != -1 and j > i:
            try:
                return json.loads(t[i:j + 1])
            except ValueError:
                pass
    raise ValueError("no JSON in reply: %r" % t[:120])
