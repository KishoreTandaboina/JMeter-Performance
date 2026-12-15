# Test plans

Put this project's JMeter plans here, one `.jmx` per test, named after the
test (for example `Checkout_LoadTest.jmx`). Keep each plan's test data under
`data/<TestName>/` and reference it with a path relative to the plan, for
example `data/Checkout_LoadTest/products.csv`, so the plan works on every
machine.

For each plan, add a settings file `config/<TestName>.cfg` (copy
`config/_template.cfg`), and optionally SLA rules for it in `sla.json`. Then
run it with `Start_LoadTest.bat <TestName>` or `./start_loadtest.sh <TestName>`.

Never put passwords, API keys or personal data in plans or data files; see
"Secrets" in the main README. Worked examples are in `examples/`.
