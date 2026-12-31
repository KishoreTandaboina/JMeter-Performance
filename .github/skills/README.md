# JMeter Copilot skills

Six Copilot skills help you create, secure, configure, check, refine and analyze JMeter
load tests in this workspace. Each skill is a folder with a `SKILL.md` file that Copilot
loads when you run its slash command in chat. Skills never run a load test; you start
every run yourself with the launcher.

## Skills at a glance

| Command | Skill folder | Use it to |
|---------|--------------|-----------|
| `/jmeter-create` | [jmeter-create](jmeter-create/SKILL.md) | Create a new JMX plan from requirements, plus its settings file |
| `/jmeter-secrets` | [jmeter-secrets](jmeter-secrets/SKILL.md) | Move literal secrets out of a plan and set up the private secrets files |
| `/jmeter-run` | [jmeter-run](jmeter-run/SKILL.md) | Set the load in a test's settings file and run the readiness check |
| `/jmeter-sla` | [jmeter-sla](jmeter-sla/SKILL.md) | Add, change or review the rules in `sla.json` |
| `/jmeter-refine` | [jmeter-refine](jmeter-refine/SKILL.md) | Review an existing plan for assertions, correlation, labels and load-model issues, then fix them |
| `/jmeter-analyze` | [jmeter-analyze](jmeter-analyze/SKILL.md) | Analyze one run, compare two runs, or review a day's runs |

## Typical workflow

1. `/jmeter-create` builds the plan and its `testplans/<App>/config/<TestName>.cfg` settings file.
2. `/jmeter-secrets` removes secrets from the plan and creates the private secrets file. You fill in the values.
3. `/jmeter-sla` adds SLA rules for the plan's transaction labels.
4. `/jmeter-run` sets the load and runs the readiness check (`--check`).
5. You start the test with `Start_LoadTest.bat <TestName>` (or `./start_loadtest.sh <TestName>`).
6. `/jmeter-analyze single <TestName>` analyzes the finished run. Use `compare` or `daily` for trends.

Use `/jmeter-refine` at any point to review an existing plan.

## Where the skills read and write

| Area | Skills | Notes |
|------|--------|-------|
| `testplans/<App>/*.jmx` | create (new), secrets, refine | Plans are never run by the skills |
| `testplans/<App>/config/<TestName>.cfg` | create, run, sla (reads) | Only the values you need change |
| `sla.json` | sla | The only SLA file; rules are keyed by `TEST_NAME` under `tests` |
| `reports\` | analyze (reads), sla (reads latest `.jtl`) | Run results written by the launcher |
| Secrets and credentials CSV files | secrets (creates through `New-SecretsFile.ps1`) | Stored outside the repo; no skill opens or prints their contents |

## Rules every skill follows

- Never ask for, display or store secret values. Secrets stay in the user's secrets file.
- Never run a load test. Only `tools/jmeter_tool.py --check` is run, to verify a plan or settings file.
- Change only the files the skill names. For example, `/jmeter-run` never changes the JMX or `sla.json`.
- Ask when a requirement is unclear, rather than guessing values, thresholds or assertions.

## Examples

Each example is a chat message you send in Copilot Chat. The text after the command is the input the skill reads; anything you leave out is either asked for or kept at its current value.

### `/jmeter-create`: build a new plan

Describe the target, the requests, the data and the load you want. The skill asks for anything missing.

```text
/jmeter-create Shop app, test name ShopBrowse. Open the home page, search for a product
from data/search_terms.csv, then open the product page. Login is not needed. Check that
each response is HTTP 200 and contains "Add to cart". Default load: 1 user, 1 iteration.
```

Result: `testplans/Shop/ShopBrowse.jmx`, `testplans/Shop/config/ShopBrowse.cfg` and a note on the data file you still need to create. Next, run `/jmeter-secrets` if the plan needs a login, then `/jmeter-sla`.

### `/jmeter-secrets`: remove literal secrets and set up private files

Point it at a plan, or at a test name whose settings file already names the plan.

```text
/jmeter-secrets ShopBrowse
```

The skill replaces any literal password in the plan with `${__P(shop.password)}`, runs `New-SecretsFile.ps1 -TestName ShopBrowse`, and lists the property names you must add. You then open `%USERPROFILE%\.jmeter-secrets\ShopBrowse.secrets.properties` yourself and enter the values. The skill never reads them back.

For several accounts, add the credentials CSV option:

```text
/jmeter-secrets ShopBrowse multiple accounts
```

### `/jmeter-run`: set the load and check it

Describe the load in plain language. The skill converts it to settings in `testplans/Shop/config/ShopBrowse.cfg`, runs the `--check` preflight, and reports the peak users and total duration.

```text
/jmeter-run ShopBrowse: 25 users for 1 hour with a 5 minute ramp-up
```

Example summary:

```text
THREADS 1 -> 25, DURATION 60 -> 3600, RAMP_UP 1 -> 300, LOOP_COUNT=INFINITE
Peak users: 25. Total duration: 60 min. Readiness: OK (1 WARN: no SLAs for ShopBrowse)
```

To run a step load instead:

```text
/jmeter-run secret-app: step from 10 to 50 users in steps of 10, 5 minutes each
```

The skill sets `LOAD_MODEL=ultimate` and the `STEP_*` settings. It never starts the test. Start it yourself with `Start_LoadTest.bat ShopBrowse`.

### `/jmeter-sla`: add or review SLA rules

Give requirements in plain language, and optionally the test name. Without a test name, the skill uses the only test settings file in `config/`.

```text
/jmeter-sla ShopBrowse: search p95 under 800 ms, every transaction p90 below 2 s, errors below 1%
```

The skill finds the real labels in the JMX, writes the rules into `sla.json` under `"tests": { "ShopBrowse": ... }`, validates them with `--check`, and prints the effective rule table.

To review the current rules without changing them:

```text
/jmeter-sla review secret-app
```

### `/jmeter-refine`: review and fix an existing plan

Attach the JMX in the chat, or name the test so the skill uses its `JMX_FILE`.

```text
/jmeter-refine testplans\secrets-test\secret-app.jmx
```

The skill reports each issue with a severity, such as:

```text
[High]   Login request has no response assertion: a 200 error page would pass.
[Medium] Transaction label "Search ${term}" contains a variable value; use "Search".
[Low]    View Results Tree listener is enabled.
```

It fixes the issues that the plan or your responses support, asks about the rest, and lists any `sla.json` rules that refer to a renamed label.

### `/jmeter-analyze`: analyze runs

Use `single` for one run, `compare` for two, and `daily` for a day's runs. A test reference can be a run folder, a plan path, or a test name with an optional `@` date.

```text
/jmeter-analyze single secret-app
/jmeter-analyze single 20261230-115758-secret-app
```

```text
/jmeter-analyze compare secret-app@20261229 secret-app@20261230
```

The first compares the latest run of `secret-app` with nothing else. The second compares the 29 December run (baseline) with the 30 December run.

```text
/jmeter-analyze daily 20261230 secret-app
```

Each run of that day is compared with its previous matching run. Recommendations are ranked by priority, and each one cites the evidence (for example, the p90 values from the report).

## Related files

- [config/_template.cfg](../../config/_template.cfg): the settings file template.
- [sla.json](../../sla.json): the SLA rules, including the `_help` key that describes the rule format.
- [README.md](../../README.md): the "Settings files", "Secrets", "Multiple user accounts" and "SLAs" sections.
- [Start_LoadTest.bat](../../Start_LoadTest.bat) and [start_loadtest.sh](../../start_loadtest.sh): the launchers.
