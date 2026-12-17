---
name: jmeter-run
description: Configure a JMeter test's settings file (standard or step load) and preflight it, ready to run
disable-model-invocation: true
---
# Prepare a JMeter load test run

Create or update the test's settings file, `testplans/<App>/config/<TestName>.cfg`, for the
load the user describes, check that it can run, and hand it over to the user
to start. The user always starts the test and types `RUN`; this skill never
does. The format of the settings file is in
[config/_template.cfg](../../../config/_template.cfg) and in the README section
"Settings files".

## Inputs

Read these from the text after the command. Ask for anything required that is
missing rather than guessing. Keep the settings file's current value for
anything optional that is not given.

- **Test** (required): a test name (`testplans/<App>/config/<TestName>.cfg`), a settings file
  path, or a JMX path. For a JMX path, use the settings file whose `JMX_FILE`
  is that plan. If there is none, create `testplans/<App>/config/<TestName>.cfg` from the
  template, with `<App>` the plan's folder under `testplans/` and `TestName` taken from the
  JMX file name.
- **Load model**, either:
  - **standard**: users (`THREADS`), ramp-up, duration or loop count, and
    optionally startup delay, delay thread creation, and same user on each
    iteration; or
  - **step load** (`LOAD_MODEL=ultimate`): start users, users per step, number
    of steps, step ramp-up, step hold and shutdown (the `STEP_*` settings), or
    the plugin's table rows (`UTG_SCHEDULE`).

  Plain language is fine, for example "25 users for 1 hour with a 5 minute
  ramp-up", or "step from 10 to 50 users in steps of 10, 5 minutes each".
- **Action after a sampler error**: `continue` (default), `startnextloop`,
  `stopthread`, `stoptest` or `stoptestnow`.
- **SLA file, secrets file, user properties or output folder**: change these
  only if the user asks.

## Steps

1. **Read the current settings.** Read `config/local.cfg` (if it exists),
   the test's settings file and the plan. Note the plan's thread groups:
   - standard Thread Groups and Ultimate Thread Groups take the settings;
   - other types, such as the Concurrency Thread Group, are not changed. Say
     so, and stop if the requested load cannot be applied.

   The JMX itself is never changed; the runner applies the settings to a
   temporary copy.
2. **Translate the request into settings.**
   - **Time-based standard test:** `LOOP_COUNT=INFINITE`,
     `SPECIFY_THREAD_LIFETIME=true`, and `DURATION` in seconds.
   - **Iteration-based standard test:** `LOOP_COUNT=<n>` and
     `SPECIFY_THREAD_LIFETIME=false`.
   - **Step load:** `LOAD_MODEL=ultimate`, the `STEP_*` settings, and an empty
     `UTG_SCHEDULE`. Use `UTG_SCHEDULE` rows
     (`threads,initial delay,startup,hold,shutdown;...`) only when the shape
     is not a simple staircase.

   Convert minutes and hours to seconds, and show the user the peak users and
   total duration that result.
3. **Edit only the values.** Change only the `KEY=value` lines you need, in
   place, and keep the comments and order. When you create a file, copy
   `config/_template.cfg` and fill it in. Rules for the file:
   - Use forward slashes in paths.
   - Set `LOAD_MODEL` back to `standard` for standard tests.
   - Never put machine paths (`JMETER_PATH`) in a test's file; they belong in
     `config/local.cfg`.
   - Never put `--confirm` anywhere.
4. **Check readiness.** Run:

   ```powershell
   python tools/jmeter_tool.py --config testplans/<App>/config/<TestName>.cfg --check
   ```

   It reports `OK`, `WARN` or `FAIL` for:
   - Python and its packages;
   - Java, JMeter and the step-load plugin;
   - the plan, its data files and possible secret leaks;
   - the secrets file (existence only);
   - the SLA file;
   - path safety.

   Fix any `FAIL` that comes from the settings, or report it as a blocker.
   Then add these two checks:
   - **Missing secrets file:** if the plan uses `${__P(...)}` and there is no
     secrets file, suggest `/jmeter-secrets`. Never open a secrets file.
   - **No SLAs for this test:** if `sla.json` has no `tests`
     entry for `TEST_NAME`, say that only the common rules apply, and suggest
     `/jmeter-sla`.
5. **Dry run.** Answer `no` at the prompt, so the runner prints the effective
   load profile and exits without starting JMeter:

   ```powershell
   cmd /c "set NO_PAUSE=1&& (echo no) | Start_LoadTest.bat <TestName>"
   ```

   On Linux or macOS, use `echo no | ./start_loadtest.sh <TestName>`. Expect
   `Test cancelled.` Show the printed `Load profile` and `SLAs` lines. If the
   runner reports an error instead, fix the settings and repeat, or report the
   blocker.
6. **Hand over.** Summarize:
   - the settings you changed (old → new);
   - the readiness results;
   - the dry-run load profile.

   Then tell the user how to start the test:
   1. Run `Start_LoadTest.bat <TestName>` (or `./start_loadtest.sh <TestName>`)
      from the workspace folder, or double-click `Start_LoadTest.bat` and pick
      the test.
   2. Check the plan, target and load profile it prints.
   3. Type `RUN` to start, only if you are authorized to load-test the target.
   4. When it finishes, check the SLA results it prints. Then analyze the run
      with `/jmeter-analyze single <TestName>`.

## Rules

- Never start a load test:
  - don't run the launchers or `tools/jmeter_tool.py` with any input other than
    `no`;
  - don't pass `--confirm`;
  - never run JMeter directly.
- Change only the test's settings file. Do not change the JMX,
  `tools/jmeter_tool.py`, `config/local.cfg`, `sla.json` or secrets files.
- Never open, print or copy secrets files or credentials CSV files.
- If the requested load is unusually high for the target, or the target looks
  like a production or third-party system, point it out and ask the user to
  confirm they are authorized before handing over.
