#!/usr/bin/env python3
"""lost-and-found: keep the user's own chat messages and search them.

`collect` copies the user's own typed messages out of the Claude Code session
logs into a store that only grows (until the user runs `forget`). Everything
else works on that store, without any model:

  collect    add new messages from the session logs to the store
  search     find messages containing all given words (substring, any case)
  get        print one whole message by its id
  questions  list question-like messages of a period (default: last 7 days)
  ideas      list messages that say "remember / later / idea / write down"
             (default: last 30 days); candidates only, a model judges them
  forget     remove messages by id, session or project and never collect them again
  stats      size of the store and the period it covers
  selftest   check the collect rules on a built-in sample

Only the standard library is used. The store is one JSON line per message in
messages.jsonl, plus files.json (which logs were already read) and
excluded.txt (what `forget` removed).
"""
import argparse, datetime, glob, json, os, re, sys, time

CONFIG = os.path.join(os.path.expanduser('~'), '.claude')
DEFAULT_STORE = os.environ.get('LOSTFOUND_DIR') or os.path.join(CONFIG, 'lost-and-found')
DEFAULT_LOGS = os.environ.get('LOSTFOUND_LOGS') or os.path.join(CONFIG, 'projects')

# a message starting like this is a system or tool message, not typed text
SKIP_START = ('<', 'Stop hook', 'Base directory for this skill', 'Caveat:', '[Request interrupted',
              'Background (from', 'This session is being continued')
# the app puts reminder blocks in front of what the user typed; they are cut off first, the typed text stays
LEADING_REMINDERS = re.compile(r'\A\s*(?:<system-reminder>.*?</system-reminder>\s*)+', re.S)
IDEA_WORDS = re.compile(r"\b(merk\w*|sp[äa]ter|ideen?|idea|aufschreib\w*|notier\w*|festhalt\w*|nicht vergessen|"
                        r"remember|later|write (it )?down|note (it )?down|don.?t forget|todo)\b", re.I)
# obvious secrets are replaced before anything is stored; this is a safety net, not a guarantee
PRIVATE_BLOCK = re.compile(r"-----BEGIN ([A-Z0-9 -]*PRIVATE KEY)-----.*?(?:-----END \1-----|\Z)", re.S | re.I)
SECRETS = re.compile(r"(sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}|"
                     r"xox[abprs]-[A-Za-z0-9-]{10,}|AIza[0-9A-Za-z_-]{30,}|eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{10,}|"
                     r"(?i:bearer)\s+[A-Za-z0-9._~+/-]{20,}|"
                     r"(?i:(?:password|passwort|passwd|secret|api[_-]?key|token)\s*[:=]\s*)\S{6,})")


def paths(store):
    return (os.path.join(store, 'messages.jsonl'), os.path.join(store, 'files.json'), os.path.join(store, 'excluded.txt'))


def load(store):
    p = paths(store)[0]
    out = []
    if os.path.exists(p):
        with open(p, encoding='utf-8', errors='replace') as fh:
            for line in fh:
                try:
                    m = json.loads(line)
                except ValueError:
                    continue
                if isinstance(m, dict) and all(isinstance(m.get(k), str) for k in ('id', 'ts', 'session', 'text')):
                    m.setdefault('project', '')
                    m.setdefault('cwd', '')
                    out.append(m)
    return out


