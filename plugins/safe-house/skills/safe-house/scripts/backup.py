"""Back up every branch, tag, stash and open worktree change of your git repositories to private repositories.

  python -I backup.py --dry-run          check everything, push nothing
  python -I backup.py                    back up
  python -I backup.py --status           last result per repository, exit code 1 if one is old or not OK
  python -I backup.py --notify           back up, then a quiet notification if something changed (for the daily run)
  Options: --config FILE (default: .safe-house/config.json in the home folder), --only NAME

Never forces, never deletes, never touches the files, index or branches of a source repository. Its hooks and filters
run as in every git command, so Git LFS can add files to its own store.
Before a push the target must be unreadable for an anonymous visitor, and no new object may match a secret pattern.
A finding stays here: a branch, stash or worktree that contains it is saved as a copy without the files in question
and without the history since they appeared (refs/backup/partial/). Any other doubt stops the backup of that
repository. The others go on. New repositories in "roots" are taken in by themselves with "auto_add" in the config, or
without it when all targets are folders with one common parent ("auto_add": false switches that off).
Once a day at most, one repository is restored from its target into a temporary folder, the one tested longest ago,
with its Git LFS files if "lfs" is on. One above "restore_test_max_mb" is recorded as skipped.
Exit codes: 0 all OK, 1 at least one repository is not fully backed up, 2 the run could not start.
"""
import argparse
import datetime
import hashlib
import html
import json
import os
import pathlib
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

APP = "safe-house"
NOW = datetime.datetime.now()
STAMP = NOW.strftime("%Y-%m-%d_%H%M%S")
STALE_HOURS = 48
REMIND_DAYS = 7  # an open point that stays the same is mentioned again after this time, not every day
SCAN_LIMIT = 100 * 2**20  # a larger object is not read, so it counts as doubt
BATCH = 50
MANIFEST = "refs/backup/manifest/"  # one dated list of all refs per change, also the sign that the target is ours
ZERO = re.compile(r"^0+$")
DEPTH = 3  # how far below a folder in "roots" projects are looked for
OWNER = "safehouse.project"  # in a target made for a new project: the folder it belongs to

SECRET_NAME = re.compile(
    r"(^|/)([\w.-]*\.env|\.envrc|\.dev\.vars|\.env(\.(?!(example|sample|template|dist)$)[\w.-]+)?|\.npmrc|\.pypirc|\.netrc|_netrc|\.git-credentials"
    r"|credentials([\w.-]*\.json)?|client_secret[\w.-]*\.json|service[-_]account[\w.-]*\.json"
    r"|[\w.-]*\.(pem|pfx|p12|key|keystore|jks|ppk|kdbx|tfvars|tfstate|tfstate\.backup)|id_(rsa|dsa|ed25519|ecdsa)|secrets?\.(json|ya?ml|toml|txt)"
    r"|auth\.json|tokens?\.(json|txt))$", re.I)

# kind -> (words of which one must be present, pattern). The words keep the scan of large histories fast.
STRICT = {
    "github": ([b"ghp_", b"gho_", b"ghs_", b"ghu_", b"ghr_", b"github_pat_"],
               rb"\bgh[pousr]_[A-Za-z0-9]{36}|\bgithub_pat_[A-Za-z0-9_]{60,}"),
    "gitlab": ([b"glpat-"], rb"\bglpat-[A-Za-z0-9_-]{20,}"),
    "anthropic-openai": ([b"sk-"], rb"\bsk-(ant-|proj-|svcacct-)?[A-Za-z0-9_-]{32,}"),
    "aws": ([b"AKIA", b"ASIA"], rb"\b(AKIA|ASIA)[0-9A-Z]{16}\b"),
    "google": ([b"AIza", b"GOCSPX-"], rb"\bAIza[0-9A-Za-z_-]{35}|\bGOCSPX-[0-9A-Za-z_-]{20,}"),
    "slack": ([b"xox", b"hooks.slack.com"],
              rb"\bxox[abeprs]-[0-9A-Za-z-]{20,}|hooks\.slack\.com/services/T\w+/B\w+/\w{16,}"),
    "stripe": ([b"k_live_"], rb"\b[rs]k_live_[0-9A-Za-z]{20,}"),
    "npm-pypi": ([b"npm_", b"pypi-"], rb"\bnpm_[A-Za-z0-9]{36}|\bpypi-[A-Za-z0-9_-]{50,}"),
    "sendgrid": ([b"SG."], rb"\bSG\.[\w-]{20,}\.[\w-]{30,}"),
    "digitalocean": ([b"dop_v1_"], rb"\bdop_v1_[a-f0-9]{64}"),
    "ai-hosts": ([b"sk_", b"hf_", b"r8_"], rb"\bsk_[a-f0-9]{48}|\bhf_[A-Za-z0-9]{34}|\br8_[A-Za-z0-9]{37}"),
    "private-key": ([b"PRIVATE KEY"],
                    rb"(?s)-----BEGIN [A-Z ]{0,30}PRIVATE KEY( BLOCK)?-----.{1,300}?[A-Za-z0-9+/=]{40}"),
    "jwt": ([b"eyJ"], rb"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{20,}"),
    "url-password": ([b"://"], rb"\b[a-z][a-z0-9+]{2,20}://[^\s/:\"'<>{}$@]*:[^\s@/\"'<>{}$*%]{6,}@[\w.-]"),
}
WORDS = rb"(api[_-]?key|secret|passwo?r?d|passwd|token|account[_-]?key|private[_-]?key)"
LOOSE = {
    "assignment": rb"(?i)" + WORDS + rb"\w{0,20}[\"']?\s{0,5}(=>|[:=])\s{0,5}[\"'][A-Za-z0-9_\-+/=.~]{20,}[\"']",
    "assignment-line": rb"(?im)^[ \t]*(export[ \t]+|set[ \t]+)?[\w.-]{0,40}" + WORDS
                       + rb"\w{0,20}[ \t]*[:=][ \t]*(?=[^\s]*[0-9])(?=[^\s]*[A-Za-z])[A-Za-z0-9_\-+/=~]{20,}[ \t]*\r?$",
    # a short password counts when it mixes letters, digits and signs
    "password": rb"(?i)(passwo?r?d|passwd|pwd)\w{0,20}[\"']?[ \t]{0,5}(=>|[:=])[ \t]{0,5}[\"']?(?=[^\s\"']*[0-9])"
                rb"(?=[^\s\"']*[A-Za-z])(?=[^\s\"']*[!@#$%^&*?~+])(?![^\s\"']*(\$\{|\$\(|[(){}<>\[\]]))[^\s\"',;]{10,}",
}
STRICT = {k: (w, re.compile(p)) for k, (w, p) in STRICT.items()}
LOOSE = {k: re.compile(p) for k, p in LOOSE.items()}

DROP = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_COMMON_DIR", "GIT_PREFIX",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE")
ENV = {k: v for k, v in os.environ.items() if k not in DROP}
ENV.update(GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never", SSH_ASKPASS_REQUIRE="never", GIT_OPTIONAL_LOCKS="0",
           GIT_NO_REPLACE_OBJECTS="1",  # a push sends the original object, so the scan must read it too
          
           LC_ALL="C", GIT_AUTHOR_NAME=APP, GIT_AUTHOR_EMAIL="backup@localhost",
           GIT_COMMITTER_NAME=APP, GIT_COMMITTER_EMAIL="backup@localhost")
HIDDEN = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
LOGFILE = None


class Stop(Exception):
    """The backup of this repository ends here and nothing more is pushed."""


def say(*parts):
    line = " ".join(str(p) for p in parts)
    if LOGFILE:
        LOGFILE.write(line + "\n")
        LOGFILE.flush()
    if sys.stdout:  # None under pythonw
        try:
            print(line, flush=True)
        except UnicodeError:
            print(line.encode("ascii", "backslashreplace").decode(), flush=True)
        except OSError:
            pass


def clean(message):
    """Error text without credentials."""
    return re.sub(r"://[^/\s@]+@", "://***@", message).strip()


def git(folder, *args, env=None, data=None, ok=(0,)):
    r = subprocess.run(["git", "-c", "core.quotePath=false", "-C", folder, *args], capture_output=True,
                       env=env or ENV, timeout=6 * 3600, **HIDDEN,
                       **({"input": data} if data is not None else {"stdin": subprocess.DEVNULL}))
    if ok is not None and r.returncode not in ok:
        raise RuntimeError("git %s: %s" % (" ".join(args[:2]), clean(r.stderr.decode("utf8", "replace"))[-500:]))
    return r


def text(folder, *args, **kw):
    return git(folder, *args, **kw).stdout.decode("utf8", "surrogateescape").strip()


def names(raw):
    return [n for n in raw.decode("utf8", "surrogateescape").split("\0") if n]


# --- Target ---------------------------------------------------------------------------------------------------------

