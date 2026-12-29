"""Where the brain keeps what it knows. One folder, passed in. Never inside the frozen data."""
import contextlib, errno, fcntl, itertools, json, os, stat, threading, time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# nothing of ours is ever written under the data/ tree of the main repo (frozen brain, frozen notes, saved picks) or of this tree


def _data_trees(repo):
    """This tree's data/ folder. When this tree is a linked git worktree (its .git is a file that points into the main checkout),
    the main checkout's data/ too, found from that pointer."""
    trees = [os.path.join(repo, "data")]
    try:
        with open(os.path.join(repo, ".git")) as f:              # a folder in a plain clone: that raises, nothing to add
            first = f.read().strip()
        if first.startswith("gitdir:"):
            gitdir = os.path.join(repo, first[len("gitdir:"):].strip())
            with open(os.path.join(gitdir, "commondir")) as f:
                common = os.path.normpath(os.path.join(gitdir, f.read().strip()))
            if os.path.basename(common) == ".git":
                trees.append(os.path.join(os.path.dirname(common), "data"))
    except (OSError, ValueError):
        pass
    return tuple(trees)


DATA_TREES = _data_trees(REPO)
FROZEN_MARKERS = ("arm_b_notes.md",)
_tmp_counter = itertools.count()
_LOCKS, _LOCKS_GUARD = {}, threading.Lock()     # one lock per folder in this process: two State objects on one folder nest, never deadlock
KEEPS_GOOD = ("sheet.json", "lean/", "builds/", "intent/")   # memory, build and intent files: a JSON object each, with a last good copy (.prev)
DIR_MODE, FILE_MODE = 0o700, 0o600   # lane 36: everything under the state root is the user's alone, whatever the umask
TIGHTENED = "private.json"           # lane 36: the record that a state tree made before that was made private, once
ASIDE = ".damaged-"                  # <name>.damaged-<time>: the untouched bytes of a file or log that could not be read
NOT_THERE = (errno.ENOENT, errno.ENOTDIR, errno.ENAMETOOLONG)   # a look that failed because no such name can be there


class StateNameError(ValueError):
    pass


def true_path(p):
    """p made absolute the way the Mac walks it: a folder link is followed before a ".." after it is applied (abspath drops "link/.."
    as text). A last-place link stays a link; a link to no folder leaves the rest as typed, so the system refuses it."""
    p = os.fspath(p)
    parts = (p if os.path.isabs(p) else os.path.join(os.getcwd(), p)).split(os.sep)
    cur = os.sep * 2 if p.startswith(os.sep * 2) and not p.startswith(os.sep * 3) else os.sep    # "//x" stays "//x", as abspath has it
    for i, part in enumerate(parts):
        if part in ("", "."):
            continue
        if part != "..":
            cur = os.path.join(cur, part)
            continue
        try:
            link = stat.S_ISLNK(os.lstat(cur).st_mode)
        except ValueError:
            link = False
        except OSError as e:               # nothing there = no link, the text is all there is. Any other failed look stops here:
            if e.errno not in NOT_THERE:   # dropping "name/.." after it would pick a folder without knowing
                raise
            link = False
        if not link:
            cur = os.path.dirname(cur)
            continue
        try:
            up = os.path.dirname(os.path.realpath(cur))
            if not os.path.samefile(up, os.path.join(cur, os.pardir)):     # realpath hides a failed look: the system has the last word
                raise OSError(errno.EIO, "the link could not be followed, try again", cur)
        except OSError as e:
            if e.errno not in NOT_THERE + (errno.ELOOP,):
                raise
            return os.sep.join([cur] + parts[i:])
        cur = up
    return cur


