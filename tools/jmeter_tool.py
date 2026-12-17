#!/usr/bin/env python3
"""Run an approved JMeter plan and produce HTML and Excel summaries."""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


@dataclass
class Samples:
    elapsed: list[int] = field(default_factory=list)
    failures: int = 0
    first_start: int | None = None
    last_end: int | None = None

    def add(self, start: int, elapsed: int, success: bool) -> None:
        self.elapsed.append(elapsed)
        self.failures += not success
        self.first_start = start if self.first_start is None else min(self.first_start, start)
        end = start + elapsed
        self.last_end = end if self.last_end is None else max(self.last_end, end)

    def row(self, label: str) -> list:
        durations = sorted(self.elapsed)
        count = len(durations)
        duration_ms = self.last_end - self.first_start

        def percentile(value: float) -> int:
            return durations[math.ceil(value * count) - 1]

        return [
            label, count, self.failures, self.failures * 100 / count,
            sum(durations) / count, durations[0], percentile(0.90),
            percentile(0.95), percentile(0.99), durations[-1],
            count * 1000 / duration_ms if duration_ms else None,
        ]


HEADERS = [
    "Label", "Samples", "Failures", "Error %", "Average ms", "Min ms",
    "P90 ms", "P95 ms", "P99 ms", "Max ms", "Throughput samples/sec",
]


def read_results(path: Path) -> tuple[list[list], int]:
    groups: dict[str, Samples] = defaultdict(Samples)
    total = Samples()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"timeStamp", "elapsed", "label", "success"}
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise ValueError(f"JTL is missing required columns: {', '.join(sorted(required))}")
        for line, record in enumerate(reader, 2):
            try:
                start = int(record["timeStamp"])
                elapsed = int(record["elapsed"])
                success_text = record["success"].strip().lower()
                if start < 0 or elapsed < 0 or success_text not in {"true", "false"}:
                    raise ValueError("invalid timestamp, elapsed, or success")
                label = record["label"]
                if label is None:
                    raise ValueError("missing label")
            except (ValueError, TypeError, AttributeError) as exc:
                raise ValueError(f"Invalid JTL row {line}: {exc}") from exc
            success = success_text == "true"
            groups[label].add(start, elapsed, success)
            total.add(start, elapsed, success)
    if not total.elapsed:
        raise ValueError("JTL contains no samples; no report can be produced")
    rows = [groups[label].row(label) for label in sorted(groups)]
    rows.append(total.row("TOTAL"))
    return rows, total.failures


def excel_value(value: object) -> object:
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def write_workbook(output: Path, rows: list[list], report_name: str, sla_results: list | None = None) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Summary"
    sheet.append(HEADERS)
    for row in rows:
        sheet.append([excel_value(value) for value in row])
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E78")
        cell.alignment = Alignment(wrap_text=True)
    sheet.freeze_panes = "B2"
    sheet.auto_filter.ref = sheet.dimensions
    for index, header in enumerate(HEADERS, 1):
        sheet.column_dimensions[get_column_letter(index)].width = max(14, min(30, len(header) + 2))
    for row in sheet.iter_rows(min_row=2):
        for cell in row[3:]:
            cell.number_format = "0.00"
    if sla_results:
        sla_sheet = workbook.create_sheet("SLA")
        sla_headers = ["Status", "Rule", "Source", "Label", "Metric", "Threshold", "Value", "Samples", "Note"]
        sla_sheet.append(sla_headers)
        for result in sla_results:
            sla_sheet.append([excel_value(value) for value in (
                result.status, result.name, result.source, result.label, result.metric, result.threshold,
                None if result.value is None else round(result.value, 2), result.count, result.note)])
        fills = {"PASS": "C6EFCE", "FAIL": "FFC7CE", "NOT EVALUATED": "FFEB9C"}
        for cell in sla_sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1F4E78")
        for row in sla_sheet.iter_rows(min_row=2):
            row[0].fill = PatternFill("solid", fgColor=fills.get(row[0].value, "FFFFFF"))
        for index, width in enumerate((14, 24, 18, 28, 20, 14, 10, 10, 34), 1):
            sla_sheet.column_dimensions[get_column_letter(index)].width = width
    workbook.save(output / f"{report_name}.xlsx")


def write_dashboard(executable: str, jtl: Path, output: Path, report_name: str, log: Path,
                    user_properties: Path | None = None) -> Path:
    """Build JMeter's HTML dashboard; its generator log is appended to ``log`` only if generation fails."""
    dashboard = output / "dashboard"
    generator_log = output / "dashboard-generator.log"
    command = [
        executable, "-g", str(jtl), "-o", str(dashboard), "-j", str(generator_log),
        "-Jjmeter.save.saveservice.default_delimiter=,",
        f"-Jjmeter.reportgenerator.temp_dir={output / 'dashboard-temp'}",
    ]
    if user_properties is not None:
        command += ["-q", str(user_properties)]
    try:
        result = run_jmeter(command, jtl.parent)
        if result.returncode:
            raise ValueError(f"JMeter dashboard generation exited with code {result.returncode}; inspect {log}")
        index = dashboard / "index.html"
        if not index.is_file() or not (dashboard / "statistics.json").is_file():
            raise ValueError(f"JMeter dashboard output is incomplete; inspect {log}")
        document = index.read_text(encoding="utf-8")
        if "<head>" not in document:
            raise ValueError(f"JMeter dashboard has an unexpected HTML format; inspect {index}")
        report = output / f"{report_name}.html"
        report.write_text(document.replace("<head>", '<head>\n    <base href="dashboard/">', 1), encoding="utf-8")
        return report
    except BaseException:
        if generator_log.is_file():
            try:
                with log.open("a", encoding="utf-8") as stream:
                    stream.write("\n===== HTML dashboard generation log =====\n")
                    stream.write(generator_log.read_text(encoding="utf-8", errors="replace"))
            except OSError as append_error:
                print(f"Warning: could not append dashboard log to {log}: {append_error}", file=sys.stderr)
        raise
    finally:
        generator_log.unlink(missing_ok=True)


# cmd.exe expands %VAR% and !VAR! and treats &|<>^" specially, even in quoted arguments to a .bat file.
BATCH_UNSAFE = re.compile(r'[%!&|<>^"\r\n]')


def check_command_safe(command: list[str]) -> None:
    """Refuse arguments that cmd.exe would rewrite or execute when the executable is a batch file."""
    if Path(command[0]).suffix.lower() not in (".bat", ".cmd"):
        return
    for argument in command[1:]:
        if BATCH_UNSAFE.search(argument):
            raise ValueError(f"Argument contains characters that are unsafe to pass to {Path(command[0]).name} "
                             f"(% ! & | < > ^ or quotes): {argument!r}. Use paths without them.")


def run_jmeter(command: list[str], cwd: Path) -> subprocess.CompletedProcess:
    check_command_safe(command)
    return subprocess.run(command, cwd=cwd, check=False)


def validate_plan(plan: Path) -> ET.ElementTree:
    if not plan.is_file() or plan.suffix.lower() != ".jmx":
        raise ValueError(f"JMX file not found: {plan}")
    # JMeter never writes DTDs; refusing them blocks entity-expansion and external-entity tricks.
    head = plan.read_bytes()
    if re.search(rb"<!\s*(DOCTYPE|ENTITY)", head, re.IGNORECASE):
        raise ValueError("JMX contains a DOCTYPE or ENTITY declaration, which JMeter plans never need; "
                         "remove it before running")
    try:
        tree = ET.ElementTree(ET.fromstring(head))
    except ET.ParseError as exc:
        raise ValueError(f"Invalid JMX XML: {exc}") from exc
    if tree.getroot().tag != "jmeterTestPlan":
        raise ValueError("File is not a JMeter test plan")
    return tree


