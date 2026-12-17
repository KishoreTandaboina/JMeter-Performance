# Test plans

Each application under test has its own folder here, holding everything for
its tests:

```text
testplans/
  <App>/                      for example Shop, PetStore
    <TestName>.jmx            one plan per test
    data/                     test data, referenced from the plan as data/<file>
    config/<TestName>.cfg     one settings file per test (copy config/_template.cfg)
```

Reference data files with paths relative to the plan, for example
`data/products.csv`, so the plan works on every machine. Put each test's SLA
rules in the root `sla.json`, under its `TEST_NAME`. Run a test by its name:
`Start_LoadTest.bat <TestName>` or `./start_loadtest.sh <TestName>`.

Never put passwords, API keys or personal data in plans, data or settings
files; see "Secrets" in the main README.

Current applications:

| Folder | Tests | Target |
|---|---|---|
| `SampleApp/` | `SampleApp` | performancetestingpractice.com |
| `PetStore/` | `PetStore_LoadTest` | petstore.octoperf.com (public demo) |
| `Demoblaze/` | `demoblaze-test` | demoblaze.com (public demo) |
| `secrets-test/` | `secret-app` | the-internet.herokuapp.com (public practice site); login with credentials from the secrets file |

Only load public sites lightly, and only if you are allowed to. Delete an
application's folder when you no longer need it.
