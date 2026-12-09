"""The stage tests' scratch state. Set before any stage module loads: the scheduling constants read these variables at import."""
import os
import tempfile
from pathlib import Path

TMP = tempfile.mkdtemp()
os.environ.update(STAGE_STATE=f'{TMP}/state', QUIET_LOCK=f'{TMP}/rpgquiet.lock', RPG_GATE_STATE=f'{TMP}/gate',
                  QUIET_GAMES_DIR=f'{TMP}/busy', STAGE_IDLE_S='0', STAGE_GIVE_S='0', STAGE_POLL_S='0.2')
Path(f'{TMP}/bin').mkdir()
Path(f'{TMP}/bin/docker').write_text('#!/bin/sh\nexit 0\n')
os.chmod(f'{TMP}/bin/docker', 0o755)
os.environ['PATH'] = f'{TMP}/bin:' + os.environ['PATH']
