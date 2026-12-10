"""stage tests: enqueue -> run (echo kind) -> results, STOP, skip, the night window, stand-back. No GPU, no models.
Run:  <genstage>/.venv-tools/bin/python -m unittest discover -s stage/tests -t .   (from the repo root)"""
import io
import json
import logging
import os
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from stage import cli, runner, spool  # noqa: E402
from stage.tests import TMP  # noqa: E402  the scratch state and environment are set in the package __init__

rq = runner.rq
rq.stand_back.process_rows = lambda: []  # the real machine may be running Godot: tests see no processes


def call(*argv):
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = cli.main(list(argv))
    return code, buf.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        import shutil
        shutil.rmtree(f'{TMP}/state', ignore_errors=True)
        self.dir = tempfile.mkdtemp(dir=TMP)
        rq.NIGHT = 'off'

    def jobs(self, rows, name='jobs.json'):
        path = Path(self.dir) / name
        path.write_text(json.dumps(rows))
        return str(path)


class Flow(Base):
    def test_enqueue_run_results(self):
        jobs = self.jobs([{'id': 'a'}, {'id': 'b', 'outcome': 'rejected'}, {'id': 'c', 'outcome': 'error'}])
        code, out = call('enqueue', 'echo', jobs)
        self.assertEqual((code, json.loads(out)['queued']), (0, 3))
        self.assertEqual(json.loads(call('status', '--json')[1])['counts']['pending'], 3)
        self.assertEqual(call('enqueue', 'echo', jobs)[1].count('"already_queued": 3'), 1)  # no duplicates
        res = runner.run()
        self.assertEqual([r['status'] for r in res], ['accepted', 'rejected', 'error'])
        counts = json.loads(call('status', '--json')[1])['counts']
        self.assertEqual(counts, {'pending': 0, 'running': 0, 'done': 2, 'failed': 1})
        rows = json.loads(call('results', '--since', '24h', '--json')[1])
        self.assertEqual([r['id'] for r in rows], ['a', 'b', 'c'])
        for key in ('id', 'kind', 'status', 'outputs', 'record', 'sheet', 'seconds', 'error'):
            self.assertIn(key, rows[0])
        self.assertTrue(rows[2]['error'])  # failures are recorded too
        self.assertEqual(len(spool.results_path().read_text().splitlines()), 3)

    def test_a_run_leaves_its_decisions_in_the_log_file(self):
        from stage import logs
        os.environ['GENSTAGE_LOG_DIR'] = f'{TMP}/logs'
        os.environ['RPG_LOG'] = 'Debug'
        try:
            path = logs.setup('stage')
            jobs = self.jobs([{'id': 'a'}, {'id': 'c', 'outcome': 'error'}])
            call('enqueue', 'echo', jobs)
            call('enqueue', 'echo', jobs)  # the second is a dedupe decision
            runner.run()
            for h in logging.getLogger().handlers:
                h.flush()
            text = path.read_text()
        finally:
            for h in [h for h in logging.getLogger().handlers if h.get_name() == logs.HANDLER_NAME]:
                logging.getLogger().removeHandler(h)
                h.close()
            os.environ.pop('RPG_LOG', None)
            os.environ.pop('GENSTAGE_LOG_DIR', None)
        for want in ('INFO  stage.spool queued echo a for day', 'DEBUG stage.spool echo a is already pending',
                     'INFO  stage.runner echo a started', 'INFO  stage.spool result: echo a accepted',
                     'ERROR stage.spool result: echo c error', 'INFO  stage.runner runner ended: 2 job(s) finished'):
            self.assertIn(want, text)

    def test_contact_sheet(self):
        try:
            import PIL  # noqa: F401
        except ImportError:
            self.skipTest('no Pillow')
        call('enqueue', 'echo', self.jobs([{'id': f'j{i:02}'} for i in range(18)]))
        runner.run()
        from PIL import Image
        sheets = sorted((Path(TMP) / 'state' / 'sheets').glob('*.png'))
        self.assertEqual(len(sheets), 2)  # 16 tiles, then 2
        self.assertEqual(Image.open(sheets[0]).size[0], 4 * 256)

    def test_direct_exit_codes(self):
        for outcome, want in (('accepted', 0), ('rejected', 2), ('error', 1)):
            job = Path(self.dir) / 'job.json'
            job.write_text(json.dumps({'id': 'x', 'outcome': outcome, 'output_dir': f'{self.dir}/o-{outcome}'}))
            code, out = call('echo', '--job', str(job))
            self.assertEqual((code, json.loads(out)['status']), (want, {0: 'accepted', 2: 'rejected', 1: 'error'}[want]))

    def test_unknown_kind_refused(self):
        self.assertEqual(call('enqueue', 'icon', self.jobs([{'id': 'a'}]))[0], 1)


