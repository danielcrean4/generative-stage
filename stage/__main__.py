import sys

from . import logs
from .cli import main

if sys.argv[1:2] not in (['status'], ['results']):  # the read-only commands are polled: they would push real runs out of the last 20
    logs.setup('stage')
sys.exit(main())
