"""The log file: its lines, levels, pruning, the stack of an unhandled exception, and what a real run leaves in it.
Run:  <genstage>/.venv-tools/bin/python -m unittest discover -s stage/tests -t .   (from the repo root)"""
import logging
import os
import re
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from stage import logs

LINE = re.compile(r'^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3} (TRACE|DEBUG|INFO |WARN |ERROR) \S+ .+')


class LogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.env = {k: os.environ.pop(k, None) for k in ('RPG_LOG', 'GENSTAGE_LOG_DIR')}
        os.environ['GENSTAGE_LOG_DIR'] = str(self.tmp)
        self.hooks = (sys.excepthook, threading.excepthook)
        self.seen = set(logging.root.manager.loggerDict)

    def tearDown(self):
        root = logging.getLogger()
        for h in [h for h in root.handlers if h.get_name() == logs.HANDLER_NAME]:
            root.removeHandler(h)
            h.close()
        for name in set(logging.root.manager.loggerDict) & self.seen:
            logging.getLogger(name).setLevel(logging.NOTSET)
        root.setLevel(logging.WARNING)
        sys.excepthook, threading.excepthook = self.hooks
        for k, v in self.env.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v

    def read(self, path):
        for h in logging.getLogger().handlers:
            h.flush()
        return path.read_text().splitlines()

    def test_a_line_is_time_level_category_message(self):
        path = logs.setup('stage')
        self.assertEqual(path.parent, self.tmp / 'stage')
        logging.getLogger('stage.spool').info('queued fake k1')
        logging.getLogger('stage.spool').warning('slow')
        lines = self.read(path)
        self.assertTrue(all(LINE.match(x) for x in lines), lines)
        self.assertTrue(any(' INFO  stage.spool queued fake k1' in x for x in lines))
        self.assertTrue(any(' WARN  stage.spool slow' in x for x in lines))

    def test_levels_default_to_info_and_a_category_can_go_lower(self):
        os.environ['RPG_LOG'] = 'Warn,stage.spool=Trace'
        path = logs.setup('stage')
        logging.getLogger('stage.spool').log(logs.TRACE, 'fine detail')
        logging.getLogger('stage.runner').info('below the default')
        logging.getLogger('stage.runner').error('kept')
        text = '\n'.join(self.read(path))
        self.assertIn('TRACE stage.spool fine detail', text)
        self.assertNotIn('below the default', text)
        self.assertIn('ERROR stage.runner kept', text)

    def test_parse_levels_ignores_what_it_does_not_know(self):
        self.assertEqual(logs.parse_levels(''), (20, {}))
        self.assertEqual(logs.parse_levels('debug'), (10, {}))
        self.assertEqual(logs.parse_levels('Debug, a.b = Trace, c=loud, nonsense'), (10, {'a.b': 5}))

    def test_only_the_last_twenty_runs_are_kept(self):
        folder = self.tmp / 'stage'
        folder.mkdir()
        for n in range(25):
            (folder / f'stage-20260101-0000{n:02d}-1.log').write_text('old\n')
        path = logs.setup('stage')
        kept = sorted(p.name for p in folder.glob('stage-*.log'))
        self.assertEqual(len(kept), logs.KEEP)
        self.assertIn(path.name, kept)
        self.assertNotIn('stage-20260101-000000-1.log', kept)
        self.assertIn('stage-20260101-000024-1.log', kept)

    def test_an_unhandled_exception_is_written_with_its_stack(self):
        path = logs.setup('stage')

        def boom():
            raise ValueError('the thread broke')

        t = threading.Thread(target=boom, name='worker-1')
        t.start()
        t.join()
        try:
            raise RuntimeError('main broke')
        except RuntimeError:
            sys.excepthook(*sys.exc_info())
        text = '\n'.join(self.read(path))
        self.assertIn('unhandled exception in worker-1', text)
        self.assertIn('ValueError: the thread broke', text)
        self.assertIn('RuntimeError: main broke', text)
        self.assertIn('Traceback (most recent call last)', text)
        self.assertIn('in boom', text)


if __name__ == '__main__':
    unittest.main()