class Controls(Base):
    def test_stop_before_and_after_first_job(self):
        call('enqueue', 'echo', self.jobs([{'id': 'a'}, {'id': 'b'}]))
        q = spool.queue_dir()
        (q / 'STOP').touch()
        self.assertEqual(runner.run(), [])
        self.assertEqual(len(spool.entries('pending')), 2)
        (q / 'STOP').unlink()
        orig = rq.run_job

        def run_then_stop(*a, **k):
            (q / 'STOP').touch()  # STOP set while the first job runs: it finishes, the next never starts
            return orig(*a, **k)
        rq.run_job = run_then_stop
        try:
            res = runner.run()
        finally:
            rq.run_job = orig
        self.assertEqual([r['id'] for r in res], ['a'])
        self.assertEqual([e['id'] for _, e in spool.entries('pending')], ['b'])

    def test_stop_while_waiting_for_machine(self):
        call('enqueue', 'echo', self.jobs([{'id': 'a'}]))
        q = spool.queue_dir()
        (Path(TMP) / 'gate' / 'queue').mkdir(parents=True, exist_ok=True)
        gate = Path(TMP) / 'gate' / 'queue' / 'x.queued'
        gate.touch()
        try:
            import threading
            threading.Timer(0.6, (q / 'STOP').touch).start()
            self.assertEqual(runner.run(), [])  # waited on the gate, STOP ended it, no job started
        finally:
            gate.unlink()
        self.assertEqual(len(spool.entries('pending')), 1)

    def test_skip_json(self):
        call('enqueue', 'echo', self.jobs([{'id': 'keep'}, {'id': 'x_weapon_y'}]))
        (spool.queue_dir() / 'skip.json').write_text(json.dumps({'reason': 'r', 'patterns': ['*_weapon_*']}))
        self.assertEqual([r['id'] for r in runner.run()], ['keep'])
        st = json.loads(call('status', '--json')[1])
        self.assertEqual([j['skipped'] for j in st['jobs'] if j['state'] == 'pending'], [True])

    def test_enqueue_skips_held_ids(self):
        jobs = self.jobs([{'id': 'new'}, {'id': 'a_weapon_b'}])
        Path(self.dir, 'skip.json').write_text(json.dumps({'patterns': ['*_weapon_*']}))
        info = json.loads(call('enqueue', 'echo', jobs)[1])
        self.assertEqual((info['ids'], info['skipped']), (['new'], 1))

    def test_prompt_lint_refuses_before_anything_is_queued(self):
        jobs = self.jobs([{'id': 'p', 'prompt': 'grim'}])
        lint = Path(self.dir) / 'lint.py'
        lint.write_text('import json, sys\nsys.exit("banned" if "grim" in open(sys.argv[1]).read() else 0)\n')
        os.environ['GENSTAGE_PROMPT_LINT'] = f'python3 {lint}'
        try:
            code, out = call('enqueue', 'echo', jobs)
            self.assertEqual((code, json.loads(out)['refused'], len(spool.entries('pending'))), (1, 'GENSTAGE_PROMPT_LINT', 0))
            self.assertEqual(call('enqueue', 'echo', self.jobs([{'id': 'q', 'prompt': 'cheerful'}], 'q.json'))[0], 0)
        finally:
            del os.environ['GENSTAGE_PROMPT_LINT']

    def test_night_window(self):
        call('enqueue', 'echo-gpu', self.jobs([{'id': 'g'}]))  # GPU kind: night by default
        self.assertEqual(spool.entries('pending')[0][1]['when'], 'night')
        rq.NIGHT = '23:00-06:30'
        noon = time.mktime((2026, 12, 7, 12, 0, 0, 0, 0, -1))
        two = time.mktime((2026, 12, 8, 2, 0, 0, 0, 0, -1))
        self.assertEqual(runner.run(now=lambda: noon), [])  # day: stays pending
        self.assertEqual(len(spool.entries('pending')), 1)
        self.assertEqual([r['id'] for r in runner.run(now=lambda: two)], ['g'])
        call('enqueue', 'echo-gpu', self.jobs([{'id': 'd'}], 'd.json'), '--day')
        self.assertEqual([r['id'] for r in runner.run(now=lambda: noon)], ['d'])  # --day runs by day

    def test_stand_back_then_runs_again(self):
        call('enqueue', 'echo', self.jobs([{'id': 'a', 'sleep': 2}]))
        seen = []
        saved = rq.godot_wanted, rq.stop_group, rq.wait_until_free
        rq.godot_wanted = lambda: None if seen else 'test godot'  # Godot wants the machine once, during the first run
        rq.wait_until_free = lambda out: True
        rq.stop_group = lambda proc, out, why: (seen.append(why), proc.kill(), proc.wait())
        try:
            res = runner.run(limit=1)
        finally:
            rq.godot_wanted, rq.stop_group, rq.wait_until_free = saved
        self.assertEqual(seen, ['test godot'])
        self.assertEqual([r['status'] for r in res], ['accepted'])  # stood back once, then run again from the start
        self.assertIn('stood back', (spool.queue_dir() / 'progress.log').read_text())


