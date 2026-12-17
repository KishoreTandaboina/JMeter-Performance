import csv
import json
import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from openpyxl import load_workbook

import jmeter_tool


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def write_jtl(self, rows):
        path = self.root / "results.jtl"
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["timeStamp", "elapsed", "label", "success"])
            writer.writerows(rows)
        return path

    def fake_jmeter(self, command, cwd, check):
        Path(command[command.index("-j") + 1]).write_text("log\n", encoding="utf-8")
        if "-g" in command:
            dashboard = Path(command[command.index("-o") + 1])
            dashboard.mkdir()
            (dashboard / "index.html").write_text(
                '<html><head><link href="content/dashboard.css"></head><body>Dashboard</body></html>',
                encoding="utf-8",
            )
            (dashboard / "statistics.json").write_text("{}", encoding="utf-8")
        else:
            jtl = Path(command[command.index("-l") + 1])
            jtl.write_text("timeStamp,elapsed,label,success\n1000,100,request,true\n", encoding="utf-8")
        return SimpleNamespace(returncode=0)

    @staticmethod
    def run_dirs(output):
        return list((output / "excel-html-reports").iterdir())

    @staticmethod
    def execution_log(output):
        log, = (output / "execution-logs").glob("JM_Logs_*.txt")
        return log.read_text(encoding="utf-8")

    def test_metrics_and_reports_handle_failures_and_untrusted_labels(self):
        path = self.write_jtl([
            (1000, 100, "=1+1", "true"),
            (1100, 300, "=1+1", "false"),
            (1000, 200, "<script>", "true"),
        ])
        rows, failures = jmeter_tool.read_results(path)
        self.assertEqual(failures, 1)
        group = next(row for row in rows if row[0] == "=1+1")
        self.assertEqual(group[1:10], [2, 1, 50, 200, 100, 300, 300, 300, 300])
        self.assertEqual(group[10], 5)
        self.assertEqual(rows[-1][1:4], [3, 1, 100 / 3])
        jmeter_tool.write_workbook(self.root, rows, "20261214-120000-test-all")
        workbook = load_workbook(self.root / "20261214-120000-test-all.xlsx", data_only=False)
        self.addCleanup(workbook.close)
        self.assertEqual(workbook["Summary"]["A3"].value, "'=1+1")

    def test_dashboard_links_to_native_files_and_discards_generator_log_on_success(self):
        jtl = self.write_jtl([(1, 1, "request", "true")])
        run_log = self.root / "run-jmeter.log"
        run_log.write_text("test run log\n", encoding="utf-8")
        with patch("jmeter_tool.subprocess.run", side_effect=self.fake_jmeter) as process:
            report = jmeter_tool.write_dashboard("jmeter", jtl, self.root, "20261214-test-all", run_log)
        self.assertIn('<base href="dashboard/">', report.read_text(encoding="utf-8"))
        self.assertTrue((self.root / "dashboard" / "index.html").is_file())
        generator_log = self.root / "dashboard-generator.log"
        self.assertEqual(process.call_args.args[0][1:7], [
            "-g", str(jtl), "-o", str(self.root / "dashboard"), "-j", str(generator_log),
        ])
        self.assertNotIn("-Jjmeter.save.saveservice.timestamp_format=ms", process.call_args.args[0])
        self.assertFalse(generator_log.exists())
        self.assertEqual(run_log.read_text(encoding="utf-8"), "test run log\n")

    def test_dashboard_generation_failures_are_reported_with_generator_log(self):
        jtl = self.write_jtl([(1, 1, "request", "true")])
        run_log = self.root / "run-jmeter.log"
        run_log.write_text("test run log\n", encoding="utf-8")

        def failing_generator(command, cwd, check):
            Path(command[command.index("-j") + 1]).write_text("ERROR report generation failed\n", encoding="utf-8")
            return SimpleNamespace(returncode=1)

        with patch("jmeter_tool.subprocess.run", side_effect=failing_generator):
            with self.assertRaisesRegex(ValueError, "dashboard generation exited with code 1"):
                jmeter_tool.write_dashboard("jmeter", jtl, self.root, "report", run_log)
        text = run_log.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("test run log\n"))
        self.assertIn("===== HTML dashboard generation log =====\nERROR report generation failed", text)
        self.assertFalse((self.root / "dashboard-generator.log").exists())
        with patch("jmeter_tool.subprocess.run", return_value=SimpleNamespace(returncode=0)):
            with self.assertRaisesRegex(ValueError, "dashboard output is incomplete"):
                jmeter_tool.write_dashboard("jmeter", jtl, self.root, "report", run_log)
        self.assertFalse((self.root / "report.html").exists())

    def test_bad_and_empty_results_are_rejected(self):
        for records in ([], [(1, -1, "request", "true")], [(1, 1, "request", "maybe")]):
            with self.subTest(records=records), self.assertRaises(ValueError):
                jmeter_tool.read_results(self.write_jtl(records))

    def test_zero_duration_throughput_is_not_infinite(self):
        rows, _ = jmeter_tool.read_results(self.write_jtl([(1, 0, "request", "true")]))
        self.assertIsNone(rows[0][-1])

    def test_run_requires_confirmation_and_reports_sample_failures(self):
        plan = self.root / "plan.jmx"
        plan.write_text("<jmeterTestPlan/>", encoding="utf-8")
        output = self.root / "output"
        with patch("jmeter_tool.shutil.which", return_value="jmeter"), \
             patch("builtins.input", return_value="no"), \
             patch("jmeter_tool.subprocess.run") as process:
            self.assertEqual(jmeter_tool.run(plan, None, output), 1)
            process.assert_not_called()
            self.assertFalse(output.exists())

        def fake_jmeter(command, cwd, check):
            if "-g" in command:
                return self.fake_jmeter(command, cwd, check)
            jtl = Path(command[command.index("-l") + 1])
            jtl.write_text("timeStamp,elapsed,label,success\n1000,100,request,false\n", encoding="utf-8")
            return type("Result", (), {"returncode": 0})()

        with patch("jmeter_tool.shutil.which", return_value="jmeter"), \
             patch("builtins.input", return_value="RUN"), \
             patch("jmeter_tool.subprocess.run", side_effect=fake_jmeter):
            self.assertEqual(jmeter_tool.run(plan, None, output), 1)
        run_dir, = self.run_dirs(output)
        self.assertRegex(run_dir.name, r"^\d{8}-\d{6}-plan$")
        html_report, = run_dir.glob("*.html")
        self.assertRegex(html_report.name, r"^\d{8}-\d{6}-plan-all\.html$")
        self.assertTrue(html_report.with_suffix(".xlsx").is_file())
        self.assertTrue(html_report.with_suffix(".jtl").is_file())
        self.assertIn("Outcome: FAILED: 1 sample(s) failed", self.execution_log(output))

    def test_jmeter_process_failure_is_not_reported_as_success(self):
        plan = self.root / "plan.jmx"
        plan.write_text("<jmeterTestPlan/>", encoding="utf-8")

        def fake_jmeter(command, cwd, check):
            if "-g" in command:
                return self.fake_jmeter(command, cwd, check)
            jtl = Path(command[command.index("-l") + 1])
            jtl.write_text("timeStamp,elapsed,label,success\n1000,100,request,true\n", encoding="utf-8")
            return type("Result", (), {"returncode": 2})()

        with patch("jmeter_tool.shutil.which", return_value="jmeter"), \
             patch("builtins.input", return_value="RUN"), \
             patch("jmeter_tool.subprocess.run", side_effect=fake_jmeter):
            self.assertEqual(jmeter_tool.run(plan, None, self.root / "output"), 1)
        run_dir, = self.run_dirs(self.root / "output")
        self.assertEqual(len(list(run_dir.glob("*.xlsx"))), 1)

    def test_explicit_report_names_and_same_second_runs(self):
        plan = self.root / "plan.jmx"
        plan.write_text("<jmeterTestPlan/>", encoding="utf-8")
        output = self.root / "output"

        with patch("jmeter_tool.shutil.which", return_value="jmeter"), \
             patch("builtins.input", return_value="RUN"), \
             patch("jmeter_tool.subprocess.run", side_effect=self.fake_jmeter), \
             patch("jmeter_tool.datetime") as clock:
            clock.now.return_value.strftime.return_value = "20261214-120000"
            for _ in range(2):
                self.assertEqual(jmeter_tool.main([
                    str(plan), "--output", str(output), "--spec-id", "2611-001",
                    "--label", "../smoke test",
                ]), 0)
        directories = self.run_dirs(output)
        self.assertEqual(sorted(directory.name for directory in directories),
                         ["20261214-120000-2611-001", "20261214-120000-2611-001-2"])
        for directory in directories:
            self.assertTrue((directory / "20261214-120000-2611-001-smoke-test.html").is_file())
            self.assertTrue((directory / "20261214-120000-2611-001-smoke-test.xlsx").is_file())
            self.assertTrue((directory / "20261214-120000-2611-001-smoke-test.jtl").is_file())
        log = self.execution_log(output)
        self.assertEqual(log.count("START OF JMETER LOAD TEST"), 2)
        self.assertEqual(log.count("END OF JMETER LOAD TEST"), 2)
        self.assertEqual(log.count("Outcome: PASSED"), 2)
        self.assertIn("Test Name: 2611-001", log)
        self.assertIn("Samples: 1, Failures: 0", log)
        for directory in directories:
            self.assertEqual(list(directory.glob("*.log")), [])
        base = "20261214-120000-2611-001-smoke-test"
        logs = sorted(path.name for path in (output / "execution-logs").iterdir())
        self.assertEqual(logs, [f"{base}-2-jmeter.log", f"{base}-jmeter.log", "JM_Logs_20261214-120000.txt"])
        self.assertNotIn("Dashboard Log", log)
        self.assertIn(f"JMeter Log: {output.resolve() / 'execution-logs' / (base + '-jmeter.log')}", log)

    def test_execution_log_records_runs_that_error(self):
        plan = self.root / "plan.jmx"
        plan.write_text("<jmeterTestPlan/>", encoding="utf-8")
        output = self.root / "output"
        with patch("jmeter_tool.shutil.which", return_value="jmeter"), \
             patch("builtins.input", return_value=" RUN "), \
             patch("jmeter_tool.subprocess.run", return_value=SimpleNamespace(returncode=3)):
            self.assertEqual(jmeter_tool.main([str(plan), "--output", str(output)]), 1)
        log = self.execution_log(output)
        self.assertIn("JMeter Exit Code: 3", log)
        self.assertIn("Outcome: ERROR: JMeter exited with code 3 without creating results", log)
        self.assertIn("END OF JMETER LOAD TEST", log)

    def test_errors_in_the_jmeter_log_fail_a_run_whose_samples_passed(self):
        plan = self.root / "plan.jmx"
        plan.write_text("<jmeterTestPlan/>", encoding="utf-8")
        output = self.root / "output"

        def broken_script(command, cwd, check):
            result = self.fake_jmeter(command, cwd, check)
            if "-n" in command:
                Path(command[command.index("-j") + 1]).write_text(
                    "2026-12-17 13:18:54,185 INFO o.a.j.JMeter: started\n"
                    "2026-12-17 13:18:54,186 ERROR o.a.j.JMeter: Uncaught exception in thread ThreadGroup 1-1\n"
                    "BUG! exception in phase 'semantic analysis'\n", encoding="utf-8")
            return result

        with patch("jmeter_tool.shutil.which", return_value="jmeter"), \
             patch("jmeter_tool.subprocess.run", side_effect=broken_script), patch("sys.stderr"):
            self.assertEqual(jmeter_tool.main([str(plan), "--output", str(output), "--confirm", "RUN"]), 1)
        log = self.execution_log(output)
        self.assertIn("JMeter Log Errors: 1, first: o.a.j.JMeter: Uncaught exception in thread ThreadGroup 1-1", log)
        self.assertIn("Outcome: FAILED: JMeter logged 1 error(s)", log)

    def test_jmeter_path_environment_variable_is_used_unless_overridden(self):
        plan = self.root / "plan.jmx"
        plan.write_text("<jmeterTestPlan/>", encoding="utf-8")
        for argument, expected in ((None, r"C:\jm\jmeter.bat"), (r"D:\other\jmeter.bat", r"D:\other\jmeter.bat")):
            with self.subTest(argument=argument), \
                 patch.dict(os.environ, {"JMETER_PATH": r'"C:\jm\jmeter.bat"'}), \
                 patch("jmeter_tool.shutil.which", return_value="jmeter") as which, \
                 patch("builtins.input", return_value="no"):
                self.assertEqual(jmeter_tool.run(plan, argument, self.root / "output"), 1)
                which.assert_called_once_with(expected)

    def test_invalid_report_name_is_rejected_before_execution(self):
        plan = self.root / "plan.jmx"
        plan.write_text("<jmeterTestPlan/>", encoding="utf-8")
        for value in ("...", " ", "a" * 81):
            with self.subTest(value=value), patch("jmeter_tool.subprocess.run") as process:
                self.assertEqual(jmeter_tool.main([str(plan), "--label", value]), 1)
                process.assert_not_called()

    THREAD_GROUP_PLAN = """<?xml version="1.0" encoding="UTF-8"?>
<jmeterTestPlan version="1.2"><hashTree><TestPlan testclass="TestPlan" testname="Plan"/><hashTree>
<ThreadGroup guiclass="ThreadGroupGui" testclass="ThreadGroup" testname="TG">
  <intProp name="ThreadGroup.num_threads">1</intProp>
  <intProp name="ThreadGroup.ramp_time">1</intProp>
  <longProp name="ThreadGroup.duration">240</longProp>
  <stringProp name="ThreadGroup.on_sample_error">continue</stringProp>
  <elementProp name="ThreadGroup.main_controller" elementType="LoopController" testclass="LoopController">
    <stringProp name="LoopController.loops">1</stringProp>
    <boolProp name="LoopController.continue_forever">false</boolProp>
  </elementProp>
</ThreadGroup><hashTree/></hashTree></hashTree></jmeterTestPlan>
"""

    def test_load_settings_override_every_thread_group_field_without_changing_plan(self):
        plan = self.root / "plans" / "plan.jmx"
        plan.parent.mkdir()
        plan.write_text(self.THREAD_GROUP_PLAN, encoding="utf-8")
        original = plan.read_bytes()
        output = self.root / "output"
        seen = {}

        def fake_jmeter(command, cwd, check):
            if "-n" in command:
                executed = Path(command[command.index("-t") + 1])
                seen["path"], seen["xml"] = executed, executed.read_text(encoding="utf-8")
            return self.fake_jmeter(command, cwd, check)

        with patch("jmeter_tool.shutil.which", return_value="jmeter"), \
             patch("builtins.input", return_value="RUN"), \
             patch("jmeter_tool.subprocess.run", side_effect=fake_jmeter):
            self.assertEqual(jmeter_tool.main([
                str(plan), "--output", str(output), "--on-sample-error", "StopThread", "--threads", "2",
                "--ramp-up", "4", "--loops", "INFINITE", "--same-user-on-each-iteration", "false",
                "--delay-thread-creation", "true", "--thread-lifetime", "true", "--duration", "120",
                "--startup-delay", "5",
            ]), 0)

        self.assertEqual(plan.read_bytes(), original)
        self.assertEqual(seen["path"].parent, plan.resolve().parent)
        self.assertRegex(seen["path"].name, r"^\.plan\.[0-9a-f]{8}\.effective\.jmx$")
        self.assertFalse(seen["path"].exists())
        run_dir, = self.run_dirs(output)
        effective, = run_dir.glob("*.jmx")
        self.assertEqual(effective.read_text(encoding="utf-8"), seen["xml"])

        group = ET.fromstring(seen["xml"]).find(".//ThreadGroup")
        values = {}
        for child in group.iter():
            name = child.get("name")
            if name and child.tag.endswith("Prop") and child.tag != "elementProp":
                self.assertNotIn(name, values, f"duplicate property {name}")
                values[name] = child.text
        self.assertEqual(values, {
            "ThreadGroup.num_threads": "2", "ThreadGroup.ramp_time": "4", "ThreadGroup.duration": "120",
            "ThreadGroup.on_sample_error": "stopthread", "LoopController.loops": "-1",
            "LoopController.continue_forever": "false", "ThreadGroup.same_user_on_next_iteration": "false",
            "ThreadGroup.delayedStart": "true", "ThreadGroup.scheduler": "true", "ThreadGroup.delay": "5",
        })
        self.assertIn("Load Profile: TG: users=2, ramp-up=4s, loops=infinite", self.execution_log(output))

    def test_unsafe_or_impossible_load_settings_are_rejected_before_execution(self):
        plan = self.root / "plan.jmx"
        no_duration = self.THREAD_GROUP_PLAN.replace('<longProp name="ThreadGroup.duration">240</longProp>', "")
        cases = {
            "infinite without lifetime": (self.THREAD_GROUP_PLAN, ["--loops", "infinite"]),
            "lifetime without duration": (no_duration, ["--thread-lifetime", "true"]),
            "no thread group": ("<jmeterTestPlan/>", ["--threads", "2"]),
        }
        for name, (xml, arguments) in cases.items():
            plan.write_text(xml, encoding="utf-8")
            with self.subTest(name), patch("builtins.input") as prompt, \
                 patch("jmeter_tool.shutil.which", return_value="jmeter"), \
                 patch("jmeter_tool.subprocess.run") as process:
                self.assertEqual(jmeter_tool.main([str(plan), "--output", str(self.root / "out"), *arguments]), 1)
                prompt.assert_not_called()
                process.assert_not_called()

    def test_user_properties_file_is_added_to_test_run_and_dashboard(self):
        plan = self.root / "plan.jmx"
        plan.write_text("<jmeterTestPlan/>", encoding="utf-8")
        properties = self.root / "user.properties"
        properties.write_text("jmeter.reportgenerator.exporter.html.series_filter=^(Home)$\n", encoding="utf-8")
        output = self.root / "output"
        with patch("jmeter_tool.shutil.which", return_value="jmeter"), \
             patch("builtins.input", return_value="RUN"), \
             patch("jmeter_tool.subprocess.run", side_effect=self.fake_jmeter) as process:
            self.assertEqual(jmeter_tool.main([
                str(plan), "--output", str(output), "--user-properties", f'"{properties}"',
            ]), 0)
        commands = [call.args[0] for call in process.call_args_list]
        self.assertEqual([command[1] for command in commands], ["-n", "-g"])
        for command in commands:
            self.assertEqual(command[command.index("-q") + 1], str(properties.resolve()))
        self.assertIn(f"User Properties: {properties.resolve()}", self.execution_log(output))

        with patch("jmeter_tool.shutil.which", return_value="jmeter"), \
             patch("builtins.input", return_value="RUN"), \
             patch("jmeter_tool.subprocess.run", side_effect=self.fake_jmeter) as process:
            self.assertEqual(jmeter_tool.main([str(plan), "--output", str(output), "--user-properties", ""]), 0)
        for call in process.call_args_list:
            self.assertNotIn("-q", call.args[0])

    def test_secrets_file_is_used_for_the_test_run_only_and_values_are_never_logged(self):
        plan = self.root / "plan.jmx"
        plan.write_text("<jmeterTestPlan/>", encoding="utf-8")
        secrets = self.root / "private" / "plan.secrets.properties"
        secrets.parent.mkdir()
        secrets.write_text("app.password=TopSecretValue\n", encoding="utf-8")
        output = self.root / "output"
        with patch("jmeter_tool.shutil.which", return_value="jmeter"), \
             patch("builtins.input", return_value="RUN"), \
             patch("jmeter_tool.subprocess.run", side_effect=self.fake_jmeter) as process:
            self.assertEqual(jmeter_tool.main([str(plan), "--output", str(output), "--secrets", str(secrets)]), 0)
        run_command, dashboard_command = (call.args[0] for call in process.call_args_list)
        self.assertEqual(run_command[run_command.index("-q") + 1], str(secrets.resolve()))
        self.assertNotIn(str(secrets.resolve()), dashboard_command)
        self.assertNotIn("TopSecretValue", " ".join(run_command))
        written = "".join(path.read_text(encoding="utf-8", errors="replace")
                          for path in output.rglob("*") if path.is_file() and path.suffix != ".xlsx")
        self.assertNotIn("TopSecretValue", written)
        self.assertIn(f"Secrets File: {secrets.resolve()}", self.execution_log(output))

    def test_missing_or_misplaced_secrets_file_is_rejected_before_execution(self):
        plan = self.root / "plan.jmx"
        plan.write_text("<jmeterTestPlan/>", encoding="utf-8")
        output = self.root / "output"
        inside_output = output / "plan.secrets.properties"
        output.mkdir()
        inside_output.write_text("a=b\n", encoding="utf-8")
        for secrets in (self.root / "missing.properties", inside_output):
            with self.subTest(str(secrets)), patch("builtins.input") as prompt, \
                 patch("jmeter_tool.subprocess.run") as process:
                self.assertEqual(jmeter_tool.main([str(plan), "--output", str(output), "--secrets", str(secrets)]), 1)
                prompt.assert_not_called()
                process.assert_not_called()

    def test_plaintext_secrets_and_secrets_in_urls_are_flagged_without_values(self):
        plan = ET.ElementTree(ET.fromstring("""<jmeterTestPlan><hashTree>
          <HeaderManager><collectionProp name="HeaderManager.headers">
            <elementProp name="a" elementType="Header"><stringProp name="Header.name">Authorization</stringProp>
              <stringProp name="Header.value">Bearer LiteralToken</stringProp></elementProp>
            <elementProp name="b" elementType="Header"><stringProp name="Header.name">X-API-Key</stringProp>
              <stringProp name="Header.value">${__P(app.api_key)}</stringProp></elementProp>
          </collectionProp></HeaderManager>
          <AuthManager><elementProp name="c" elementType="Authorization">
            <stringProp name="Authorization.username">bob</stringProp>
            <stringProp name="Authorization.password">LiteralPassword</stringProp></elementProp></AuthManager>
          <HTTPSamplerProxy testname="Search"><stringProp name="HTTPSampler.method">GET</stringProp>
            <elementProp name="HTTPsampler.Arguments" elementType="Arguments"><collectionProp name="Arguments.arguments">
              <elementProp name="k" elementType="HTTPArgument"><stringProp name="Argument.name">api_key</stringProp>
                <stringProp name="Argument.value">${__P(app.api_key)}</stringProp></elementProp>
              <elementProp name="q" elementType="HTTPArgument"><stringProp name="Argument.name">keyword</stringProp>
                <stringProp name="Argument.value">fish</stringProp></elementProp>
            </collectionProp></elementProp></HTTPSamplerProxy>
        </hashTree></jmeterTestPlan>"""))
        risks = jmeter_tool.find_secret_risks(plan)
        self.assertEqual(len(risks), 3, risks)
        text = " ".join(risks)
        for expected in ("'Authorization' has a literal value", "'Authorization.password' has a literal value",
                         "'Search' sends 'api_key' in the URL query string"):
            self.assertIn(expected, text)
        for value in ("LiteralToken", "LiteralPassword", "bob", "keyword", "X-API-Key"):
            self.assertNotIn(value, text)

    def test_missing_user_properties_file_is_rejected_before_execution(self):
        plan = self.root / "plan.jmx"
        plan.write_text("<jmeterTestPlan/>", encoding="utf-8")
        with patch("builtins.input") as prompt, patch("jmeter_tool.subprocess.run") as process:
            self.assertEqual(jmeter_tool.main([str(plan), "--user-properties", str(self.root / "missing.properties")]), 1)
            prompt.assert_not_called()
            process.assert_not_called()

    def test_invalid_load_setting_values_are_rejected(self):
        plan = self.root / "plan.jmx"
        plan.write_text(self.THREAD_GROUP_PLAN, encoding="utf-8")
        for arguments in (["--threads", "0"], ["--loops", "0"], ["--ramp-up", "-1"], ["--duration", "x"],
                          ["--on-sample-error", "retry"], ["--thread-lifetime", "maybe"],
                          ["--load-model", "ultimate"],
                          ["--load-model", "ultimate", "--step-start-users", "5", "--step-count", "2", "--threads", "2"],
                          ["--load-model", "ultimate", "--step-start-users", "5", "--step-count", "2"],
                          ["--load-model", "ultimate", "--utg-schedule", "1,0,1,1,0", "--step-count", "2"],
                          ["--load-model", "ultimate", "--utg-schedule", "1,0,1,1"],
                          ["--load-model", "ultimate", "--utg-schedule", "0,0,1,1,0"],
                          ["--load-model", "ultimate", "--utg-schedule", "1,0,0,0,0"],
                          ["--utg-schedule", "1,0,1,1,0"]):
            with self.subTest(arguments=arguments), patch("sys.stderr"), self.assertRaises(SystemExit) as raised:
                jmeter_tool.main([str(plan), *arguments])
            self.assertEqual(raised.exception.code, 2)

    # ---- Security ------------------------------------------------------------

    def test_batch_file_arguments_with_cmd_metacharacters_are_rejected(self):
        for argument in (r"C:\a%PATH%\plan.jmx", r"C:\a&calc\plan.jmx", 'C:\\a"b', r"C:\a!x!\p.jmx"):
            with self.subTest(argument=argument), self.assertRaisesRegex(ValueError, "unsafe"):
                jmeter_tool.check_command_safe([r"C:\jmeter\bin\jmeter.bat", "-t", argument])
        jmeter_tool.check_command_safe(["/opt/jmeter/bin/jmeter", "-t", "/plans/100%.jmx"])
        jmeter_tool.check_command_safe([r"C:\jmeter\bin\jmeter.bat", "-t", r"C:\My Plans\plan-1.jmx"])

    def test_plans_with_dtd_or_entities_are_rejected(self):
        plan = self.root / "plan.jmx"
        plan.write_text('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><jmeterTestPlan>&a;</jmeterTestPlan>',
                        encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "DOCTYPE or ENTITY"):
            jmeter_tool.validate_plan(plan)

    def test_literal_secrets_in_request_bodies_and_scripts_are_flagged_without_values(self):
        tree = ET.ElementTree(ET.fromstring("""<jmeterTestPlan><hashTree>
          <HTTPSamplerProxy testname="Login"><boolProp name="HTTPSampler.postBodyRaw">true</boolProp>
            <elementProp name="HTTPsampler.Arguments" elementType="Arguments"><collectionProp name="Arguments.arguments">
              <elementProp name="" elementType="HTTPArgument"><stringProp name="Argument.name"></stringProp>
                <stringProp name="Argument.value">{"user":"bob","password":"Hunter2","client_secret":"${__P(c)}"}</stringProp>
              </elementProp></collectionProp></elementProp></HTTPSamplerProxy>
          <JSR223PreProcessor testname="Token"><stringProp name="script">def apiKey = "AbC123"
log.info("token " + vars.get("token"))</stringProp></JSR223PreProcessor>
          <JSR223PreProcessor testname="Fine"><stringProp name="script">def password = props.get("app.password")</stringProp>
          </JSR223PreProcessor></hashTree></jmeterTestPlan>"""))
        risks = jmeter_tool.find_secret_risks(tree)
        text = " ".join(risks)
        self.assertEqual(len(risks), 3, risks)
        self.assertIn("'Login' request body has a literal 'password' value", text)
        self.assertIn("'Token' script assigns a literal to 'apiKey'", text)
        self.assertIn("'Token' script may log 'token'", text)
        for value in ("Hunter2", "AbC123", "client_secret", "Fine"):
            self.assertNotIn(value, text)

    # ---- Settings files, discovery and unattended runs -------------------------

    def write_settings(self, name, text):
        folder = self.root / "config"
        folder.mkdir(exist_ok=True)
        path = folder / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_settings_file_maps_to_options_for_the_chosen_load_model(self):
        with patch.dict(os.environ, {"PLANS": str(self.root)}):
            path = self.write_settings("T.cfg", "# comment\nJMX_FILE=%PLANS%/t.jmx\nTEST_NAME=T\nLOAD_MODEL=ultimate\n"
                                                "THREADS=9\nSTEP_START_USERS=5\nSTEP_COUNT=2\nSTEP_HOLD=60\n"
                                                "SAME_USER_ON_EACH_ITERATION=\"false\"\n")
            settings = jmeter_tool.read_settings(path)
        self.assertTrue(settings["JMX_FILE"].startswith(str(self.root)))
        argv = jmeter_tool.settings_to_argv(settings)
        self.assertIn("--step-start-users", argv)
        self.assertNotIn("--threads", argv)
        self.assertNotIn("--label", argv)
        self.assertEqual(argv[argv.index("--same-user-on-each-iteration") + 1], "false")
        settings["LOAD_MODEL"] = "standard"
        self.assertNotIn("--step-start-users", jmeter_tool.settings_to_argv(settings))
        bad = self.write_settings("Bad.cfg", "THREDS=5\n")
        with self.assertRaisesRegex(ValueError, "unknown setting THREDS"):
            jmeter_tool.read_settings(bad)
        legacy = self.write_settings("Legacy.cfg", "SLA_FILE=other.json\n")
        with self.assertRaisesRegex(ValueError, "SLA_FILE is no longer supported"):
            jmeter_tool.read_settings(legacy)
        old_label = self.write_settings("OldLabel.cfg", "VU=2\n")
        with self.assertRaisesRegex(ValueError, "VU is no longer supported"):
            jmeter_tool.read_settings(old_label)
        commented = self.write_settings("Commented.cfg", "LOAD_MODEL=standard # or ultimate\nDURATION= # seconds\n"
                                                         "TEST_NAME=\"Shop #1\"  # quoted\nJMX_FILE=a#b.jmx\n")
        self.assertEqual(jmeter_tool.read_settings(commented),
                         {"LOAD_MODEL": "standard", "DURATION": "", "TEST_NAME": "Shop #1", "JMX_FILE": "a#b.jmx"})

    def test_config_run_merges_local_settings_builds_label_and_skips_prompt_with_confirm(self):
        plan = self.root / "plan.jmx"
        plan.write_text(self.THREAD_GROUP_PLAN, encoding="utf-8")
        output = self.root / "out"
        self.write_settings("local.cfg", f"JMETER_PATH=C:/jm/bin/jmeter.bat\nOUTPUT_DIR={self.root / 'ignored'}\n")
        config = self.write_settings("Shop.cfg", f"JMX_FILE={plan}\nTEST_NAME=Shop\nOUTPUT_DIR={output}\nTHREADS=4\n"
                                                 "RAMP_UP=2\nLOOP_COUNT=INFINITE\nSPECIFY_THREAD_LIFETIME=true\n"
                                                 "DURATION=60\n")
        with patch("jmeter_tool.shutil.which", return_value="jmeter") as which, \
             patch("builtins.input") as prompt, \
             patch("jmeter_tool.subprocess.run", side_effect=self.fake_jmeter):
            self.assertEqual(jmeter_tool.main(["--config", str(config), "--confirm", "RUN", "--threads", "6", "--sla", ""]), 0)
        prompt.assert_not_called()
        which.assert_called_once_with("C:/jm/bin/jmeter.bat")
        run_dir, = self.run_dirs(output)
        self.assertTrue((run_dir / f"{run_dir.name}-6Users60Secs.html").is_file())
        self.assertNotIn("SLA File", self.execution_log(output))

    def test_command_line_load_model_replaces_the_settings_files_model(self):
        plan = self.root / "plan.jmx"
        plan.write_text(self.THREAD_GROUP_PLAN, encoding="utf-8")
        config = self.write_settings("Std.cfg", f"JMX_FILE={plan}\nOUTPUT_DIR={self.root / 'out'}\nTHREADS=4\n"
                                                "SPECIFY_THREAD_LIFETIME=true\nDURATION=60\nSTEP_START_USERS=9\n"
                                                "STEP_COUNT=9\nSTEP_HOLD=9\n")
        with patch("jmeter_tool.shutil.which", return_value="jmeter"), patch("builtins.input", return_value="no"), \
             patch("sys.stdout") as stdout:
            self.assertEqual(jmeter_tool.main(["--config", str(config), "--load-model", "ultimate", "--sla", "",
                                               "--step-start-users", "2", "--step-count", "2", "--step-hold", "5"]), 1)
        printed = "".join(call.args[0] for call in stdout.write.call_args_list)
        self.assertIn("Ultimate Thread Group, peak users=4", printed)
        self.assertIn("Test cancelled.", printed)

    def test_machine_settings_apply_without_a_settings_file(self):
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)
        self.write_settings("local.cfg", "JMETER_PATH=C:/tools/jmeter/bin/jmeter.bat\nTHREADS=99\n")
        plan = self.root / "plan.jmx"
        plan.write_text("<jmeterTestPlan/>", encoding="utf-8")
        with patch("jmeter_tool.shutil.which", return_value="jmeter") as which, \
             patch("builtins.input", return_value="no") as prompt:
            self.assertEqual(jmeter_tool.main([str(plan)]), 1)
        prompt.assert_called_once()
        which.assert_called_once_with("C:/tools/jmeter/bin/jmeter.bat")

    def test_jmeter_home_is_used_when_jmeter_path_is_not_set(self):
        with patch.dict(os.environ, {"JMETER_HOME": r"D:\tools\jmeter", "JMETER_PATH": ""}), \
             patch("jmeter_tool.shutil.which", return_value="found") as which:
            self.assertEqual(jmeter_tool.resolve_jmeter(None)[1], "found")
        expected = Path(r"D:\tools\jmeter") / "bin" / ("jmeter.bat" if os.name == "nt" else "jmeter")
        which.assert_called_once_with(str(expected))

    def test_check_reports_missing_jmeter_and_plan_problems(self):
        plan = self.root / "plan.jmx"
        plan.write_text(self.THREAD_GROUP_PLAN.replace("</ThreadGroup>", "</ThreadGroup><CSVDataSet testname='d'>"
                        "<stringProp name='filename'>data/missing.csv</stringProp></CSVDataSet>"), encoding="utf-8")
        with patch("jmeter_tool.shutil.which", return_value=None), patch("sys.stdout") as stdout:
            self.assertEqual(jmeter_tool.main(["--check", str(plan)]), 1)
        printed = "".join(call.args[0] for call in stdout.write.call_args_list)
        self.assertIn("[FAIL] JMeter", printed)
        self.assertIn("[FAIL] Data file: data/missing.csv not found", printed)
        self.assertIn("[OK  ] Test plan", printed)

    # ---- SLA gate -----------------------------------------------------------------

    def sla_samples(self):
        samples = []
        for second in range(0, 100):
            start = 1_000_000 + second * 1000
            samples.append({"start": start, "elapsed": 100 if second < 10 else 300, "label": "Tx", "ok": True,
                            "parent": True, "latency": 0, "connect": 0, "message": "Number of samples"})
            samples.append({"start": start, "elapsed": 90, "label": "Req", "ok": second != 50, "parent": False,
                            "latency": 80, "connect": 10, "message": "OK"})
        return samples

    def test_slas_are_evaluated_on_steady_state_with_per_label_and_missing_labels(self):
        rules = [({"name": "Tx p90", "label": "*", "rows": "transactions", "per_label": True,
                   "metric": "response_time", "percentile": 90, "max": 250}, "common"),
                 ({"name": "Errors", "label": "*", "metric": "error_pct", "max": 1}, "common"),
                 ({"name": "Server", "label": "Req", "metric": "server_time", "percentile": "avg", "max": 100}, "T"),
                 ({"name": "Rate", "label": "Req", "metric": "throughput", "min": 1}, "T"),
                 ({"name": "Gone", "label": "Missing", "metric": "error_pct", "max": 1}, "T")]
        results = jmeter_tool.evaluate_slas(self.sla_samples(), rules, [(20, 100)], 0)
        by_name = {result.name: result for result in results}
        self.assertEqual((by_name["Tx p90"].status, by_name["Tx p90"].value, by_name["Tx p90"].label), ("FAIL", 300, "Tx"))
        self.assertEqual(by_name["Errors"].status, "FAIL")
        self.assertAlmostEqual(by_name["Errors"].value, 100 / 80)
        self.assertEqual((by_name["Server"].status, by_name["Server"].value), ("PASS", 70))
        self.assertEqual(by_name["Rate"].status, "PASS")
        self.assertEqual(by_name["Gone"].status, "NOT EVALUATED")
        fastest = [({"name": "p5", "label": "Tx", "metric": "response_time", "percentile": 5, "max": 1000}, "T")]
        self.assertEqual(jmeter_tool.evaluate_slas(self.sla_samples(), fastest, [(0, 100)], 0)[0].value, 100)
        self.assertEqual(jmeter_tool.evaluate_slas(self.sla_samples(), fastest, [(20, 100)], 0)[0].value, 300)

    def test_step_load_steady_windows_skip_every_ramp(self):
        tree = ET.ElementTree(ET.fromstring(f"""<jmeterTestPlan><{jmeter_tool.UTG_CLASS} testclass="{jmeter_tool.UTG_CLASS}">
          <collectionProp name="{jmeter_tool.UTG_DATA}">
            <collectionProp name="1"><stringProp name="1">5</stringProp><stringProp name="2">0</stringProp>
              <stringProp name="3">10</stringProp><stringProp name="4">110</stringProp><stringProp name="5">10</stringProp></collectionProp>
            <collectionProp name="2"><stringProp name="1">5</stringProp><stringProp name="2">60</stringProp>
              <stringProp name="3">10</stringProp><stringProp name="4">50</stringProp><stringProp name="5">10</stringProp></collectionProp>
          </collectionProp></{jmeter_tool.UTG_CLASS}></jmeterTestPlan>"""))
        self.assertEqual(jmeter_tool.steady_windows(tree), ([(10, 60), (70, 120)], 0))

    def test_invalid_sla_rules_stop_the_run_before_the_prompt(self):
        plan = self.root / "plan.jmx"
        plan.write_text("<jmeterTestPlan/>", encoding="utf-8")
        sla = self.root / "sla.json"
        sla.write_text('{"common": [{"name": "x", "label": "*", "metric": "latency", "max": 1}]}', encoding="utf-8")
        with patch("jmeter_tool.shutil.which", return_value="jmeter"), patch("builtins.input") as prompt, \
             patch("sys.stderr") as stderr:
            self.assertEqual(jmeter_tool.main([str(plan), "--sla", str(sla)]), 1)
        prompt.assert_not_called()
        self.assertIn("metric must be one of", "".join(call.args[0] for call in stderr.write.call_args_list))

    def test_failed_sla_fails_the_run_and_is_logged_and_added_to_excel(self):
        plan = self.root / "plan.jmx"
        plan.write_text("<jmeterTestPlan/>", encoding="utf-8")
        sla = self.root / "sla.json"
        sla.write_text(json.dumps({"common": [{"name": "Fast", "label": "request", "metric": "response_time",
                                               "percentile": 90, "max": 50}],
                                   "tests": {"plan": {"rules": [{"name": "Errors", "label": "*",
                                                                 "metric": "error_pct", "max": 1}]}}}),
                       encoding="utf-8")
        output = self.root / "output"
        with patch("jmeter_tool.shutil.which", return_value="jmeter"), \
             patch("jmeter_tool.subprocess.run", side_effect=self.fake_jmeter):
            self.assertEqual(jmeter_tool.main([str(plan), "--output", str(output), "--sla", str(sla),
                                               "--confirm", "RUN"]), 1)
        log = self.execution_log(output)
        self.assertIn("SLAs: 1/2 passed", log)
        self.assertIn("SLA: FAIL: Fast [common] request response_time p90 = 100 (threshold < 50, n=1)", log)
        self.assertIn("Outcome: FAILED: 1 SLA check(s) failed", log)
        workbook = load_workbook(next(self.run_dirs(output)[0].glob("*.xlsx")))
        self.addCleanup(workbook.close)
        self.assertEqual([cell.value for cell in workbook["SLA"]["A"]], ["Status", "FAIL", "PASS"])

    def test_step_schedule_ends_all_steps_together(self):
        rows = jmeter_tool.step_schedule(10, 5, 3, 30, 300, 10)
        self.assertEqual(rows, [(10, 0, 30, 960, 10), (5, 330, 30, 630, 10), (5, 660, 30, 300, 10)])
        self.assertEqual(jmeter_tool.schedule_totals(rows), (20, 1000))
        self.assertEqual(jmeter_tool.schedule_totals([(5, 0, 10, 20, 0), (7, 100, 0, 10, 0)]), (7, 110))

    def run_step_load(self, plan_xml, arguments):
        plan = self.root / "plan.jmx"
        plan.write_text(plan_xml, encoding="utf-8")
        original = plan.read_bytes()
        output = self.root / "output"
        seen = {}

        def fake_jmeter(command, cwd, check):
            if "-n" in command:
                seen["xml"] = Path(command[command.index("-t") + 1]).read_text(encoding="utf-8")
            return self.fake_jmeter(command, cwd, check)

        with patch("jmeter_tool.shutil.which", return_value="jmeter"), \
             patch("jmeter_tool.check_ultimate_plugin"), \
             patch("builtins.input", return_value="RUN"), \
             patch("jmeter_tool.subprocess.run", side_effect=fake_jmeter):
            self.assertEqual(jmeter_tool.main([str(plan), "--output", str(output), "--load-model", "ultimate",
                                               *arguments]), 0)
        self.assertEqual(plan.read_bytes(), original)
        return ET.fromstring(seen["xml"]), self.execution_log(output)

    @staticmethod
    def schedule_rows(group):
        data = next(child for child in group if child.get("name") == jmeter_tool.UTG_DATA)
        return [[value.text for value in row] for row in data]

    def test_step_load_runs_standard_thread_group_as_ultimate_thread_group(self):
        root, log = self.run_step_load(self.THREAD_GROUP_PLAN, [
            "--step-start-users", "10", "--step-users", "5", "--step-count", "3", "--step-ramp-up", "30",
            "--step-hold", "300", "--step-shutdown", "10", "--on-sample-error", "stopthread",
        ])
        self.assertIsNone(root.find(".//ThreadGroup"))
        group = root.find(f".//{jmeter_tool.UTG_CLASS}")
        self.assertEqual((group.get("testclass"), group.get("guiclass"), group.get("testname")),
                         (jmeter_tool.UTG_CLASS, jmeter_tool.UTG_CLASS + "Gui", "TG"))
        self.assertEqual(self.schedule_rows(group), [
            ["10", "0", "30", "960", "10"], ["5", "330", "30", "630", "10"], ["5", "660", "30", "300", "10"]])
        names = {child.get("name") for child in group}
        self.assertFalse(names & jmeter_tool.STANDARD_ONLY_PROPS)
        self.assertEqual(jmeter_tool._prop(group, "ThreadGroup.on_sample_error"), "stopthread")
        controller = next(child for child in group if child.get("name") == "ThreadGroup.main_controller")
        self.assertEqual(jmeter_tool._prop(controller, "LoopController.loops"), "-1")
        self.assertIn("Load Profile: TG: Ultimate Thread Group, peak users=20, total duration=1000s, "
                      "schedule=[10 users after 0s, startup 30s, hold 960s, shutdown 10s;", log)

    def test_utg_schedule_replaces_existing_ultimate_thread_group_rows(self):
        plan_xml = f"""<jmeterTestPlan><hashTree>
<{jmeter_tool.UTG_CLASS} testclass="{jmeter_tool.UTG_CLASS}" testname="UTG">
  <collectionProp name="{jmeter_tool.UTG_DATA}"><collectionProp name="1">
    <stringProp name="1">1</stringProp><stringProp name="2">0</stringProp><stringProp name="3">1</stringProp>
    <stringProp name="4">60</stringProp><stringProp name="5">0</stringProp></collectionProp></collectionProp>
</{jmeter_tool.UTG_CLASS}><hashTree/></hashTree></jmeterTestPlan>"""
        root, log = self.run_step_load(plan_xml, ["--utg-schedule", " 10,0,30,600,10 ; 10,330,30,270,10 "])
        group, = root.iter(jmeter_tool.UTG_CLASS)
        self.assertEqual(self.schedule_rows(group), [["10", "0", "30", "600", "10"], ["10", "330", "30", "270", "10"]])
        self.assertEqual(next(row for row in group.iter("collectionProp") if row.get("name") != jmeter_tool.UTG_DATA)
                         .find("stringProp").get("name"), str(jmeter_tool._java_hash("10")))
        self.assertIn("UTG: Ultimate Thread Group, peak users=20, total duration=640s", log)

    def test_missing_ultimate_thread_group_plugin_is_rejected_before_execution(self):
        extensions = self.root / "jmeter" / "lib" / "ext"
        extensions.mkdir(parents=True)
        executable = self.root / "jmeter" / "bin" / "jmeter.bat"
        executable.parent.mkdir()
        plan = self.root / "plan.jmx"
        plan.write_text(self.THREAD_GROUP_PLAN, encoding="utf-8")
        with patch("jmeter_tool.shutil.which", return_value=str(executable)), patch("builtins.input") as prompt, \
             patch("sys.stderr") as stderr, patch("jmeter_tool.subprocess.run") as process:
            self.assertEqual(jmeter_tool.main([str(plan), "--load-model", "ultimate", "--utg-schedule", "1,0,1,1,0"]), 1)
            prompt.assert_not_called()
            process.assert_not_called()
        self.assertIn("jmeter-plugins-casutg", "".join(call.args[0] for call in stderr.write.call_args_list))
        (extensions / "jmeter-plugins-casutg-3.1.1.jar").touch()
        jmeter_tool.check_ultimate_plugin(ET.ElementTree(ET.fromstring(
            f'<jmeterTestPlan><x testclass="{jmeter_tool.UTG_CLASS}"/></jmeterTestPlan>')), str(executable))


if __name__ == "__main__":
    unittest.main()