SECRET_PROPERTY = re.compile(r"password|passwd|secret|token|api[-_.]?key|apikey|private[-_.]?key", re.IGNORECASE)
SECRET_NAME = re.compile(SECRET_PROPERTY.pattern + r"|authorization|cookie|bearer|credential", re.IGNORECASE)
_SECRET_KEY = r"[\w.-]*(?:password|passwd|secret|token|api[-_.]?key|apikey|private[-_.]?key)[\w.-]*"
# "password": "literal" in JSON, or password=literal in form or query text; values with ${...} are fine.
BODY_SECRET = re.compile(r'"(' + _SECRET_KEY + r')"\s*:\s*"(?!\$\{)([^"]+)"|(?<![\w.])(' + _SECRET_KEY
                         + r')=(?!\$\{)([^&\s"]+)', re.IGNORECASE)
# password = "literal" in Groovy, BeanShell or JavaScript.
SCRIPT_SECRET = re.compile(r"(?<![\w.])(" + _SECRET_KEY + r")\s*=\s*(['\"])(?!\$\{)([^'\"]+)\2", re.IGNORECASE)
SCRIPT_LOGS_SECRET = re.compile(r"(log\.\w+|println|print|OUT\.\w+)\s*\([^)]*(" + _SECRET_KEY + r")", re.IGNORECASE)
SCRIPT_ELEMENTS = re.compile(r"^(JSR223|BeanShell)")


def find_secret_risks(tree: ET.ElementTree) -> list[str]:
    """Describe likely plaintext secrets and secrets sent in URLs; values are never included."""
    risks = []
    for sampler in tree.iter("HTTPSamplerProxy"):
        method = (_prop(sampler, "HTTPSampler.method") or "GET").upper()
        for argument in sampler.iter("elementProp"):
            name = _prop(argument, "Argument.name") or ""
            if method == "GET" and SECRET_NAME.search(name):
                risks.append(f"'{sampler.get('testname')}' sends '{name}' in the URL query string, which is saved "
                             "in the results; send it in a header or request body instead")
    for element in tree.iter():
        name = _prop(element, "Header.name") or _prop(element, "Argument.name")
        value = _prop(element, "Header.value") if _prop(element, "Header.name") else _prop(element, "Argument.value")
        if name and value and SECRET_NAME.search(name) and "${" not in value:
            risks.append(f"'{name}' has a literal value; use ${{__P(...)}} with a secrets file")
        if element.tag == "stringProp" and SECRET_PROPERTY.search(element.get("name", "")) \
                and (element.text or "").strip() and "${" not in element.text:
            risks.append(f"'{element.get('name')}' has a literal value; use ${{__P(...)}} with a secrets file")
    for sampler in tree.iter("HTTPSamplerProxy"):
        if (_prop(sampler, "HTTPSampler.postBodyRaw") or "").lower() != "true":
            continue
        for argument in sampler.iter("elementProp"):
            for match in BODY_SECRET.finditer(_prop(argument, "Argument.value") or ""):
                risks.append(f"'{sampler.get('testname')}' request body has a literal '{match.group(1) or match.group(3)}' "
                             "value; use ${__P(...)} with a secrets file")
    for element in tree.iter():
        if not SCRIPT_ELEMENTS.match(element.tag):
            continue
        script = _prop(element, "script") or _prop(element, "BeanShellSampler.query") or ""
        name = element.get("testname") or element.tag
        for match in SCRIPT_SECRET.finditer(script):
            risks.append(f"'{name}' script assigns a literal to '{match.group(1)}'; read it with props.get(...) "
                         "from a secrets file")
        for match in SCRIPT_LOGS_SECRET.finditer(script):
            risks.append(f"'{name}' script may log '{match.group(2)}'; never log secrets")
    return list(dict.fromkeys(risks))


SAMPLE_ERROR_ACTIONS = ("continue", "startnextloop", "stopthread", "stoptest", "stoptestnow")
UTG_CLASS = "kg.apc.jmeter.threads.UltimateThreadGroup"
UTG_DATA = "ultimatethreadgroupdata"
# Standard Thread Group properties that an Ultimate Thread Group does not use.
STANDARD_ONLY_PROPS = {
    "ThreadGroup.num_threads", "ThreadGroup.ramp_time", "ThreadGroup.scheduler", "ThreadGroup.duration",
    "ThreadGroup.delay", "ThreadGroup.delayedStart",
}

# One Ultimate Thread Group row: threads, initial delay, startup time, hold load, shutdown time (seconds).
ScheduleRow = tuple[int, int, int, int, int]


@dataclass
class ThreadSettings:
    """Thread Group overrides; None keeps the value from the plan."""
    on_sample_error: str | None = None
    threads: int | None = None
    ramp_up: int | None = None
    loops: int | None = None  # -1 means infinite
    same_user: bool | None = None
    delayed_start: bool | None = None
    lifetime: bool | None = None
    duration: int | None = None
    startup_delay: int | None = None
    ultimate: list[ScheduleRow] | None = None  # step load: run every thread group as an Ultimate Thread Group

    def any(self) -> bool:
        return any(value is not None for value in vars(self).values())


def step_schedule(start_users: int, step_users: int, steps: int, ramp_up: int, hold: int,
                  shutdown: int) -> list[ScheduleRow]:
    """Rows for a stepped load: each step adds users, and all steps stop together after the last hold."""
    period = ramp_up + hold
    end = steps * period
    return [(start_users if step == 0 else step_users, step * period, ramp_up, end - step * period - ramp_up,
             shutdown) for step in range(steps)]


def schedule_totals(rows: list[ScheduleRow]) -> tuple[int, int]:
    """Peak concurrent users at full load, and total duration in seconds."""
    peak = max(sum(threads for threads, delay, startup, hold, _ in rows
                   if delay + startup <= moment <= delay + startup + hold)
               for moment in (delay + startup for _, delay, startup, _, _ in rows))
    return peak, max(sum(row[1:]) for row in rows)


def _prop(element: ET.Element, name: str) -> str | None:
    for child in element:
        if child.get("name") == name:
            return (child.text or "").strip()
    return None


def _set_prop(element: ET.Element, tag: str, name: str, value: str) -> None:
    for child in [child for child in element if child.get("name") == name]:
        element.remove(child)
    ET.SubElement(element, tag, {"name": name}).text = value


def _int(value: str | None, default: int = 0) -> int:
    try:
        return int(value) if value else default
    except ValueError:
        return default


def _bool(value: str | None) -> bool:
    return (value or "").lower() == "true"


def thread_groups(tree: ET.ElementTree) -> list[ET.Element]:
    return [element for element in tree.getroot().iter() if element.get("testclass") == "ThreadGroup"]


def ultimate_groups(tree: ET.ElementTree) -> list[ET.Element]:
    return [element for element in tree.getroot().iter() if element.get("testclass") == UTG_CLASS]


def _main_controller(group: ET.Element) -> ET.Element:
    controller = next((child for child in group if child.get("name") == "ThreadGroup.main_controller"), None)
    if controller is None:
        controller = ET.SubElement(group, "elementProp", {
            "name": "ThreadGroup.main_controller", "elementType": "LoopController",
            "guiclass": "LoopControlPanel", "testclass": "LoopController", "testname": "Loop Controller",
        })
    return controller


def _java_hash(text: str) -> int:
    """Java's String.hashCode, which JMeter uses to name collection items when it saves a plan."""
    value = 0
    for character in text:
        value = (31 * value + ord(character)) & 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


def apply_ultimate_settings(tree: ET.ElementTree, settings: ThreadSettings) -> None:
    groups = [element for element in tree.getroot().iter() if element.get("testclass") in ("ThreadGroup", UTG_CLASS)]
    if not groups:
        raise ValueError("Step load settings were given, but the plan has no standard or Ultimate Thread Group "
                         "to apply them to")
    for group in groups:
        if group.get("testclass") == "ThreadGroup":
            group.tag = UTG_CLASS
            group.set("guiclass", f"{UTG_CLASS}Gui")
            group.set("testclass", UTG_CLASS)
            for child in [child for child in group if child.get("name") in STANDARD_ONLY_PROPS]:
                group.remove(child)
        controller = _main_controller(group)
        # The schedule decides when threads stop, so each thread loops until then.
        _set_prop(controller, "stringProp", "LoopController.loops", "-1")
        _set_prop(controller, "boolProp", "LoopController.continue_forever", "false")
        for child in [child for child in group if child.get("name") == UTG_DATA]:
            group.remove(child)
        data = ET.SubElement(group, "collectionProp", {"name": UTG_DATA})
        for row in settings.ultimate:
            values = [str(value) for value in row]
            item = ET.SubElement(data, "collectionProp", {"name": str(_java_hash(",".join(values)))})
            for value in values:
                ET.SubElement(item, "stringProp", {"name": str(_java_hash(value))}).text = value
        if settings.on_sample_error is not None:
            _set_prop(group, "stringProp", "ThreadGroup.on_sample_error", settings.on_sample_error)
        if settings.same_user is not None:
            _set_prop(group, "boolProp", "ThreadGroup.same_user_on_next_iteration", str(settings.same_user).lower())