class State:
    """A state folder:  sheet.json, lean/<project>.json, archive.jsonl, record.jsonl, cache/, shots/ ."""

    def __init__(self, root):
        root = true_path(root)
        real = os.path.realpath(root)
        for d in DATA_TREES:
            if _inside(root, real, d):
                raise ValueError("state folder %s is inside the data/ tree (read only for the brain)" % root)
        for m in FROZEN_MARKERS:
            if m in root + os.sep or root.endswith(m):
                raise ValueError("state folder %s is inside frozen data" % root)
        if os.path.basename(root) != "ghost_state" and not os.environ.get("GHOST_ANY_STATE_NAME") and "ghost_state" not in root \
                and "practice" not in root and not _is_temp(root):
            raise StateNameError("state folder must be a ghost_state folder, a practice folder or a temp folder: %s. "
                                 "Name the folder ghost_state (for example ~/.vantis/ghost_state), or unset GHOST_STATE." % root)
        self.root = root
        self.notes = []          # lane 35: plain lines about files that could not be read; the answer says each once
        self.damaged = {}        # file -> its line (ghost/sleep.py reports them)
        self.background = False  # a background step: its lines wait in trouble.jsonl for the next answer to say
        try:
            if not os.path.lexists(root):                  # the mode is for the last folder only: the root is 700 from the start,
                os.makedirs(root, DIR_MODE, exist_ok=True)  # the folders above it are made as before
            os.makedirs(os.path.join(root, "lean"), DIR_MODE, exist_ok=True)
            os.makedirs(os.path.join(root, "cache"), DIR_MODE, exist_ok=True)
        except OSError:
            if not os.path.isdir(root):
                raise            # a folder that cannot be read or written still opens: what is in it is used
        with _LOCKS_GUARD:
            self._held = _LOCKS.setdefault(os.path.realpath(root), [threading.RLock(), 0])
        if not os.path.lexists(self.path(TIGHTENED)):
            try:
                self.write_json(TIGHTENED, dict(_tighten(root), at=int(time.time())))
            except Exception:
                pass             # a folder that cannot be written: tried again next time (one walk), never an error

    def dirs(self, p):
        """Lane 36: folder p inside this state folder, made private, with no link anywhere on the way (private_dirs). -> p."""
        return private_dirs(p, self.root)

    def open_private(self, p, mode="w", **kw):
        """Lane 36: file p inside this state folder, opened to write, private, never through a link (private_file)."""
        return private_file(p, mode, root=self.root, **kw)

    @contextlib.contextmanager
    def lock(self):
        """One writer at a time for the fork log and the record, across threads AND across separate command runs (a file lock).
        Safe to nest inside the same thread: only the outermost call takes the file lock."""
        held = self._held
        with held[0]:
            if held[1]:
                held[1] += 1
                try:
                    yield
                finally:
                    held[1] -= 1
                return
            fds = []
            try:
                for flags in (os.O_CREAT | os.O_RDWR, os.O_RDONLY):
                    try:
                        fds.append(os.open(os.path.join(self.root, ".lock"), flags, 0o600))
                        break
                    except OSError:
                        pass
                # lane 35: the folder itself too, always: a run that cannot open .lock (read only, a full disk) still takes its turn
                fds.append(os.open(self.root, os.O_RDONLY))
                for fd in fds:
                    fcntl.flock(fd, fcntl.LOCK_EX)
                held[1] = 1
                try:
                    yield
                finally:
                    held[1] = 0
            finally:
                for fd in fds:
                    os.close(fd)           # closing releases the file lock

    @property
    def cache_dir(self):
        return os.path.join(self.root, "cache")

    def path(self, *parts):
        return os.path.join(self.root, *parts)

    def _load(self, rel, p):
        with os.fdopen(_open_regular(p, os.O_RDONLY), "rb") as f:
            got = json.loads(f.read())
        if rel.startswith(KEEPS_GOOD) and not isinstance(got, dict):
            raise ValueError("not a JSON object")
        return got

    def read_json(self, rel, default):
        """The read rule (lane 35): a file that does not read (damaged, empty, the wrong shape, a folder, no permission, a disk error) is
        moved to <name>.damaged-<time> with every byte, or left as it is when it cannot be moved. Then, for a memory, build or intent
        file, missing or unreadable, its last good copy (<name>.prev) is used and put back; never an empty answer while it reads."""
        p = self.path(rel)
        try:
            return self._load(rel, p)
        except FileNotFoundError:
            if not (rel.startswith(KEEPS_GOOD) and os.path.exists(p + ".prev")):
                return default
        except Exception as e:
            if not _unreadable(e):
                raise
        with self.lock():                                # looked at again once held: another terminal may have mended it
            try:
                if self._clear(rel, p):
                    return self._load(rel, p)
            except OSError as e:
                self._said(rel, "%s." % e.strerror)       # left where it is: never written over (write_json)
            try:
                good = self._load(rel, p + ".prev") if rel.startswith(KEEPS_GOOD) else None
            except Exception:
                good = None
            if good is None:
                return default
            if not os.path.lexists(p):
                try:
                    self.write_json(rel, good)           # put back; a save over a missing file never moves .prev
                except OSError:
                    pass
            self._said(rel, "%s: its last good copy was used." % rel)
            return good

    def _clear(self, rel, p):
        """The write rule (lane 35), right before `p` is replaced: True = it reads (a good copy), False = there is none. One that does
        not read is moved aside with every byte (said once); one that cannot be moved raises, so it is never written over."""
        if not os.path.lexists(p):
            return False
        try:
            self._load(rel, p)
            return True
        except Exception:
            pass
        with self.lock():
            try:
                self._load(rel, p)
                return True
            except FileNotFoundError:
                return False
            except Exception as e:
                if not _unreadable(e):           # a passing trouble (too many open files): an error, never a good file moved
                    raise
            aside = self._aside(p, os.rename)
            if not aside:
                raise OSError(errno.EIO, "%s could not be read or moved aside, so it was left as it is and nothing was written over it"
                              % os.path.basename(p))
            self._said(rel, "%s could not be read, so it was set aside as %s." % (os.path.basename(p), os.path.basename(aside)))
            return False

    def _said(self, rel, line):
        self.notes.append(line)
        self.damaged[rel] = line
        if self.background:
            try:
                fd = _open_regular(self.path("trouble.jsonl"), os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW)
                try:
                    os.write(fd, (json.dumps({"line": line}) + "\n").encode())
                finally:
                    os.close(fd)
            except OSError:
                pass

    def unsaid(self):
        """The lines background steps left since the last answer, taken once (so said once)."""
        p = self.path("trouble.jsonl")
        tmp = "%s.%d.taking" % (p, os.getpid())
        try:
            if not os.path.isfile(p):
                return []                        # missing, or not a regular file: nothing to say, nothing moved
            os.rename(p, tmp)
            rows, _, bad = _parse(tmp)
            if bad:
                self._aside(tmp, os.rename)      # a line that could not be read is kept, never deleted
            else:
                os.remove(tmp)
            return [r["line"] for r in rows if isinstance(r.get("line"), str)]
        except OSError:
            return []

    def _aside(self, p, how):
        """<p>.damaged-<time>, a name nobody has taken (a clock set back cannot make two the same). None when it cannot be made."""
        base = "%s%s%s" % (p, ASIDE, time.strftime("%Y%m%d-%H%M%S"))
        for i in range(100):
            aside = base if not i else "%s-%d" % (base, i)
            try:
                if os.path.lexists(aside):
                    continue
                how(p, aside)
                return aside
            except OSError:
                return None
        return None

    def set_aside(self, rel):
        """The copies of `rel` set aside as damaged that are still in its folder, by name: rows it lost may be in them. None when
        the folder cannot be listed, so "none seen" is never taken for "none there"."""
        p = self.path(rel)
        try:
            return sorted(n for n in os.listdir(os.path.dirname(p)) if n.startswith(os.path.basename(p) + ASIDE))
        except FileNotFoundError:
            return []
        except OSError:
            return None

    def write_json(self, rel, obj):
        """Saved whole (temp file, then rename), with the old file's permissions. The write rule (_clear) runs first; a memory, build or
        intent file keeps the copy it replaces as <name>.prev, and an unreadable .prev is moved aside the same way before."""
        p = self.path(rel)
        self.dirs(os.path.dirname(p))
        tmp = "%s.%d.%d.%d.tmp" % (p, os.getpid(), threading.get_ident(), next(_tmp_counter))   # a name nobody else uses
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, FILE_MODE), "w") as f:
            json.dump(obj, f, indent=1)                  # private; _same_mode gives it the old file's permissions when there is one
        try:
            _same_mode(p, tmp)
            good = self._clear(rel, p)
        except OSError:
            os.remove(tmp)
            raise
        if good and rel.startswith(KEEPS_GOOD):
            try:
                self._clear(rel, p + ".prev")
                os.link(p, tmp + ".prev")
                os.replace(tmp + ".prev", p + ".prev")
            except OSError:
                pass                             # an unreadable .prev that cannot be moved stays as it is
        os.replace(tmp, p)

    def append_jsonl(self, rel, obj):
        """One row, one write, under the folder's lock: two writers never mix, a kill cannot land between two halves of a row, and a
        write that fails part way (a full disk) is cut back off. A torn row left by an older writer stays its own line, never glued."""
        p = self.path(rel)
        self.dirs(os.path.dirname(p))
        data = (json.dumps(obj) + "\n").encode()
        with self.lock():
            fd = _open_regular(p, os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW)   # lane 36: never a write through a link
            try:
                size = os.fstat(fd).st_size
                if size and os.pread(fd, 1, size - 1) != b"\n":
                    data = b"\n" + data
                try:
                    if os.write(fd, data) != len(data):
                        raise OSError(errno.ENOSPC, "the disk is full")
                except BaseException:
                    os.ftruncate(fd, size)
                    raise
            finally:
                os.close(fd)

    def _read_log(self, rel, p):
        try:
            return _parse(p)
        except OSError as e:                     # a folder, a pipe or a device in its place: never opened as a log
            self._said(rel, "%s is not a file that can be read (%s), so it was skipped." % (rel, (e.strerror or "").lower()))
            return [], [], 0

    def read_jsonl(self, rel):
        """Every row that reads. A damaged line (half written, cut inside a character, not JSON) is skipped and counted, and the file
        is cleaned once under the lock: its bytes as they were are kept as <name>.damaged-<time> (a hard link, no copy)."""
        p = self.path(rel)
        try:
            os.lstat(p)
        except (FileNotFoundError, NotADirectoryError, ValueError):
            return []                            # not there: an empty log
        except OSError as e:                     # a disk error or no permission: it may be there, so it is never taken for empty
            self._said(rel, "%s could not be looked up (%s), so it was skipped." % (rel, (e.strerror or "").lower()))
            return []
        rows, good, bad = self._read_log(rel, p)
        if not bad:
            return rows
        with self.lock():
            rows, good, bad = self._read_log(rel, p)
            if bad:
                aside = self._aside(p, os.link)
                if aside:
                    tmp = "%s.%d.%d.tmp" % (p, os.getpid(), next(_tmp_counter))
                    try:
                        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:     # private while it is written
                            f.write(b"".join(good))
                        _same_mode(p, tmp)
                        os.replace(tmp, p)
                    except OSError:              # a full disk: the file stays as it is, and so does nothing extra
                        for junk in (tmp, aside):
                            if os.path.lexists(junk):
                                os.remove(junk)
                        aside = None
                self._said(rel, "%d damaged line%s in %s could not be read and %s skipped; %s." % (
                    bad, "" if bad == 1 else "s", rel, "was" if bad == 1 else "were",
                    "the file as it was is kept as " + os.path.basename(aside) if aside else "the folder cannot be written, so it stays"))
        return rows


