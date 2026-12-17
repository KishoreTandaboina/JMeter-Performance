---
name: jmeter-refine
description: Refine a JMeter test plan with Copilot
disable-model-invocation: true
---
# Refine a JMeter test plan

Inspect the JMX file provided in this chat and its relevant supporting files. Identify missing
assertions, correlation, regular expressions, test data, configuration and load-model issues.
Ask for response examples or expected behavior before inventing assertions or extractors.
Preserve the intended behavior, credentials handling, existing settings and valid JMeter
test-element/hashTree structure. Make targeted changes and summarize them, including assumptions
and any required plugins or data files. Do not run the plan.

If no plan is attached, use `JMX_FILE` from the test's settings file (`testplans/<App>/config/<TestName>.cfg`) and say
so; ask which test if there are several.

## Review checklist

Report each issue found with its severity (High, Medium or Low), then fix it if the fix is
supported by the plan, the user's request or supplied responses; otherwise list it as a question.

- **Assertions:** every request checks the response code and content that proves success. Without
  them, an error page with HTTP 200 counts as a pass.
- **Correlation:** dynamic values (session IDs, CSRF tokens, IDs from earlier responses) are
  extracted and reused, not hard-coded from a recording.
- **Labels:** business steps are wrapped in Transaction Controllers with stable labels. Labels do
  not contain variable values (they fragment results and break SLA matching in `sla.json`). If
  you rename a label, list the `sla.json` rules that referred to the old name.
- **Think time:** timers exist where real users pause, and are excluded from transaction times.
- **Test data:** CSV Data Set Configs use paths relative to the plan's folder, not absolute paths
  on one machine; the file exists; sharing mode, recycle and stop-on-EOF fit the test.
- **Load model:** one standard Thread Group whose settings the test's settings file can override, or
  an Ultimate Thread Group for step loads (needs `jmeter-plugins-casutg`). Flag other plugin
  thread groups, because the settings file cannot change their load.
- **Sessions and caching:** an HTTP Cookie Manager for logged-in flows, a Cache Manager where
  browsers would cache, and `SAME_USER_ON_EACH_ITERATION` that matches the login design.
- **Listeners:** View Results Tree, Aggregate Report and similar listeners are disabled for load
  runs; the runner records results itself.
- **Efficiency:** prefer built-in components and Groovy JSR223 with caching over BeanShell; avoid
  saving response data.

## Secrets

Flag any secret that is a literal value, or that is sent in a URL query string or logged by a
script. Never repeat secret values. Replace literal secrets with `${__P(name)}` and list the
property names the user must add to their secrets file (see README "Secrets", or run
`/jmeter-secrets` for the full setup).

## Verify and hand over

1. Check that the plan still parses, its data files exist, and review any remaining secret
   warnings: `python tools/jmeter_tool.py --config testplans/<App>/config/<TestName>.cfg --check` (or
   `python tools/jmeter_tool.py <plan> --check` when the plan has no settings file).
2. Summarize the changes by element name, the issues left open with their questions, and any new
   data files, properties or plugins.
3. Suggest the next steps: review the plan in JMeter; `/jmeter-sla` if labels changed;
   `/jmeter-run` to configure and preflight the next run.
