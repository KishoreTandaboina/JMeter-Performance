---
name: jmeter-sla
description: Add, change or review the SLA rules in sla.json that every run and /jmeter-analyze check
disable-model-invocation: true
---
# Manage SLAs in sla.json

Turn the user's SLA requirements into rules in [sla.json](../../../sla.json).
The runner checks these rules after every run started from a settings file,
and fails the run when one fails; `/jmeter-analyze` reports them in detail. A
test can use another file through `SLA_FILE` in its settings file; edit that
file instead when it is set. The rule format is described in the file's
`_help` key and in the README section "SLAs".

## Inputs

Read these from the text after the command:

- **Test name**: the `TEST_NAME` the rules belong to, or `common` for rules
  that apply to every test. If the user names no test and `config/` holds a
  single test settings file, use its `TEST_NAME`; otherwise ask.
- **Requirements** in plain language, for example "Search p95 under 800 ms",
  "every transaction p90 below 2 s", "errors below 1%", "at least 5 requests
  per second", "Home server time p90 under 1 s".
- **Action**: add or change (default), remove, or `review` to only report the
  current rules for a test.

## Steps

1. **Read the current rules.** Read `sla.json`, and work out the test's
   effective rules: the common rules unless `use_common` is `false`, with test
   rules of the same `name` replacing common ones, plus the other test rules.
2. **Find the real labels.** List the labels the test records, so each rule
   matches real samples:
   - transaction controller and sampler `testname` values in the test's JMX
     (from `JMX_FILE` in `config/<TestName>.cfg`, or the plan the user names);
   - if a run exists, the `label` column of its latest `.jtl` under
     `reports\`. Transaction parent rows have a `URL` of `null`.
   Labels that contain variable values, such as a search term, need a prefix
   ending in `*`.
3. **Translate each requirement into a rule:**
   - `name`: short and unique within the test, for example `Search p95`.
   - `label`: an exact label, a prefix ending in `*`, or `*`.
   - `rows`: `transactions` for transaction controllers, `requests` (the
     default) for HTTP requests, or `all`. It applies only to `*` and prefixes.
   - `per_label`: `true` when each matching label must pass on its own.
   - `metric`: `response_time`, `server_time` (HTTP requests only),
     `error_pct` or `throughput`.
   - `percentile`: a number such as `90` or `95`, or `avg`, for time metrics
     only.
   - `max` (pass when strictly below) or `min` (pass when at or above), in ms,
     percent or per second.

   Ask rather than guess when the metric, percentile, threshold or label is
   unclear. To override a common rule for one test, use the same `name` in the
   test's rules. Set `use_common` to `false` only when the user asks for the
   test to skip the common rules.
4. **Edit `sla.json`.** Change only the affected rules and keep the `_help`
   key, the other tests, the order and the one-rule-per-line style. Create the
   test's `tests` entry when needed, with `"use_common": true`.
5. **Validate.** Check the file with the runner, which rejects malformed rules
   exactly as a run would:

   ```powershell
   python jmeter_tool.py --config config/<TestName>.cfg --check
   ```

   The `SLA file` line must be `OK` and show the expected rule count. Without
   a settings file, use
   `python -c "import jmeter_tool, pathlib; print(len(jmeter_tool.load_sla_rules(pathlib.Path('sla.json'), '<TestName>')))"`.
   Also make sure no rule uses `server_time` on transaction rows.
6. **Report.** Show a table of the test's effective rules after the change:
   name, source (common or the test), label, rows, metric, percentile,
   threshold and whether it is new, changed or unchanged. Flag any rule whose
   label matches nothing in the plan or the latest results. Then say how the
   rules are used: the next `Start_LoadTest.bat <TestName>` run prints a
   PASS/FAIL line per rule and fails on any FAIL; `/jmeter-analyze single
   <TEST_NAME>` reports them with margins.

## Rules

- Change only the SLA file (`sla.json`, or the test's `SLA_FILE`).
- Do not invent thresholds. If the user asks for suggestions, base them on
  measured values from a previous run, label them as suggestions, and confirm
  them with the user before writing them.