def _unreadable(e):
    """Damage, not a passing hiccup: bad bytes, nested too deep, the wrong shape, a folder or pipe in its place, no permission, a disk read error."""
    return isinstance(e, (ValueError, RecursionError, IsADirectoryError, PermissionError)) or (isinstance(e, OSError) and e.errno in (errno.EIO, errno.EINVAL))


def _open_regular(p, flags):
    """Lane 35: open p only when it is a regular file (or missing, with O_CREAT): never a folder, a pipe or a device, and never wait
    on a pipe (O_NONBLOCK)."""
    fd = os.open(p, flags | os.O_NONBLOCK, FILE_MODE)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise OSError(errno.EINVAL, "not a regular file", p)
    return fd


def private_dirs(p, root=None):
    """Lane 36: folder p, and every folder missing on the way to it, made private (700). -> p. Below `root` (the state folder) no
    part of the way may be a link or a file: it is refused (OSError), never followed, so nothing is made or written outside it."""
    p = os.path.abspath(p)
    if root is not None and p.startswith(os.path.abspath(root) + os.sep):
        cur = os.path.abspath(root)
        if not os.path.isdir(cur):
            private_dirs(cur)
        for part in os.path.relpath(p, cur).split(os.sep):
            cur = os.path.join(cur, part)
            try:
                os.mkdir(cur, DIR_MODE)
            except FileExistsError:
                st = os.lstat(cur)
                if stat.S_ISLNK(st.st_mode):
                    raise OSError(errno.ELOOP, "a link inside the state folder is never followed", cur)
                if not stat.S_ISDIR(st.st_mode):
                    raise OSError(errno.ENOTDIR, "not a folder", cur)
        return p
    if os.path.isdir(p):
        return p
    up = os.path.dirname(p)
    if up != p:
        private_dirs(up)
    try:
        os.mkdir(p, DIR_MODE)
    except FileExistsError:
        if not os.path.isdir(p):
            raise
    return p


