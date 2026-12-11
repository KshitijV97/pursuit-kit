import json
from pathlib import Path
from subprocess import CompletedProcess
import tempfile
import unittest
from unittest.mock import Mock, patch

from scripts import acceptance, project_status


class AcceptanceReportTests(unittest.TestCase):
    def test_report_records_success_failure_and_unstarted_checks_as_distinct_verdicts(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "acceptance.json"
            criteria = {
                "AC01": ("Happy path", ["passcase"]),
                "AC02": ("Known regression", ["failcase"]),
                "AC03": ("Skipped coverage", ["skipcase"]),
            }
            def run(cases):
                return Mock(wasSuccessful=Mock(return_value=cases != ["failcase"]),
                            testsRun=1, skipped=[("test", "not available")] if cases == ["skipcase"] else [])
            with patch.object(acceptance, "CRITERIA", criteria), patch.object(acceptance, "run_cases", side_effect=run):
                self.assertEqual(acceptance.regression(path), 1)
            saved = json.loads(path.read_text())
            self.assertEqual([row["status"] for row in saved.values()], ["Passed", "Failed", "Not run"])
            self.assertTrue(all(row["tests"] == 1 for row in saved.values()))

    def test_missing_or_invalid_criterion_results_do_not_show_as_passing(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "acceptance.json"
            self.assertTrue(all(row["status"] == "Not run" for row in project_status.read_report(path).values()))
            path.write_text("{unfinished")
            self.assertTrue(all(row["status"] == "Not run" for row in project_status.read_report(path).values()))
            path.write_text(json.dumps({"AC01": {"status": "Passed", "tests": 1},
                                        "AC02": {"status": "garbage", "tests": 1},
                                        "AC03": {"status": "Passed", "tests": "unknown"}}))
            report = project_status.read_report(path)
            self.assertEqual(report["AC01"]["status"], "Passed")
            self.assertEqual(report["AC02"]["status"], "Not run")
            self.assertEqual(report["AC03"]["status"], "Not run")
            self.assertIn("[Workflow run](https://example.test/run)",
                          project_status.markdown_summary(report, "https://example.test/run"))


class ProjectPublisherTests(unittest.TestCase):
    def setUp(self):
        self.options = [{"name": label, "id": label.lower()} for label in ("Passed", "Failed", "Not run")]
        self.project = {"id": "example-project", "field": {"id": "field", "options": self.options}}
        self.calls = []

    def test_graphql_reports_failed_operation_without_printing_raw_github_output(self):
        cases = [
            ('{"errors":[{"type":"INSUFFICIENT_SCOPES","message":"private detail"}]}',
             "private detail", "token needs the project write scope"),
            ("", "gh: Bad credentials (HTTP 401) private detail", "GitHub rejected the token"),
            ('{"errors":[{"type":"undefinedField","message":"private detail"}]}',
             "private detail", "GitHub rejected the GraphQL operation"),
        ]
        for stdout, stderr, message in cases:
            with self.subTest(message=message):
                result = CompletedProcess(["gh"], 1, stdout, stderr)
                with patch.object(project_status.subprocess, "run", return_value=result):
                    with self.assertRaisesRegex(RuntimeError, f"FindProject.*{message}") as error:
                        project_status.graphql("query FindProject { viewer { login } }", {})
                self.assertNotIn("private detail", str(error.exception))

    def test_board_reuses_existing_draft_cards_and_writes_one_status_for_every_criterion(self):
        report = {
            "AC01": {"title": "Draft a PDF", "status": "Passed", "tests": 3},
            "AC02": {"title": "Handle an invalid citation", "status": "Failed", "tests": 2},
        }
        def request(query, variables):
            self.calls.append((query, variables))
            if "user(login" in query:
                return {"user": {"projectV2": self.project}}
            if "items(first" in query:
                return {"node": {"items": {"pageInfo": {"hasNextPage": False}, "nodes": [
                    {"id": "old-item", "content": {"id": "old-draft", "title": "Pursuit Kit AC01 — Previous criterion wording"}},
                ]}}}
            if "updateProjectV2DraftIssue" in query:
                self.assertEqual(variables["id"], "old-draft")
                self.assertEqual(variables["title"], "Pursuit Kit AC01 — Draft a PDF")
                self.assertIn("Passed", variables["body"])
                return {"updateProjectV2DraftIssue": {}}
            if "addProjectV2DraftIssue" in query:
                self.assertIn("AC02", variables["title"])
                return {"addProjectV2DraftIssue": {"projectItem": {"id": "new-item"}}}
            if "updateProjectV2ItemFieldValue" in query:
                return {"updateProjectV2ItemFieldValue": {}}
            raise AssertionError("Unexpected GitHub API operation")

        project_status.update_project("owner", 1, report, "https://example.test/run", request)
        updates = [values for query, values in self.calls if "updateProjectV2ItemFieldValue" in query]
        self.assertEqual([(value["item"], value["status"]) for value in updates],
                         [("old-item", "passed"), ("new-item", "failed")])
        self.assertEqual([values["field"] for values in updates], ["field", "field"],
                         "Regression statuses must use their own field, not the board's Status column")

    def test_missing_status_field_is_created_with_three_explicit_options(self):
        result = {"createProjectV2Field": {"projectV2Field": self.project["field"]}}
        request = Mock(return_value=result)
        field, options = project_status.get_field({"id": "example-project", "field": None}, request)
        self.assertEqual(field, "field")
        self.assertEqual(set(options), {"Passed", "Failed", "Not run"})
        sent = request.call_args.args[1]["input"]
        self.assertEqual(sent["name"], "Pursuit Kit regression")
        self.assertEqual(sent["dataType"], "SINGLE_SELECT")
        with self.assertRaisesRegex(RuntimeError, "needs Passed"):
            project_status.get_field({"id": "example-project", "field": {"id": "other", "options": []}})
