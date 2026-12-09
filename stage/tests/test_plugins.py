"""Plugin kinds: a directory named in GENSTAGE_STAGE_PLUGINS (or the machine config's stage_plugins) adds a kind that
`stage run` executes. The plugin here is a stand-in that writes one file; no model, no GPU.
Run:  <genstage>/.venv-tools/bin/python -m unittest discover -s stage/tests -t .   (from the repo root)"""
import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from stage import cli, kinds, runner, schedule, spool

PLUGIN = '''
import json
import sys
from pathlib import Path

RUN = "import json,sys; from pathlib import Path; j = json.loads(Path(sys.argv[1]).read_text()); o = Path(j['output_dir']); o.mkdir(parents=True, exist_ok=True); (o / 'made.txt').write_text(j['id']); sys.exit(0)"


def command(job_file):
    return [sys.executable, "-c", RUN, str(job_file)]


def collect(job):
    made = Path(job["output_dir"]) / "made.txt"
    return [str(made)], str(made), None, None


KINDS = {"make": {"gpu": False, "command": command, "collect": collect,
                  "prepare": lambda job: {**job, "marked": True}}}
'''


def call(*argv):
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = cli.main(list(argv))
    return code, buf.getvalue()


class Plugins(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        env = {'STAGE_STATE': str(self.tmp / 'state'), 'GENSTAGE_MACHINE_CONFIG': str(self.tmp / 'machine.json')}
        self.addCleanup(kinds.load_plugins)  # runs last: back to the built-ins once the environment is restored
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        # the scheduling constants are read from the environment when the module loads, so they are set here instead
        for module, name, value in ((schedule, 'IDLE_S', 0.0), (schedule, 'GIVE_S', 0.0), (schedule, 'POLL_S', 0.2),
                                    (schedule, 'NIGHT', 'off'), (schedule, 'SLOTS', [self.tmp / 'lock', self.tmp / 'lock.2']),
                                    (schedule, 'GATES', self.tmp / 'gate' / 'queue'),
                                    (schedule.stand_back, 'LOCK', self.tmp / 'lock'),
                                    (schedule.stand_back, 'BUSY', self.tmp / 'busy'),
                                    (schedule.stand_back, 'GATES', self.tmp / 'gate' / 'queue'),
                                    (schedule.stand_back, 'process_rows', lambda: [])):
            patch = mock.patch.object(module, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        (self.tmp / 'busy').mkdir()
        os.environ.pop('GENSTAGE_STAGE_PLUGINS', None)
        (self.tmp / 'machine.json').write_text('{}')
        self.plugins = self.tmp / 'plugins'
        self.plugins.mkdir()
        (self.plugins / 'make.py').write_text(PLUGIN)
        (self.plugins / 'helper.py').write_text('X = 1\n')  # no KINDS: not a plugin, left alone

    def jobs(self, rows):
        path = self.tmp / 'jobs.json'
        path.write_text(json.dumps(rows))
        return str(path)

    def test_without_a_plugin_the_kind_is_unknown(self):
        self.assertEqual(call('enqueue', 'make', self.jobs([{'id': 'a'}]))[0], 1)
        self.assertEqual(sorted(kinds.KINDS), ['echo', 'echo-gpu', 'studio-run'])

    def test_a_plugin_directory_in_the_environment_adds_a_kind_that_run_executes(self):
        os.environ['GENSTAGE_STAGE_PLUGINS'] = str(self.plugins)
        code, out = call('enqueue', 'make', self.jobs([{'id': 'a'}]))
        self.assertEqual((code, json.loads(out)['queued']), (0, 1))
        res = runner.run()
        self.assertEqual([(r['id'], r['kind'], r['status']) for r in res], [('a', 'make', 'accepted')])
        made = Path(res[0]['outputs'][0])
        self.assertEqual(made.read_text(), 'a')
        self.assertEqual(spool.read_results()[0]['kind'], 'make')
        job = json.loads(call('make', '--job', self.jobs({'id': 'b'}))[1])  # one job now, outside the queue
        self.assertEqual(job['status'], 'accepted')

    def test_the_machine_config_lists_plugins_too(self):
        (self.tmp / 'machine.json').write_text(json.dumps({'stage_plugins': ['./plugins']}))
        self.assertIn('make', kinds.load_plugins())

    def test_an_importable_module_is_a_plugin(self):
        import sys
        sys.path.insert(0, str(self.plugins))
        self.addCleanup(sys.path.remove, str(self.plugins))
        os.environ['GENSTAGE_STAGE_PLUGINS'] = 'make'
        self.assertIn('make', kinds.load_plugins())

    def test_bad_plugins_are_errors_that_name_them(self):
        (self.plugins / 'dup.py').write_text('KINDS = {"echo": {"gpu": False, "command": print}}\n')
        os.environ['GENSTAGE_STAGE_PLUGINS'] = str(self.plugins)
        with self.assertRaisesRegex(ValueError, r"dup\.py.*'echo' is already defined"):
            kinds.load_plugins()
        (self.plugins / 'dup.py').write_text('KINDS = {"run": {"gpu": False, "command": print}}\n')
        with self.assertRaisesRegex(ValueError, 'stage command'):
            kinds.load_plugins()
        (self.plugins / 'dup.py').write_text('KINDS = {"odd": {"gpu": "no"}}\n')
        with self.assertRaisesRegex(ValueError, "'odd' needs"):
            kinds.load_plugins()
        (self.plugins / 'dup.py').unlink()
        os.environ['GENSTAGE_STAGE_PLUGINS'] = str(self.tmp / 'nowhere')
        with self.assertRaisesRegex(ValueError, 'neither a directory nor an importable module'):
            kinds.load_plugins()
        self.assertEqual(call('status')[0], 1)  # the CLI says so and exits 1


if __name__ == '__main__':
    unittest.main()