def web_address(url):
    """The https address of a hosted repository, None for a folder on this machine or network."""
    if os.path.isabs(url):
        return None
    if url.startswith("-") or "::" in url:
        raise Stop("target form not supported: use https://, ssh://, user@host:path or an absolute folder path")
    if "://" in url:
        u = urllib.parse.urlsplit(url)
        host, path = u.hostname or "", u.path
        if u.password or (u.username and u.scheme != "ssh"):
            raise Stop("target contains credentials: remove them from the address and use a credential helper")
        if u.query or u.fragment:
            raise Stop("target address contains a query or fragment")
        if u.scheme == "http" and host in ("127.0.0.1", "localhost"):
            return url.rstrip("/")
        if u.scheme not in ("https", "ssh"):
            raise Stop("target scheme %s is not supported" % u.scheme)
        if u.scheme == "https" and u.port:
            host += ":%d" % u.port
    else:
        m = re.match(r"^(?:[\w.-]+@)?([\w.-]{2,}):(?!/)(.+)$", url)
        if not m:
            raise Stop("target form not supported: use https://, ssh://, user@host:path or an absolute folder path")
        host, path = m.groups()
    host = {"ssh.github.com": "github.com"}.get(host, host)
    return "https://%s/%s" % (host, path.strip("/"))


def rewritten(repo, url):
    """Every address git really uses for this one (url.<base>.insteadOf and pushInsteadOf)."""
    rules = {"insteadof": [], "pushinsteadof": []}
    for entry in names(git(repo, "config", "-z", "--get-regexp", r"^url\..*\.(push)?insteadof$", ok=(0, 1)).stdout):
        key, _, prefix = entry.partition("\n")
        base, kind = key[4:].rsplit(".", 1)
        if url.startswith(prefix):
            rules[kind.lower()].append((len(prefix), base + url[len(prefix):]))
    fetch = max(rules["insteadof"])[1] if rules["insteadof"] else url
    push = max(rules["pushinsteadof"])[1] if rules["pushinsteadof"] else fetch
    return {fetch, push}


def check_private(repo, url):
    """Raise Stop unless an anonymous visitor is refused with 401. A public repository answers 200."""
    for real in rewritten(repo, url):
        web = web_address(real)
        if web is None:
            if not os.path.isdir(real) or text(real, "rev-parse", "--is-bare-repository", ok=None) != "true":
                raise Stop("target folder is not a bare git repository: " + real)
            continue
        ask = urllib.request.Request(web + "/info/refs?service=git-upload-pack", headers={"User-Agent": "git/2.40"})
        try:
            with urllib.request.urlopen(ask, timeout=30) as r:
                code = r.status
        except urllib.error.HTTPError as e:
            code = e.code
        except (OSError, ValueError) as e:
            raise Stop("target visibility could not be checked (%s)" % type(e).__name__)
        if code == 200:
            raise Stop("TARGET IS PUBLIC: anyone can read " + web)
        if code != 401:
            raise Stop("target visibility unclear (HTTP %d instead of 401)" % code)


def same_place(a, b):
    def norm(u):
        try:
            u = web_address(u) or os.path.realpath(u)
        except Stop:
            pass
        return re.sub(r"(/\.git|\.git)$", "", u.replace("\\", "/").rstrip("/")).lower()
    return norm(a) == norm(b)


def check_not_own_remote(repo, url):
    for key_value in names(git(repo, "config", "-z", "--get-regexp", r"^remote\..*\.(push)?url$", ok=(0, 1)).stdout):
        own = key_value.partition("\n")[2]
        if own.lower().startswith("file://"):
            own = urllib.request.url2pathname(own[7:])
        if "://" not in own and not re.match(r"^[^/\\]{2,}:", own):
            own = os.path.join(repo, own)
        for real in rewritten(repo, url) | {url}:
            if same_place(own, real):
                raise Stop("target is also a normal remote of this repository: use a separate backup repository")


def remote_refs(repo, url):
    lines = text(repo, "ls-remote", url).splitlines()
    return {ref: sha for sha, ref in (line.split("\t", 1) for line in lines) if not ref.endswith("^{}")}


def present(repo, ids, env):
    """Those of `ids` that git can read on this computer. A target and the state also know ids that it cannot: a commit
    that was rebased away and pruned, or a snapshot or copy made on an earlier day."""
    if not ids:
        return set()
    rows = git(repo, "cat-file", "--batch-check", data=("\n".join(set(ids)) + "\n").encode(), env=env).stdout
    return {r.split()[0] for r in rows.decode().splitlines() if not r.endswith("missing")}


# --- Secrets --------------------------------------------------------------------------------------------------------

def scan_bytes(content):
    """{(kind, fingerprint)} for one object. The secret itself never leaves this function."""
    found = set()
    binary = b"\0" in content[:8000]
    views = [content] + ([content.replace(b"\0", b"")] if binary else [])  # the second view reads UTF-16 text
    for i, view in enumerate(views):
        rules = [(k, rx) for k, (words, rx) in STRICT.items() if any(w in view for w in words)]
        if i == len(views) - 1:
            rules += LOOSE.items()
        for kind, rx in rules:
            for m in rx.finditer(view):
                found.add((kind, hashlib.sha256(m.group(0).strip()).hexdigest()[:12]))
    return found


