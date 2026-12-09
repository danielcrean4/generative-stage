"""The studio-run kind's command (#59): `python -m stage.studio_run job.json`. Asks the Generative Studio to run one run it
holds as `waiting` and blocks until that run ends, so the spool's slots (Godot, the gate, the night window) are held for the
whole run. The job is {id, project, job, run, url, connect_wait_s?}; the Studio is named by `url` (its own address, written
when the run was queued). Exit 0 succeeded, 2 not run (cancelled or no longer waiting), 1 failed or the Studio never answered.
The outcome is left in output_dir/studio-run.json for the result line."""
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

CONNECT_WAIT_S = 600  # the Studio may be restarting: ask again for this long before giving up


def execute(job):
    """(exit code, outcome) of asking the Studio to run the job's run."""
    base = f'{job["url"].rstrip("/")}/api/v1/projects/{job["project"]}/jobs/{job["job"]}/runs/{job["run"]}/execute'
    deadline = time.time() + float(job.get('connect_wait_s', CONNECT_WAIT_S))
    while True:
        req = urllib.request.Request(base, data=b'{}', method='POST',
                                     headers={'Content-Type': 'application/json', 'X-Studio-Request': '1'})
        try:
            with urllib.request.urlopen(req, timeout=None) as resp:
                body = json.loads(resp.read())
            return (0 if body.get('status') == 'succeeded' else 1), {'status': body.get('status'), 'run': job['run']}
        except urllib.error.HTTPError as err:
            detail = json.loads(err.read() or b'{}').get('error', {})
            if err.code == 409:  # cancelled, or already started: nothing to do
                return 2, {'status': 'not run', 'reason': detail.get('message', 'not waiting'), 'run': job['run']}
            return 1, {'status': 'error', 'reason': f'the Studio answered {err.code}: {detail.get("message", "")}', 'run': job['run']}
        except (urllib.error.URLError, ConnectionError, OSError) as err:
            if time.time() >= deadline:
                return 1, {'status': 'error', 'reason': f'the Studio at {job["url"]} did not answer: {err}', 'run': job['run']}
            time.sleep(min(5.0, max(0.05, deadline - time.time())))


def main(argv=None):
    job = json.loads(Path((argv or sys.argv[1:])[0]).read_text())
    code, outcome = execute(job)
    out = Path(job['output_dir'])
    out.mkdir(parents=True, exist_ok=True)
    (out / 'studio-run.json').write_text(json.dumps(outcome, indent=1) + '\n')
    print(json.dumps(outcome))
    return code


if __name__ == '__main__':
    sys.exit(main())
