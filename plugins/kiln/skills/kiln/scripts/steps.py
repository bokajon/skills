"""Step timer: one JSON file per set records when each step started and ended.

python steps.py <log.json> start <step>
python steps.py <log.json> end <step> [note]
python steps.py <log.json> show

Times are wall clock seconds. A step may be started twice only after it ended (the second run is stored as
<step>_2). Used for the closing page ("time of each step, measured").
"""
import json
import os
import sys
import time

log, cmd = sys.argv[1], sys.argv[2]
data = json.load(open(log, encoding='utf-8')) if os.path.exists(log) else {'steps': []}
now = time.time()
if cmd == 'start':
    name = sys.argv[3]
    n = sum(1 for s in data['steps'] if s['step'].split('#')[0] == name)
    data['steps'].append({'step': name if n == 0 else f'{name}#{n + 1}', 'start': now, 'end': None, 'note': ''})
elif cmd == 'end':
    name = sys.argv[3]
    open_ = [s for s in data['steps'] if s['step'].split('#')[0] == name and s['end'] is None]
    if not open_:
        sys.exit(f'step not started: {name}')
    open_[-1]['end'] = now
    open_[-1]['seconds'] = round(now - open_[-1]['start'], 1)
    open_[-1]['note'] = ' '.join(sys.argv[4:])
elif cmd == 'show':
    for s in data['steps']:
        print(f"{s['step']:28s} {s.get('seconds', '...')} s  {s.get('note', '')}")
    sys.exit(0)
json.dump(data, open(log, 'w', encoding='utf-8'), indent=1)
print(cmd, sys.argv[3], 'ok')