def private_file(p, mode="w", root=None, **kw):
    """Lane 36: open p to write from its start, made private (600) when it is new. Never through a link: p itself is opened with
    O_NOFOLLOW, and below `root` no folder on the way may be a link (private_dirs). Only a regular file is cut to empty, so a link,
    a pipe or a device in its place is refused before anything is erased. The writers into the state folder that do not go
    through write_json or append_jsonl (a temp file then a rename, a picture) use this, through State.open_private."""
    if root is not None:
        private_dirs(os.path.dirname(p), root)
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, FILE_MODE)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(errno.EINVAL, "not a regular file", p)
        os.ftruncate(fd, 0)
        return os.fdopen(fd, mode, **kw)
    except BaseException:
        os.close(fd)
        raise


def _tighten(root):
    """Lane 36: a state tree an older build made (755 folders, 644 files) made private: every folder and file under root loses its
    group and other permissions. Nothing outside root is ever touched:
      - a root whose own path is a link is left as it is (counted as "link"): its tree is wherever the link leads;
      - os.walk does not enter a linked folder, a link is skipped, and chmod never follows one;
      - a file with more names (hard links) than the tree holds has a name outside it: skipped and counted as "shared".
    A chmod that fails is counted ("failed"), never raised. -> {"changed", "failed", "shared", "link"}."""
    got = {"changed": 0, "failed": 0, "shared": 0, "link": 0}
    try:
        if stat.S_ISLNK(os.lstat(root).st_mode):
            got["link"] = 1
            return got
    except OSError:
        got["failed"] += 1
        return got
    seen, names = [], {}
    for base, dirs, files in [(os.path.dirname(root), [os.path.basename(root)], [])] + list(os.walk(root)):
        for n in dirs + files:
            p = os.path.join(base, n)
            try:
                st = os.lstat(p)
            except OSError:
                got["failed"] += 1
                continue
            seen.append((p, st))
            names[(st.st_dev, st.st_ino)] = names.get((st.st_dev, st.st_ino), 0) + 1
    for p, st in seen:
        mode = stat.S_IMODE(st.st_mode)
        if stat.S_ISLNK(st.st_mode) or not mode & 0o077:
            continue
        if not stat.S_ISDIR(st.st_mode) and st.st_nlink > names[(st.st_dev, st.st_ino)]:
            got["shared"] += 1
            continue
        try:
            os.chmod(p, mode & ~0o077, follow_symlinks=False)
            got["changed"] += 1
        except (OSError, NotImplementedError):
            got["failed"] += 1
    return got


