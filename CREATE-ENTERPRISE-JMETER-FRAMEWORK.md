# Create the Enterprise JMeter Framework (QA)

This file is a build recipe for an AI agent. When you run it, the agent creates a
ready-to-use JMeter framework folder, `JMeter-Enterprise-Framework`, next to this
repository. The new folder has the same structure as this repository, plus a
`.env.qa` file for your QA credentials.

**You add the credentials to `.env.qa` yourself. The agent never asks for them.**

---

## Part 1: One-time prerequisites (you)

| Requirement | How to check |
|---|---|
| Windows, VS Code, and GitHub Copilot Chat (Agent mode) | Open VS Code and press `Ctrl+Alt+I` |
| Git | `git --version` |
| Python 3.10 or newer | `python --version` |
| A Java version supported by your JMeter | `java -version` |
| Apache JMeter 5.6 or newer | `jmeter --version`, or check that `JMETER_HOME` points to it |
| Custom Thread Groups plugin (only for step loads) | Install with the JMeter Plugins Manager |

---

## Part 2: Run this file (you)

1. Open this repository in VS Code.
2. Open **Copilot Chat** and choose **Agent** mode.
3. Attach this file with **Add Context**, then send this message:

   ```text
   Follow CREATE-ENTERPRISE-JMETER-FRAMEWORK.md exactly, from start to finish.
   Do not ask me for credentials or passwords; I will add them to .env.qa myself.
   Report the result when you are done.
   ```

4. Wait until the agent reports **"Framework ready"**. The agent does not run any load test.

---

## Part 3: Instructions for the agent

### Rules

- Never ask for, print, read, or store credentials. Create `.env.qa` empty, as described below.
- Use Windows PowerShell and Windows paths with backslashes.
- Never overwrite an existing folder. If the target folder already exists, stop and report it.
- Never start a load test and never run the launchers.
- Never commit to git. Only run `git init` in the new folder.

### Step 1: Resolve the paths

- `SOURCE` = the git repository root that contains this file. Get it with `git rev-parse --show-toplevel`.
- `TARGET` = `JMeter-Enterprise-Framework`, in the parent folder of `SOURCE`.
- If `TARGET` already exists, stop and report it.

### Step 2: Copy the framework structure

Copy every git-tracked file from `SOURCE`, so the folder structure is identical:

```powershell
$src = '<SOURCE>'
$dst = '<TARGET>'
New-Item -ItemType Directory -Path $dst | Out-Null
git -C $src ls-files | ForEach-Object {
    $target = Join-Path $dst $_
    New-Item -ItemType Directory -Force -Path (Split-Path $target) | Out-Null
    Copy-Item -LiteralPath (Join-Path $src $_) -Destination $target
}
git -C $dst init
```

Untracked and ignored files (`reports/`, `config/local.cfg`, `.env*`) are not copied.

The skills guide `.github/skills/README.md` may not be committed yet. If it exists in `SOURCE` and is not tracked, copy it too:

```powershell
New-Item -ItemType Directory -Force -Path (Join-Path '<TARGET>' '.github\skills') | Out-Null
Copy-Item -LiteralPath '<SOURCE>\.github\skills\README.md' -Destination '<TARGET>\.github\skills\README.md'
```

This folder also includes `config/local.cfg.example` (tracked, so it is copied), `New-SecretsFile.ps1`, `sla.json`, `config/_report.cfg`, and `tools/report_tool.py`. Nothing else needs to be created for them.

### Step 3: Add QA environment file support

**3a.** Create `TARGET\.env.qa.example` with exactly this content:

```text
# QA environment secrets, read by every test run.
# Copy this file to .env.qa and fill in the values. .env.qa is ignored by git.
# Never commit .env.qa and never paste its values into chat.
# Plans read each value as ${__P(name)}. One KEY=value per line, no spaces around "=".
# Write each backslash as \\ (for example C:\\certs\\client.pfx).
secretapp.username=
secretapp.password=
```

**3b.** Create `TARGET\.env.qa` as a copy of `.env.qa.example`. Keep the values empty.

**3c.** Create `TARGET\config\local.cfg` with exactly this content. Git ignores this file:

```text
# Machine-specific settings for this QA machine. Git ignores this file.
# Every test reads its QA secrets from .env.qa (see README "QA environment file").
SECRETS_FILE=.env.qa
# JMeter script, only if JMETER_HOME or PATH does not find it:
#JMETER_PATH=C:/apache-jmeter-5.6.3/bin/jmeter.bat
```

**3d.** Append these lines to the end of `TARGET\.gitignore`, after the `config/local.cfg` line:

```text
# QA environment file with secrets (see README "QA environment file").
.env.*
!.env.qa.example
```

**3e.** In `TARGET\README.md`, insert this section immediately before the line `## Results and logs`:

```markdown
## QA environment file (.env.qa)

Put QA credentials in `.env.qa`, in the framework folder. It uses `KEY=value`
lines, read by JMeter as a properties file. Git never commits it: `.gitignore`
ignores `.env.*` except `.env.qa.example`.

- `config/local.cfg` sets `SECRETS_FILE=.env.qa`, so every test reads it. A
  test's own settings file can override it with its own `SECRETS_FILE`.
- Plans read values as `${__P(key)}`, for example `${__P(secretapp.password)}`.
- Write each backslash as `\\`.
- The runner passes the file to the test run only. Values never appear on the
  console, in logs or in reports.
- The runner warns that the file is inside the working folder. That warning is
  expected here. Keep the file private and never copy it elsewhere.
- Other option: `/jmeter-secrets` or `New-SecretsFile.ps1` create a private file
  in `%USERPROFILE%\.jmeter-secrets\<TestName>.secrets.properties`. Use that
  instead of `.env.qa` when a test should not depend on the QA file. The
  runner uses it when no `SECRETS_FILE` is set.

```

