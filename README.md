# JMeter performance testing toolkit

A reusable toolkit for client performance-testing projects. Use VS Code Copilot
to create, refine and analyze JMeter plans. Run them locally or in CI from one
settings file per test, with automatic SLA checks. Share a single Word report
with stakeholders.

- **Portable:** no machine paths or client data in the toolkit. JMeter is
  found through `JMETER_PATH`, `JMETER_HOME` or `PATH`, and machine settings
  live in an untracked `config/local.cfg`.
- **One folder per application:** `testplans/<App>/` holds the app's plans, its
  `data/` and its `config/`, with one settings file per test,
  `config/<TestName>.cfg`, for the plan, load model and files. The same file works with the Windows and Linux/macOS
  launchers.
- **SLA gate:** `sla.json` is checked after every run on steady-state data. A
  failed SLA fails the run with a nonzero exit code.
- **Reports:** per run, an HTML dashboard, an Excel summary with an SLA sheet,
  and execution logs. Per analysis, a branded Word report with tables and
  charts.
- **Safe by default:** an explicit `RUN` confirmation, secrets kept outside
  the repository, scans for leaked secrets, and hardened XML and command-line
  handling (see [Security](#security)).

The command-line tools never call an AI model. Creation, refinement and
analysis happen in Copilot chat.

## Contents

- [Quick start for a new client project](#quick-start-for-a-new-client-project)
- [Project layout](#project-layout)
- [Copilot skills](#copilot-skills)
- [Running tests](#running-tests)
- [Load profiles](#load-profiles)
- [SLAs](#slas)
- [Secrets](#secrets)
- [Results and logs](#results-and-logs)
- [Analyze and share reports](#analyze-and-share-reports)
- [Security](#security)
- [Examples](#examples)
- [Development](#development)

## Quick start for a new client project

1. **Install the prerequisites:**
   - a Java version supported by your JMeter;
   - [Apache JMeter](https://jmeter.apache.org/), with any plugins your plans
     use. Step loads need the Custom Thread Groups plugin, installed with the
     JMeter Plugins Manager;
   - Python 3.10 or newer, and the Python packages:

     ```powershell
     python -m pip install -r requirements.txt
     ```
2. **Copy this toolkit** into the client's repository, or start from a clean
   copy. Leave `reports/` and `config/local.cfg` out; `.gitignore` already
   excludes them.
3. **Tell the toolkit where JMeter is**, if `jmeter` isn't on `PATH`. Use one
   of these:
   - set `JMETER_HOME`, or `JMETER_PATH` to the `jmeter.bat` or `jmeter`
     script, for example
     `setx JMETER_HOME "C:\apache-jmeter-5.6.3"` (then open a new terminal);
   - or copy `config/local.cfg.example` to `config/local.cfg` and set
     `JMETER_PATH` there.
4. **Check the machine:**

   ```powershell
   python tools/jmeter_tool.py --check
   ```
5. **Brand the reports** (optional): fill in `config/_report.cfg` with the
   client, project, your company, the author, a logo and a classification.
6. **Create the test.** Save the plan as `testplans/<App>/<TestName>.jmx`, with
   test data under `testplans/<App>/data/`. Use `/jmeter-create` to start from
   requirements, or `/jmeter-refine` to improve an existing plan.
7. **Configure it.** Copy `config/_template.cfg` to
   `testplans/<App>/config/<TestName>.cfg`
   and set the load, or ask `/jmeter-run` to do it. Add SLA targets with
   `/jmeter-sla`, and secrets with `/jmeter-secrets`.
8. **Run it.** Run `Start_LoadTest.bat <TestName>` (Windows) or
   `./start_loadtest.sh <TestName>` (Linux/macOS), check the plan and load it
   prints, and type `RUN`.
9. **Analyze and share.** Run `/jmeter-analyze single <TestName>` and send the
   `.docx` from `reports/analysis` to stakeholders.

## Project layout

| Path | Contents | In git |
|---|---|---|
| `testplans/<App>/` | One folder per application: its JMX plans | Yes |
| `testplans/<App>/data/` | The application's test data | Yes |
| `testplans/<App>/config/<TestName>.cfg` | One settings file per test | Yes |
| `config/_template.cfg` | Template listing every setting | Yes |
| `config/_report.cfg` | Word report branding | Yes |
| `config/local.cfg` | This machine's settings, such as `JMETER_PATH` (from `local.cfg.example`) | **No** |
| `sla.json` | The only SLA file: common rules, plus per test | Yes |
| `Start_LoadTest.bat`, `start_loadtest.sh` | Launchers | Yes |
| `tools/jmeter_tool.py` | Runner: settings, load overrides, SLA gate, reports, `--check` | Yes |
| `tools/report_tool.py` | Converts an analysis to a branded Word report | Yes |
| `tools/test_*.py` | Unit tests for both tools | Yes |
| `New-SecretsFile.ps1` | Creates private secrets files (Windows) | Yes |
| `.github/skills/` | Copilot skills | Yes |
| `reports/` | Run results, execution logs and analyses | **No** |
| `~/.jmeter-secrets/` | Private secrets, outside the repository | **No** |

## Copilot skills

Six Copilot skills in [.github/skills](.github/skills) cover the workflow:

| Skill | What it does | Changes |
|---|---|---|
| `/jmeter-create` | Creates a JMX plan from your requirements, with its settings file. | `testplans/<App>/`, its `config/<TestName>.cfg` |
| `/jmeter-refine` | Reviews a plan and fixes assertions, correlation, labels, data, load model and listeners. | The plan |
| `/jmeter-secrets` | Makes a plan secret-safe and creates your private secrets or credentials files. | The plan, files in `~/.jmeter-secrets` |
| `/jmeter-sla` | Adds, changes or reviews SLA rules. | `sla.json` |
| `/jmeter-run` | Configures a test's settings (standard or step load), then checks it with a dry run. It never starts the test. | `config/<TestName>.cfg` |
| `/jmeter-analyze` | Analyzes one test, compares two, or analyzes a day's runs, and creates the Word report. | `reports/analysis` |

Skills only start when you call them by name. None of them starts a load
test: you always start it yourself by typing `RUN`. Do not include secrets in
chat or JMX files, and follow the client's and your organization's policies
before sharing plans or response data with any AI service.

### How to run a skill

1. Open this folder in VS Code.
2. Open **Copilot Chat** (`Ctrl+Alt+I`) and choose **Agent** mode, so the
   skill can read and edit files and run its checks.
3. Type `/` and pick the skill, or type its name, followed by your request.
4. Attach files if useful, with **Add Context**: for example a JMX file, or
   sample responses for assertions.
5. Answer any questions Copilot asks; skills ask rather than guess.
6. Review the summary and the changed files, and keep or undo them.

### Examples for each skill

```text
/jmeter-create Create testplans/Shop/Shop_Browse.jmx. Steps: GET https://shop.example.com/ (expect 200 and "Welcome"),
               then GET /products/42 (expect 200 and "Add to cart"). Think time 2-5 s between steps.
/jmeter-refine testplans/Shop/Shop_Browse.jmx Make the data paths portable and strengthen the assertions.
/jmeter-secrets testplans/Shop/Shop_Checkout.jmx multiple accounts
/jmeter-sla Shop_Browse: Product page p95 under 800 ms, errors below 1%
/jmeter-sla review Shop_Browse
/jmeter-run Shop_Browse 25 users for 30 minutes, 5 minute ramp-up
/jmeter-run Shop_Browse step load from 10 to 50 users, +10 every 5 minutes
/jmeter-analyze single Shop_Browse
/jmeter-analyze compare Shop_Browse@20261214 Shop_Browse@20261215
/jmeter-analyze daily
```

### Typical workflow

1. `/jmeter-create` a plan, or `/jmeter-refine` an existing one.
2. `/jmeter-secrets` if it logs in or uses API keys.
3. `/jmeter-sla` to agree the targets.
4. `/jmeter-run` to configure and preflight. Then run
   `Start_LoadTest.bat <TestName>` and type `RUN`.
5. `/jmeter-analyze single <TestName>`. After a change, run again and use
   `/jmeter-analyze compare <before> <after>`.

## Running tests

### Settings files

Each test has a settings file, `testplans/<App>/config/<TestName>.cfg`, with
one `KEY=value` per line. Text after ` #` is a comment, for example
`THREADS=5  # users`. Start from
[config/_template.cfg](config/_template.cfg), which describes every setting.
The file is read as data, never run as a script, and an unknown key is an
error, so typos are caught. The report label is built from the load settings,
for example `25Users3600Secs`, `50UsersStep1660Secs` or `20UsersUTG640Secs`.

| Setting | Meaning |
|---|---|
| `JMX_FILE` | Plan to run, for example `testplans/Shop/Shop_Browse.jmx`. |
| `TEST_NAME` | Test name in report names. It also selects the test's rules in `sla.json`. Default: the JMX file name. |
| `LOAD_MODEL` | `standard` (Thread Group settings) or `ultimate` (step load). |
| `ON_SAMPLE_ERROR`, `SAME_USER_ON_EACH_ITERATION` | Apply to both load models. |
| `THREADS`, `RAMP_UP`, `LOOP_COUNT`, `DELAY_THREAD_CREATION`, `SPECIFY_THREAD_LIFETIME`, `DURATION`, `STARTUP_DELAY` | Standard Thread Group; see [Load profiles](#load-profiles). |
| `STEP_START_USERS`, `STEP_USERS`, `STEP_COUNT`, `STEP_RAMP_UP`, `STEP_HOLD`, `STEP_SHUTDOWN`, `UTG_SCHEDULE` | Step load. |
| `SECRETS_FILE` | Private secrets file. Default: `~/.jmeter-secrets/<TEST_NAME>.secrets.properties`, or `JMETER_SECRETS`, when it exists. |
| `USER_PROPERTIES` | JMeter user properties for the run and the dashboard. |
| `OUTPUT_DIR` | Output folder. Default: `reports`. |
| `JMETER_PATH` | JMeter script. It belongs in `config/local.cfg`, not in test settings. |

**How paths work:**
- Use forward slashes, so the same file works on every platform.
- Paths in settings files are relative to the workspace folder. Data paths
  inside a plan are relative to the plan's folder, for example
  `data/products.csv`.
- `%VAR%`, `$VAR` and `~` are expanded.

**Where values come from:**
- `config/local.cfg` is read first, if it exists. It holds machine settings
  such as `JMETER_PATH`, `USER_PROPERTIES` and `OUTPUT_DIR`.
- The test's file then overrides it.
- Command-line options override both.

### Launchers

```powershell
.\Start_LoadTest.bat                         # lists the tests in testplans\ and asks which one to run
.\Start_LoadTest.bat Shop_Browse             # runs testplans\<App>\config\Shop_Browse.cfg
.\Start_LoadTest.bat path\to\other.cfg       # runs another settings file
.\Start_LoadTest.bat Shop_Browse --threads 5 # options after the test override its settings
.\Start_LoadTest.bat Shop_Browse --check     # checks the machine and the test's files
```

```sh
./start_loadtest.sh Shop_Browse              # Linux and macOS: same arguments
```

A test name is looked up in every application's `config/` folder, so test
names must be unique across applications. Both launchers print the plan, the
JMeter used, the secrets file path, the effective load profile and the SLA
rule count. They then ask you to type `RUN`. The batch file pauses at the end
unless `CI` or `NO_PAUSE` is set.

You can also call the runner directly, with a settings file or with options
only:

```powershell
python tools/jmeter_tool.py --config testplans/Shop/config/Shop_Browse.cfg
python tools/jmeter_tool.py testplans/Shop/Shop_Browse.jmx --threads 25 --ramp-up 60 `
    --loops infinite --thread-lifetime true --duration 3600 --sla sla.json
python tools/jmeter_tool.py --help
```

### Environment check

```powershell
python tools/jmeter_tool.py --check                                 # this machine
.\Start_LoadTest.bat Shop_Browse --check                      # this machine and one test
```

It reports `OK`, `WARN` or `FAIL` for each of these:
- Python and the required packages;
- Java, JMeter, and the Custom Thread Groups plugin;
- the test's plan and data files;
- possible secret leaks;
- the secrets file (it checks that the file exists, without reading it);
- the user properties file and the SLA file;
- whether any paths are unsafe to pass to JMeter.

It exits with 1 when something blocks a run.

### Unattended runs and CI

- Pass `--confirm RUN` to skip the prompt, only for targets you are authorized
  to load-test. Never put the confirmation in a settings file.
- Set `CI` (most CI systems do) or `NO_PAUSE` so the batch file doesn't wait
  for a key.
- Exit codes:
  - `0`: every sample passed and every SLA passed;
  - `1`: a failed sample, a failed SLA, a JMeter or report error, or invalid
    settings;
  - `2`: invalid command-line options.
- Write the secrets file from the pipeline's secret store to a temporary path,
  set `JMETER_SECRETS` to it, and delete it after the run.
- Publish `reports/excel-html-reports/<run folder>` and
  `reports/execution-logs` as build artifacts.

Example GitHub Actions step on a runner with Java and JMeter installed:

```yaml
- run: python -m pip install -r requirements.txt
- run: ./start_loadtest.sh Shop_Browse --confirm RUN
  env:
    JMETER_HOME: /opt/apache-jmeter
    JMETER_SECRETS: ${{ runner.temp }}/shop.secrets.properties
```

## Load profiles

The JMX file is never modified. The runner applies the load settings to a
copy:
- It writes the effective plan to the run folder as
  `<run>-<scope>.jmx`.
- It runs a temporary `.<plan>.<id>.effective.jmx` from the plan's folder, so
  relative data paths resolve as before.
- It deletes the temporary copy at the end. If the process is killed, the
  copy can be left behind; you can delete it.

### Standard Thread Group

`THREADS`, `RAMP_UP`, `LOOP_COUNT`, `SAME_USER_ON_EACH_ITERATION`,
`DELAY_THREAD_CREATION`, `SPECIFY_THREAD_LIFETIME`, `DURATION`,
`STARTUP_DELAY` and `ON_SAMPLE_ERROR` mirror JMeter's Thread Group screen. The
command-line options are `--threads`, `--ramp-up` and so on.

**How they apply:**
- They replace those settings in every standard Thread Group; settings you
  leave out keep the plan's values.
- setUp/tearDown and other plugin thread groups, such as the Concurrency
  Thread Group, are not changed.
- A plan without a standard Thread Group is rejected when settings are given.

**Checks before the prompt:**
- Infinite loops without a thread lifetime, and a thread lifetime without a
  duration, are rejected, so an unattended run always ends.
- With a lifetime, the test stops at the duration or when the loops finish,
  whichever comes first. Use `LOOP_COUNT=INFINITE` for a time-based test.

### Step loads (Ultimate Thread Group)

`LOAD_MODEL=ultimate` (`--load-model ultimate`) runs a step load with the
Ultimate Thread Group from the Custom Thread Groups plugin
(`jmeter-plugins-casutg`):
- Every standard Thread Group runs as an Ultimate Thread Group, keeping its
  name and children.
- The schedule of an existing Ultimate Thread Group is replaced.
- If the plugin is missing from JMeter's `lib/ext` folder, the run is rejected
  before the prompt.

Give the schedule in one of two ways:

- **Simple steps:** `STEP_START_USERS`, `STEP_COUNT` and `STEP_HOLD` are
  required; `STEP_USERS`, `STEP_RAMP_UP` and `STEP_SHUTDOWN` are optional.
  - The first step starts `STEP_START_USERS` users.
  - Every `STEP_RAMP_UP + STEP_HOLD` seconds, another step adds `STEP_USERS`
    users (default: the same number as the first step).
  - After the last step's hold, all users stop together over `STEP_SHUTDOWN`
    seconds.

  For example, start 10, add 10, 5 steps, 30 s ramp-up and 300 s hold runs
  10, 20, 30, 40 and then 50 users, with 5 minutes at each level.
- **Plugin table rows:** `UTG_SCHEDULE=10,0,30,600,10;10,330,30,270,10`.
  - Each row is `threads,initial delay,startup time,hold load,shutdown time`
    in seconds, and rows are separated by `;`.
  - When set, it takes precedence over the step settings.

`ON_SAMPLE_ERROR` and `SAME_USER_ON_EACH_ITERATION` still apply; the standard
Thread Group settings don't. The load profile shown before the prompt, and
recorded in the log, lists the peak users, the total duration and every row.

## SLAs

[`sla.json`](sla.json) at the workspace root is the only SLA file. It holds
the agreed targets:

- **`common`:** rules for every test.
- **`tests`:** extra rules for one test, under its `TEST_NAME`.

A test rule with the same `name` as a common rule replaces it for that test.
With `"use_common": false`, a test uses only its own rules.

```json
"tests": {
  "Shop_Browse": {
    "use_common": true,
    "rules": [
      { "name": "Product page p95", "label": "UT_Shop_Product", "metric": "response_time", "percentile": 95, "max": 800 },
      { "name": "Throughput", "label": "*", "rows": "transactions", "metric": "throughput", "min": 5 }
    ]
  }
}
```

**Rule fields:**

| Field | Meaning |
|---|---|
| `name` | The rule's display name. |
| `label` | An exact transaction or request label, a prefix ending in `*`, or `*` for every label in `rows`. |
| `rows` | Which rows `*` and prefixes match: `transactions`, `requests` (the default) or `all`. A plan without transaction controllers uses its requests for `transactions`. |
| `per_label` | `true` checks each matching label on its own; `false` (the default) checks the rows together. |
| `metric` | `response_time` (elapsed), `server_time` (time to first byte minus connect; HTTP requests only), `error_pct`, or `throughput` (per second). |
| `percentile` | For time metrics: a number such as `90`, or `"avg"`. Nearest-rank. |
| `max` / `min` | The threshold: passes below `max`, or at or above `min`. |

**When SLAs are checked:**

- **After every run.** Runs started from a settings file always check
  `sla.json` at the workspace root. When you run `tools/jmeter_tool.py` directly
  with a plan, add `--sla sla.json`.
  - Rules are checked on steady state only. For a standard load, that is from
    the end of the ramp-up to the end of the thread lifetime. For a step load,
    it is each step's hold period. Transactions cut off at the end are left
    out.
  - Each rule is reported as `PASS`, `FAIL` or `NOT EVALUATED` (no matching
    samples).
  - The results are shown on the console, recorded in the daily log, and
    added to an **SLA** sheet in the Excel summary.
  - A failed SLA makes the outcome `FAILED` and the exit code 1.
  - A malformed rule stops the run before the prompt.
- **In `/jmeter-analyze`.** The analysis re-checks the SLAs with margins and
  sample counts. SLAs typed after the command, for example
  `p95<800ms errors<1%`, replace the file's rules for that analysis only.

## Secrets

Never put usernames, passwords, API keys or tokens in a JMX, CSV file, settings
file or `user.properties` file. Keep them in a private secrets file outside
the repository, and have the plan read them as JMeter properties.
`/jmeter-secrets` does all of this for you.

1. **Create your private file once per test.**
   - On Windows:

     ```powershell
     powershell -ExecutionPolicy Bypass -File .\New-SecretsFile.ps1 -TestName Shop_Checkout
     ```

     This creates `%USERPROFILE%\.jmeter-secrets\Shop_Checkout.secrets.properties`
     from a template, with access limited to your account (and SYSTEM).
   - On Linux and macOS:

     ```sh
     mkdir -m 700 -p ~/.jmeter-secrets && touch ~/.jmeter-secrets/Shop_Checkout.secrets.properties && chmod 600 ~/.jmeter-secrets/Shop_Checkout.secrets.properties
     ```
2. **Add the real values.** Put lines such as `shop.password=...` in the file.
   Write each backslash as `\\`.
3. **Reference them in the plan** as `${__P(shop.password)}`. If a property is
   missing, JMeter sends `1`, so a run without its secrets fails visibly.
4. **Run as usual.** The runner passes the secrets file automatically when it
   exists. To use another file, set `SECRETS_FILE` or `JMETER_SECRETS`.

### Multiple user accounts

When threads log in as different users:

1. **Create a private credentials file** next to the secrets file:

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\New-SecretsFile.ps1 -TestName Shop_Checkout -WithCredentialsCsv
   ```

   This creates `<TestName>.credentials.csv`, with a `username,password`
   header and 5 placeholder rows. It also adds a `credentials.csv=<path>` line
   to the secrets file.
2. **Fill in one row per account.** If a password contains a comma, set
   `quotedData` to `true` and quote the password.
3. **Add a CSV Data Set Config** under the Thread Group, and use `${username}`
   and `${password}` in the login request:

   | Field | Value |
   |---|---|
   | Filename | `${__P(credentials.csv)}` |
   | File encoding | `UTF-8` |
   | Variable names | `username,password` |
   | Ignore first line | `True` |
   | Recycle on EOF | `True` |
   | Stop thread on EOF | `False` |
   | Sharing mode | `All threads` |

**How the rows are used:**
- Each thread takes the next row; with more threads than rows, rows are
  reused. If accounts must never be shared, keep `THREADS` no higher than the
  number of rows.
- To keep each thread signed in as one account, put the login in a
  **Once Only Controller**, keep the session with the HTTP Cookie Manager, and
  set `SAME_USER_ON_EACH_ITERATION=true`.

### How secrets are protected

**What the runner does:**
- **Run only:** the secrets file is passed with `-q` to the test run only,
  never to report generation. Values never appear on the command line, the
  console, the logs or the reports; only the file's path is recorded.
- **Location checks:** a secrets file inside the output folder is rejected,
  and one inside the working folder gets a warning.
- **Leak scan:** before the prompt, the plan is scanned for:
  - literal values in password, secret, token, API key, `Authorization` and
    `Cookie` fields;
  - secrets in URL query strings, which JMeter saves in the results;
  - literal secrets in raw request bodies;
  - scripts that assign or log secrets.

  Warnings name the field, never the value, and are logged as
  `Secret Warning` lines.

**What you still need to watch:**
- **Query strings:** the results save every URL, so send secrets in headers or
  bodies.
- **Logs:** don't log secrets from scripts, put them in labels, or enable
  DEBUG logging for HTTP components.
- **Listeners:** saving response data, or using View Results Tree, can expose
  tokens returned by the server.
- **Version control:** `.gitignore` excludes secrets, credentials, `.env`,
  key and certificate files, `config/local.cfg` and `reports/`.
- **Rotation:** use dedicated, least-privilege test accounts. Change any
  secret that may have reached a plan, log or result.

## Results and logs

**Run folders.** Each run gets its own folder,
`<output>/excel-html-reports/<YYYYMMDD-HHMMSS>-<TestName>`, with `-2`, `-3`
and so on added if two runs start in the same second.
Its files are all named
`<YYYYMMDD-HHMMSS>-<TestName>-<scope>`:

| File | Contents |
|---|---|
| `.jtl` | Raw results (CSV). This is the source for every analysis. |
| `.html` + `dashboard/` | JMeter's HTML dashboard. Keep the folder with the file. |
| `.xlsx` | A per-label summary (samples, failures, error %, average, min, nearest-rank P90/P95/P99, max, throughput), plus an **SLA** sheet when SLAs are checked. |
| `.jmx` | The effective plan, when load settings were applied. |

**Naming rules:**
- Test names and labels are reduced to ASCII letters, digits, `.`, `_` and
  `-`, at most 80 characters.
- The Excel totals include transaction rows, if the plan records them.

**Logs.** All logs are kept in `<output>/execution-logs`:
- **`JM_Logs_YYYYMMDD.txt`:** the daily execution log.
  - A START block records the test, scope, JMX, effective JMX, load profile,
    JMeter, user properties, secrets file path, SLA file, output folder and
    start time.
  - An END block records the end time, duration, exit code, samples and
    failures, `SLA:` results, file paths and the outcome: `PASSED`,
    `FAILED: ...` or `ERROR: ...`.
  - Cancelled runs are not logged. A START without an END means the process
    was killed.
- **`<run>-<scope>-jmeter.log`:** JMeter's log, one per run. If dashboard
  generation fails, its log is appended to this file.

**Exit status.** The exit code is nonzero if any of these happen:
- JMeter fails;
- report generation fails;
- any sample fails;
- any SLA fails.

Results and logs can contain sensitive data, so protect them like the client's
data.

## Analyze and share reports

In Copilot chat (Agent mode):

| Command | What it does |
|---|---|
| `/jmeter-analyze single <test>` | Analyzes one run on its own. |
| `/jmeter-analyze compare <test 1> <test 2>` | Compares test 2 with test 1. It checks first that the two runs are comparable, then compares metrics, behaviour over time (step by step for step loads), errors and SLAs. |
| `/jmeter-analyze daily [YYYYMMDD]` | Analyzes every run of a day, each against its previous matching run. |

**What a test can be:**
- a run folder;
- a plan (`.jmx`), meaning its latest run;
- a test name, meaning its latest run. Add `@YYYYMMDD` or `@YYYYMMDD-HHMMSS` to
  pick an earlier one.

Reports are saved in `reports/analysis` as
`Analysis_<mode>_<YYYYMMDD>_<HHMMSS>_<TestName>.md`. The compare report is
named after both runs.

### Word reports

Each analysis is also saved as a `.docx` with the same name. It is the single
file to send to stakeholders, and contains:
- a cover page, plus a header and footer with page numbers;
- the full analysis, with formatted tables;
- for each run named in the report, a **Test results dashboard** section, with:
  - JMeter's APDEX, Statistics and Errors tables;
  - charts of active users, response times, throughput and errors, and a
    response-time summary.

The HTML dashboard's charts are interactive and run in a browser, so the Word
charts are drawn from the same `.jtl` file instead.

**Branding.** Fill in [config/_report.cfg](config/_report.cfg):

| Key | Where it appears |
|---|---|
| `CLIENT`, `PROJECT` | Cover page and page header |
| `PREPARED_BY`, `AUTHOR` | Cover page |
| `LOGO` | Cover page. PNG, JPEG, GIF or BMP; other formats Pillow can read, such as AVIF or WebP, are converted to PNG automatically |
| `CLASSIFICATION` | Cover page and every footer, for example `Confidential - prepared for Contoso` |

**To create or refresh a Word report yourself,** for example after editing
the Markdown:

```powershell
python tools/report_tool.py reports/analysis/Analysis_single_20261215_162955_Shop_Browse.md
python tools/report_tool.py reports/analysis --client "Contoso" --classification "Confidential"
```

## Security

**What the runner protects against:**
- **Explicit consent:** every run needs a typed `RUN`, or `--confirm RUN` for
  unattended runs. Only test systems you are authorized to load.
- **Settings are data:** settings files are parsed, never run as scripts, and
  unknown keys are rejected.
- **Command-line safety:** Windows runs `jmeter.bat` through `cmd.exe`, which
  would expand `%VAR%` and act on `& | < > ^ !` even inside quotes. Paths
  containing these characters are rejected before the prompt.
- **Safe XML:** plans with `DOCTYPE` or `ENTITY` declarations, which JMeter
  never writes, are rejected. This blocks XML entity-expansion and
  external-entity tricks.
- **Secrets:** handled as described in [Secrets](#secrets).
- **Excel:** labels that start with `=`, `+`, `-` or `@` are written as text,
  so they can't run as formulas.

**What you still need to watch:**
- **JMX files are code:** they can run scripts and send network traffic.
  Review plans from others before running them, and review plugins before
  installing them.
- **AI services:** follow the client's policies before sharing plans, data or
  results with Copilot.

## Examples

`testplans/` already holds four applications to learn from. Each has its
plan, data and settings file:

| Application | Test | Run it with |
|---|---|---|
| `testplans/SampleApp/` | `SampleApp`: one account per user from a private credentials CSV, re-login when the session drops, then several pages, with correlation and user properties | `.\Start_LoadTest.bat SampleApp` |
| `testplans/PetStore/` | `PetStore_LoadTest`: home page and CSV-driven search, with SLAs in `sla.json` | `.\Start_LoadTest.bat PetStore_LoadTest` |
| `testplans/Demoblaze/` | `demoblaze-test`: one page, iteration-based load | `.\Start_LoadTest.bat demoblaze-test` |
| `testplans/secrets-test/` | `secret-app`: login, secure page and logout, with the username and password from the secrets file (`secretapp.username`, `secretapp.password`) and content assertions | `.\Start_LoadTest.bat secret-app` |

Only load public sites lightly, and only if you're allowed to. Delete an
application's folder when you no longer need it.

## Development

```powershell
python -m unittest discover -s tools -v
```

The tests cover the following:
- result parsing and reports;
- load overrides and step loads;
- settings files and the launcher options;
- the SLA gate and the environment check;
- the security checks;
- the Word report.