def check_ultimate_plugin(tree: ET.ElementTree, executable: str) -> None:
    """Fail before the RUN prompt when the plan needs the Custom Thread Groups plugin and it is missing."""
    if not ultimate_groups(tree):
        return
    extensions = Path(executable).resolve().parent.parent / "lib" / "ext"
    if extensions.is_dir() and not any(extensions.glob("jmeter-plugins-casutg-*.jar")):
        raise ValueError(f"The Ultimate Thread Group needs the Custom Thread Groups plugin (jmeter-plugins-casutg), "
                         f"which is not in {extensions}; install it with the JMeter Plugins Manager")


def apply_thread_settings(tree: ET.ElementTree, settings: ThreadSettings) -> None:
    if settings.ultimate is not None:
        apply_ultimate_settings(tree, settings)
        return
    groups = thread_groups(tree)
    if not groups:
        hint = " (it uses an Ultimate Thread Group; use --load-model ultimate)" if ultimate_groups(tree) else ""
        raise ValueError(f"Load settings were given, but the plan has no standard Thread Group to apply them to{hint}")
    for group in groups:
        controller = _main_controller(group)
        if settings.on_sample_error is not None:
            _set_prop(group, "stringProp", "ThreadGroup.on_sample_error", settings.on_sample_error)
        if settings.threads is not None:
            _set_prop(group, "stringProp", "ThreadGroup.num_threads", str(settings.threads))
        if settings.ramp_up is not None:
            _set_prop(group, "stringProp", "ThreadGroup.ramp_time", str(settings.ramp_up))
        if settings.loops is not None:
            _set_prop(controller, "stringProp", "LoopController.loops", str(settings.loops))
            # JMeter's Thread Group expresses "Infinite" as loops=-1, not continue_forever.
            _set_prop(controller, "boolProp", "LoopController.continue_forever", "false")
        if settings.same_user is not None:
            _set_prop(group, "boolProp", "ThreadGroup.same_user_on_next_iteration", str(settings.same_user).lower())
        if settings.delayed_start is not None:
            _set_prop(group, "boolProp", "ThreadGroup.delayedStart", str(settings.delayed_start).lower())
        if settings.lifetime is not None:
            _set_prop(group, "boolProp", "ThreadGroup.scheduler", str(settings.lifetime).lower())
        if settings.duration is not None:
            _set_prop(group, "stringProp", "ThreadGroup.duration", str(settings.duration))
        if settings.startup_delay is not None:
            _set_prop(group, "stringProp", "ThreadGroup.delay", str(settings.startup_delay))

        name = group.get("testname") or "Thread Group"
        loops = _int(_prop(controller, "LoopController.loops"), 1)
        if _bool(_prop(group, "ThreadGroup.scheduler")):
            if _int(_prop(group, "ThreadGroup.duration")) < 1:
                raise ValueError(f"{name}: thread lifetime is enabled, so duration must be at least 1 second")
        elif loops < 0:
            raise ValueError(f"{name}: infinite loops require a thread lifetime with a duration, "
                             "otherwise the test never ends")


def describe_ultimate_group(group: ET.Element) -> str:
    data = next((child for child in group if child.get("name") == UTG_DATA), None)
    raw = [[(value.text or "").strip() for value in row] for row in (data if data is not None else [])]
    parts = ["Ultimate Thread Group"]
    if raw and all(len(row) == 5 and all(value.isdigit() for value in row) for row in raw):
        peak, total = schedule_totals([tuple(int(value) for value in row) for row in raw])
        parts += [f"peak users={peak}", f"total duration={total}s"]
    steps = "; ".join(f"{row[0]} users after {row[1]}s, startup {row[2]}s, hold {row[3]}s, shutdown {row[4]}s"
                      if len(row) == 5 else ",".join(row) for row in raw)
    parts.append(f"schedule=[{steps}]")
    parts.append(f"same user on each iteration={_bool(_prop(group, 'ThreadGroup.same_user_on_next_iteration') or 'true')}")
    parts.append(f"on sampler error={_prop(group, 'ThreadGroup.on_sample_error') or 'continue'}")
    disabled = " (disabled)" if group.get("enabled") == "false" else ""
    return f"{group.get('testname') or 'Thread Group'}{disabled}: " + ", ".join(parts)


def describe_thread_groups(tree: ET.ElementTree) -> list[str]:
    lines = []
    for group in tree.getroot().iter():
        if group.get("testclass") == UTG_CLASS:
            lines.append(describe_ultimate_group(group))
            continue
        if group.get("testclass") != "ThreadGroup":
            continue
        controller = next((child for child in group if child.get("name") == "ThreadGroup.main_controller"), group)
        loops = _int(_prop(controller, "LoopController.loops"), 1)
        lifetime = _bool(_prop(group, "ThreadGroup.scheduler"))
        parts = [
            f"users={_int(_prop(group, 'ThreadGroup.num_threads'), 1)}",
            f"ramp-up={_int(_prop(group, 'ThreadGroup.ramp_time'))}s",
            f"loops={'infinite' if loops < 0 else loops}",
            f"same user on each iteration={_bool(_prop(group, 'ThreadGroup.same_user_on_next_iteration'))}",
            f"delay thread creation={_bool(_prop(group, 'ThreadGroup.delayedStart'))}",
            f"thread lifetime={lifetime}",
        ]
        if lifetime:
            parts += [f"duration={_int(_prop(group, 'ThreadGroup.duration'))}s",
                      f"startup delay={_int(_prop(group, 'ThreadGroup.delay'))}s"]
        parts.append(f"on sampler error={_prop(group, 'ThreadGroup.on_sample_error') or 'continue'}")
        disabled = " (disabled)" if group.get("enabled") == "false" else ""
        lines.append(f"{group.get('testname') or 'Thread Group'}{disabled}: " + ", ".join(parts))
    return lines


def filename_component(value: str, field: str) -> str:
    component = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("._-")
    if not component:
        raise ValueError(f"{field} must contain at least one ASCII letter or digit")
    if len(component) > 80:
        raise ValueError(f"{field} must be at most 80 characters after normalization")
    return component


LOG_ERROR = re.compile(r"^\S+ \S+ (?:ERROR|FATAL) (.*)$")


def jmeter_log_errors(log: Path) -> list[str]:
    """ERROR and FATAL lines from JMeter's log, such as script failures or uncaught exceptions that stop threads."""
    if not log.is_file():
        return []
    errors = []
    for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
        match = LOG_ERROR.match(line)
        if match:
            errors.append(match.group(1).strip()[:200])
    return errors


def append_log(path: Path, lines: list[str]) -> None:
    with path.open("a", encoding="utf-8") as stream:
        stream.write("\n".join(lines) + "\n")


# ------------------------------------------------------------ Settings files ---

