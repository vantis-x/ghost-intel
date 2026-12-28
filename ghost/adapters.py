"""The intent page in the memory file each agent already reads.   bin/ghost-page install|uninstall

Claude Code reads CLAUDE.md, Codex reads AGENTS.md, Gemini and Antigravity read GEMINI.md, Cursor reads .cursor/rules/*.mdc. `install`
writes the page (ghost/page.py render, without the receipt: a file would carry stale counts) into the named agent's file inside ONE block:

    <!-- ghost-intel:start -->
    ...the page...
    <!-- ghost-intel:end -->

Everything outside the block stays byte for byte. A second install replaces only the block (the page is capped, so the file never grows).
`uninstall` takes the block out again; a file that held nothing but the block is removed.

Safety, the way a careful engineer would want it in someone else's repo:
- a file only ever changes when --agent names it;
- never through a symlink (or a linked folder) that leads out of the folder; a link that stays inside is written through, and stays a link;
- the new file is written next to the real one and moved over it (atomic), keeping its permissions;
- the first time a block goes into a file that already had content, that content is copied to <file>.ghost-intel.bak, once;
- a file over MAX_BYTES, or with a broken block (a start without its end, two starts), is refused and left alone.
Nothing here makes a model call.
"""
import contextlib, os, stat, tempfile

from ghost import page

START, END = b"<!-- ghost-intel:start -->", b"<!-- ghost-intel:end -->"
NOTE = b"<!-- Written by Ghost Intel (ghost-page install). This block is replaced on every install; edit outside it. -->"
MAX_BYTES = 1024 * 1024
BACKUP_SUFFIX = ".ghost-intel.bak"
CURSOR_HEAD = b"---\ndescription: Ghost Intel intent page (this person's picks)\nalwaysApply: true\n---\n"
AGENTS = {                                   # agent -> its memory file, relative to the folder; a new file starts with the head
    "claude": ("CLAUDE.md", b""),
    "codex": ("AGENTS.md", b""),
    "gemini": ("GEMINI.md", b""),
    "cursor": (os.path.join(".cursor", "rules", "ghost-intel.mdc"), CURSOR_HEAD),
}
CHOICES = tuple(AGENTS) + ("all",)


class Refused(Exception):
    """This file is left exactly as it was; the message says why."""


def targets(agent):
    if agent == "all":
        return list(AGENTS)
    if agent not in AGENTS:
        raise ValueError("unknown agent %r (one of: %s)" % (agent, ", ".join(CHOICES)))
    return [agent]


def _inside(root, path):
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _resolve(folder, rel):
    """The real file to write for `rel` under `folder`, after every link on the way. Refused when that leads out of the folder."""
    root = os.path.realpath(folder)
    if not os.path.isdir(root):
        raise Refused("no such folder: %s" % folder)
    real = os.path.realpath(os.path.join(root, rel))
    if not _inside(root, real):
        raise Refused("%s leads out of %s through a link" % (rel, folder))
    if os.path.exists(real) and not os.path.isfile(real):
        raise Refused("%s is not a plain file" % rel)
    return real


def _read(real, pin=None):
    try:
        fd = os.open(real if pin is None else os.path.basename(real), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=pin)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise Refused("%s is not a plain file" % real)
        data = f.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise Refused("%s is over %d bytes" % (real, MAX_BYTES))
        return data


def _span(data, start=START, end=END):
    """(start, end) of the block, `end` just past its END marker and one newline; None when there is no block. Refused when broken."""
    n_start, n_end = data.count(start), data.count(end)
    if n_start == 0 and n_end == 0:
        return None
    a = data.find(start)
    b = data.find(end)
    if n_start != 1 or n_end != 1 or b < a:
        raise Refused("the ghost-intel block is broken (%d start, %d end markers); fix it by hand" % (n_start, n_end))
    b += len(end)
    if data[b:b + 2] == b"\r\n":
        b += 2
    elif data[b:b + 1] == b"\n":
        b += 1
    return a, b


def block(state, project):
    text = page.render(state, project).encode("utf-8")
    if START in text or END in text:                         # page.clean escapes "<", so this cannot happen; never write it if it does
        raise Refused("the page holds a block marker")
    return START + b"\n" + NOTE + b"\n" + text.rstrip(b"\n") + b"\n" + END + b"\n"


def _held(pin, folder):
    """pin = an open descriptor of the folder the caller checked (None = no such check). Refused once `folder` leads elsewhere."""
    if pin is not None and not os.path.samestat(os.fstat(pin), os.stat(folder)):
        raise Refused("%s is no longer the folder that was checked" % folder)


@contextlib.contextmanager
def _parent(pin, root, real):
    """A nested rule or an internal link can put the file several folders below the held project."""
    with contextlib.ExitStack() as opened:
        if pin is not None:
            _held(pin, root)
            folder = os.path.dirname(real)
            if not _inside(root, folder):
                raise Refused("%s leads out of %s through a link" % (real, root))
            for part in os.path.relpath(folder, root).split(os.sep):
                if part == ".":
                    continue
                try:
                    os.mkdir(part, dir_fd=pin)
                except FileExistsError:
                    pass
                pin = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=pin)
                opened.callback(os.close, pin)
        yield pin