def _same_mode(old, new):
    """Lane 35: a file that replaces another (or is put back from its last good copy) keeps its permissions: private stays private."""
    for src in (old, old + ".prev"):
        try:
            return os.chmod(new, stat.S_IMODE(os.stat(src).st_mode))
        except FileNotFoundError:
            pass


def _parse(p):
    rows, good, bad = [], [], 0
    with os.fdopen(_open_regular(p, os.O_RDONLY), "rb") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except (ValueError, RecursionError):     # RecursionError: a line nested too deep to read
                row = None
            if isinstance(row, dict):            # every row is a JSON object: anything else is damage too
                rows.append(row)
                good.append(line if line.endswith(b"\n") else line + b"\n")
            else:
                bad += 1
    return rows, good, bad


def _inside(root, real, tree):
    """Is `root` the data tree or anything under it? Compared by the folder itself (device + inode, os.path.samefile) while
    walking up the path, because the Mac file system ignores case ("DATA" is "data") and realpath keeps the case as typed
    (and a path that starts with /System/Volumes/Data is the same folder as the short one). The typed text is also compared, for a tree that does not exist yet."""
    tree_real = os.path.realpath(tree)
    if real == tree_real or real.startswith(tree_real + os.sep):
        return True
    if not os.path.exists(tree):
        return False
    for start in (root, real):                      # the typed path, then where it really leads (a symlink to a folder that does not exist yet)
        p = start
        while True:
            try:
                if os.path.exists(p) and os.path.samefile(p, tree):
                    return True
            except OSError:
                pass
            parent = os.path.dirname(p)
            if parent == p:
                break
            p = parent
    return False


def _is_temp(root):
    import tempfile
    t = os.path.realpath(tempfile.gettempdir())
    r = os.path.realpath(root)
    return r.startswith(t) or r.startswith("/private/tmp") or r.startswith("/private/var")
