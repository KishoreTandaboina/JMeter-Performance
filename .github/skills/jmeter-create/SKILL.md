---
name: jmeter-create
description: Create a JMeter test plan with Copilot
disable-model-invocation: true
---
# Create a JMeter test plan

Create a JMeter JMX test plan from the requirements and any reference files provided in this chat.
Ask for missing target, request, authentication, data, load and expected-result details rather
than inventing them. Do not embed credentials. Include meaningful assertions and correlation
extractors only when supported by the supplied requirements or response examples. Preserve valid
JMeter test-element/hashTree structure and use compatible built-in components unless requested
otherwise. Explain assumptions and any required plugins or data files. Do not run the plan.

## Workspace conventions

Follow these so the plan works with the launchers, `sla.json` and `/jmeter-analyze`:

- Each application has its own folder, `testplans/<App>/` (for example `testplans/Shop/`), holding
  its plans, a `data/` folder and a `config/` folder. Ask which application the plan belongs to if
  it is unclear, and reuse its folder when it exists.
- Save plans as `testplans/<App>/<TestName>.jmx` and test data under `testplans/<App>/data/`. Do not
  overwrite an existing plan without asking.
- Create the test's settings file `testplans/<App>/config/<TestName>.cfg` by copying `config/_template.cfg`: set
  `JMX_FILE=testplans/<App>/<TestName>.jmx`, `TEST_NAME=<TestName>` and the load the user asked for (or
  modest defaults). Use forward slashes. `TEST_NAME` names the reports and selects SLAs.
- Use one standard Thread Group. The settings file replaces its users, ramp-up, duration and loops
  for each run (or runs it as a step load with `LOAD_MODEL=ultimate`), so set modest defaults in
  the plan, such as 1 user and 1 iteration, rather than the real load.
- Wrap each business step in a Transaction Controller with a stable, descriptive label (for
  example `UT_<App>_<Step>`, "Generate parent sample" on, timers excluded). SLAs and analysis use
  these labels. Keep variable values out of labels.
- Put shared settings in HTTP Request Defaults (protocol, host) and an HTTP Header Manager. Add an
  HTTP Cookie Manager for sessions, and a Cache Manager to model browser caching.
- Add think time with a timer (for example a Uniform Random Timer in a Flow Control Action between
  steps), unless the requirements say otherwise.
- Add assertions to each request: response code, plus content that proves the right page or data
  came back.
- Reference test data with paths relative to the plan's folder (for example
  `data/search_terms.csv`), never absolute paths. Note any data file the user must create,
  and keep personal data out of data files.
- Disable listeners such as View Results Tree and Aggregate Report (`enabled="false"`). The runner
  records results itself.

## Secrets (passwords, API keys, tokens, client secrets, private keys)

- Never put secret values in the JMX, CSV files or chat output. Read each one with `${__P(name)}`.
- Use dotted, test-prefixed names, for example `${__P(petstore.password)}`.
- Send secrets in headers or request bodies, never in URL query strings. The URL is saved in the
  results.
- Do not log secrets from JSR223 scripts or include them in sampler labels.
- List the property names the plan needs, so the user can add them to their secrets file (see
  README "Secrets", or run `/jmeter-secrets`).

## Verify and hand over

1. Check the plan, its data files and secret warnings with the runner's environment check:
   `python tools/jmeter_tool.py --config testplans/<App>/config/<TestName>.cfg --check`
   Fix any `FAIL` for the plan or its files, and explain any `WARN`.
2. Summarize the plan: thread group defaults, transactions and requests, assertions, extractors,
   timers, data files, required properties and plugins, the settings file, and assumptions.
3. List the next steps: open the plan in JMeter to review it; `/jmeter-secrets` if it needs
   secrets; `/jmeter-sla` to add SLAs for its transaction labels; `/jmeter-run` to adjust the load
   and preflight the run; then `Start_LoadTest.bat <TestName>`.
