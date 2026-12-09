# The server log

The Studio server (`uv run python -m authoring.server`) writes a log file for every run, so a failed
request or job can be read afterwards.

- **Where:** `~/Library/Logs/generative-stage/studio/studio-<date>-<time>-<pid>.log`. The last 20 runs are kept.
- **Lines:** plain text, `time level category message`, for example
  `2026-12-08 19:38:42.427 INFO  authoring.server POST /api/v1/projects 422 0ms`. Levels are TRACE, DEBUG,
  INFO, WARN and ERROR.
- **What is logged:** at Info, start-up and stop, each write request with its status and time, and each job
  run's start and end; at Debug, every read; at Warn, survived problems (a run that failed, a machine-config
  note); at Error, an exception with its stack (a request, a job, any thread, or the main program).
- **Levels:** set with `RPG_LOG`: `RPG_LOG=Debug` for everything, or
  `RPG_LOG=Warn,authoring.api_v1=Debug` for one category. The default is Info. The console shows Warn and above.
- **Where the folder is:** `GENSTAGE_LOG_DIR` (or `RPG_LOG_DIR`) replaces `~/Library/Logs/generative-stage`. The tests and the end-to-end API
  server use it, so they never write to the real folder.
