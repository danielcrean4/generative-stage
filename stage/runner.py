"""The one runner. It owns scheduling for every kind (schedule.py): stand back for Godot and the gate queue, the night window
(23:00-06:30, STAGE_NIGHT), the two Godot slots, STOP and skip.json. Nothing here starts a model itself: a kind's command
does, and GPU kinds only run with the slots held.

GPU kinds are queued for the night and wait for the window unless enqueued --day. CPU kinds run any time but still
stand back for Godot. queue/STOP ends the run after the job in hand and is honoured during every wait.
"""
import json
import logging
import os
import time
from typing import Any

from . import kinds, sheet, spool
from . import schedule as rq

log = logging.getLogger('stage.runner')


def recover(q):
    """Running files whose runner died go back to pending."""
    for path, env in spool.entries('running'):
        pid = env.get('pid')
        if not pid or not rq.alive(pid):
            log.warning('%s %s was running under a dead runner (pid %s): back to pending', env.get('kind'), env.get('id'), pid)
            spool.move(path, 'pending', {k: v for k, v in env.items() if k not in ('pid', 'started')})


def eligible(env, skip, now):
    if rq.skipped(env['id'], skip):
        log.debug('%s is held by skip.json', env['id'])
        return False
    if env.get('when') == 'night' and not rq.in_night(now):
        log.debug('%s waits for the night window', env['id'])
        return False
    return True


def next_job(skip, now):
    return next(((p, e) for p, e in spool.entries('pending') if eligible(e, skip, now)), None)


def run(limit=None, now=time.time):
    """Run eligible pending jobs one at a time until none is left, STOP appears or limit jobs have run. Returns the
    result lines. A job stood back for Godot goes back to pending and is run again; a finished batch gets a contact
    sheet (at most 16 tiles each) beside the queue."""
    q = spool.queue_dir()
    skip = rq.load_skip(q / 'skip.json')
    results: list[Any] = []
    log.info('runner started (limit %s)', limit)
    recover(q)
    try:
        while not rq.stopped(q) and (limit is None or len(results) < limit):
            picked = next_job(skip, now())
            if not picked:
                break
            path, env = picked
            kind, job = env['kind'], kinds.prepare(env['kind'], env['job'])
            log.info('%s %s picked up', kind, env['id'])
            path = spool.move(path, 'running', dict(env, pid=os.getpid(), started=spool.now_iso()))
            took = rq.take_slots(q) if kinds.KINDS[kind]['gpu'] else rq.wait_until_free(q)
            if not took:  # STOP appeared while waiting: no job starts
                log.info('STOP appeared while %s waited: it goes back to pending', env['id'])
                spool.move(path, 'pending', env)
                break
            job_file = path.with_suffix('.job.json')
            job_file.write_text(json.dumps(job, indent=1) + '\n')
            started = time.time()
            log.info('%s %s started', kind, env['id'])
            try:
                code, stood_back = rq.run_job(path.with_suffix('.log'), q, kinds.command(kind, job_file))
            finally:
                if kinds.KINDS[kind]['gpu']:
                    rq.give_slots()
                    time.sleep(rq.GIVE_S)
                job_file.unlink(missing_ok=True)
            if stood_back:
                log.warning('%s %s stood back for Godot', kind, env['id'])
                rq.say(q, env['id'], 'stood back for Godot; it runs again later')
                spool.move(path, 'pending', env)
                continue
            res = kinds.result(kind, job, code, time.time() - started)
            line = spool.record_result(res)
            spool.move(path, 'done' if res['status'] != 'error' else 'failed', dict(env, result=res))
            rq.say(q, env['id'], kind, res['status'], f'{res["seconds"]}s')
            print(json.dumps(line), flush=True)
            results.append(line)
    except Exception:
        log.exception('the runner stopped on an error')
        raise
    finally:
        rq.give_slots()
    if rq.stopped(q):
        rq.say(q, 'STOP file found')
    log.info('runner ended: %d job(s) finished', len(results))
    paths = sheet.make_sheets(results, q.parent / 'sheets' / time.strftime('%Y%m%d-%H%M%S'))
    for p in paths:
        rq.say(q, 'contact sheet', p)
    return results
