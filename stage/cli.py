"""stage KIND --job job.json | enqueue KIND jobs.json [--night|--day] | cancel KIND ID | run | status --json | results --since 24h --json

Each job prints one JSON line {id, kind, status, outputs, record, sheet, seconds, error} (plus ts when recorded).
Exit codes of a single job: 0 accepted, 2 rejected, 1 error. KIND is a built-in kind or one a plugin adds (docs/stage.md)."""
import argparse
import json
import logging
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

from . import kinds, runner, spool
from . import schedule as rq

log = logging.getLogger('stage.cli')


def run_direct(kind, job_path):
    """One job now, outside the queue (no slots taken: a model's own command takes the GPU lock itself)."""
    job = kinds.prepare(kind, json.loads(Path(job_path).read_text()))
    out = Path(job['output_dir'])
    out.mkdir(parents=True, exist_ok=True)
    spec = out / 'stage-job.json'
    spec.write_text(json.dumps(job, indent=1) + '\n')
    started = time.time()
    log.info('%s %s started now, outside the queue', kind, job['id'])
    with (out / 'stage.log').open('w') as job_log:
        code = subprocess.run(kinds.command(kind, spec), stdout=job_log, stderr=subprocess.STDOUT).returncode
    res = kinds.result(kind, job, code, time.time() - started)
    print(json.dumps(spool.record_result(res)))
    return {'accepted': 0, 'rejected': 2}.get(res['status'], 1)


def lint_refusal(jobs_file):
    """The jobs-file lint's output when it refuses, else None. GENSTAGE_PROMPT_LINT names a command that is run with the
    jobs file as its last argument (a project's prompt lint); unset, nothing is checked. Prevents a batch whose prompts
    the project has already ruled out from waiting a night for the GPU."""
    lint = os.environ.get('GENSTAGE_PROMPT_LINT')
    if not lint:
        return None
    done = subprocess.run(shlex.split(lint) + [str(jobs_file)], capture_output=True, text=True)
    return None if done.returncode == 0 else (done.stdout + done.stderr).strip() or f'exit {done.returncode}'


def enqueue(args):
    kinds.check(args.kind)
    refusal = lint_refusal(Path(args.jobs).resolve())
    if refusal:
        log.error('enqueue %s refused by GENSTAGE_PROMPT_LINT: %s', args.jobs, refusal)
        print(json.dumps({'queued': 0, 'refused': 'GENSTAGE_PROMPT_LINT', 'lint': refusal}))
        return 1
    jobs = json.loads(Path(args.jobs).read_text())
    jobs = jobs if isinstance(jobs, list) else [jobs]
    jobs_file = Path(args.jobs).resolve()
    skip = rq.load_skip(args.skip or jobs_file.parent / 'skip.json')
    when = 'day' if args.day else 'night' if args.night or kinds.KINDS[args.kind]['gpu'] else 'day'
    made: list[str] = []
    held: list[str] = []
    dupes: list[str] = []
    for job in jobs:
        if rq.skipped(job['id'], skip):
            log.debug('%s is held by skip.json', job['id'])
            held.append(job['id'])
            continue
        (made if spool.enqueue(args.kind, job, when) else dupes).append(job['id'])
    log.info('enqueue %s: %d queued, %d skipped, %d already queued', args.kind, len(made), len(held), len(dupes))
    print(json.dumps({'queued': len(made), 'ids': made, 'when': when, 'skipped': len(held), 'already_queued': len(dupes)}))
    return 0


def cancel(args):
    """Remove the pending file of a job (a running one is left to finish). Prints {"cancelled": n}."""
    kinds.check(args.kind)
    gone = 0
    for path, env in spool.entries('pending'):
        if env['kind'] == args.kind and env['id'] == args.id:
            path.unlink(missing_ok=True)
            gone += 1
    log.info('cancel %s %s: %d pending file(s) removed', args.kind, args.id, gone)
    print(json.dumps({'cancelled': gone}))
    return 0


def status(args):
    q = spool.queue_dir()
    skip = rq.load_skip(q / 'skip.json')
    rows = [{'id': e['id'], 'kind': e['kind'], 'state': s, 'when': e.get('when'),
             'skipped': s == 'pending' and rq.skipped(e['id'], skip)} for s in spool.STATES for _, e in spool.entries(s)]
    data = {'queue': str(q), 'counts': {s: sum(r['state'] == s for r in rows) for s in spool.STATES},
            'stop': rq.stopped(q), 'night': rq.in_night(), 'night_window': rq.NIGHT, 'machine_wanted': rq.machine_wanted(),
            'jobs': rows}
    print(json.dumps(data) if args.json else '\n'.join(f'{r["state"]:8} {r["kind"]:9} {r["id"]}' for r in rows)
          + f'\n{data["counts"]}')
    return 0


def results(args):
    rows = spool.read_results(spool.parse_since(args.since) if args.since else None)
    print(json.dumps(rows) if args.json else '\n'.join(json.dumps(r) for r in rows))
    return 0


def main(argv=None):
    try:
        kinds.load_plugins()
    except ValueError as err:
        log.error('stage plugins: %s', err)
        print(json.dumps({'error': str(err)}), file=sys.stderr)
        return 1
    p = argparse.ArgumentParser(prog='stage', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='cmd', required=True)
    for kind in sorted(kinds.KINDS):
        k = sub.add_parser(kind, help=f'run one {kind} job now')
        k.add_argument('--job', required=True)
    e = sub.add_parser('enqueue', help='write one pending file per job; runs nothing')
    e.add_argument('kind')
    e.add_argument('jobs')
    e.add_argument('--skip', help='skip file (default skip.json beside JOBS)')
    w = e.add_mutually_exclusive_group()
    w.add_argument('--night', action='store_true', help='run only in the night window (the default for GPU kinds)')
    w.add_argument('--day', action='store_true', help='run any time the machine is free')
    r = sub.add_parser('run', help='the runner: work through the eligible pending jobs, then exit')
    r.add_argument('--limit', type=int)
    c = sub.add_parser('cancel', help='remove one pending job')
    c.add_argument('kind')
    c.add_argument('id')
    s = sub.add_parser('status')
    s.add_argument('--json', action='store_true')
    t = sub.add_parser('results')
    t.add_argument('--since')
    t.add_argument('--json', action='store_true')
    a = p.parse_args(argv)
    try:
        if a.cmd in kinds.KINDS:
            return run_direct(a.cmd, a.job)
        if a.cmd == 'run':
            runner.run(a.limit)
            return 0
        return {'enqueue': enqueue, 'cancel': cancel, 'status': status, 'results': results}[a.cmd](a)
    except (ValueError, OSError) as err:
        log.error('stage %s failed: %s', a.cmd, err, exc_info=err)
        print(json.dumps({'error': str(err)}), file=sys.stderr)
        return 1
