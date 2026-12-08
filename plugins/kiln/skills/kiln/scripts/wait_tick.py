"""Wait N seconds (default 45, at most 100) in the foreground, then print the time. Used between two polls of Tripo or Codex."""
import sys
import time

n = min(100, int(sys.argv[1])) if len(sys.argv) > 1 else 45
time.sleep(n)
print('waited', n, 's', time.strftime('%H:%M:%S'))