def find_secrets(repo, new, known, env, allow, cache):
    """Scan everything reachable from `new` and not from `known`. Returns ({(id, where)}, {lfs oid}).
    `cache` keeps the result per object, so a second look at the same object costs nothing."""
    if not new:
        return set(), set()
    span = ("\n".join(list(new) + ["^" + s for s in known]) + "\n").encode()
    where = {}
    for line in git(repo, "rev-list", "--objects", "--stdin", data=span, env=env).stdout.decode(
            "utf8", "surrogateescape").splitlines():
        sha, _, path = line.partition(" ")
        where.setdefault(sha, path)
    if not where:  # the target already has every object, only the ref is new
        return set(), set()
    found, lfs = set(), set()
    # rev-list names an object once, so file names come from the changes of every commit instead
    commits = git(repo, "log", "--stdin", "--no-show-signature", "--format=", "--name-only", "--diff-filter=d",
                  "--no-renames", "-m", "--root", "-z", data=span, env=env).stdout
    for name in set(names(commits)):
        name = name.lstrip("\n")
        if SECRET_NAME.search(name):
            found.add(("filename:" + name, name))
    kinds = git(repo, "cat-file", "--batch-check", data="\n".join(where).encode() + b"\n", env=env).stdout.decode()
    p = subprocess.Popen(["git", "-C", repo, "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         env=env, **HIDDEN)
    try:
        for row in kinds.splitlines():
            sha, kind, *size = row.split()
            if kind == "tree":
                continue
            if kind not in ("blob", "commit", "tag"):
                raise Stop("object %s cannot be read, so it cannot be checked" % sha[:12])
            label = where[sha] if kind == "blob" else "(%s message)" % kind
            label += "  [object %s]" % sha[:12]
            if int(size[0]) > SCAN_LIMIT:
                found.add(("too-large-to-check:" + sha[:12], label))
                cache[sha] = ({"too-large-to-check:" + sha[:12]}, set())
                continue
            if sha in cache:
                found.update((hit, label) for hit in cache[sha][0])
                lfs |= cache[sha][1]
                continue
            p.stdin.write((sha + "\n").encode())
            p.stdin.flush()
            n = int(p.stdout.readline().split()[2])
            content = p.stdout.read(n)
            p.stdout.read(1)
            if len(content) != n:
                raise Stop("object %s cannot be read, so it cannot be checked" % sha[:12])
            pointer = n < 1024 and content.startswith(b"version https://git-lfs.github.com/spec/")
            oids = {m.decode() for m in re.findall(rb"oid sha256:([0-9a-f]{64})", content)} if pointer else set()
            cache[sha] = ({"%s:%s" % hit for hit in scan_bytes(content)}, oids)
            found.update((hit, label) for hit in cache[sha][0])
            lfs |= oids
    finally:
        p.stdin.close()
        p.stdout.close()
        p.wait()
    return {f for f in found if f[0] not in allow}, lfs


def check_lfs_server(repo):
    """A server set by hand would get the files instead of the target."""
    own = git(repo, "config", "-z", "--get-regexp", r"^(lfs|remote\..*)\.(lfs)?(push)?url$", ok=(0, 1)).stdout
    if any(re.match(r"lfs\.|.*\.lfs(push)?url$", n.partition("\n")[0], re.I) for n in names(own)):
        raise Stop("Git LFS uses a server of its own (lfs.url), so its files would not go to the target")
    for t in worktrees(repo):
        path = os.path.join(t["worktree"], ".lfsconfig")
        content = open(path, encoding="utf8", errors="replace").read() if os.path.isfile(path) else ""
        content += text(repo, "show", t["HEAD"] + ":.lfsconfig", ok=None)
        if re.search(r"(?im)^\s*(lfs)?(push)?url\s*=", content):
            raise Stop("Git LFS uses a server of its own (.lfsconfig), so its files would not go to the target")


def check_lfs(repo, oids, allow):
    """Find the local Git LFS files of these ids and scan them too."""
    store = re.search(r"(?m)^LocalMediaDir=(.+)$", text(repo, "lfs", "env"))
    if not store:
        raise Stop("the Git LFS store was not found")
    base = store.group(1).strip()
    here, missing, found = [], [], set()
    for oid in sorted(oids):
        path = os.path.join(base, oid[:2], oid[2:4], oid)
        if not os.path.isfile(path):
            missing.append(oid)
            continue
        here.append(oid)
        if os.path.getsize(path) > SCAN_LIMIT:
            found.add(("too-large-to-check:" + oid[:12], "LFS file"))
        else:
            with open(path, "rb") as f:
                found.update(("%s:%s" % hit, "LFS file " + oid[:12]) for hit in scan_bytes(f.read()))
    return here, missing, {f for f in found if f[0] not in allow}


# --- Open work ------------------------------------------------------------------------------------------------------

def worktrees(repo):
    trees, cur = [], {}
    for line in text(repo, "worktree", "list", "--porcelain").splitlines() + [""]:
        if line:
            key, _, value = line.partition(" ")
            cur[key] = value
        elif cur:
            trees.append(cur)
            cur = {}
    return [t for t in trees if "HEAD" in t]


def ref_name(*parts):
    return "/".join(re.sub(r"[^A-Za-z0-9_-]+", "_", p) or "_" for p in parts)


def snapshot(path, head, env, tmp, limit, allow):
    """Commit the files of one worktree as they are on disk, using a private index and object folder.
    Returns (sha or None, tree, left out, unreadable)."""
    unborn = bool(ZERO.match(head))
    index = os.path.join(tmp, "index")
    if os.path.exists(index):
        os.remove(index)
    env = dict(env, GIT_INDEX_FILE=index)
    try:
        shutil.copy2(text(path, "rev-parse", "--path-format=absolute", "--git-path", "index"), index)
    except OSError:
        if not unborn:
            git(path, "read-tree", head, env=env)
    hidden = [n[2:] for n in names(git(path, "ls-files", "-v", "-z", env=env).stdout)
              if (n[0].islower() or n[0] == "S") and os.path.lexists(os.path.join(path, n[2:]))]
    if hidden:  # files git was told to ignore although they changed; only in the private index
        for flag in ("--no-assume-unchanged", "--no-skip-worktree"):
            git(path, "update-index", flag, "-z", "--stdin", env=env,
                data="\0".join(hidden).encode("utf8", "surrogateescape"))
    changed = names(git(path, "ls-files", "-z", "-o", "-m", "--exclude-standard", env=env).stdout)
    staged = names(git(path, "diff", "--cached", "--name-only", "-z", "--no-renames", *([] if unborn else [head]),
                       env=env, ok=(0, 1)).stdout)
    out = []
    for f in dict.fromkeys(changed + staged):
        full = os.path.join(path, f)
        if f.endswith("/"):
            out.append((f, "a git repository of its own, list it in the config"))
        elif os.path.isfile(full) and os.path.getsize(full) > limit:
            if not text(path, "check-attr", "filter", "--", f, env=env).endswith(": lfs"):
                out.append((f, "larger than max_file_mb"))
        elif SECRET_NAME.search(f) and "filename:" + f not in allow and os.path.lexists(full):
            out.append((f, "name looks like a secret"))
    staged_out = [f for f, _ in out if f in set(staged)]
    if staged_out:
        spec = "\0".join(":(top,literal)" + f for f in staged_out).encode("utf8", "surrogateescape")
        undo = ["rm", "--cached", "-q", "-f"] if unborn else ["reset", "-q", head]
        git(path, *undo, "--pathspec-from-file=-", "--pathspec-file-nul", env=env, data=spec)
    spec = "\0".join([":(top)"] + [":(exclude,top,literal)" + f.rstrip("/") for f, _ in out])
    added = git(path, "-c", "core.safecrlf=false", "-c", "advice.addEmbeddedRepo=false", "add", "-A", "--sparse",
                "--ignore-errors", "--pathspec-from-file=-", "--pathspec-file-nul", env=env, ok=None,
                data=spec.encode("utf8", "surrogateescape"))
    unreadable = clean(added.stderr.decode("utf8", "replace"))[-300:] if added.returncode else ""
    if os.path.isfile(os.path.join(path, ".gitmodules")):
        for line in text(path, "submodule", "foreach", "--quiet", "echo $sm_path", ok=None).splitlines():
            sub = os.path.join(path, line)
            if text(sub, "status", "--porcelain", ok=None) or text(sub, "stash", "list", ok=None) or text(
                    sub, "log", "-1", "--format=%h", "HEAD", "--branches", "--not", "--remotes", ok=None):
                out.append((line, "submodule with work of its own, list it in the config"))
    tree = text(path, "write-tree", env=env)
    base = git(path, "hash-object", "-t", "tree", "--stdin", data=b"").stdout.decode().strip() if unborn \
        else text(path, "rev-parse", head + "^{tree}")
    if tree == base:
        return None, tree, out, unreadable
    message = "Open work in %s, %s" % (os.path.basename(path.rstrip("/\\")), STAMP)
    sha = text(path, "commit-tree", tree, *([] if unborn else ["-p", head]), "-m", message, env=env)
    return sha, tree, out, unreadable


def shown(name):
    """A ref or file name as it may be written into the backup: not if the name itself looks like a secret."""
    if scan_bytes(name.encode("utf8", "surrogateescape")):
        return "(a name that looks like a secret)"
    return name.replace("\r", " ").replace("\n", " ")

def salvage(repo, sha, what, known, env, allow, cache, tmp, found):
    """A commit with everything of `sha` that has no finding: its files without those in question, on top of the newest
    clean commit before it. Returns (commit, files left out) or None."""
    if text(repo, "cat-file", "-t", sha, env=env) != "commit":
        return None
    chain = text(repo, "rev-list", "--first-parent", sha, env=env).splitlines()[1:]
    low, high = 0, len(chain)  # along this line a commit after a finding always contains it, so search by halves
    while low < high:
        mid = (low + high) // 2
        hits, oids = find_secrets(repo, {chain[mid]}, known, env, allow, cache)
        if hits or (oids and check_lfs(repo, oids, allow)[2]):
            low = mid + 1
        else:
            high = mid
    base = chain[low] if low < len(chain) else None
    bad = {s for s, (hits, _) in cache.items() if hits - allow}
    lfs_bad = {label.split()[-1] for _, label in found if label.startswith("LFS file ")}
    bad |= {s for s, (_, oids) in cache.items() if any(o[:12] in lfs_bad for o in oids)}
    bad_names = {ident[len("filename:"):] for ident, _ in found if ident.startswith("filename:")}
    if bad_names:  # a file whose name gave it away stays out under any other name it had or got
        span = ("\n".join([sha] + ["^" + k for k in known]) + "\n").encode()
        raw = names(git(repo, "log", "--stdin", "--reverse", "--topo-order", "--no-show-signature", "--format=",
                        "--raw", "--no-abbrev", "-M", "-m", "--root", "-z", data=span, env=env).stdout)
        i = 0
        while i < len(raw):
            _, _, old, new, state = raw[i].lstrip("\n").split(" ")
            paths = raw[i + 1:i + (3 if state[0] in "RC" else 2)]
            i += 1 + len(paths)
            if bad_names.intersection(paths):
                bad_names.update(paths)
                bad.update((old, new))
    index = os.path.join(tmp, "salvage")
    if os.path.exists(index):
        os.remove(index)
    own = dict(env, GIT_INDEX_FILE=index)
    git(repo, "read-tree", sha, env=own)
    drop = []
    for row in names(git(repo, "ls-files", "-s", "-z", env=own).stdout):
        meta, _, path = row.partition("\t")
        if meta.split()[1] in bad or path in bad_names:
            drop.append(path)
    if drop:
        git(repo, "update-index", "--force-remove", "-z", "--stdin", env=own,
            data=("\0".join(drop) + "\0").encode("utf8", "surrogateescape"))
    tree = text(repo, "write-tree", env=own)
    if base and tree == text(repo, "rev-parse", base + "^{tree}", env=env):
        return base, drop
    # the date of the base, so the same content gives the same commit on every day
    date = text(repo, "show", "-s", "--format=%cI", base or sha, env=env)
    own.update(GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    message = "Copy of %s without possible secrets" % what
    return text(repo, "commit-tree", tree, *(["-p", base] if base else []), "-m", message, env=own), drop


def prepare_target(repo, url, implicit):
    """For a repository taken in by itself: create the empty private repository if it does not exist yet."""
    if os.path.isabs(url):
        if not free(url, repo):
            raise Stop("new project: %s holds something else already, give the project an entry of its own" % url)
        if not os.path.lexists(url):
            parent = os.path.dirname(url)
            if implicit and not os.path.isdir(parent):  # a disk that is not connected is not made up anew
                raise Stop("new project: the backup folder %s is missing" % parent)
            os.makedirs(parent, exist_ok=True)
            git(repo, "init", "--bare", "-q", url)
        git(repo, "config", "--file", os.path.join(url, "config"), OWNER, os.path.realpath(repo))
        return
    m = re.match(r"^(?:https://github\.com/|git@github\.com:)([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url)
    if not m:
        return  # another host: the repository has to exist, or the run says that it failed
    there = git(repo, "ls-remote", url, ok=None)
    if there.returncode == 0 and there.stdout.strip():
        return
    gh = shutil.which("gh")
    if not gh:
        raise Stop("new project: install and sign in the GitHub CLI (gh), or create %s yourself" % m.group(1))

    def run(*args):
        r = subprocess.run([gh, *args], capture_output=True, stdin=subprocess.DEVNULL, timeout=120, **HIDDEN)
        if r.returncode:
            raise Stop("new project: gh %s failed: %s" % (args[0], clean(r.stderr.decode("utf8", "replace"))[-300:]))

    if there.returncode:
        run("repo", "create", m.group(1), "--private")
    # before the first push, so that no pushed branch starts a workflow
    run("api", "-X", "PUT", "repos/%s/actions/permissions" % m.group(1), "-F", "enabled=false")


def lfs_lost(folder, url):
    """Download every Git LFS file that the restored history names, only from the target, and check its content.
    Returns (number of files, number missing or damaged, None) or (number of files, None, why it could not be asked)."""
    ids = "".join(line[:40] + "\n" for line in text(folder, "rev-list", "--objects", "--all").splitlines())
    rows = git(folder, "cat-file", "--batch-check", data=ids.encode()).stdout.decode().splitlines()
    small = [r.split()[0] for r in rows if r.split()[1] == "blob" and int(r.split()[2]) < 1024]
    raw = git(folder, "cat-file", "--batch", data="".join(s + "\n" for s in small).encode()).stdout
    oids, at = set(), 0
    for _ in small:
        end = raw.index(b"\n", at)
        size = int(raw[at:end].split()[2])
        content, at = raw[end + 1:end + 1 + size], end + size + 2
        if content.startswith(b"version https://git-lfs.github.com/spec/"):
            oids.update(m.decode() for m in re.findall(rb"oid sha256:([0-9a-f]{64})", content))
    if not oids:
        return 0, 0, None
    git(folder, "remote", "add", "backup", pathlib.Path(url).as_uri() if os.path.isabs(url) else url)
    store = os.path.join(folder, "lfs")  # its own empty store, so no file can come from a cache on this computer
    git(folder, "config", "lfs.storage", store.replace("\\", "/"))  # not with -c: the target would take it for its own
    r = git(folder, "lfs", "fetch", "--all", "backup", ok=None)
    lost = 0
    for oid in oids:
        path = os.path.join(store, "objects", oid[:2], oid[2:4], oid)
        if not os.path.isfile(path):
            lost += 1
            continue
        digest = hashlib.sha256()
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(2**20), b""):
                digest.update(block)
        lost += digest.hexdigest() != oid
    message = clean((r.stdout + r.stderr).decode("utf8", "replace"))
    if lost and r.returncode and not re.search(r"(?i)missing|invalid hash|does not exist|not found|404|corrupt", message):
        return len(oids), None, message[-300:]
    return len(oids), lost, None


def prove(url, shas, tmp, lfs=False):
    """Restore everything from the target into an empty folder. Returns (True or False, note), or (None, note) when the
    target could not be reached, which says nothing about the backup."""
    folder = os.path.join(tmp, "proof")
    git(tmp, "init", "--bare", "-q", folder)
    r = git(folder, "fetch", "-q", "--no-tags", url, "+refs/*:refs/*", ok=None)
    if r.returncode:
        message = clean(r.stderr.decode("utf8", "replace"))[-300:]
        broken = re.search(r"corrupt|missing|bad object|did not send|unpack|inflate", message)
        return (False if broken else None), message
    r = git(folder, "rev-list", "--objects", "--all", ok=None)
    if r.returncode:
        return False, "objects are missing: " + clean(r.stderr.decode("utf8", "replace"))[-300:]
    have = {line[:40] for line in r.stdout.decode("utf8", "replace").splitlines()}
    lost = [s for s in set(shas) if s[:40] not in have]
    if lost:
        return False, "%d of %d saved points did not come back" % (len(lost), len(set(shas)))
    note = "%d saved points came back" % len(set(shas))
    if lfs:
        files, gone, why = lfs_lost(folder, url)
        if why:
            return None, why
        if gone:
            return False, "%d of %d Git LFS files are missing or damaged on the target" % (gone, files)
        note += " and %d Git LFS files" % files
    return True, note


# --- One repository -------------------------------------------------------------------------------------------------

def push(repo, url, specs, env):
    """Push in batches. A refused batch is repeated one by one, so one bad branch does not hold back the others."""
    errors = []
    base = ["-c", "push.followTags=false", "push", "--no-follow-tags", "--no-signed", "--recurse-submodules=no", url]
    for i in range(0, len(specs), BATCH):
        part = specs[i:i + BATCH]
        if git(repo, *base, *part, env=env, ok=None).returncode:
            for spec in part:
                r = git(repo, *base, spec, env=env, ok=None)
                if r.returncode:
                    errors.append(spec.split(":", 1)[1] + ": " + clean(r.stderr.decode("utf8", "replace"))[-400:])
    return errors


def back_up(entry, cfg, state, dry, tmp, facts):
    """Returns the result line. facts collects what the notification and the report say about this repository."""
    repo, url = os.path.abspath(os.path.expanduser(entry["path"])), entry["target"]
    if not os.path.isdir(repo):
        raise Stop("local folder is missing: " + repo)
    if entry.get("auto"):
        check_not_own_remote(repo, url)
        if not dry:
            prepare_target(repo, url, entry["implicit"])
            state.setdefault("names", {})[os.path.normcase(os.path.realpath(repo))] = entry["name"]
        elif not os.path.isdir(url) if os.path.isabs(url) else git(repo, "ls-remote", url, ok=None).returncode:
            return "DRY RUN: new project, %s would be created" % url
        facts["auto"] = True
    check_private(repo, url)
    check_not_own_remote(repo, url)
    allow = set(entry.get("allow", []))
    limit = cfg.get("max_file_mb", 95) * 2**20
    there = remote_refs(repo, url)
    if there and not any(ref.startswith(MANIFEST) for ref in there):
        raise Stop("target is not empty and was not filled by this script: use a new, empty repository")
    if web_address(url) is None and os.stat(url).st_dev == os.stat(repo).st_dev:
        say("   note: the target is on the same drive as the repository, so it does not survive a broken disk")

    objects = os.path.join(tmp, "objects")
    os.makedirs(objects)
    source = text(repo, "rev-parse", "--path-format=absolute", "--git-path", "objects")
    env = dict(ENV, GIT_OBJECT_DIRECTORY=objects, GIT_ALTERNATE_OBJECT_DIRECTORIES='"%s"' % source.replace("\\", "/"))

    want = {}  # remote ref -> sha
    for line in text(repo, "for-each-ref", "--format=%(objectname) %(refname)", "refs/heads", "refs/tags",
                     "refs/notes").splitlines():
        sha, ref = line.split(" ", 1)
        want[ref] = sha
    branches = sum(r.startswith("refs/heads/") for r in want)
    for sha in text(repo, "stash", "list", "--format=%H", ok=None).splitlines():
        want["refs/backup/stash/" + sha[:12]] = sha
    snaps, left_out, problems = {}, 0, []
    seen = state.setdefault("open", {})
    for t in worktrees(repo):
        path, head = t["worktree"], t["HEAD"]
        if "detached" in t and not text(repo, "for-each-ref", "--count=1", "--contains", head, "refs/heads"):
            want["refs/backup/detached/" + head[:12]] = head
        if not os.path.isdir(path):
            say("   left out: worktree folder is missing or not connected:", path)
            left_out += 1
            continue
        try:
            sha, tree, out, unreadable = snapshot(path, head, env, tmp, limit, allow)
        except (RuntimeError, OSError) as e:
            problems.append("worktree %s: %s" % (path, e))
            continue
        for f, why in out:
            say("   left out:", os.path.join(path, f), "-", why)
            facts["left_out"].append("%s (%s)" % (f, why))
        left_out += len(out)
        if unreadable:
            problems.append("worktree %s, some files could not be read: %s" % (path, unreadable))
        key, mark = url + "|" + path, head + ":" + tree
        old = seen.get(key, {})
        if sha and old.get("mark") == mark and there.get(old.get("ref")) == old.get("sha"):
            want[old["ref"]] = old["sha"]  # unchanged since an earlier run, so that snapshot still counts
        elif sha:
            branch = t.get("branch", "detached").replace("refs/heads/", "")
            tail = os.path.basename(path.rstrip("/\\")) + "-" + hashlib.sha256(path.encode("utf8", "replace")).hexdigest()[:6]
            ref = "refs/backup/open/" + ref_name(STAMP, branch + "--" + tail)
            want[ref] = sha
            snaps[ref] = (key, {"mark": mark, "ref": ref, "sha": sha})

    new = {ref: sha for ref, sha in want.items() if there.get(ref) != sha}
    known = present(repo, there.values(), ENV)
    cache, cut, gaps = {}, [], {}
    found, lfs = find_secrets(repo, set(new.values()), known, env, allow, cache)
    lfs |= set(state.get("lfs_missing", {}).get(url, []))  # their pointers may be on the target already
    lfs_here, lfs_missing, held = [], [], []
    if lfs:
        if not entry.get("lfs"):
            raise Stop('%d Git LFS files found: set "lfs": true for this repository to back them up as well' % len(lfs))
        check_lfs_server(repo)
        lfs_here, lfs_missing, more = check_lfs(repo, lfs, allow)
        found |= more
        if lfs_missing:
            problems.append("%d Git LFS files are not on this computer (git lfs fetch --all gets them)" % len(lfs_missing))
    if found:
        for ident, label in sorted(found)[:40]:
            say("   possible secret:", ident, "in", label.encode("utf8", "replace").decode("utf8"))
        # Look at every ref alone, with its whole new history. A ref with a finding gets a copy without it.
        for ref, sha in list(new.items()):
            own, oids = find_secrets(repo, {sha}, known, env, allow, cache)
            more = check_lfs(repo, oids, allow)[2] if oids else set()
            if not own and not more:
                continue
            held.append(ref)
            for group in (new, want, snaps):
                group.pop(ref, None)
            what = plain(ref)
            made = salvage(repo, sha, what, known, env, allow, cache, tmp, own | more)
            if made:
                copy, dropped = made
                clean_hits, oids = find_secrets(repo, {copy}, known, env, allow, cache)
                if clean_hits or (oids and check_lfs(repo, oids, allow)[2]):
                    made = None
            if not made:
                say("   held back:", ref)
                gaps[ref] = ["nothing of it is saved"]
                continue
            # without the date of the run, so the same copy keeps the same name
            tail = ref.split("/", 4)[-1] if ref.startswith("refs/backup/open/") else ref[len("refs/"):]
            tail = ("open/" + tail) if ref.startswith("refs/backup/open/") else tail.replace("backup/", "", 1)
            name = "refs/backup/partial/%s/%s" % (copy[:12], tail)
            want[name] = copy
            if there.get(name) != copy:
                new[name] = copy
            facts["partial"].append(what)
            say("   held back:", ref, "- saved without it as", name)
            gaps[ref] = ["saved only as " + name] + ["file not in it: " + shown(f) for f in dropped]
            for f in dropped:
                say("      not in that copy:", f)
            if ref.startswith("refs/heads/"):
                cut.append((ref, sha))
        # only ids: a commit subject can hold the secret itself
        for ref, sha in cut:
            try:  # extra information only: whatever goes wrong here, the backup goes on
                # an unchanged snapshot in `want` exists only on the target, and git stops at an id it cannot read
                span = "".join(s + "\n" for s in [sha] + ["^" + k for k in present(repo, want.values(), env) | known])
                ids = text(repo, "rev-list", "--abbrev-commit", "--stdin", data=span.encode(), env=env).split()
                if ids:
                    facts["cut"][plain(ref)] = ids
                    gaps[ref].append("commits not in the backup: " + " ".join(ids))
                    say("   commits of %s that are not in the backup: %s" % (ref, ", ".join(ids)))
            except Exception as x:
                say("   note: the commits of %s that are not in the backup could not be listed: %s" % (ref, clean(str(x))))
                gaps[ref].append("commits not in the backup: could not be listed")
        facts["held"] = list(dict.fromkeys(plain(ref) for ref in held))
        if not want:
            raise Stop("POSSIBLE SECRETS (%d), nothing pushed" % len(found))
        # The same check once more over exactly what will be pushed. It has to be clean, or nothing goes out.
        again, lfs = find_secrets(repo, set(new.values()), known, env, allow, cache) if new else (set(), set())
        if lfs:
            lfs_here, _, more = check_lfs(repo, lfs, allow)
            again |= more
        else:
            lfs_here = []
        if again:
            raise Stop("POSSIBLE SECRETS (%d), nothing pushed" % len(found))
    # a file that was missing in an earlier run has to follow its pointer, also when no ref is new
    late = []
    for oid in sorted(set(state.get("lfs_missing", {}).get(url, []))):
        here, _, more = check_lfs(repo, {oid}, allow)
        if here and not more:
            late.append(oid)
    lfs_here = list(dict.fromkeys(lfs_here + late))
    say("   %d branches, %d refs new or changed, %d of them open work" % (branches, len(new), len(snaps)))
    if dry:
        for p in problems:
            say("   problem:", p)
        if held:
            return "DRY RUN, POSSIBLE SECRETS (%d): %d refs would be held back, %d pushed" % (len(found), len(held), len(new))
        return "DRY RUN%s: %d refs would be pushed, %d files left out, %d problems" % (
            ", INCOMPLETE" if problems else "", len(new), left_out, len(problems))

    goal, specs = {}, []
    for ref, sha in new.items():
        old = there.get(ref)
        blocked = any(r.startswith(ref + "/") or ref.startswith(r + "/") for r in there)
        if old:  # a tag never moves, a branch only forward
            blocked = blocked or not ref.startswith("refs/heads/") or old not in known or git(
                repo, "merge-base", "--is-ancestor", old, sha, ok=(0, 1)).returncode == 1
        goal[ref] = "refs/backup/rewritten/%s/%s" % (sha[:12], ref[len("refs/"):]) if blocked else ref
        if there.get(goal[ref]) != sha:
            specs.append("%s:%s" % (sha, goal[ref]))  # the checked object, even if the branch has moved since
    listing = "".join("%s %s\n" % (sha, ref) for ref, sha in sorted(want.items()))
    # so that the backup alone tells what is missing, also when this computer is gone
    for ref in sorted(gaps):
        # an open snapshot has the date of the run in its name, which would make a new list on every run
        what = "open work " + ref.split("/", 4)[-1] if ref.startswith("refs/backup/open/") else ref
        listing += "# incomplete: %s\n" % shown(what) + "".join("#   %s\n" % line for line in gaps[ref])
    mark = hashlib.sha256(listing.encode("utf8", "surrogateescape")).hexdigest()
    first = not any(ref.startswith(MANIFEST) for ref in there)
    manifest = None
    if specs or first or late or state.get("manifest", {}).get(url) != mark:
        manifest = MANIFEST + STAMP
        blob = git(repo, "hash-object", "-w", "--stdin", env=env, data=listing.encode("utf8", "surrogateescape"))
        manifest_sha = blob.stdout.decode().strip()
    if manifest:
        check_private(repo, url)  # the scan can take long, so ask again right before the push
        # Git LFS accepts a folder as target only in this form, also in its own pre-push hook
        place = pathlib.Path(url).as_uri() if entry.get("lfs") and os.path.isabs(url) else url
        for i in range(0, len(lfs_here), BATCH):
            git(repo, "lfs", "push", "--object-id", place, *lfs_here[i:i + BATCH])
        problems += push(repo, place, [manifest_sha + ":" + manifest], env)  # first, it marks the target as ours
        problems += push(repo, place, specs, env)
        there = remote_refs(repo, url)
    missing = [ref for ref, sha in want.items() if there.get(goal.get(ref, ref)) != sha]
    if manifest and there.get(manifest) != manifest_sha:
        missing.append(manifest)
    elif manifest:
        state.setdefault("manifest", {})[url] = mark
    state.setdefault("lfs_missing", {})[url] = lfs_missing
    for ref, (key, record) in snaps.items():
        if ref not in missing:
            seen[key] = record
    for p in problems:
        say("   problem:", p)
    saved = [ref for ref in want if ref not in missing]
    facts.update(done=True, branches=sum(ref.startswith("refs/heads/") for ref in saved),
                 open=sum(ref.startswith("refs/backup/open/") or "/open/" in ref for ref in saved),
                 shas=[want[ref] for ref in saved], url=url, repo=repo,
                 missing=list(dict.fromkeys(plain(ref) for ref in missing)), problems=problems)
    if held:
        return "POSSIBLE SECRETS (%d): %d refs held back, %d other refs confirmed on the target, %d problems" % (
            len(found), len(held), len(want) - len([m for m in missing if m in want]), len(missing) + len(problems))
    if missing or problems:
        return "INCOMPLETE: %d refs missing on the target, %d problems (see log)" % (len(missing), len(problems))
    return "OK: %d refs confirmed on the target, %d pushed now%s" % (
        len(want), len(specs), ", %d files left out (see log)" % left_out if left_out else "")


# --- Notification and report ----------------------------------------------------------------------------------------

def plain(ref):
    """A ref in words, without the date, so that the same open point reads the same on the next day."""
    parts = ref.split("/", 4)
    if ref.startswith("refs/backup/open/"):
        return "uncommitted changes on " + parts[-1].rsplit("-", 1)[0].replace("--", " in ")
    if ref.startswith("refs/backup/partial/"):
        return "the copy of " + ref.split("/", 4)[-1]
    if ref.startswith("refs/backup/"):
        return {"stash": "a stash", "detached": "a commit on no branch"}.get(parts[2], "the list of branches")
    kind = {"heads": "branch", "tags": "tag"}.get(parts[1], "note")
    return kind + " " + ref.split("/", 2)[2]


def open_points(name, result, facts, ok_at):
    """What the user should know about one repository: (what, why, next step), in plain words."""
    ask = 'Tell your agent: "Safe House: look at %s"' % name
    def gone(what):
        ids = facts["cut"].get(what)
        return "" if not ids else " Commits not in the backup: %s%s." % (
            ", ".join(ids[:20]), " and %d more" % (len(ids) - 20) if len(ids) > 20 else "")

    points = [(w, "It may contain a password or key. " + (
        "Its other files are saved, only that part stays on this computer." + gone(w) if w in facts["partial"]
        else "It stays on this computer."), ask + ". It shows you the place, and you decide.") for w in facts["held"]]
    points += [(w, "It did not arrive in the backup.", ask + ".") for w in facts["missing"]]
    if facts["problems"]:
        points.append(("some files", "They could not be read or sent. The log names them.", ask + "."))
    if facts.get("proof_failed"):
        points.append(("restore test", "The backup did not come back complete: " + facts["proof_failed"], ask + "."))
    if points or result.startswith("OK"):
        return points
    if "PUBLIC" in result:
        return [("everything", "Strangers could read the backup repository, so nothing was sent.",
                 "Make the backup repository private.")]
    if "SECRETS" in result:
        return [("everything", "Something may contain a password or key, so nothing was sent.", ask + ".")]
    if result.startswith("FAILED"):
        if ok_at and NOW - datetime.datetime.fromisoformat(ok_at) < datetime.timedelta(hours=STALE_HOURS):
            return []  # a day without internet is no news, the next run catches up
        return [("everything", "The backup could not finish. Often it is the internet connection or the sign-in.",
                 "Check the connection. If it stays like this: " + ask + ".")]
    return [("everything", "The backup stopped: " + result.partition(": ")[2], ask + ".")]


def count(n, one, many=None):
    return "%d %s" % (n, one if n == 1 else many or one + "s")


def news(told, points, unsure, today):
    """Compare with what the user already knows. Returns (kind or None, new state).
    unsure: repositories that could not be looked at, so their old points are neither fixed nor new."""
    now = {"%s|%s" % (name, what) for name, what, _, _ in points}
    first, old = not told, set(told.get("points", []))
    known = now | {p for p in old if p.partition("|")[0] in unsure}
    kind = None
    if first:
        kind = "first"
    elif now - old:
        kind = "new"
    elif old - known:
        kind = "fixed"
    elif known and (today - datetime.date.fromisoformat(told["on"])).days >= REMIND_DAYS:
        kind = "still"
    return kind, {"points": sorted(known), "on": today.isoformat() if kind else told["on"]}


def words(kind, points, saved, waiting=()):
    """Title and two short lines. First what is safe, then what is open. No paths, no values."""
    safe = "Safe: %s, %s%s." % (count(saved["projects"], "project"), count(saved["branches"], "branch", "branches"),
                               " and your uncommitted changes" if saved["open"] else "")
    if not saved["projects"]:
        safe = "Nothing was saved in this run. Older backups stay as they are."
    if waiting and not points:
        return ("One thing sorted" if kind == "fixed" else "Not every project was saved this time"), safe, (
            "Not in this run: %s. Click to see why." % ", ".join(waiting)[:80])
    if not points:
        return ("All sorted, everything is backed up" if kind == "fixed" else "Your work is backed up"), safe, ""
    title = {"fixed": "One thing sorted, %s still open" % count(len(points), "point"),
             "still": "A small reminder about your backup"}.get(
        kind, "Your backup needs a quick look")
    if kind in ("new", "first") and saved["projects"]:
        title = "Backed up, with %s to look at" % count(len(points), "point")
    name, what = points[0][:2]
    line = "Not yet: %s%s" % (name if what == "everything" else "%s, %s" % (name, what),
                              " and %d more" % (len(points) - 1) if len(points) > 1 else "")
    return title, safe, line[:110] + ". Click to see what to do."


CSS = """body{background:#17181c;color:#e8e6e1;font:17px/1.55 system-ui,sans-serif;max-width:44rem;margin:3rem auto;padding:0 1.5rem}
h1{font-size:1.7rem;line-height:1.25;margin-bottom:.3rem}h2{font-size:1.1rem;margin:2.2rem 0 .7rem}p{margin:.3rem 0}.quiet{color:#a5a39c}
article{background:#212329;border-radius:10px;padding:1rem 1.2rem;margin:.8rem 0;overflow-wrap:anywhere}ul{padding-left:1.2rem}"""


def write_report(path, title, points, rows, left_out, waiting=()):
    """One page that a click on the notification opens."""
    e = lambda t: html.escape(clean(str(t)))
    out = ["<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width'>",
           "<title>Safe House</title><style>%s</style><h1>%s</h1>" % (CSS, e(title)),
           "<p class=quiet>Run of %s</p>" % NOW.strftime("%Y-%m-%d %H:%M")]
    if points:
        out.append("<h2>What needs you</h2>")
        out += ["<article><b>%s: %s</b><p>%s</p><p>%s</p></article>" % tuple(map(e, p)) for p in points]
    out.append("<h2>What is safe</h2><ul>%s</ul>" % "".join("<li>%s</li>" % e(r) for r in rows or ["Nothing in this run."]))
    if waiting:
        out.append("<h2>Not in this run</h2><ul>%s</ul>" % "".join("<li>%s</li>" % e(w) for w in waiting))
    if left_out:
        out.append("<h2>Left out on purpose</h2><ul>%s</ul>" % "".join("<li>%s</li>" % e(f) for f in left_out[:50]))
        if len(left_out) > 50:
            out.append("<p>And %d more, see the log.</p>" % (len(left_out) - 50))
    out.append("<p class=quiet>Files that .gitignore excludes are never backed up. Details of every run lie in the "
               "log folder next to this page.</p></html>")
    with open(path + ".new", "w", encoding="utf-8", errors="replace") as f:
        f.write("\n".join(out))
    os.replace(path + ".new", path)


# Windows PowerShell brings an app ID that may show notifications, so nothing has to be installed or registered.
WINDOWS_APP = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
WINDOWS_TOAST = """$ErrorActionPreference='Stop'
$null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
$null = [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]
$x = New-Object Windows.Data.Xml.Dom.XmlDocument; $x.LoadXml($env:SAFE_HOUSE_XML)
$n = New-Object Windows.UI.Notifications.ToastNotification $x; $n.Tag = 'safe-house'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($env:SAFE_HOUSE_APP).Show($n)
Start-Sleep -Milliseconds 700"""


def notify(title, lines, report):
    """One quiet system notification. A new one replaces the old one. The text never becomes part of a script."""
    if os.environ.get("SAFE_HOUSE_NOTIFY_FILE"):  # tests
        with open(os.environ["SAFE_HOUSE_NOTIFY_FILE"], "a", encoding="utf-8") as f:
            f.write(json.dumps([title, *lines]) + "\n")
        return
    env = dict(os.environ)
    if os.name == "nt":
        texts = "".join("<text>%s</text>" % html.escape(t) for t in [title, *lines])
        env.update(SAFE_HOUSE_APP=WINDOWS_APP, SAFE_HOUSE_XML=(
            '<toast activationType="protocol" launch="%s"><visual><binding template="ToastGeneric">%s'
            '<text placement="attribution">Safe House</text></binding></visual><audio silent="true"/></toast>')
            % (html.escape(pathlib.Path(report).as_uri()), texts))
        command = [os.path.join(os.environ["SystemRoot"], "System32", "WindowsPowerShell", "v1.0",
                                "powershell.exe"), "-NoProfile", "-NonInteractive", "-Command", WINDOWS_TOAST]
    elif sys.platform == "darwin":
        command = ["osascript", "-e", "on run a", "-e", "display notification (item 2 of a) with title (item 1 of a)",
                   "-e", "end run", title, "\n".join(lines)]
    else:
        command = ["notify-send", "--app-name=Safe House", "--", title, "\n".join(lines)]
    r = subprocess.run(command, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=40, **HIDDEN)
    if r.returncode:
        raise RuntimeError(r.stderr.decode("utf8", "replace").strip()[:300] or "exit code %d" % r.returncode)


def tell(home, cfg, state, runs, show):
    """Write the report, and show a notification when there is something new. runs: name -> (result, facts)."""
    points, rows, left_out, unsure, waiting = [], [], [], set(), {}
    saved = {"projects": 0, "branches": 0, "open": 0}
    for e in projects(cfg, state):
        if e.get("off"):
            continue
        name = e["name"]
        if name not in runs:  # --only
            unsure.add(name)
            waiting[name] = "%s: this run was only for another project." % name
            continue
        result, facts = runs[name]
        ok_at = state["repos"].get(name, {}).get("ok_at")
        mine = [(name, *p) for p in open_points(name, result, facts, ok_at)]
        points += mine
        if not mine and not facts["done"]:  # failed soon after a good run
            waiting[name] = "%s: the backup could not finish. The last good one is from %s, the next run tries again." % (
                name, ok_at.replace("T", " ")[:16])
        left_out += ["%s: %s" % (name, f) for f in facts["left_out"]]
        if facts["done"]:
            saved["projects"] += 1
            saved["branches"] += facts["branches"]
            saved["open"] += facts["open"]
            last = state["repos"].get(name, {})
            proof = last.get("proof", "")
            tested = ", restore tested on " + last.get("proved_at", "")[:10] if proof.startswith("OK") else ""
            if proof.startswith("SKIPPED: "):
                tested = ", restore test skipped: " + proof[len("SKIPPED: "):]
            rows.append("%s: %s%s%s%s" % (name, count(facts["branches"], "branch", "branches"),
                                          " and the uncommitted changes" if facts["open"] else "",
                                          ", added by itself" if facts.get("auto") else "",
                                          tested))
        else:
            unsure.add(name)
    points += [(os.path.basename(p), "everything", "This repository is not in the backup yet.",
                'Tell your agent: "Safe House: add this repository", or that it should stay out.') for p in not_covered(cfg)]
    points += [(os.path.basename(link), "everything", link_note(number),
                'Tell your agent: "Safe House: add the projects behind this link", or that they should stay out.')
               for link, number in linked_away(cfg)]
    kind, told = news(state.get("told", {}), points, unsure, NOW.date())
    title, *lines = words(kind or ("still" if points else "first"), points, saved, waiting)
    report = os.path.join(home, "report.html")
    write_report(report, title, points, rows, left_out, waiting.values())
    if not show:
        return
    seen = state.get("taken_in", [])
    taken = [n for n, (_, f) in runs.items() if f.get("auto") and f["done"] and n not in seen]
    if taken:
        said = "Taken in by itself: %s." % ", ".join(taken)[:80]
        if not kind:
            title, lines = "New in your backup", [lines[0], said]
        elif lines[1]:
            lines = [said + " " + lines[0], lines[1]]
        else:
            lines = [lines[0], said]
    if kind or taken:
        notify(title, [line for line in lines if line], report)
        say("Notification sent:", title)
    state["told"] = told
    state["taken_in"] = seen + taken


# --- Run ------------------------------------------------------------------------------------------------------------

def linked(entry):
    """A symbolic link or a junction. Other reparse points, such as OneDrive folders, are ordinary folders."""
    tag = getattr(entry.stat(follow_symlinks=False), "st_reparse_tag", 0)
    return entry.is_symlink() or tag == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", -1)


def found_below(folder, depth=1, links=None):
    """Git repositories up to DEPTH levels below `folder`. Nothing is searched inside a repository, in node_modules or in
    a hidden folder, and no link is followed (links to folders are collected in `links`). A linked worktree belongs to
    a repository that is listed itself."""
    try:
        with os.scandir(folder) as scan:
            entries = sorted(scan, key=lambda e: e.name)
    except OSError:
        if depth == 1:
            raise
        return []
    result = []
    for e in entries:
        try:
            if e.name == "node_modules" or e.name.startswith("."):
                continue
            if getattr(e.stat(follow_symlinks=False), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_HIDDEN:
                continue
            if linked(e):
                if links is not None and e.is_dir():
                    links.append((depth, e.path))
                continue
            if not e.is_dir(follow_symlinks=False):
                continue
            mark = os.path.join(e.path, ".git")
            if os.path.isfile(mark):
                with open(mark, encoding="utf8", errors="replace") as f:
                    if "/worktrees/" in f.read().replace("\\", "/"):
                        continue
        except OSError:
            continue
        if os.path.exists(mark):
            result.append((depth, e.path))
        elif depth < DEPTH:
            result += found_below(e.path, depth + 1, links)
    return result


def uncovered(cfg):
    """Repositories in the configured roots that no entry names, the less deep ones first."""
    known = {os.path.normcase(os.path.realpath(os.path.expanduser(e["path"]))) for e in cfg["repos"]}
    result = []
    for root in cfg.get("roots", []):
        root = os.path.expanduser(root)
        if not os.path.isdir(root):
            result.append(root + " (this folder in roots does not exist)")
            continue
        for _, path in sorted(found_below(root), key=lambda f: f[0]):
            real = os.path.normcase(os.path.realpath(path))
            if real not in known:
                known.add(real)  # roots may lie inside each other
                result.append(path)
    return result


def linked_away(cfg):
    """(link, number of git repositories behind it that no run backs up) for every link to a folder in "roots"."""
    place = lambda p: os.path.normcase(os.path.realpath(p))
    known = {place(os.path.expanduser(e["path"])) for e in cfg["repos"]}
    links = []
    for root in cfg.get("roots", []):
        root = os.path.expanduser(root)
        if os.path.isdir(root):
            known.update(place(path) for _, path in found_below(root, links=links))
    result = []
    for depth, link in dict((path, (depth, path)) for depth, path in links).values():
        if os.path.exists(os.path.join(link, ".git")):
            behind = [link]
        else:
            behind = [path for _, path in found_below(link, depth + 1)] if depth < DEPTH else []
        missing = {place(path) for path in behind} - known
        if missing:
            result.append((link, len(missing)))
    return result

def link_note(number):
    return "A link to a folder, which is not followed, so %s behind it %s not backed up." % (
        count(number, "git project"), "is" if number == 1 else "are")

def empty(path):
    try:
        return os.listdir(path) == [".git"] and not text(path, "for-each-ref", "--count=1")
    except (OSError, RuntimeError):
        return False


def auto_pattern(cfg):
    """(target pattern for new projects or None, True if no "auto_add" says so). Without that key, new projects get a
    bare repository next to the others when every target is a folder and all of them share one parent folder.
    "auto_add": false switches it off. A repository on an online host is only created with a pattern."""
    if "auto_add" in cfg:
        return cfg["auto_add"] or None, False
    targets = [e["target"] for e in cfg["repos"]]
    if not targets or not all(os.path.isabs(t) for t in targets):
        return None, False
    parents = [os.path.dirname(os.path.normpath(t)) for t in targets]
    if len({os.path.normcase(p) for p in parents}) != 1:
        return None, False
    return os.path.join(parents[0], "{name}.git"), True


def free(url, path):
    """True if the project in `path` may use this folder: nothing is there, it was made for this project, or it is an
    empty bare repository. Anything else stays as it is."""
    if not os.path.lexists(url):
        return True
    own = os.path.join(url, "config")
    if not os.path.isfile(own) or not os.path.isfile(os.path.join(url, "HEAD")):
        return False
    owner = text(url, "config", "--file", own, "--get", OWNER, ok=None)
    if owner:
        return os.path.normcase(owner) == os.path.normcase(os.path.realpath(path))
    return (text(url, "rev-parse", "--is-bare-repository", ok=None) == "true"
            and not text(url, "for-each-ref", "--count=1", ok=None))


def projects(cfg, state):
    """The configured repositories and every new one in roots that the pattern for new projects covers. A project keeps
    the name, and with it the target, that it got first."""
    entries = list(cfg["repos"])
    pattern, implicit = auto_pattern(cfg)
    if not pattern:
        return entries
    given = state.get("names", {})
    taken = {e["name"].lower() for e in entries}
    reserved = taken | {n.lower() for n in given.values()}
    targets = [e["target"] for e in entries]

    def target(name):
        return os.path.expanduser(pattern.replace("{name}", name))

    for path in uncovered(cfg):
        if not os.path.isdir(path) or empty(path):
            continue
        name = given.get(os.path.normcase(os.path.realpath(path)))
        if not name or name.lower() in taken:
            base = re.sub(r"[^A-Za-z0-9_.-]+", "-", os.path.basename(path)).strip(".-") or "project"
            code = base + "-" + hashlib.sha256(path.encode("utf8", "replace")).hexdigest()[:6]
            for name in [base, code] + ["%s-%d" % (code, i) for i in range(2, 10)]:
                url = target(name)
                if (name.lower() not in reserved and not any(same_place(url, t) for t in targets)
                        and (not os.path.isabs(url) or free(url, path))):
                    break
        taken.add(name.lower())
        reserved.add(name.lower())
        targets.append(target(name))
        entries.append({"name": name, "path": path, "target": target(name), "auto": True, "implicit": implicit})
    return entries


def not_covered(cfg):
    """What no run backs up: where new projects are taken in, only a folder in roots that is gone."""
    taken_in = auto_pattern(cfg)[0]
    return [p for p in uncovered(cfg) if not (taken_in and os.path.isdir(p))]


def status(cfg, state):
    good = True
    for e in projects(cfg, state):
        if e.get("off"):
            continue
        last = state.get("repos", {}).get(e["name"], {})
        ok = last.get("ok_at")
        age = (NOW - datetime.datetime.fromisoformat(ok)).total_seconds() / 3600 if ok else None
        fine = last.get("result", "").startswith("OK") and age is not None and age < STALE_HOURS
        good = good and fine
        say("%s  %s: last good run %s. Last run %s: %s" % (
            "ok  " if fine else "LOOK", e["name"], "%.0f hours ago" % age if ok else "never",
            last.get("at", "never"), last.get("result", "no run yet")))
        if last.get("proof"):
            say("      restore test %s%s" % (last.get("proved_at", "")[:10] + ": " if last.get("proved_at") else "",
                                             last["proof"]))
            good = good and not last["proof"].startswith("FAILED")
    for path in not_covered(cfg):
        good = False
        say("LOOK  not backed up, not in the config:", path)
    for link, number in linked_away(cfg):
        good = False
        say("LOOK  %s: %s" % (link, link_note(number)))
    return 0 if good else 1


def restore_test(cfg, state, runs):
    """At most one real test a day, of the repository tested longest ago, so the cost stays the same however many there
    are. A repository that is too large is recorded as skipped, and the next one gets its turn."""
    today = NOW.date().isoformat()
    limit = cfg.get("restore_test_max_mb", 500)
    ready = [n for n, (_, f) in runs.items() if f["done"] and f.get("shas")]
    failed = {n for n in ready if state["repos"][n].get("proof", "").startswith("FAILED: ")}
    for name in failed:  # stays on the report until a later test passes
        runs[name][1]["proof_failed"] = state["repos"][name]["proof"][len("FAILED: "):]
    for name in sorted(ready, key=lambda n: (n not in failed, state["repos"][n].get("proved_at", ""), n)):
        facts, last = runs[name][1], state["repos"][name]
        tmp = None
        try:
            # the size of the source says how much the test downloads, in KiB from git
            sizes = dict(line.split(": ") for line in text(facts["repo"], "count-objects", "-v").splitlines())
            size = (int(sizes.get("size", 0)) + int(sizes.get("size-pack", 0))) >> 10
            if facts["lfs"]:
                store = re.search(r"(?m)^LocalMediaDir=(.+)$", text(facts["repo"], "lfs", "env"))
                if store:
                    size += sum(os.path.getsize(os.path.join(p, f))
                                for p, _, files in os.walk(store.group(1).strip()) for f in files) >> 20
            if size > limit:
                note = "larger than restore_test_max_mb (%d MB, limit %d MB)" % (size, limit)
                say("Restore test of %s skipped: %s" % (name, note))
                if name not in failed:  # a failure is not forgotten because the repository has grown
                    last.pop("proved_at", None)
                    last["proof"] = "SKIPPED: " + note
                continue
            if state.get("proof_day") == today:
                continue
            tmp = tempfile.mkdtemp(prefix=APP + "-tmp-")
            begun = datetime.datetime.now()
            passed, note = prove(facts["url"], facts["shas"], tmp, facts["lfs"])
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as x:
            passed, note = None, clean(str(x))[-300:]
        finally:
            if tmp:
                remove_temp(tmp)
        if passed is None:
            say("Restore test of %s not possible: %s" % (name, note))
            continue
        say("Restore test of %s %s in %.0f s: %s" % (name, "passed" if passed else "FAILED",
                                                  (datetime.datetime.now() - begun).total_seconds(), note))
        state["proof_day"] = today
        last.update(proved_at=NOW.isoformat(timespec="seconds"), proof=("OK: " if passed else "FAILED: ") + note)
        if passed:
            facts.pop("proof_failed", None)
        else:
            facts["proof_failed"] = note
    return not any(f.get("proof_failed") for _, f in runs.values())


def remove_temp(folder):
    """git marks its objects read-only, and Windows does not delete such files."""
    for path, _, files in os.walk(folder):
        for f in files:
            try:
                os.chmod(os.path.join(path, f), 0o600)
            except OSError:
                pass
    shutil.rmtree(folder, ignore_errors=True)
    if os.path.exists(folder):
        say("   note: temporary copies of open work could not be removed:", folder)


def remove_old_temp():
    """A run that was killed leaves its folder behind, with copies of open work in it."""
    base = tempfile.gettempdir()
    for name in os.listdir(base):
        path = os.path.join(base, name)
        if re.match(re.escape(APP) + r"-tmp-\w+$", name) and os.path.isdir(path):
            if NOW.timestamp() - os.path.getmtime(path) > 24 * 3600:
                remove_temp(path)


def lock(folder):
    """One run at a time. The system frees the lock when the process ends, also after a crash."""
    f = open(os.path.join(folder, "run.lock"), "a+")
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return None
    return f


def main():
    global LOGFILE
    ap = argparse.ArgumentParser(description="Back up branches and open work to private repositories.")
    ap.add_argument("--config", default=os.path.join(os.path.expanduser("~"), "." + APP, "config.json"))
    ap.add_argument("--only")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--notify", action="store_true")
    a = ap.parse_args()
    home = os.path.dirname(os.path.abspath(a.config))
    state_file = os.path.join(home, "state.json")
    if not a.status and os.path.isdir(home):  # opened first, a run without a window has no other place for errors
        os.makedirs(os.path.join(home, "log"), exist_ok=True)
        LOGFILE = open(os.path.join(home, "log", STAMP + ".log"), "a", encoding="utf-8", errors="replace")
    try:
        with open(state_file, encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {}
    try:
        with open(a.config, encoding="utf-8-sig") as f:
            cfg = json.load(f)
        listed = [e["name"] for e in cfg["repos"]]
        targets = [e["target"] for e in cfg["repos"]]
        if [e for e in cfg["repos"] if not e["path"]] or len(set(listed)) != len(listed):
            raise ValueError("every repository needs a path and a name of its own")
        if any(same_place(a, b) for i, a in enumerate(targets) for b in targets[:i]):
            raise ValueError("every repository needs a target of its own")
        if a.only and a.only not in [e["name"] for e in projects(cfg, state)]:
            raise ValueError("no repository is named " + a.only)
    except (OSError, ValueError, KeyError, TypeError, Stop) as e:
        say("Config %s cannot be used: %s %s" % (a.config, type(e).__name__, e))
        if a.notify:
            try:
                report = os.path.join(home, "report.html")
                step = 'Tell your agent: "Safe House: the config cannot be read"'
                title = "Your backup could not start"
                write_report(report, title, [("Safe House", "the config", "It cannot be read, so nothing was saved.", step)],
                             [], [])
                notify(title, ["Older backups stay as they are.", "Click to see what to do."], report)
            except Exception as x:
                say("The notification could not be shown:", clean(str(x)))
        return 2
    if a.status:
        return status(cfg, state)
    held = lock(home)
    if not held:
        say("Another backup is running, nothing done.")
        return 2
    remove_old_temp()
    good, runs = True, {}

    def save():
        with open(state_file + ".new", "w", encoding="utf-8") as f:
            json.dump(state, f, indent=1)
        os.replace(state_file + ".new", state_file)

    entries = projects(cfg, state)
    for e in entries:
        if e.get("off") or (a.only and e["name"] != a.only):
            continue
        say("==", e["name"])
        if e.get("auto"):
            say("   new project in", e["path"])
        tmp = tempfile.mkdtemp(prefix=APP + "-tmp-")
        facts = {"done": False, "held": [], "partial": [], "cut": {}, "missing": [], "problems": [], "left_out": [],
                 "branches": 0, "open": 0, "lfs": bool(e.get("lfs"))}
        try:
            result = back_up(e, cfg, state, a.dry_run, tmp, facts)
        except Stop as x:
            result = "STOPPED: %s" % x
        except Exception as x:  # one repository may fail, the others are still backed up
            result = "FAILED: %s" % clean(str(x))[-600:]
        finally:
            remove_temp(tmp)
        say("   ->", result)
        good = good and result.startswith(("OK", "DRY RUN:"))
        runs[e["name"]] = result, facts
        if not a.dry_run:
            last = state.setdefault("repos", {}).setdefault(e["name"], {})
            last.update(at=NOW.isoformat(timespec="seconds"), result=result)
            if result.startswith("OK"):
                last["ok_at"] = last["at"]
            save()
    for path in not_covered(cfg):
        say("Not in the config, so not backed up:", path)
    for link, number in linked_away(cfg):
        say("Not backed up: %s - %s" % (link, link_note(number)))
    if not a.dry_run and cfg.get("restore_test", True):
        good = restore_test(cfg, state, runs) and good
        save()
    if not a.dry_run:
        try:
            tell(home, cfg, state, runs, a.notify)
            save()
        except Exception as x:  # the backup is done, a missing notification never changes its result
            say("The notification could not be shown:", clean(str(x)))
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
