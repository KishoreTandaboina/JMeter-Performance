import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from docx import Document

import report_tool


class WordReportTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.reports = Path(self.directory.name) / "reports"
        (self.reports / "analysis").mkdir(parents=True)

    def make_run(self, name):
        run = self.reports / "excel-html-reports" / name
        (run / "dashboard" / "content" / "js").mkdir(parents=True)
        rows = ["timeStamp,elapsed,label,success,allThreads,URL"]
        for i in range(20):
            rows.append(f"{1000 + i * 1000},{100 + i},Tx,true,2,null")
            rows.append(f"{1000 + i * 1000},{90 + i},Req,{'false' if i == 5 else 'true'},2,https://x/a")
        (run / f"{name}-2Users.jtl").write_text("\n".join(rows) + "\n", encoding="utf-8")
        (run / "dashboard" / "statistics.json").write_text(json.dumps({
            "Total": {"transaction": "Total", "sampleCount": 40, "errorPct": 2.5, "meanResTime": 104.5},
            "Req": {"transaction": "Req", "sampleCount": 20, "errorPct": 5.0, "meanResTime": 99.5},
        }), encoding="utf-8")
        (run / "dashboard" / "content" / "js" / "dashboard.js").write_text(
            'createTable($("#apdexTable"), {"overall": {"data": [0.95, 500, 1500, "Total"]}, '
            '"items": [{"data": [0.9, 500, 1500, "Req"]}]}, function(index, item){ return item; });\n'
            'createTable($("#errorsTable"), {"titles": ["Type of error", "Number of errors", "% in errors", '
            '"% in all samples"], "items": [{"data": ["500/Internal", 1, 100.0, 2.5]}]}, function(){});\n',
            encoding="utf-8")
        return run

    def test_markdown_report_becomes_word_document_with_tables_and_formatting(self):
        report = self.reports / "analysis" / "Analysis_single_x.md"
        report.write_text(
            "# Title here\n\n## 1. Summary\n\nVerdict: **Healthy** with `code` and [a link](x.md).\n"
            "continued line.\n\n- bullet one\n  - nested bullet\n1. **First** item\n   wrapped text\n\n"
            "| A | B |\n|---|---|\n| 1 | **2** |\n\n```text\n/jmeter-run x\n```\n", encoding="utf-8")
        document = Document(report_tool.build(report))
        texts = [p.text for p in document.paragraphs]
        self.assertEqual([p.text for p in document.paragraphs if p.style.name == "Title"], ["Title here"])
        self.assertIn("Verdict: Healthy with code and a link. continued line.", texts)
        self.assertIn("1. First item wrapped text", texts)
        self.assertIn("nested bullet", texts)
        self.assertIn("/jmeter-run x", texts)
        self.assertTrue(any(run.bold and run.text == "Healthy" for p in document.paragraphs for run in p.runs))
        table, = document.tables
        self.assertEqual([[c.text for c in row.cells] for row in table.rows], [["A", "B"], ["1", "2"]])
        self.assertEqual(len(document.inline_shapes), 0)

    def test_referenced_runs_get_dashboard_tables_and_charts_before_findings(self):
        self.make_run("20261215-120000-Demo")
        self.make_run("20261215-120000-Demo-2")
        report = self.reports / "analysis" / "Analysis_single_20261215_120000_Demo.md"
        report.write_text(
            "# Report\n\n## 3. Results\n\nRun `20261215-120000-Demo`, file "
            "20261215-120000-Demo-2Users.jtl.\n\n## 4. Findings\n\nNone.\n", encoding="utf-8")
        output = report_tool.build(report)
        self.assertEqual(output, report.with_suffix(".docx"))
        document = Document(output)
        headings = [p.text for p in document.paragraphs if p.style.name.startswith("Heading")]
        self.assertEqual(headings.count("Test results dashboard: 20261215-120000-Demo"), 1)
        self.assertNotIn("Test results dashboard: 20261215-120000-Demo-2", headings)
        self.assertLess(headings.index("Test results dashboard: 20261215-120000-Demo"), headings.index("4. Findings"))
        self.assertEqual(len(document.inline_shapes), 4)
        tables = {tuple(c.text for c in t.rows[0].cells): [[c.text for c in r.cells] for r in t.rows]
                  for t in document.tables}
        self.assertEqual(tables[("Label", "APDEX", "Satisfied up to", "Tolerated up to")][1:],
                         [["Total", "0.950", "500 ms", "1500 ms"], ["Req", "0.900", "500 ms", "1500 ms"]])
        statistics = next(rows for header, rows in tables.items() if header[:2] == ("Label", "Samples"))
        self.assertEqual([row[0] for row in statistics[1:]], ["Req", "Total"])
        errors = next(rows for header, rows in tables.items() if header[0] == "Type of error")
        self.assertEqual(errors[1], ["500/Internal", "1", "100.00%", "2.50%"])

    def test_branding_adds_cover_details_logo_header_and_classification(self):
        logo = Path(self.directory.name) / "logo.png"
        logo.write_bytes(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="))
        branding_file = Path(self.directory.name) / "report.cfg"
        branding_file.write_text(f"# brand\nCLIENT=Contoso\nPROJECT=Store 2.4\nAUTHOR=Kim\nLOGO={logo}\n"
                                 "CLASSIFICATION=Confidential\n", encoding="utf-8")
        report = self.reports / "analysis" / "Analysis_single_x.md"
        report.write_text("# My test\n\n## 1. Summary\n\nFine.\n", encoding="utf-8")
        self.assertEqual(report_tool.main([str(report), "--branding", str(branding_file), "--prepared-by", "Fabrikam"]), 0)
        document = Document(report.with_suffix(".docx"))
        text = "\n".join(p.text for p in document.paragraphs)
        for expected in ("Client: Contoso", "Project: Store 2.4", "Prepared by: Kim, Fabrikam", "Confidential"):
            self.assertIn(expected, text)
        self.assertEqual(len(document.inline_shapes), 1)
        section = document.sections[0]
        self.assertTrue(section.different_first_page_header_footer)
        self.assertEqual(section.header.paragraphs[0].text, "Contoso · Store 2.4")
        self.assertTrue(section.footer.paragraphs[0].text.startswith("Confidential · Performance test report"))
        branding_file.write_text("CLIENTS=x\n", encoding="utf-8")
        with patch("sys.stderr"):
            self.assertEqual(report_tool.main([str(report), "--branding", str(branding_file)]), 1)

    def test_logos_in_other_formats_are_converted_and_non_images_are_rejected_cleanly(self):
        from PIL import Image
        logo = Path(self.directory.name) / "logo.png"
        Image.new("RGB", (40, 20), "navy").save(logo, "WEBP")
        report = self.reports / "analysis" / "Analysis_single_x.md"
        report.write_text("# T\n\nText.\n", encoding="utf-8")
        document = Document(report_tool.build(report, branding={"LOGO": str(logo)}))
        self.assertEqual(len(document.inline_shapes), 1)
        logo.write_text("not an image", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "not a readable image"):
            report_tool.build(report, branding={"LOGO": str(logo)})


if __name__ == "__main__":
    unittest.main()