# KEY=value settings files (testplans\<App>\config\<TestName>.cfg) map onto command-line options, so the batch and shell
# launchers stay thin and the same file works on every platform. Values are data, never executed.
COMMON_KEYS = {
    "JMX_FILE": "--plan", "TEST_NAME": "--spec-id", "OUTPUT_DIR": "--output",
    "JMETER_PATH": "--jmeter", "USER_PROPERTIES": "--user-properties", "SECRETS_FILE": "--secrets",
    "LOAD_MODEL": "--load-model", "ON_SAMPLE_ERROR": "--on-sample-error",
    "SAME_USER_ON_EACH_ITERATION": "--same-user-on-each-iteration",
}
STANDARD_KEYS = {
    "THREADS": "--threads", "RAMP_UP": "--ramp-up", "LOOP_COUNT": "--loops",
    "DELAY_THREAD_CREATION": "--delay-thread-creation", "SPECIFY_THREAD_LIFETIME": "--thread-lifetime",
    "DURATION": "--duration", "STARTUP_DELAY": "--startup-delay",
}
STEP_KEYS = {
    "STEP_START_USERS": "--step-start-users", "STEP_USERS": "--step-users", "STEP_COUNT": "--step-count",
    "STEP_RAMP_UP": "--step-ramp-up", "STEP_HOLD": "--step-hold", "STEP_SHUTDOWN": "--step-shutdown",
}
SETTINGS_KEYS = {**COMMON_KEYS, **STANDARD_KEYS, **STEP_KEYS, "UTG_SCHEDULE": "--utg-schedule"}
PATH_KEYS = {"JMX_FILE", "OUTPUT_DIR", "JMETER_PATH", "USER_PROPERTIES", "SECRETS_FILE"}
# Every run started from a settings file checks this one file, at the workspace root.
SLA_FILE = Path("sla.json")
# Run folders (JTL, Excel, HTML dashboard) go here, under the output folder.
RUNS_FOLDER = "excel-html-reports"
LOCAL_SETTINGS = "local.cfg"


def read_settings(path: Path) -> dict[str, str]:
    """Read a KEY=value settings file. Lines starting with # are comments; unknown keys are errors."""
    if not path.is_file():
        raise ValueError(f"Settings file not found: {path}")
    settings = {}
    for number, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith(("#", ";")):
            continue
        key, separator, value = line.partition("=")
        key = key.strip().upper()
        if not separator or not re.fullmatch(r"[A-Z_]+", key):
            raise ValueError(f"{path}:{number}: expected KEY=value")
        if key == "VU":
            raise ValueError(f"{path}:{number}: VU is no longer supported; the report label is built from the load "
                             "settings, for example 2Users120Secs. Remove this line.")
        if key == "SLA_FILE":
            raise ValueError(f"{path}:{number}: SLA_FILE is no longer supported; every test uses sla.json at the "
                             "workspace root. Remove this line and put the test's rules under \"tests\" in sla.json.")
        if key not in SETTINGS_KEYS:
            raise ValueError(f"{path}:{number}: unknown setting {key}; known settings: {', '.join(sorted(SETTINGS_KEYS))}")
        value = strip_inline_comment(value)
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key in PATH_KEYS and value:
            value = os.path.expanduser(os.path.expandvars(value))
        settings[key] = value
    return settings


def strip_inline_comment(value: str) -> str:
    """Drop a trailing comment ("THREADS=5  # users"); a quoted value keeps any # inside its quotes."""
    value = value.strip()
    if value[:1] in ("\"", "'"):
        end = value.find(value[0], 1)
        if end > 0 and re.fullmatch(r"(\s+#.*)?", value[end + 1:]):
            return value[:end + 1]
    return re.sub(r"(^|\s+)#.*$", "", value).strip()


def load_settings(config: Path) -> dict[str, str]:
    """Machine settings from config/local.cfg (and local.cfg next to the file), then the test's own settings."""
    settings: dict[str, str] = {}
    seen = {config.resolve()}
    for local in (Path("config") / LOCAL_SETTINGS, config.parent / LOCAL_SETTINGS):
        if local.is_file() and local.resolve() not in seen:
            seen.add(local.resolve())
            settings.update(read_settings(local))
    settings.update(read_settings(config))
    return settings


def settings_to_argv(settings: dict[str, str]) -> list[str]:
    model = (settings.get("LOAD_MODEL") or "standard").strip().lower()
    keys = dict(COMMON_KEYS)
    if model == "ultimate":
        keys.update({"UTG_SCHEDULE": "--utg-schedule"} if settings.get("UTG_SCHEDULE") else STEP_KEYS)
    else:
        keys.update(STANDARD_KEYS)
    argv = []
    for key, option in keys.items():
        if settings.get(key, "") != "":
            argv += [option, settings[key]]
    return argv


def resolve_jmeter(jmeter: str | None) -> tuple[str, str | None]:
    """The configured JMeter command and the executable found: --jmeter, JMETER_PATH, JMETER_HOME, then PATH."""
    configured = (jmeter or os.environ.get("JMETER_PATH", "")).strip().strip('"')
    home = os.environ.get("JMETER_HOME", "").strip().strip('"')
    if not configured and home:
        configured = str(Path(home) / "bin" / ("jmeter.bat" if os.name == "nt" else "jmeter"))
    configured = configured or "jmeter"
    found = shutil.which(configured)
    return configured, str(Path(found)) if found else None


def default_secrets(test_name: str) -> Path | None:
    """JMETER_SECRETS, else ~/.jmeter-secrets/<test>.secrets.properties, if the file exists."""
    candidate = os.environ.get("JMETER_SECRETS", "").strip().strip('"')
    path = Path(candidate).expanduser() if candidate else Path.home() / ".jmeter-secrets" / f"{test_name}.secrets.properties"
    return path if path.is_file() else None


def auto_label(settings: ThreadSettings, from_steps: bool) -> str:
    """Report scope built from the load settings, like 25Users3600Secs or 50UsersStep1660Secs."""
    if settings.ultimate:
        peak, total = schedule_totals(settings.ultimate)
        return f"{peak}Users{'Step' if from_steps else 'UTG'}{total}Secs"
    if settings.threads is None:
        return "all"
    if settings.lifetime and settings.duration:
        return f"{settings.threads}Users{settings.duration}Secs"
    if settings.loops and settings.loops > 0:
        return f"{settings.threads}Users{settings.loops}Loops"
    return f"{settings.threads}Users"


# ---------------------------------------------------------------------- SLAs ---

SLA_METRICS = ("response_time", "server_time", "error_pct", "throughput")
SLA_ROWS = ("transactions", "requests", "all")


@dataclass
class SlaResult:
    name: str
    source: str
    label: str
    metric: str
    threshold: str
    value: float | None
    count: int
    status: str  # PASS, FAIL or NOT EVALUATED
    note: str = ""