class NativeGodot(Base):
    """stage/stand_back.py with faked locks, markers, processes and containers (no Godot, no docker)."""

    def setUp(self):
        super().setUp()
        import shutil

        from stage import stand_back as sb
        self.sb = sb
        for p in (sb.LOCK.parent.glob(sb.LOCK.name + '*'), sb.BUSY.glob('*')):
            for f in p:
                shutil.rmtree(f, ignore_errors=True) if f.is_dir() else f.unlink()
        sb.BUSY.mkdir(exist_ok=True)

    def other_pid(self):
        return os.getppid()  # a live process that is not this one

    def test_free(self):
        self.assertIsNone(self.sb.wanted(rows=[], run_docker=lambda: ''))

    def test_checkout_lock_slot_lock_and_busy_marker_of_a_live_run(self):
        for make, word in ((lambda pid: (Path(f'{self.sb.LOCK}.root.proj') / 'pid', 'is waiting'), 'proj'),
                           (lambda pid: (Path(f'{self.sb.LOCK}.2') / 'pid', 'rpgquiet.lock.2'), '.2'),
                           (lambda pid: (Path(f'{self.sb.LOCK}.fast') / 'pid', 'fast'), 'fast'),
                           (lambda pid: (self.sb.BUSY / str(pid), 'x'), 'busy pid')):
            path, _ = make(self.other_pid())
            path.parent.mkdir(parents=True, exist_ok=True) if path.name == 'pid' else None
            path.write_text(str(self.other_pid()))
            why = self.sb.wanted(rows=[], run_docker=lambda: '')
            self.assertIn(word, why or '')
            import shutil
            shutil.rmtree(path.parent, ignore_errors=True) if path.name == 'pid' else path.unlink()

    def test_dead_and_own_pids_do_not_count(self):
        slot = Path(f'{self.sb.LOCK}.root.x')
        slot.mkdir()
        (slot / 'pid').write_text('999999')  # no such process
        (self.sb.BUSY / str(os.getpid())).write_text('mine')
        (self.sb.BUSY / '999999').write_text('dead')
        self.assertIsNone(self.sb.wanted(rows=[], run_docker=lambda: ''))

    def test_native_godot_process_without_markers(self):
        godot = '/home/d/Developer/rpg-engine/tools/godot-mono-4.7.2/Godot_mono.app/Contents/MacOS/Godot --headless --path /home/d/Library/Caches/rpgquiet/rpgquiet-proj/hosts/godot'
        why = self.sb.wanted(rows=[('4242', godot)], run_docker=lambda: '')
        self.assertIn('native Godot', why)
        script = '/bin/bash /home/d/Developer/rpg-engine/proj/hosts/godot/quiet/native.sh /r /c /g'
        self.assertIn('4242', self.sb.wanted(rows=[('4242', script)], run_docker=lambda: ''))
        for bystander in ('vim hosts/godot/quiet.sh', '/usr/bin/python3 -m stage run',
                          'Godot --path /home/d/Developer/other-project'):  # editors and unrelated Godots do not count
            self.assertIsNone(self.sb.wanted(rows=[('4243', bystander)], run_docker=lambda: ''))

    def test_docker_container_and_the_runner_uses_the_same_check(self):
        self.assertIn('rpgquiet-proj-1', self.sb.wanted(rows=[], run_docker=lambda: 'rpgquiet-proj-1\nweb\n'))
        self.assertIsNone(self.sb.wanted(rows=[], run_docker=lambda: 'web\n'))
        (self.sb.BUSY / str(self.other_pid())).write_text('native x')
        self.assertIn('a game is running', rq.godot_wanted())  # the runner's stand-back is the shared check
        self.assertEqual(rq.machine_wanted(), rq.godot_wanted())


