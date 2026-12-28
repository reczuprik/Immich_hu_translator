# R1 findings

One row per finding; the ID comes from `python3 scripts/dev/next_id.py finding`. Class = requirement gap, test gap or
implementation error, with its evidence. Without evidence, write `hypothesis`.

| ID | Step | Finding | Class and evidence | Invariant now tested | State |
|---|---|---|---|---|---|
| R1-1 | S10 | No container on a host whose Docker logs to journald: the compose file gave log size options without naming a driver | Implementation error, and a test gap (the container test ran only with the default json-file driver). Evidence: `unknown log opt 'max-size' for journald log driver`, reproduced with that default driver. Class: a compose setting that depends on the host's Docker defaults | log options name the driver they belong to (`tests/test_container.py`) | fixed |