### Step 4: Install the Python packages

```powershell
Set-Location '<TARGET>'
python -m pip install -r requirements.txt
```

### Step 5: Verify (every check must pass)

Run these in `TARGET`:

```powershell
python -m unittest discover -s tools -p "test_*.py"
git check-ignore -v .env.qa config/local.cfg
git -C '<SOURCE>' ls-files | Where-Object { -not (Test-Path -LiteralPath (Join-Path '<TARGET>' $_)) }
python tools\jmeter_tool.py --config testplans\secrets-test\config\secret-app.cfg --check
```

Expected results:

- Unit tests end with `OK`.
- `git check-ignore` prints a line for `.env.qa` and for `config/local.cfg`.
- The `git ls-files` comparison prints nothing, which means every file was copied.
- The `--check` output shows `OK` for the secrets file. A `FAIL` on the JMeter line is expected until the user sets JMeter (Part 4, step 3). Report it, but do not change the framework to hide it.

If a check fails for another reason, fix it and run the checks again.

### Step 6: Report

Tell the user, without any credential values:

1. `Framework ready` and the full path of `TARGET`.
2. The verification results from Step 5.
3. The Part 4 steps the user still has to do.

---

## Part 4: What you do next (you)

1. **Open the new framework** in VS Code:

   ```powershell
   code "<parent folder of this repository>\JMeter-Enterprise-Framework"
   ```

2. **Add your QA credentials.** Open `.env.qa` in the new folder and fill in the values:

   ```properties
   secretapp.username=<your QA user>
   secretapp.password=<your QA password>
   ```

   - Add one line for each credential a plan needs. Plans reference them as `${__P(key)}`.
   - Write each backslash as `\\`.
   - Never commit `.env.qa`. Git ignores it.

3. **Tell the framework where JMeter is.** Use one of these options:
   - Set `JMETER_HOME` and open a new terminal, for example
     `setx JMETER_HOME "C:\apache-jmeter-5.6.3"`.
   - Or uncomment and set `JMETER_PATH` in `config\local.cfg`.
   - `JMETER_HOME` is the install folder (for example `C:\apache-jmeter-5.6.3`), not its `bin` folder. `JMETER_PATH` is the `jmeter.bat` script.

4. **Check the machine and the test** (run from the framework folder):

   ```powershell
   .\Start_LoadTest.bat secret-app --check
   ```

   Every line must show `OK`. Fix any `FAIL` before you continue.

5. **Run the test.** There is no confirmation prompt. The run starts as soon as you run the launcher:

   ```powershell
   .\Start_LoadTest.bat secret-app
   ```

   Check the plan and load it prints. The window waits for a key at the end; set `NO_PAUSE=1` to skip the wait.

6. **Find the results:**
   - `reports\excel-html-reports\<run folder>`: the Excel summary, the SLA sheet and the HTML dashboard.
   - `reports\execution-logs`: the daily START and END log.

7. **Analyze and share** in Copilot Chat (Agent mode):

   ```text
   /jmeter-analyze single secret-app
   ```

   The Word report is written to `reports\analysis`, branded from `config\_report.cfg`. Send it to stakeholders. `/jmeter-analyze compare` and `/jmeter-analyze daily` cover comparisons between runs and daily summaries.

8. **Use the Copilot skills** (Agent mode, `.github\skills\`). Each skill has a README with examples in `.github\skills\README.md`:

   | Command | Use it to |
   |---|---|
   | `/jmeter-create` | Create a plan under `testplans\<App>\` from requirements |
   | `/jmeter-secrets` | Create private secrets files and check for leaks |
   | `/jmeter-run` | Set the load in a test's settings file and run it |
   | `/jmeter-sla` | Add or change SLA rules in `sla.json` |
   | `/jmeter-refine` | Improve an existing plan |
   | `/jmeter-analyze` | Create the Word report from a run |

9. **Add your own test** (optional):
   - Use `/jmeter-create` to create a plan under `testplans\<App>\`.
   - Copy `config\_template.cfg` to `testplans\<App>\config\<TestName>.cfg` and set the load.
   - Add SLA rules to `sla.json` with `/jmeter-sla`. Its `"tests"` map is keyed by test name. Secrets are added with `/jmeter-secrets`.
   - Brand the reports in `config\_report.cfg`.

10. **Commit when ready** to your own repository. `.env.qa` and `config\local.cfg` stay out of the commit.

### Troubleshooting

| Symptom | Fix |
|---|---|
| `JMeter not found` | Set `JMETER_HOME` (new terminal) or `JMETER_PATH` in `config\local.cfg`. |
| `Secrets file not found` | Check that `.env.qa` exists in the framework folder. |
| The test logs in with an empty or `1` value | A key is missing or misspelled in `.env.qa`. The plan's `${__P(...)}` name must match the key exactly. |
| `Unknown setting` | A settings file has a typo in a key name. Compare it with `config\_template.cfg`. |
| SLA failures | Read the Excel SLA sheet. A failed SLA fails the run with exit code 1. |
| `Secrets file must not be inside the output directory` | Move the file out of `reports\`. Keep `.env.qa` in the framework root. |
| Word report is missing | Run `/jmeter-analyze` after a run finishes, and check `reports\analysis`. Install the Python packages again if `python-docx` is missing. |
| Skills are not available in Copilot Chat | Open the framework folder itself in VS Code, so `.github\skills\` is loaded. |