class StudioRun(Base):
    two = time.mktime((2026, 12, 8, 2, 0, 0, 0, 0, -1))
    """The studio-run kind (#59) against a stand-in Studio that answers the execute route."""

    def setUp(self):
        super().setUp()
        rq.NIGHT = '23:00-06:30'

    def serve(self, status, body):
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        seen = []

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers.get('Content-Length', 0)))
                seen.append((self.path, self.headers.get('X-Studio-Request')))
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass
        srv = HTTPServer(('127.0.0.1', 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return f'http://127.0.0.1:{srv.server_port}', seen

    def job(self, url, **extra):
        return {'id': 'run1', 'project': 'p', 'job': 'j1', 'run': 'run1', 'url': url, 'connect_wait_s': 0, **extra}

    def test_the_run_goes_through_the_spool_and_calls_the_studio(self):
        url, seen = self.serve(200, {'run': 'run1', 'status': 'succeeded'})
        self.assertEqual(json.loads(call('enqueue', 'studio-run', self.jobs(self.job(url)))[1])['when'], 'night')
        rq.NIGHT = '23:00-06:30'
        noon = time.mktime((2026, 12, 7, 12, 0, 0, 0, 0, -1))
        self.assertEqual(runner.run(now=lambda: noon), [])  # by day it waits in the spool
        res = runner.run(now=lambda: self.two)
        self.assertEqual([(r['kind'], r['status']) for r in res], [('studio-run', 'accepted')])
        self.assertEqual(seen, [('/api/v1/projects/p/jobs/j1/runs/run1/execute', '1')])

    def test_a_failed_run_is_an_error_and_a_cancelled_one_is_rejected(self):
        url, _ = self.serve(200, {'run': 'run1', 'status': 'failed'})
        call('enqueue', 'studio-run', self.jobs(self.job(url)))
        self.assertEqual(runner.run(now=lambda: self.two)[0]['status'], 'error')
        url, _ = self.serve(409, {'error': {'code': 'not_waiting', 'message': 'run is not waiting to start'}})
        call('enqueue', 'studio-run', self.jobs(dict(self.job(url), id='run2', run='run2')))
        res = runner.run(now=lambda: self.two)
        self.assertEqual((res[0]['status'], res[0]['error']), ('rejected', 'run is not waiting to start'))

    def test_a_studio_that_does_not_answer_fails_the_job(self):
        call('enqueue', 'studio-run', self.jobs(self.job('http://127.0.0.1:9')))
        res = runner.run(now=lambda: self.two)
        self.assertEqual(res[0]['status'], 'error')
        self.assertIn('did not answer', res[0]['error'])

    def test_cancel_removes_only_the_pending_file(self):
        url, _ = self.serve(200, {'status': 'succeeded'})
        call('enqueue', 'studio-run', self.jobs(self.job(url)))
        self.assertEqual(json.loads(call('cancel', 'studio-run', 'run1')[1]), {'cancelled': 1})
        self.assertEqual(json.loads(call('cancel', 'studio-run', 'run1')[1]), {'cancelled': 0})
        self.assertEqual(json.loads(call('status', '--json')[1])['counts']['pending'], 0)
        self.assertEqual(runner.run(now=lambda: self.two), [])


if __name__ == '__main__':
    unittest.main()
