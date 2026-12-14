"""The spool queue and the results record, all plain files under STAGE_STATE (default ~/.local/state/generative-stage).

    queue/{pending,running,done,failed}/<ms>-<kind>-<id>.json   one job each; the file is moved as the job moves
    queue/STOP, queue/skip.json, queue/progress.log               the runner's controls and log (as roster_queue)
    results.jsonl                                                 append-only: one line per finished job, failures too
"""
import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any

log = logging.getLogger('stage.spool')
STATES = ('pending', 'running', 'done', 'failed')
SAFE_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}')


def state_dir():
    return Path(os.environ.get('STAGE_STATE', str(Path.home() / '.local/state/generative-stage')))


def queue_dir():
    q = state_dir() / 'queue'
    for name in STATES:
        (q / name).mkdir(parents=True, exist_ok=True)
    return q


def results_path():
    return state_dir() / 'results.jsonl'


def now_iso(t=None):
    return time.strftime('%Y-%m-%dT%H:%M:%S%z', time.localtime(t))


def entries(state):
    """(path, envelope) of each job file in a state, oldest first; unreadable files are skipped."""
    rows: list[Any] = []
    for path in sorted((queue_dir() / state).glob('*.json')):
        if path.name.endswith('.job.json'):   # the runner's copy of the inner job beside a running entry, not an entry
            continue
        try:
            rows.append((path, json.loads(path.read_text())))
        except (OSError, ValueError):
            continue
    return rows


def enqueue(kind, job, when):
    """Write one pending file; None when a job with that kind and id is already pending or running."""
    if not isinstance(job.get('id'), str) or not SAFE_ID.fullmatch(job['id']):
        raise ValueError(f'job id {job.get("id")!r} is not a safe identifier')
    for state in ('pending', 'running'):
        if any(e['kind'] == kind and e['id'] == job['id'] for _, e in entries(state)):
            log.debug('%s %s is already %s: not queued again', kind, job['id'], state)
            return None
    env = {'id': job['id'], 'kind': kind, 'when': when, 'enqueued': now_iso(), 'job': job}
    path = queue_dir() / 'pending' / f'{int(time.time() * 1000):013d}-{kind}-{job["id"]}.json'
    path.write_text(json.dumps(env, indent=1) + '\n')
    log.info('queued %s %s for %s', kind, job['id'], when)
    return path


def move(path, state, env=None):
    dest = queue_dir() / state / path.name
    log.debug('%s -> %s', path.name, state)
    if env is not None:
        path.write_text(json.dumps(env, indent=1) + '\n')
    os.replace(path, dest)
    return dest


def record_result(result):
    """Append one line to results.jsonl (with a ts) and return the line as written."""
    line = dict(result, ts=now_iso())
    results_path().parent.mkdir(parents=True, exist_ok=True)
    with results_path().open('a') as f:
        f.write(json.dumps(line) + '\n')
    log.log(logging.ERROR if result.get('status') == 'error' else logging.INFO, 'result: %s %s %s %ss', result.get('kind'),
            result.get('id'), result.get('status'), result.get('seconds'))
    return line


def parse_since(text):
    m = re.fullmatch(r'(\d+)([smhd])', text.strip())
    if not m:
        raise ValueError('--since looks like 90m, 24h or 7d')
    return int(m.group(1)) * {'s': 1, 'm': 60, 'h': 3600, 'd': 86400}[m.group(2)]


def read_results(since_seconds=None):
    rows: list[Any] = []
    try:
        lines = results_path().read_text().splitlines()
    except OSError:
        return rows
    cutoff = time.time() - since_seconds if since_seconds else None
    for line in lines:
        try:
            row = json.loads(line)
            stamp = time.mktime(time.strptime(row['ts'], '%Y-%m-%dT%H:%M:%S%z')) if cutoff else 0
        except (ValueError, KeyError):
            continue
        if cutoff is None or stamp >= cutoff - 1:
            rows.append(row)
    return rows