def _temporary(folder, name, pin):
    if pin is None:
        return tempfile.mkstemp(dir=folder, prefix="." + name + ".", suffix=".tmp")
    _held(pin, folder)
    tmp = ".%s.%s.tmp" % (name, os.urandom(8).hex())
    return os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=pin), tmp


def _write(real, data, pin=None, root=None):
    """Create, replace and clean up against the same open directory, even if its name is reused."""
    folder, name = os.path.dirname(real), os.path.basename(real)
    target = real if pin is None else os.path.relpath(real, root)
    if pin is not None and target != name:
        raise Refused("%s leads out of %s through a link" % (real, root))
    try:
        mode = stat.S_IMODE(os.stat(target, dir_fd=pin, follow_symlinks=False).st_mode)
    except FileNotFoundError:
        mode = None
    fd, tmp = _temporary(folder, name, pin)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            os.fchmod(f.fileno(), mode if mode is not None else 0o666 & ~_umask())     # the open file, not its path
        os.replace(tmp, target, src_dir_fd=pin, dst_dir_fd=pin)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.remove(tmp, dir_fd=pin)
        raise


def _umask():
    m = os.umask(0)
    os.umask(m)
    return m


def _install_one(agent, folder, new_block, rel=None, head=b"", marks=(START, END), pin=None):
    if rel is None:
        rel, head = AGENTS[agent]
    _held(pin, folder)
    root = os.path.realpath(folder)
    real = _resolve(root, rel)
    if pin is None and not os.path.exists(real):
        os.makedirs(os.path.dirname(real), exist_ok=True)
        if not _inside(root, os.path.realpath(os.path.dirname(real))):   # a folder made on the way, then linked out
            raise Refused("%s leads out of %s through a link" % (rel, folder))
    with _parent(pin, root, real) as parent:
        return _install_at(real, new_block, head, marks, parent)


def _install_at(real, new_block, head, marks, pin):
    folder = os.path.dirname(real)
    old = _read(real, pin)
    if old is None:
        _write(real, head + new_block, pin, folder)
        return "installed"
    span = _span(old, *marks)
    if span is None:
        sep = b"" if not old or old.endswith(b"\n") else b"\n"
        data = old + sep + (b"\n" if old.strip() else b"") + new_block
        status = "installed"
    else:
        data = old[:span[0]] + new_block + old[span[1]:]
        status = "updated"
    if data == old:
        return "unchanged"
    if len(data) > MAX_BYTES:
        raise Refused("%s would pass %d bytes" % (real, MAX_BYTES))
    if span is None and old.strip():
        bak = (real if pin is None else os.path.basename(real)) + BACKUP_SUFFIX
        with contextlib.suppress(FileExistsError):
            fd = os.open(bak, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o666, dir_fd=pin)
            with os.fdopen(fd, "wb") as f:
                f.write(old)
    _write(real, data, pin, folder)
    return status


def _uninstall_one(agent, folder):
    rel, head = AGENTS[agent]
    real = _resolve(folder, rel)
    old = _read(real)
    if old is None:
        return "no file"
    span = _span(old)
    if span is None:
        return "no block"
    before, after = old[:span[0]], old[span[1]:]
    if before.endswith(b"\n\n") and not after:                        # the blank line install put before the block
        before = before[:-1]
    data = before + after
    if not data.strip() or data == head:
        os.remove(real)                                              # it held nothing but the block
        return "removed"
    _write(real, data)
    return "removed"


def _each(agent, folder, fn):
    out = []
    for name in targets(agent):
        rel = AGENTS[name][0]
        try:
            out.append({"agent": name, "file": os.path.join(folder, rel), "status": fn(name)})
        except (Refused, OSError) as e:
            out.append({"agent": name, "file": os.path.join(folder, rel), "status": "refused", "why": str(e)})
    return out


def install(state, project, agent, folder):
    """Write the page into the agent's memory file (every agent for "all"). One result dict per file: agent, file, status
    (installed, updated, unchanged, refused) and, when refused, why."""
    new_block = block(state, project)
    return _each(agent, folder, lambda name: _install_one(name, folder, new_block))


def uninstall(agent, folder):
    """Take the block out of the agent's memory file. Status: removed, no block, no file, refused."""
    return _each(agent, folder, lambda name: _uninstall_one(name, folder))


def marks(tag):
    """Lane 25: the markers of a named block (<!-- ghost-intel:<tag>:start -->). The page's own block stays START/END."""
    return b"<!-- ghost-intel:%s:start -->" % tag.encode(), b"<!-- ghost-intel:%s:end -->" % tag.encode()


def put(folder, rel, head, tag, text, pin=None):
    """Lane 25: write text into the named block of folder/rel, with every safety of install (links, atomic, one backup, size, broken
    blocks); nothing outside the block changes. -> {"file", "status"[, "why"]}. pin: see _held."""
    start, end = marks(tag)
    body = text.encode("utf-8").rstrip(b"\n")
    note = b"<!-- Written by Ghost Intel. Rewritten as you build; edit outside this block. -->"
    path = os.path.join(folder, rel)
    try:
        if b"<!-- ghost-intel" in body:
            raise Refused("the text holds a block marker")
        blk = start + b"\n" + note + b"\n" + body + b"\n" + end + b"\n"
        return {"file": path, "status": _install_one(None, folder, blk, rel, head, (start, end), pin)}
    except (Refused, OSError) as e:
        return {"file": path, "status": "refused", "why": str(e)}