def read_json(p, default):
    try:
        with open(p, encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def private_dir(store):
    os.makedirs(store, exist_ok=True)
    try:
        os.chmod(store, 0o700)  # no effect on Windows, which uses folder permissions
    except OSError:
        pass


class Lock:
    """One writer at a time: a lock file created exclusively, stale after 10 minutes."""
    def __init__(self, store):
        self.p = os.path.join(store, '.lock')

    def __enter__(self):
        for _ in range(60):
            try:
                os.close(os.open(self.p, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                return self
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(self.p) > 600:
                        os.remove(self.p)
                        continue
                except OSError:
                    pass
                time.sleep(1)
        sys.exit('another collect or forget is running (lock file ' + self.p + '); try again in a minute')

    def __exit__(self, *x):
        try:
            os.remove(self.p)
        except OSError:
            pass


def user_text(e):
    msg = e.get('message')
    c = msg.get('content') if isinstance(msg, dict) else None
    if isinstance(c, list):
        c = '\n'.join(b.get('text', '') for b in c if isinstance(b, dict) and b.get('type') == 'text' and isinstance(b.get('text'), str))
    return c.strip() if isinstance(c, str) else ''


def typed_text(e):
    """The text the user typed: leading app reminder blocks removed. Empty if nothing typed is left."""
    return LEADING_REMINDERS.sub('', user_text(e)).strip()


def excluded_sets(p):
    ids, sessions, projects = set(), set(), set()
    if os.path.exists(p):
        for line in open(p, encoding='utf-8'):
            k, _, v = line.strip().partition(':')
            {'id': ids, 'session': sessions, 'project': projects}.get(k, set()).add(v)
    return ids, sessions, projects


def cmd_collect(a):
    private_dir(a.store)
    mp, fp, xp = paths(a.store)
    with Lock(a.store):
        seen = {m['id'] for m in load(a.store)}
        state = read_json(fp, {})
        files_state = state.get('files', {}) if isinstance(state, dict) else {}
        x_ids, x_sessions, x_projects = excluded_sets(xp)
        files = sorted(glob.glob(os.path.join(a.logs, '*', '*.jsonl')))
        n = dict(read=0, unchanged=0, failed=0, user_records=0, added=0, dup=0, filtered=0, long=0, malformed=0, secrets=0)
        batch = []
        for f in files:
            try:
                st = os.stat(f)
            except OSError:
                n['failed'] += 1
                continue
            sig = [int(st.st_mtime), st.st_size]
            if files_state.get(f) == sig and not a.rescan:
                n['unchanged'] += 1
                continue
            proj = os.path.basename(os.path.dirname(f))
            if proj in x_projects:
                continue
            try:
                fh = open(f, encoding='utf-8', errors='replace')
            except OSError:
                n['failed'] += 1
                continue
            with fh:
                n['read'] += 1
                for line in fh:
                    if '"user"' not in line:
                        continue
                    try:
                        e = json.loads(line)
                    except ValueError:
                        n['malformed'] += 1
                        continue
                    if not isinstance(e, dict) or e.get('type') != 'user' or e.get('isMeta') or e.get('isSidechain'):
                        continue
                    n['user_records'] += 1
                    uid, ts = e.get('uuid'), e.get('timestamp')
                    if not isinstance(uid, str) or not isinstance(ts, str):
                        n['malformed'] += 1
                        continue
                    if uid in seen or uid in x_ids:
                        n['dup'] += 1
                        continue
                    t = typed_text(e)
                    if not t or t.startswith(SKIP_START):
                        n['filtered'] += 1
                        continue
                    if len(t) > a.max_chars:  # orders and handovers, not quick thoughts
                        n['long'] += 1
                        continue
                    sid = e.get('sessionId') if isinstance(e.get('sessionId'), str) else os.path.basename(f)[:-6]
                    if sid in x_sessions:
                        continue
                    t, blocks = PRIVATE_BLOCK.subn('[REDACTED]', t)
                    t, k = SECRETS.subn('[REDACTED]', t)
                    n['secrets'] += k + blocks
                    seen.add(uid)
                    cwd = e.get('cwd') if isinstance(e.get('cwd'), str) else ''
                    batch.append(json.dumps({'id': uid, 'ts': ts, 'session': sid, 'project': proj, 'cwd': cwd, 'text': t}, ensure_ascii=False))
                    n['added'] += 1
            files_state[f] = sig
        if batch:
            with open(mp, 'a', encoding='utf-8') as out:
                out.write('\n'.join(batch) + '\n')  # one write, so an abort cannot leave half a batch
        state = {'files': files_state, 'last_collect': datetime.datetime.now().isoformat(timespec='seconds')}
        with open(fp + '.tmp', 'w', encoding='utf-8') as fh:
            json.dump(state, fh)
        os.replace(fp + '.tmp', fp)
        for q in (mp, fp):
            try:
                os.chmod(q, 0o600)
            except OSError:
                pass
    print(f"log files found {len(files)}: read {n['read']}, unchanged {n['unchanged']}, failed {n['failed']}; "
          f"user records {n['user_records']}: added {n['added']}, already known {n['dup']}, system or empty {n['filtered']}, "
          f"longer than {a.max_chars} chars {n['long']}, malformed {n['malformed']}; secrets masked {n['secrets']}; store {mp}")
    if not files:
        print('WARNING: no log files found under ' + a.logs + ' - wrong folder? (give --logs <projects folder> or set LOSTFOUND_LOGS)')
    elif n['user_records'] == 0 and n['read']:
        print('WARNING: log files were read but no user records matched - the log format may have changed.')


def in_range(m, a):
    d = m['ts'][:10]
    if a.since and d < a.since:
        return False
    if a.until and d > a.until:
        return False
    if a.project and a.project.lower() not in (m['project'] + ' ' + m['cwd']).lower():
        return False
    return True


def check_date(s):
    if s:
        try:
            datetime.date.fromisoformat(s)
        except ValueError:
            sys.exit(f'date must look like 2026-12-07, got: {s}')
    return s


def snippet(text, words, width=300):
    t = ' '.join(text.split())
    if len(t) <= width:
        return t
    i = min([p for p in (t.lower().find(w) for w in words) if p >= 0] or [0])
    s = max(0, i - width // 3)
    return ('...' if s else '') + t[s:s + width] + ('...' if s + width < len(t) else '')


def show(m, words=()):
    print(f"{m['ts'][:10]}  id {m['id']}  session {m['session']}  {m['cwd'] or m['project']}\n    {snippet(m['text'], words)}")


def cmd_search(a):
    check_date(a.since); check_date(a.until)
    words = [w.lower() for w in a.words]
    hits = [m for m in load(a.store) if in_range(m, a) and all(w in m['text'].lower() for w in words)]
    hits.sort(key=lambda m: m['ts'], reverse=True)
    for m in hits[a.offset:a.offset + a.limit]:
        show(m, words)
    shown = len(hits[a.offset:a.offset + a.limit])
    print(f'\n{len(hits)} hits, showing {shown} (newest first, from {a.offset})' +
          (f'; more with --offset {a.offset + a.limit}' if a.offset + a.limit < len(hits) else '') +
          ('. Whole message: get <id>. Reopen the session: claude --resume <session id>' if hits else ''))


def cmd_get(a):
    for m in load(a.store):
        if m['id'] == a.id or m['id'].startswith(a.id):
            print(f"{m['ts']}  session {m['session']}  {m['cwd'] or m['project']}\n\n{m['text']}")
            return
    sys.exit('no message with that id')


def default_since(a, days):
    if a.since is None:
        a.since = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
        print(f'(period: since {a.since}; give --since YYYY-MM-DD or --since all for another)', file=sys.stderr)
    elif a.since == 'all':
        a.since = None


def dedupe(ms):
    """Briefs that a session hands to its helpers show up in many sessions with the same start: show one, count the rest."""
    first, count = {}, {}
    for m in ms:
        k = ' '.join(m['text'].split())[:80].lower()
        count[k] = count.get(k, 0) + 1
        first.setdefault(k, m)
    return [(m, count[k]) for k, m in first.items()]


def tag(n):
    return f'  [same start in {n} sessions]' if n > 1 else ''


def cmd_questions(a):
    default_since(a, 7)
    check_date(a.since); check_date(a.until)
    ms = [m for m in load(a.store) if in_range(m, a) and '?' in m['text'] and a.min_chars <= len(m['text']) <= a.max_chars]
    ms.sort(key=lambda m: m['ts'])
    for m in ms[:a.limit]:
        print(f"{m['id']}\t{m['ts'][:10]}\t{m['session']}\t{' '.join(m['text'].split())}")
    print(f'\n{len(ms)} question-like messages' + (f', first {a.limit} shown, narrow the period' if len(ms) > a.limit else ''), file=sys.stderr)


def cmd_ideas(a):
    default_since(a, 30)
    check_date(a.since); check_date(a.until)
    ms = [m for m in load(a.store) if in_range(m, a) and IDEA_WORDS.search(m['text'])]
    ms.sort(key=lambda m: m['ts'])
    for m in ms[:a.limit]:
        print(f"{m['id']}\t{m['ts'][:10]}\t{m['session']}\t{' '.join(m['text'].split())[:400]}")
    print(f'\n{len(ms)} idea-like messages' + (f', first {a.limit} shown, narrow the period' if len(ms) > a.limit else '') +
          '. These are candidates by keyword only, a model must judge them.', file=sys.stderr)


def cmd_forget(a):
    selectors = [v for v in (a.id, a.session, a.project) if v is not None]
    if len(selectors) != 1 or not selectors[0].strip() or len(selectors[0].splitlines()) != 1 or selectors[0] != selectors[0].strip():
        sys.exit('give exactly one nonempty --id, --session or --project')
    private_dir(a.store)
    mp, fp, xp = paths(a.store)
    with Lock(a.store):
        ms = load(a.store)
        def hit(m):
            return (a.id and m['id'] == a.id) or (a.session and m['session'] == a.session) or \
                   (a.project and a.project.lower() in (m['project'] + ' ' + m['cwd']).lower())
        gone = [m for m in ms if hit(m)]
        if a.id and len(gone) != 1:
            sys.exit('give a unique full message ID')
        keep = [m for m in ms if not hit(m)]
        with open(mp + '.tmp', 'w', encoding='utf-8') as fh:
            for m in keep:
                fh.write(json.dumps(m, ensure_ascii=False) + '\n')
        with open(xp, 'a', encoding='utf-8') as fh:  # so collect does not bring them back while the log exists
            for m in gone:
                fh.write('id:' + m['id'] + '\n')
            if a.session:
                fh.write('session:' + a.session + '\n')
            if a.project:
                for proj in {m['project'] for m in gone}:
                    fh.write('project:' + proj + '\n')
        os.replace(mp + '.tmp', mp)
    print(f'removed {len(gone)} messages, {len(keep)} left')


def cmd_stats(a):
    ms = load(a.store)
    if not ms:
        print('store is empty or missing, run collect first')
        return
    days = sorted({m['ts'][:10] for m in ms})
    last = read_json(paths(a.store)[1], {}).get('last_collect', 'unknown')
    print(f"{len(ms)} messages, {len({m['session'] for m in ms})} sessions, {days[0]} to {days[-1]} ({len(days)} days with messages), "
          f"{sum(len(m['text']) for m in ms)} characters, last collect {last}")


def cmd_selftest(a):
    import tempfile
    rem = '<system-reminder>\nLinked sessions now: x\n</system-reminder>'

    def rec(i, content):
        return json.dumps({'type': 'user', 'uuid': 'u%d' % i, 'timestamp': '2026-12-07T10:00:0%dZ' % i, 'sessionId': 's1',
                           'cwd': '/work/p', 'message': {'role': 'user', 'content': content}})
    recs = [rec(1, 'plain question?'),
            rec(2, rem + '\n\nwhy does this fail?'),
            rec(3, [{'type': 'text', 'text': rem}, {'type': 'text', 'text': rem}, {'type': 'text', 'text': 'two blocks then text'}]),
            rec(4, rem),
            rec(5, '<command-name>/x</command-name>'),
            rec(6, rem + ' This session is being continued from a previous conversation that ran out of context.'),
            rec(7, 'mid ' + rem + ' stays')]
    with tempfile.TemporaryDirectory() as d:
        logs, store = os.path.join(d, 'logs'), os.path.join(d, 'store')
        os.makedirs(os.path.join(logs, 'proj'))
        with open(os.path.join(logs, 'proj', 's1.jsonl'), 'w', encoding='utf-8') as fh:
            fh.write('\n'.join(recs) + '\n')
        b = argparse.Namespace(store=store, logs=logs, max_chars=1500, rescan=False)
        cmd_collect(b)
        got = sorted(m['text'] for m in load(store))
        want = sorted(['plain question?', 'why does this fail?', 'two blocks then text', 'mid ' + rem + ' stays'])
        assert got == want, (got, want)
        b.rescan = True
        cmd_collect(b)  # a full reread adds nothing twice
        assert len(load(store)) == len(want)
    print('selftest OK: reminder blocks stripped, compact summaries, tag-only texts and duplicates handled')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--store', default=DEFAULT_STORE, help='folder of the growing store (env LOSTFOUND_DIR)')
    sub = ap.add_subparsers(dest='cmd', required=True)

    def rng(p):
        p.add_argument('--since', help='YYYY-MM-DD, or "all"')
        p.add_argument('--until', help='YYYY-MM-DD')
        p.add_argument('--project', help='part of the project folder or working directory')

    p = sub.add_parser('collect'); p.add_argument('--logs', default=DEFAULT_LOGS)
    p.add_argument('--max-chars', type=int, default=1500); p.add_argument('--rescan', '--full', dest='rescan', action='store_true',
                   help='read every log again, also unchanged ones (known messages are still skipped by id)')
    p.set_defaults(f=cmd_collect)
    p = sub.add_parser('search'); p.add_argument('words', nargs='+'); rng(p)
    p.add_argument('--limit', type=int, default=20); p.add_argument('--offset', type=int, default=0); p.set_defaults(f=cmd_search)
    p = sub.add_parser('get'); p.add_argument('id'); p.set_defaults(f=cmd_get)
    p = sub.add_parser('questions'); rng(p); p.add_argument('--min-chars', type=int, default=12)
    p.add_argument('--max-chars', type=int, default=500); p.add_argument('--limit', type=int, default=150); p.set_defaults(f=cmd_questions)
    p = sub.add_parser('ideas'); rng(p); p.add_argument('--limit', type=int, default=100); p.set_defaults(f=cmd_ideas)
    p = sub.add_parser('forget'); p.add_argument('--id'); p.add_argument('--session'); p.add_argument('--project')
    p.set_defaults(f=cmd_forget)
    p = sub.add_parser('stats'); p.set_defaults(f=cmd_stats)
    p = sub.add_parser('selftest', help='check the collect rules on a built-in sample'); p.set_defaults(f=cmd_selftest)
    a = ap.parse_args()
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    if getattr(a, 'limit', 1) < 1 or getattr(a, 'offset', 0) < 0:
        sys.exit('--limit must be 1 or more, --offset 0 or more')
    a.f(a)


if __name__ == '__main__':
    main()