def load_sla_rules(path: Path, test_name: str) -> list[tuple[dict, str]]:
    """Effective rules for a test: common rules (unless use_common is false), replaced by same-named test rules."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read SLA file {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"SLA file {path} must contain a JSON object")
    test = (data.get("tests") or {}).get(test_name) or {}
    own = test.get("rules") or []
    names = {rule.get("name") for rule in own if isinstance(rule, dict)}
    common = [] if test.get("use_common") is False else (data.get("common") or [])
    rules = [(rule, "common") for rule in common if isinstance(rule, dict) and rule.get("name") not in names]
    rules += [(rule, test_name) for rule in own]
    for rule, source in rules:
        problem = sla_rule_problem(rule)
        if problem:
            raise ValueError(f"Invalid SLA rule {rule.get('name', '?')!r} ({source}) in {path}: {problem}")
    return rules


def sla_rule_problem(rule) -> str | None:
    if not isinstance(rule, dict):
        return "a rule must be a JSON object"
    for key in ("name", "label", "metric"):
        if not isinstance(rule.get(key), str) or not rule[key].strip():
            return f"'{key}' is required"
    if rule["metric"] not in SLA_METRICS:
        return f"metric must be one of {', '.join(SLA_METRICS)}"
    if rule.get("rows", "requests") not in SLA_ROWS:
        return f"rows must be one of {', '.join(SLA_ROWS)}"
    if "max" not in rule and "min" not in rule:
        return "'max' or 'min' is required"
    for key in ("max", "min"):
        if key in rule and (isinstance(rule[key], bool) or not isinstance(rule[key], (int, float))):
            return f"'{key}' must be a number"
    if rule["metric"] in ("response_time", "server_time"):
        percentile = rule.get("percentile")
        if percentile != "avg" and (isinstance(percentile, bool) or not isinstance(percentile, (int, float))
                                    or not 0 < percentile <= 100):
            return "'percentile' must be a number from 1 to 100, or \"avg\""
    elif "percentile" in rule:
        return "'percentile' applies to response_time and server_time only"
    return None


def read_samples(path: Path) -> list[dict]:
    samples = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for record in csv.DictReader(stream):
            try:
                samples.append({
                    "start": int(record["timeStamp"]), "elapsed": int(record["elapsed"]), "label": record["label"],
                    "ok": record["success"].strip().lower() == "true", "parent": record.get("URL") == "null",
                    "latency": int(record.get("Latency") or 0), "connect": int(record.get("Connect") or 0),
                    "message": record.get("responseMessage") or "",
                })
            except (KeyError, TypeError, ValueError):
                continue
    return samples


def steady_windows(tree: ET.ElementTree) -> tuple[list[tuple[float, float]], float]:
    """Steady-state windows in seconds from the test start, and the delay before the first thread starts."""
    for group in tree.getroot().iter():
        if group.get("enabled") == "false":
            continue
        if group.get("testclass") == UTG_CLASS:
            data = next((child for child in group if child.get("name") == UTG_DATA), None)
            rows = [tuple(_int((value.text or "").strip()) for value in row) for row in (data if data is not None else [])]
            rows = [row for row in rows if len(row) == 5]
            if not rows:
                continue
            points = sorted({p for t, d, s, h, sd in rows for p in (d, d + s, d + s + h, d + s + h + sd)})
            windows = []
            for low, high in zip(points, points[1:]):
                middle = (low + high) / 2
                ramping = any(d <= middle < d + s or d + s + h <= middle < d + s + h + sd for t, d, s, h, sd in rows)
                holding = any(d + s <= middle < d + s + h for t, d, s, h, sd in rows)
                if holding and not ramping:
                    if windows and windows[-1][1] == low:
                        windows[-1] = (windows[-1][0], high)
                    else:
                        windows.append((low, high))
            return windows, min(row[1] for row in rows)
        if group.get("testclass") == "ThreadGroup":
            ramp = _int(_prop(group, "ThreadGroup.ramp_time"))
            if _bool(_prop(group, "ThreadGroup.scheduler")):
                delay = _int(_prop(group, "ThreadGroup.delay"))
                return [(delay + ramp, delay + _int(_prop(group, "ThreadGroup.duration")))], delay
            return [(ramp, math.inf)], 0
    return [(0, math.inf)], 0


def _nearest_rank(values: list[float], percentile: float) -> float:
    ordered = sorted(values)
    return ordered[max(0, math.ceil(percentile / 100 * len(ordered)) - 1)]


def evaluate_slas(samples: list[dict], rules: list[tuple[dict, str]], windows: list[tuple[float, float]],
                  first_delay: float) -> list[SlaResult]:
    if not samples:
        return []
    test_start = min(s["start"] for s in samples) - first_delay * 1000
    test_end = max(s["start"] + s["elapsed"] for s in samples)
    windows = [(low, min(high, (test_end - test_start) / 1000)) for low, high in windows]
    windows = [(low, high) for low, high in windows if high > low]
    steady_seconds = sum(high - low for low, high in windows)

    def steady(sample):
        start = (sample["start"] - test_start) / 1000
        end = start + sample["elapsed"] / 1000
        # Transactions cut off at the end of the thread lifetime have an empty message; leave them out.
        if sample["parent"] and not sample["message"]:
            return False
        return any(low <= start and end <= high + 0.001 for low, high in windows)

    data = [s for s in samples if steady(s)]
    has_transactions = any(s["parent"] for s in data)
    results = []
    for rule, source in rules:
        label, metric = rule["label"], rule["metric"]
        rows = rule.get("rows", "requests")
        if label == "*" or label.endswith("*"):
            prefix = label[:-1]
            if rows == "transactions" and not has_transactions:
                rows = "requests"
            matched = [s for s in data if s["label"].startswith(prefix)
                       and (rows == "all" or s["parent"] == (rows == "transactions"))]
        else:
            matched = [s for s in data if s["label"] == label]
        if metric == "server_time":
            matched = [s for s in matched if not s["parent"]]
        groups = {}
        if rule.get("per_label"):
            for s in matched:
                groups.setdefault(s["label"], []).append(s)
        else:
            groups[label] = matched
        percentile = rule.get("percentile")
        metric_text = metric + (f" p{percentile:g}" if isinstance(percentile, (int, float)) else
                                " avg" if percentile == "avg" else "")
        limits = ([f"< {rule['max']:g}"] if "max" in rule else []) + ([f">= {rule['min']:g}"] if "min" in rule else [])
        for group_label, group in (groups.items() if groups else [(label, [])]):
            base = SlaResult(rule["name"], source, group_label, metric_text, " and ".join(limits), None, len(group),
                             "NOT EVALUATED")
            if not group:
                base.note = "no matching steady-state samples"
                results.append(base)
                continue
            if metric == "error_pct":
                value = 100 * sum(not s["ok"] for s in group) / len(group)
            elif metric == "throughput":
                if not steady_seconds:
                    base.note = "no steady-state window"
                    results.append(base)
                    continue
                value = len(group) / steady_seconds
            else:
                values = [s["elapsed"] if metric == "response_time" else s["latency"] - s["connect"] for s in group]
                value = sum(values) / len(values) if percentile == "avg" else _nearest_rank(values, percentile)
            passed = ("max" not in rule or value < rule["max"]) and ("min" not in rule or value >= rule["min"])
            base.value, base.status = value, "PASS" if passed else "FAIL"
            results.append(base)
    return results


def format_sla(result: SlaResult) -> str:
    value = "-" if result.value is None else f"{result.value:.2f}".rstrip("0").rstrip(".")
    note = f" ({result.note})" if result.note else ""
    return (f"{result.status}: {result.name} [{result.source}] {result.label} {result.metric} = {value} "
            f"(threshold {result.threshold}, n={result.count}){note}")


def run(plan: Path, jmeter: str | None, output_root: Path,
        spec_id: str | None = None, label: str = "all", settings: ThreadSettings | None = None,
        user_properties: Path | None = None, secrets: Path | None = None, sla: Path | None = None,
        confirmed: bool = False) -> int:
    plan = plan.resolve()
    tree = validate_plan(plan)
    if user_properties is not None:
        user_properties = user_properties.resolve()
        if not user_properties.is_file():
            raise ValueError(f"User properties file not found: {user_properties}")
    if secrets is not None:
        secrets = secrets.resolve()
        if not secrets.is_file():
            raise ValueError(f"Secrets file not found: {secrets}")
        if secrets.is_relative_to(output_root.resolve()):
            raise ValueError(f"Secrets file must not be inside the output directory: {secrets}")
    secret_risks = find_secret_risks(tree)
    overridden = settings is not None and settings.any()
    if overridden:
        apply_thread_settings(tree, settings)
    load_profile = describe_thread_groups(tree)
    spec_name = filename_component(spec_id if spec_id is not None else plan.stem, "Spec ID")
    scope = filename_component(label, "Label")
    sla_rules = None
    if sla is not None:
        sla = sla.resolve()
        sla_rules = load_sla_rules(sla, spec_name)
    configured, executable = resolve_jmeter(jmeter)
    if not executable:
        raise ValueError(f"JMeter not found: {configured}. Install JMeter, then set JMETER_PATH or JMETER_HOME, "
                         "add it to PATH, or pass --jmeter (see python tools/jmeter_tool.py --check).")
    check_ultimate_plugin(tree, executable)
    check_command_safe([executable, str(plan), str(output_root.resolve()),
                        *(str(path) for path in (user_properties, secrets) if path is not None)])
    try:
        import openpyxl  # noqa: F401
    except ImportError as exc:
        raise ValueError("openpyxl is required; install dependencies from requirements.txt") from exc

    print(f"Plan: {plan}")
    print(f"JMeter: {executable}")
    if user_properties is not None:
        print(f"User properties: {user_properties}")
    if secrets is not None:
        print(f"Secrets file: {secrets} (values are not shown or logged)")
        if secrets.is_relative_to(Path.cwd().resolve()):
            print("Warning: the secrets file is inside the working folder; keep it outside the repository.",
                  file=sys.stderr)
    for risk in secret_risks:
        print(f"Warning: possible secret exposure: {risk}", file=sys.stderr)
    if load_profile:
        print("Load profile" + (" (overrides the plan's Thread Group settings):" if overridden else " (from the plan):"))
        for line in load_profile:
            print(f"  {line}")
    if sla is not None:
        print(f"SLAs: {len(sla_rules)} rule(s) from {sla}")
    print("Review the plan, target systems, load and scripts before running.")
    print("JMX files can execute local code and send network traffic.")
    if confirmed:
        print("Confirmed with --confirm RUN.")
    else:
        try:
            confirmation = input("Type RUN to confirm an authorized local test: ")
        except EOFError as exc:
            raise ValueError("Confirmation required; type RUN, or pass --confirm RUN for unattended runs") from exc
        if confirmation.strip() != "RUN":
            print("Test cancelled.")
            return 1

    started_at = datetime.now()
    timestamp = started_at.strftime("%Y%m%d-%H%M%S")
    report_name = f"{timestamp}-{spec_name}-{scope}"
    run_name = f"{timestamp}-{spec_name}"
    output_root = output_root.resolve()
    runs_root = output_root / RUNS_FOLDER
    runs_root.mkdir(parents=True, exist_ok=True)
    for attempt in range(1, 1000):
        output = runs_root / (run_name if attempt == 1 else f"{run_name}-{attempt}")
        try:
            output.mkdir()
            break
        except FileExistsError:
            continue
    else:
        raise ValueError(f"Could not create a unique run folder for {run_name} in {runs_root}")
    jtl = output / f"{report_name}.jtl"
    logs = output_root / "execution-logs"
    logs.mkdir(parents=True, exist_ok=True)
    execution_log = logs / f"JM_Logs_{started_at.strftime('%Y%m%d')}.txt"
    log = logs / f"{report_name}-jmeter.log"
    attempt = 2
    while log.exists():
        log = logs / f"{report_name}-{attempt}-jmeter.log"
        attempt += 1
    run_plan = plan
    if overridden:
        tree.write(output / f"{report_name}.jmx", encoding="UTF-8", xml_declaration=True)
        # Run the copy from the plan's folder so relative CSV, script and include paths still resolve.
        run_plan = plan.parent / f".{plan.stem}.{uuid.uuid4().hex[:8]}.effective.jmx"
    command = [
        executable, "-n", "-t", str(run_plan), "-l", str(jtl), "-j", str(log),
        "-Jjmeter.save.saveservice.output_format=csv",
        "-Jjmeter.save.saveservice.default_delimiter=,",
        "-Jjmeter.save.saveservice.print_field_names=true",
        "-Jjmeter.save.saveservice.timestamp_format=ms",
        "-Jjmeter.save.saveservice.timestamp=true",
        "-Jjmeter.save.saveservice.time=true",
        "-Jjmeter.save.saveservice.label=true",
        "-Jjmeter.save.saveservice.successful=true",
        "-Jjmeter.save.saveservice.response_code=true",
        "-Jjmeter.save.saveservice.response_message=true",
        "-Jjmeter.save.saveservice.thread_name=true",
        "-Jjmeter.save.saveservice.data_type=true",
        "-Jjmeter.save.saveservice.assertion_results_failure_message=true",
        "-Jjmeter.save.saveservice.bytes=true",
        "-Jjmeter.save.saveservice.sent_bytes=true",
        "-Jjmeter.save.saveservice.thread_counts=true",
        "-Jjmeter.save.saveservice.latency=true",
        "-Jjmeter.save.saveservice.connect_time=true",
        "-Jjmeter.save.saveservice.idle_time=true",
        "-Jsampleresult.timestamp.start=true",
    ]
    if user_properties is not None:
        command += ["-q", str(user_properties)]
    if secrets is not None:
        # Test run only: the dashboard generator does not need secrets.
        command += ["-q", str(secrets)]
    print(f"Output directory: {output}", flush=True)
    append_log(execution_log, [
        "############### START OF JMETER LOAD TEST ###############",
        f"Test Name: {spec_name}",
        f"Scope: {scope}",
        f"JMX File: {plan}",
        *([f"Effective JMX: {output / (report_name + '.jmx')}"] if overridden else []),
        *[f"Load Profile: {line}" for line in load_profile],
        f"JMeter: {executable}",
        *([f"User Properties: {user_properties}"] if user_properties is not None else []),
        *([f"Secrets File: {secrets}"] if secrets is not None else []),
        *([f"SLA File: {sla}"] if sla is not None else []),
        *[f"Secret Warning: {risk}" for risk in secret_risks],
        f"Output Directory: {output}",
        f"JMeter Log: {log}",
        f"Load Test Start Time: {started_at.strftime('%Y-%m-%d %H:%M:%S')}",
    ])
    started = time.monotonic()
    summary: list[str] = []
    outcome = "ERROR: run did not complete"
    temp_created = False
    try:
        if overridden:
            with run_plan.open("xb") as stream:
                temp_created = True
                tree.write(stream, encoding="UTF-8", xml_declaration=True)
        result = run_jmeter(command, plan.parent)
        summary.append(f"JMeter Exit Code: {result.returncode}")
        log_errors = jmeter_log_errors(log)
        if log_errors:
            summary.append(f"JMeter Log Errors: {len(log_errors)}, first: {log_errors[0]}")
            print(f"JMeter logged {len(log_errors)} error(s); first: {log_errors[0]}", file=sys.stderr)
        if not jtl.is_file():
            raise ValueError(f"JMeter exited with code {result.returncode} without creating results: {jtl}")
        summary.append(f"Results: {jtl}")
        rows, failures = read_results(jtl)
        summary.append(f"Samples: {rows[-1][1]}, Failures: {failures}")
        sla_results = []
        if sla_rules is not None:
            windows, first_delay = steady_windows(tree)
            sla_results = evaluate_slas(read_samples(jtl), sla_rules, windows, first_delay)
            passed = sum(check.status == "PASS" for check in sla_results)
            print(f"SLAs: {passed}/{len(sla_results)} passed")
            for check in sla_results:
                print(f"  {format_sla(check)}")
            summary.append(f"SLAs: {passed}/{len(sla_results)} passed")
            summary += [f"SLA: {format_sla(check)}" for check in sla_results]
        write_workbook(output, rows, report_name, sla_results)
        summary.append(f"Excel: {output / (report_name + '.xlsx')}")
        print(f"Excel: {output / (report_name + '.xlsx')}")
        report = write_dashboard(executable, jtl, output, report_name, log, user_properties)
        summary.append(f"HTML: {report}")
        print(f"HTML: {report}")
        sla_failures = sum(check.status == "FAIL" for check in sla_results)
        if result.returncode:
            outcome = f"FAILED: JMeter exited with code {result.returncode}"
            print(f"JMeter exited with code {result.returncode}; inspect {log}", file=sys.stderr)
            return 1
        problems = ([f"{failures} sample(s) failed"] if failures else []) + \
                   ([f"{sla_failures} SLA check(s) failed"] if sla_failures else []) + \
                   ([f"JMeter logged {len(log_errors)} error(s)"] if log_errors else [])
        if problems:
            outcome = "FAILED: " + ", ".join(problems)
            print(f"{', '.join(problems)}; inspect {jtl} and {log}", file=sys.stderr)
            return 1
        outcome = "PASSED"
        return 0
    except BaseException as exc:
        outcome = f"ERROR: {exc or type(exc).__name__}"
        raise
    finally:
        if temp_created:
            try:
                run_plan.unlink(missing_ok=True)
            except OSError as cleanup_error:
                print(f"Warning: could not delete temporary plan {run_plan}: {cleanup_error}", file=sys.stderr)
        try:
            append_log(execution_log, [
                f"Load Test End Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
                f"Duration: {round(time.monotonic() - started)} sec",
                *summary,
                f"Outcome: {outcome}",
                "############### END OF JMETER LOAD TEST ###############",
                "",
            ])
            print(f"Execution log: {execution_log}")
        except OSError as log_error:
            print(f"Warning: could not update execution log {execution_log}: {log_error}", file=sys.stderr)


def _bool_arg(value: str) -> bool:
    text = value.strip().lower()
    if text in ("true", "yes", "y", "1"):
        return True
    if text in ("false", "no", "n", "0"):
        return False
    raise argparse.ArgumentTypeError(f"expected true or false, got {value!r}")


def _int_arg(minimum: int):
    def parse(value: str) -> int:
        try:
            number = int(value.strip())
        except ValueError:
            raise argparse.ArgumentTypeError(f"expected a whole number, got {value!r}") from None
        if number < minimum:
            raise argparse.ArgumentTypeError(f"must be at least {minimum}, got {number}")
        return number
    return parse


def _loops_arg(value: str) -> int:
    if value.strip().lower() in ("infinite", "-1"):
        return -1
    return _int_arg(1)(value)


def _schedule_arg(value: str) -> list[ScheduleRow]:
    rows = []
    for text in (part.strip() for part in re.split(r"[;\r\n]+", value)):
        if not text:
            continue
        fields = [field.strip() for field in text.split(",")]
        if len(fields) != 5:
            raise argparse.ArgumentTypeError(
                f"each row needs 5 values (threads,initial delay,startup time,hold,shutdown), got {text!r}")
        try:
            row = tuple(int(field) for field in fields)
        except ValueError:
            raise argparse.ArgumentTypeError(f"expected whole numbers, got {text!r}") from None
        if row[0] < 1 or min(row[1:]) < 0:
            raise argparse.ArgumentTypeError(f"threads must be at least 1 and times at least 0, got {text!r}")
        if row[2] + row[3] < 1:
            raise argparse.ArgumentTypeError(f"startup time plus hold must be at least 1 second, got {text!r}")
        rows.append(row)
    if not rows:
        raise argparse.ArgumentTypeError("the schedule has no rows")
    return rows


def _optional_path(value: str) -> Path | None:
    value = value.strip().strip('"')
    return Path(value) if value else None


def plan_data_files(tree: ET.ElementTree, plan: Path) -> list[tuple[str, Path | None]]:
    """CSV data file names in the plan, with the resolved path (None when it uses variables)."""
    files = []
    for element in tree.iter("CSVDataSet"):
        if element.get("enabled") == "false":
            continue
        name = _prop(element, "filename") or ""
        if not name:
            continue
        files.append((name, None if "${" in name else (Path(name) if Path(name).is_absolute() else plan.parent / name)))
    return files


def check_environment(args: argparse.Namespace, plan: Path | None, secrets_given: bool) -> int:
    """Print the readiness of this machine and, when given, a test's settings; nonzero if anything blocks a run."""
    results = []

    def report(status: str, item: str, detail: str = "") -> None:
        results.append(status)
        print(f"[{status:<4}] {item}" + (f": {detail}" if detail else ""))

    version = sys.version_info
    report("OK" if version >= (3, 10) else "FAIL", "Python", f"{sys.version.split()[0]} (3.10 or newer required)")
    for module, purpose, status in (("openpyxl", "Excel summaries", "FAIL"), ("docx", "Word reports", "WARN"),
                                    ("matplotlib", "charts in Word reports", "WARN")):
        try:
            __import__(module)
            report("OK", f"Python package {module}", purpose)
        except ImportError:
            report(status, f"Python package {module}", f"missing ({purpose}); run python -m pip install -r requirements.txt")
    java_home = os.environ.get("JAVA_HOME", "").strip().strip('"')
    java = shutil.which("java") or (shutil.which(str(Path(java_home) / "bin" / "java")) if java_home else None)
    if java:
        try:
            probe = subprocess.run([java, "-version"], capture_output=True, text=True, check=False, timeout=30)
            report("OK", "Java", ((probe.stderr or probe.stdout).splitlines() or [java])[0])
        except (OSError, subprocess.TimeoutExpired) as exc:
            report("FAIL", "Java", f"{java} could not be run: {exc}")
    else:
        report("FAIL", "Java", "not found on PATH or in JAVA_HOME; install a Java version supported by JMeter")
    configured, executable = resolve_jmeter(args.jmeter)
    if executable:
        report("OK", "JMeter", executable)
        extensions = Path(executable).resolve().parent.parent / "lib" / "ext"
        if extensions.is_dir():
            found = any(extensions.glob("jmeter-plugins-casutg-*.jar"))
            report("OK" if found else "WARN", "Custom Thread Groups plugin (step loads)",
                   "installed" if found else "missing; install it with the JMeter Plugins Manager for step loads")
    else:
        report("FAIL", "JMeter", f"{configured} not found; set JMETER_PATH or JMETER_HOME, or add JMeter's bin "
                                 "folder to PATH")
    if args.config:
        report("OK", "Settings", str(args.config))
    if plan is not None:
        try:
            tree = validate_plan(plan.resolve())
            report("OK", "Test plan", str(plan))
        except ValueError as exc:
            report("FAIL", "Test plan", str(exc))
            tree = None
        if tree is not None:
            groups = [g.get("testclass") for g in tree.iter() if "ThreadGroup" in (g.get("testclass") or "")]
            other = sorted({g for g in groups if g not in ("ThreadGroup", UTG_CLASS, "SetupThreadGroup",
                                                           "PostThreadGroup")})
            if other:
                report("WARN", "Thread groups", f"{', '.join(other)} are not changed by the load settings")
            for name, path in plan_data_files(tree, plan.resolve()):
                if path is None:
                    report("OK", "Data file", f"{name} (set at run time)")
                elif not path.is_file():
                    report("FAIL", "Data file", f"{name} not found at {path}")
                elif Path(name).is_absolute():
                    report("WARN", "Data file", f"{name} is an absolute path; use a path relative to the plan")
                else:
                    report("OK", "Data file", name)
            for risk in find_secret_risks(tree):
                report("WARN", "Possible secret exposure", risk)
            uses_properties = any("__P(" in (e.text or "") for e in tree.iter())
            secrets = args.secrets if secrets_given else default_secrets(args.spec_id or plan.stem)
            if secrets is not None:
                report("OK" if secrets.is_file() else "FAIL", "Secrets file",
                       f"{secrets}{'' if secrets.is_file() else ' not found'} (contents not read)")
            elif uses_properties:
                report("WARN", "Secrets file", "the plan reads properties with ${__P(...)} but no secrets file was "
                                               "found; see /jmeter-secrets")
    if args.user_properties is not None:
        report("OK" if args.user_properties.is_file() else "FAIL", "User properties", str(args.user_properties))
    if args.sla is not None:
        try:
            rules = load_sla_rules(args.sla, args.spec_id or (plan.stem if plan else ""))
            report("OK", "SLA file", f"{args.sla} ({len(rules)} rule(s) for this test)")
        except ValueError as exc:
            report("FAIL", "SLA file", str(exc))
    if executable and plan is not None:
        secrets = args.secrets if secrets_given else default_secrets(args.spec_id or plan.stem)
        try:
            check_command_safe([executable, str(plan.resolve()), str(args.output.resolve()),
                                *(str(p.resolve()) for p in (args.user_properties, secrets) if p is not None)])
        except ValueError as exc:
            report("FAIL", "Paths", str(exc))
    failed, warnings = results.count("FAIL"), results.count("WARN")
    print(f"\n{f'{failed} problem(s) must be fixed before running' if failed else 'Ready'}"
          f"{f', {warnings} warning(s)' if warnings else ''}.")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    pre = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    pre.add_argument("--config", type=Path)
    pre.add_argument("--load-model", type=str.lower)
    known, _ = pre.parse_known_args(argv)
    cli_options = {token.split("=", 1)[0] for token in argv if token.startswith("--")}
    config_argv: list[str] = []
    try:
        if known.config is not None:
            settings_file = load_settings(known.config)
        else:
            # Machine settings still apply when running a plan directly or checking the environment.
            local = Path("config") / LOCAL_SETTINGS
            settings_file = {key: value for key, value in read_settings(local).items()
                             if key in ("JMETER_PATH", "OUTPUT_DIR", "USER_PROPERTIES")} if local.is_file() else {}
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    if known.load_model:
        settings_file["LOAD_MODEL"] = known.load_model
    if cli_options & ({"--utg-schedule"} | set(STEP_KEYS.values())):
        # A schedule given on the command line replaces the file's schedule as a whole.
        settings_file = {key: value for key, value in settings_file.items()
                         if key not in STEP_KEYS and key != "UTG_SCHEDULE"}
    pairs = settings_to_argv(settings_file)
    config_argv = [token for option, value in zip(pairs[::2], pairs[1::2]) if option not in cli_options
                   for token in (option, value)]
    if known.config is not None and "--sla" not in cli_options and SLA_FILE.is_file():
        config_argv += ["--sla", str(SLA_FILE)]
    tokens = config_argv + argv
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("plan", type=Path, nargs="?", help="JMeter .jmx test plan (or JMX_FILE in --config)")
    parser.add_argument("--plan", dest="plan_option", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--config", type=Path,
                        help="Settings file such as testplans\\MyApp\\config\\MyTest.cfg (KEY=value); config\\local.cfg is "
                             "read first for machine settings. Command-line options override the file.")
    parser.add_argument("--confirm", choices=["RUN"],
                        help="Skip the interactive prompt for unattended runs, for example in CI. Only use it for "
                             "targets you are authorized to load-test.")
    parser.add_argument("--check", action="store_true",
                        help="Check Java, JMeter, plugins, Python packages and the test's files, then exit")
    parser.add_argument("--jmeter", help="Path to JMeter executable (defaults to JMETER_PATH, JMETER_HOME, then PATH)")
    parser.add_argument("--output", type=Path, default=Path("reports"), help="Output root directory")
    parser.add_argument("--spec-id", help="Report spec ID (defaults to the JMX filename without extension)")
    parser.add_argument("--label", help="Report scope label (defaults to one built from the load settings, or all)")
    parser.add_argument("--sla", type=_optional_path,
                        help="SLA file (sla.json format) to evaluate after the run; a failed SLA fails the run. "
                             "With --config, sla.json is used when present; empty to skip")
    parser.add_argument("--user-properties", type=_optional_path,
                        help="JMeter user properties file added with -q to the test run and dashboard generation, "
                             "e.g. for jmeter.reportgenerator.exporter.html.series_filter; empty to skip")
    parser.add_argument("--secrets", type=_optional_path,
                        help="Properties file with secrets, kept outside the repository and read in plans with "
                             "${__P(name)}; added with -q to the test run only, never logged. Defaults to "
                             "JMETER_SECRETS or ~/.jmeter-secrets/<spec id>.secrets.properties when it exists; "
                             "empty to skip")
    load = parser.add_argument_group(
        "load profile", "Override every standard Thread Group in the plan; omitted options keep the plan's values. "
                        "The JMX file itself is not modified.")
    load.add_argument("--on-sample-error", type=str.lower, choices=SAMPLE_ERROR_ACTIONS,
                      help="Action to be taken after a sampler error")
    load.add_argument("--threads", type=_int_arg(1), help="Number of threads (users)")
    load.add_argument("--ramp-up", type=_int_arg(0), help="Ramp-up period in seconds")
    load.add_argument("--loops", type=_loops_arg, help="Loop count, or 'infinite' (requires thread lifetime)")
    load.add_argument("--same-user-on-each-iteration", type=_bool_arg, metavar="true|false")
    load.add_argument("--delay-thread-creation", type=_bool_arg, metavar="true|false",
                      help="Delay thread creation until needed")
    load.add_argument("--thread-lifetime", type=_bool_arg, metavar="true|false",
                      help="Specify thread lifetime (enables duration and startup delay)")
    load.add_argument("--duration", type=_int_arg(1), help="Thread lifetime duration in seconds")
    load.add_argument("--startup-delay", type=_int_arg(0), help="Thread lifetime startup delay in seconds")
    load.add_argument("--load-model", type=str.lower, choices=("standard", "ultimate"), default="standard",
                      help="standard: Thread Group options above; ultimate: step load with the Ultimate Thread "
                           "Group plugin, from --utg-schedule or the --step-* options")
    step = parser.add_argument_group(
        "step load (--load-model ultimate)",
        "Run every standard or Ultimate Thread Group in the plan as an Ultimate Thread Group with this schedule. "
        "Give --utg-schedule, or the --step-* options. --on-sample-error and --same-user-on-each-iteration "
        "also apply; the other Thread Group options do not.")
    step.add_argument("--utg-schedule", type=_schedule_arg, metavar="ROWS",
                      help="Rows of 'threads,initial delay,startup time,hold,shutdown' in seconds, separated by ';', "
                           "as in the plugin's table, e.g. '10,0,30,600,10;10,330,30,270,10'")
    step.add_argument("--step-start-users", type=_int_arg(1), help="Users started in the first step")
    step.add_argument("--step-users", type=_int_arg(1), help="Users added by each later step "
                                                             "(defaults to --step-start-users)")
    step.add_argument("--step-count", type=_int_arg(1), help="Number of steps, including the first")
    step.add_argument("--step-ramp-up", type=_int_arg(0), help="Seconds to start each step's users (default 0)")
    step.add_argument("--step-hold", type=_int_arg(1), help="Seconds to hold the load after each step's ramp-up")
    step.add_argument("--step-shutdown", type=_int_arg(0), help="Seconds to stop all users at the end (default 0)")
    args = parser.parse_args(tokens)
    plan = args.plan or args.plan_option
    secrets_given = any(token == "--secrets" or token.startswith("--secrets=") for token in tokens)
    if args.check:
        return check_environment(args, plan, secrets_given)
    if plan is None:
        parser.error("give a .jmx plan, or a settings file with JMX_FILE (--config)")
    step_values = {"--step-start-users": args.step_start_users, "--step-users": args.step_users,
                   "--step-count": args.step_count, "--step-ramp-up": args.step_ramp_up,
                   "--step-hold": args.step_hold, "--step-shutdown": args.step_shutdown}
    has_steps = any(value is not None for value in step_values.values())
    schedule = None
    if args.load_model == "ultimate":
        standard = [option for option, value in (
            ("--threads", args.threads), ("--ramp-up", args.ramp_up), ("--loops", args.loops),
            ("--delay-thread-creation", args.delay_thread_creation), ("--thread-lifetime", args.thread_lifetime),
            ("--duration", args.duration), ("--startup-delay", args.startup_delay)) if value is not None]
        if standard:
            parser.error(f"{', '.join(standard)} do not apply to --load-model ultimate; "
                         "use --utg-schedule or the --step-* options")
        if args.utg_schedule is not None and has_steps:
            parser.error("use either --utg-schedule or the --step-* options, not both")
        if args.utg_schedule is not None:
            schedule = args.utg_schedule
        elif has_steps:
            missing = [option for option in ("--step-start-users", "--step-count", "--step-hold")
                       if step_values[option] is None]
            if missing:
                parser.error(f"step load needs {', '.join(missing)}")
            schedule = step_schedule(args.step_start_users, args.step_users or args.step_start_users,
                                     args.step_count, args.step_ramp_up or 0, args.step_hold, args.step_shutdown or 0)
        else:
            parser.error("--load-model ultimate needs --utg-schedule or the --step-* options")
    elif args.utg_schedule is not None or has_steps:
        parser.error("--utg-schedule and the --step-* options need --load-model ultimate")
    settings = ThreadSettings(
        on_sample_error=args.on_sample_error, threads=args.threads, ramp_up=args.ramp_up, loops=args.loops,
        same_user=args.same_user_on_each_iteration, delayed_start=args.delay_thread_creation,
        lifetime=args.thread_lifetime, duration=args.duration, startup_delay=args.startup_delay, ultimate=schedule,
    )
    secrets = args.secrets if secrets_given else default_secrets(args.spec_id or plan.stem)
    label = args.label or auto_label(settings, from_steps=args.utg_schedule is None)
    try:
        return run(plan, args.jmeter, args.output, args.spec_id, label, settings, args.user_properties,
                   secrets, args.sla, confirmed=args.confirm == "RUN")
    except (OSError, ValueError, csv.Error) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
