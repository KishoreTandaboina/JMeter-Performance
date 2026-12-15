---
name: jmeter-secrets
description: Make a JMeter plan secret-safe and set up its private secrets and credentials files
disable-model-invocation: true
---
# Set up secrets for a JMeter test

Make sure a plan reads every password, API key, token and multi-user credential
from a private file outside the repository, as described in the README
section "Secrets". The secret values never pass through chat, the JMX, or the
repository.

## Inputs

Read these from the text after the command:

- **Plan**: the JMX to secure. Default: `JMX_FILE` in the test's settings file
  (`config/<TestName>.cfg`).
- **Test name**: names the secrets file. Default: `TEST_NAME` in that settings
  file, else the JMX file name.
- **Multiple accounts**: whether threads log in as different users from a
  credentials CSV file. Ask if the plan logs in and this is unclear.

## Steps

1. **Scan the plan.** Run the runner's own check, which names fields but never
   values:

   ```powershell
   python -c "import jmeter_tool, pathlib; [print(r) for r in jmeter_tool.find_secret_risks(jmeter_tool.validate_plan(pathlib.Path(r'<plan>')))]"
   ```

   Then read the plan for what the scan cannot see:
   - literal secrets in request bodies, JSR223 scripts, User Defined Variables,
     HTTP Authorization Manager and keystore settings;
   - secrets in sampler labels, or written to logs by scripts;
   - CSV Data Set Configs that read credentials from a file inside the
     workspace;
   - existing `${__P(...)}` names, to keep naming consistent.
2. **Fix the plan.** Make targeted edits that keep valid test-element/hashTree
   structure:
   - Replace each literal secret with `${__P(<prefix>.<name>)}`, using a short,
     dotted, test-specific prefix such as `petstore.password`.
   - Move secrets sent as URL query parameters into a header or request body.
     If the API only accepts them in the query string, leave them, warn that
     the value is saved in the results, and suggest a short-lived token.
   - Remove secrets from labels and script logging.
   - For multiple accounts, point the CSV Data Set Config at
     `${__P(credentials.csv)}` with the settings in the README section
     "Multiple user accounts" (UTF-8, `username,password`, ignore first line,
     recycle on EOF, sharing mode All threads), and use `${username}` and
     `${password}` in the login request.

   Never write the removed values anywhere: refer to them by field name only.
3. **Create the private files.** On Windows, run the script; it never
   overwrites existing files and restricts access to the current user:

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\New-SecretsFile.ps1 -TestName <TEST_NAME>
   ```

   Add `-WithCredentialsCsv` for multiple accounts. On Linux or macOS, create
   an empty file with owner-only access instead:
   `mkdir -m 700 -p ~/.jmeter-secrets && touch ~/.jmeter-secrets/<TEST_NAME>.secrets.properties && chmod 600 ~/.jmeter-secrets/<TEST_NAME>.secrets.properties`.
   Report the file paths. Do not open, read or edit the created files.
4. **Verify.** Re-run the scan from step 1 and confirm that it prints nothing,
   or explain each remaining warning. Then run
   `python jmeter_tool.py --config config/<TestName>.cfg --check` (or
   `python jmeter_tool.py <plan> --check`): the plan must parse and the
   `Secrets file` line must be `OK`. Check that `.gitignore` covers any
   secrets-like file inside the workspace, and flag any that is not covered.
5. **Hand over.** List:
   - the changes made to the plan, by element name;
   - every property name the user must add to the secrets file, as
     `name=` lines without values;
   - the user's steps:
     1. Open `~/.jmeter-secrets/<TEST_NAME>.secrets.properties`
        (`%USERPROFILE%\.jmeter-secrets\...` on Windows) in an editor and add
        the listed `name=value` lines (write each backslash as `\\`).
     2. For multiple accounts, fill in
        `~/.jmeter-secrets/<TEST_NAME>.credentials.csv`, one
        `username,password` row per account.
     3. Change any secret that was in the plan before, because it may already
        be in version control or old results.
     4. Run the test with `/jmeter-run` or `Start_LoadTest.bat <TestName>`. The
        runner passes the secrets file automatically when it exists; set
        `SECRETS_FILE` in the settings file or `JMETER_SECRETS` for another
        location.

## Rules

- Never ask for, display, store or repeat secret values, including values found
  in the plan. If the user pastes one, do not repeat it, and advise them to
  change it.
- Never open secrets files or credentials CSV files, inside or outside the
  workspace.
- Change only the plan, and create files only through `New-SecretsFile.ps1` (or
  the owner-only `mkdir`/`touch`/`chmod` command on Linux and macOS).
- Do not run the test.
