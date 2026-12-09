import base64
import io
import json
import tempfile
import unittest
import zipfile
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from unittest.mock import patch
from urllib.error import HTTPError

from app import (CAREER_TEMPLATE, ENDPOINT, GO_API, MODEL, DraftEvidenceError, UserError, check_go_key,
                 evidence, extract_file, fetch_job, generate_go, new_server, validate_draft)


def file_data(name, body):
    return {"name": name, "data": base64.b64encode(body).decode()}


PROFILE = {
    "name": "Alex Test", "contact": "alex@example.test", "linkedin": "https://www.linkedin.com/in/example",
    "portfolio": "https://example.test", "github": "https://github.com/example",
    "career": "# Work experience\n## Engineer at Example\n- Built a scheduler for 3 services using Python.",
}
def sourced(record, wording):
    return {"section": "Experience", "id": record["id"],
            "source_excerpt": record["evidence"], "text": wording}


OUTPUT = {"bullets": [sourced(evidence(PROFILE["career"])[0], "Built a Python scheduler for 3 services.")]}
JOB = "Create developer infrastructure and maintain robust Python services."


class TestEvidence(unittest.TestCase):
    def test_template_has_no_evidence_and_real_notes_do(self):
        self.assertEqual(evidence(CAREER_TEMPLATE), [])
        self.assertEqual(evidence(PROFILE["career"])[0]["heading"], "Engineer at Example")

    def test_unknown_citations_and_invented_numbers_and_urls_fail(self):
        items = evidence(PROFILE["career"])
        for bad in (
            {"id": "2", "text": "Built a scheduler."},
            sourced(items[0], "Maintained 40 services."),
            sourced(items[0], "Built a scheduler at https://example.test/private."),
        ):
            with self.subTest(bad=bad), self.assertRaises(UserError):
                validate_draft({"bullets": [{"section": "Experience", **bad}]}, items)
        self.assertEqual(validate_draft(OUTPUT, items)[0]["source"]["evidence"], items[0]["evidence"])

    def test_number_formatting_matches_but_a_changed_value_reports_the_cited_note(self):
        items = evidence("# Work\n## Engineer\n- Reduced latency by 12 % across 5,000 requests.")
        formatted = sourced(items[0], "Reduced latency by 12% across 5000 requests.")
        self.assertEqual(validate_draft({"bullets": [formatted]}, items)[0]["text"], formatted["text"])
        invented = {**formatted, "text": "Reduced latency by 20% across 5000 requests."}
        with self.assertRaises(DraftEvidenceError) as raised:
            validate_draft({"bullets": [invented]}, items)
        self.assertEqual(raised.exception.issues, [{
            "kind": "number", "bullet": 1, "wording": invented["text"], "missing": ["20%"], "source": items[0],
        }])
        self.assertEqual(items[0]["line"], 3)

    def test_bullet_position_or_wrong_id_cannot_change_the_attributed_employer(self):
        items = evidence("# Work\n## Bank A\n- Built the internal scheduling service for 40 pipelines."
                         "\n## Bank B\n- Delivered the payment platform with ISO 20022 files.")
        intended = sourced(items[1], "Delivered the payments platform with ISO 20022 files.")
        self.assertTrue(all(item["id"].startswith("ev_") for item in items))
        for wrong_id in ("1", items[0]["id"]):
            bullet = {**intended, "id": wrong_id}
            result = validate_draft({"bullets": [bullet]}, items)
            self.assertEqual(result[0]["source"]["heading"], "Bank B")
        unmatched = {**intended, "id": items[0]["id"], "source_excerpt": "The year-end test report does not exist."}
        with self.assertRaises(DraftEvidenceError) as raised:
            validate_draft({"bullets": [unmatched]}, items)
        self.assertEqual(raised.exception.issues, [{
            "kind": "citation", "bullet": 1, "wording": intended["text"],
        }])

    def test_bare_github_link_does_not_turn_account_digits_into_a_metric(self):
        items = evidence("# Projects\n- Measured F1 at 0.943 using the benchmark (https://github.com/sample97/test).")
        bullet = sourced(items[0], "Measured F1 at 0.943 (github.com/sample97/test).")
        self.assertEqual(validate_draft({"bullets": [bullet]}, items)[0]["text"], bullet["text"])
        with self.assertRaisesRegex(UserError, "link absent"):
            validate_draft({"bullets": [{**bullet, "text": bullet["text"].replace("sample97", "sample98")}]}, items)

    def test_word_file_extracts_paragraphs(self):
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as zipped:
            zipped.writestr("word/document.xml",
                          '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                          '<w:body><w:p><w:r><w:t>Build a scheduler</w:t></w:r></w:p>'
                          '<w:p><w:r><w:t>Use Python</w:t></w:r></w:p></w:body></w:document>')
        self.assertEqual(extract_file(file_data("job.docx", output.getvalue()), 100), "Build a scheduler\nUse Python")

    def test_job_link_refuses_private_hosts_and_mixed_dns(self):
        with self.assertRaises(UserError):
            fetch_job("https://127.0.0.1/")
        resolver = [
            (2, 1, 6, "", ("8.8.8.8", 443)),
            (2, 1, 6, "", ("192.168.1.10", 443)),
        ]
        with patch("app.socket.getaddrinfo", return_value=resolver), self.assertRaises(UserError):
            fetch_job("https://job.test/")


class TestGo(unittest.TestCase):
    @patch("app.build_opener")
    def test_inference_identifies_pursuit_kit_and_uses_a_session(self, build):
        seen = []
        def enforce_client_contract(request, timeout):
            headers = {name.lower(): value for name, value in request.header_items()}
            if headers.get("user-agent") != "PursuitKit/1.0" or not headers.get("x-opencode-session"):
                raise HTTPError(request.full_url, 403, "Forbidden", {}, io.BytesIO(b"{}"))
            seen.append(request)
            return io.BytesIO(json.dumps({
                "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(OUTPUT)}}],
            }).encode())

        build.return_value.open.side_effect = enforce_client_contract
        draft, _ = generate_go("fixture-key", MODEL, JOB, [], "", "Software Engineering")
        self.assertEqual(draft, OUTPUT)
        self.assertEqual(seen[0].full_url, ENDPOINT)
        self.assertNotIn(b"fixture-key", seen[0].data)

    @patch("app.build_opener")
    def test_inference_denial_is_not_mistaken_for_an_entitlement_error(self, build):
        opener = build.return_value
        opener.open.side_effect = HTTPError(ENDPOINT, 403, "Forbidden", {},
                                             io.BytesIO(b'{"error":{"message":"private upstream text"}}'))
        with self.assertRaisesRegex(UserError, "HTTP 403.*Test Go key"):
            generate_go("fixture-key", MODEL, JOB, [], "", "Software Engineering")

    @patch("app.build_opener")
    def test_usage_check_only_sends_the_key_to_the_read_only_endpoint(self, build):
        opener = build.return_value
        meters = {"rolling": {"status": "ok"}, "weekly": {"status": "rate-limited"}, "monthly": {"status": "ok"}}
        for payload in (meters, {"usage": meters}):
            opener.open.return_value = io.BytesIO(json.dumps(payload).encode())
            self.assertEqual(check_go_key("fixture-key"), ["weekly"])
        request = opener.open.call_args.args[0]
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(request.full_url, GO_API + "/v1/usage")
        self.assertIsNone(request.data)

        opener.open.side_effect = HTTPError(request.full_url, 403, "Forbidden", {},
                                             io.BytesIO(b'{"error":{"type":"EntitlementError"}}'))
        with self.assertRaisesRegex(UserError, "does not have OpenCode Go access"):
            check_go_key("fixture-key")


class TestWorkflow(unittest.TestCase):
    def setUp(self):
        self.workspace = tempfile.TemporaryDirectory()
        self.model_calls = []
        self.fetch_calls = []
        self.output = OUTPUT

        def writer(key, model, job, career, reference, role):
            self.model_calls.append((key, model, job, career, reference, role))
            return self.output, {"prompt_tokens": 40, "completion_tokens": 12}

        def fetch(url):
            self.fetch_calls.append(url)
            return JOB

        self.server = new_server(0, Path(self.workspace.name), model_call=writer, job_fetch=fetch)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.token = self.request("GET", "/api/state")[1]["token"]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.workspace.cleanup()

    def request(self, method, path, payload=None, *, token=True, host=None):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        headers = {}
        if token and hasattr(self, "token"):
            headers["X-Pursuit-Token"] = self.token
        if host:
            headers["Host"] = host
        try:
            conn.request(method, path, body=json.dumps(payload).encode() if payload is not None else None, headers=headers)
            response = conn.getresponse()
            contents = response.read().decode()
            if response.headers.get_content_type() == "application/json":
                contents = json.loads(contents)
            return response.status, contents
        finally:
            conn.close()

    def setup_profile(self):
        self.assertEqual(self.request("POST", "/api/profile", PROFILE)[0], 200)
        self.assertEqual(self.request("POST", "/api/settings", {"model": "glm-5.3-flash", "key": "fake-key"})[0], 200)

    def test_profile_references_three_job_inputs_and_approval(self):
        self.setup_profile()
        for name in ("First", "Second"):
            self.assertEqual(self.request("POST", "/api/references", {"name": name, "content": "Experience\n- Short bullet."})[0], 200)
        _, state = self.request("GET", "/api/state")
        self.assertEqual(len(state["references"]), 2)
        self.assertEqual(state["profile"]["career"].strip(), PROFILE["career"])
        self.assertNotIn("fake-key", json.dumps(state))
        ref = state["references"][0]["id"]
        for job_source in ({"job": JOB}, {"url": "https://jobs.test/x"}, {"file": file_data("job.txt", JOB.encode())}):
            status, draft = self.request("POST", "/api/generate", {
                **job_source, "role": "AI Platform Engineering", "reference": ref, "label": "Test opening",
            })
            self.assertEqual(status, 200, draft)
            route = "/print/" + draft["id"]
            self.assertEqual(self.request("GET", route)[0], 409)
            self.assertEqual(self.request("POST", "/api/approve", {"id": draft["id"]})[0], 200)
            status, rendered = self.request("GET", route)
            self.assertEqual(status, 200)
            self.assertIn("Built a Python scheduler for 3 services.", rendered)
            self.assertIn("linkedin.com/in/example", rendered)
            self.assertNotIn(PROFILE["career"], rendered)
        self.assertEqual(len(self.model_calls), 3)
        self.assertEqual(self.fetch_calls, ["https://jobs.test/x"])
        self.assertTrue(all(call[2] == JOB for call in self.model_calls))
        history = self.request("GET", "/api/state")[1]["runs"]
        self.assertEqual(len(history), 3)
        self.assertTrue(all(item["approved"] for item in history))

    def test_profile_has_its_own_page_and_settings_is_a_dialog_on_both_pages(self):
        workspace_status, workspace = self.request("GET", "/")
        profile_status, profile = self.request("GET", "/profile")
        self.assertEqual((workspace_status, profile_status), (200, 200))
        self.assertIn('id="job-form"', workspace)
        self.assertIn('id="reference-list"', workspace)
        self.assertIn('id="history-list"', workspace)
        self.assertNotIn('id="profile-form"', workspace)
        self.assertIn('id="profile-form"', profile)
        self.assertNotIn('id="job-form"', profile)
        for page in (workspace, profile):
            self.assertIn('<dialog id="settings"', page)

    def test_generation_reports_every_unsupported_number_and_saves_only_after_correction(self):
        self.setup_profile()
        item = evidence(PROFILE["career"])[0]
        self.output = {"bullets": [
            sourced(item, "Built a scheduler for 4 services."),
            sourced(item, "Reduced run time by 25%."),
        ]}
        job = {"job": JOB, "role": "Software Engineering"}
        status, problem = self.request("POST", "/api/generate", job)
        self.assertEqual(status, 400)
        self.assertEqual([issue["missing"] for issue in problem["issues"]], [["4"], ["25%"]])
        self.assertEqual(problem["issues"][0]["source"]["line"], 3)
        self.assertIn("3 services", problem["issues"][0]["source"]["evidence"])
        self.assertEqual(self.request("GET", "/api/state")[1]["runs"], [])
        fixed = {**PROFILE, "career": "# Work experience\n## Engineer at Example\n- Built a scheduler for 4 services and reduced run time by 25%."}
        fixed["careerRevision"] = self.request("GET", "/api/state")[1]["profileRevision"]
        self.assertEqual(self.request("POST", "/api/profile", fixed)[0], 200)
        self.output = {"bullets": [sourced(evidence(fixed["career"])[0], bullet["text"]) for bullet in self.output["bullets"]]}
        self.assertEqual(self.request("POST", "/api/generate", job)[0], 200)

    def test_education_only_output_cannot_drop_work_or_projects_from_saved_profile(self):
        career = PROFILE["career"] + (
            "\n# Projects\n## Example model service\n- Deployed a model-serving service with FastAPI."
            "\n# Education\n## Example University\n- Studying machine learning in the MEng program."
        )
        self.assertEqual(self.request("POST", "/api/profile", {**PROFILE, "career": career})[0], 200)
        self.assertEqual(self.request("POST", "/api/settings", {"model": "glm-5.3-flash", "key": "fake"})[0], 200)
        self.output = {"bullets": [{
            **sourced(evidence(career)[-1], "Studying machine learning in the MEng program."),
            "section": "Education",
        }]}
        status, run = self.request("POST", "/api/generate", {"job": JOB, "role": "AI Platform Engineering"})
        self.assertEqual(status, 200, run)
        self.assertEqual([bullet["section"] for bullet in run["bullets"]], ["Experience", "Projects", "Education"])
        self.assertTrue(all(bullet["from_profile"] for bullet in run["bullets"][:2]))
        self.assertEqual(run["bullets"][0]["source"]["heading"], "Engineer at Example")

    def test_export_uses_project_titles_and_links_and_sorts_experience_independently_of_model_order(self):
        career = (
            "# Work experience\n"
            "## Older role — Jun 2020 – Sep 2022\n- Launched a reliable payment processing service.\n"
            "## Current role — Oct 2024 – Present\n- Operate model serving and alerting for production.\n"
            "## Recent role — 2022 – 2024\n- Shipped a self-service developer platform.\n"
            "# Projects\n"
            "## Opaque name\n- Resume title: Model Serving and Monitoring Dashboard\n"
            "- GitHub: https://github.com/example/serve\n- Website: https://serve.example.test\n"
            "- Built a dashboard for tracking model latency.\n"
            "## Separate project\n- GitHub: https://github.com/example/parity\n"
            "- Built a model parity test runner for deployment.\n"
        )
        self.assertEqual(self.request("POST", "/api/profile", {**PROFILE, "career": career})[0], 200)
        self.assertEqual(self.request("POST", "/api/settings", {"model": "glm-5.3-flash", "key": "fake"})[0], 200)
        records = evidence(career)
        self.output = {"bullets": [
            sourced(records[0], records[0]["evidence"]),
            sourced(records[2], records[2]["evidence"]),
            sourced(records[1], records[1]["evidence"]),
            {**sourced(records[6], records[6]["evidence"]), "section": "Projects", "project_title": "Wrong preview title"},
            {**sourced(records[8], records[8]["evidence"]), "section": "Projects", "project_title": "Model Deployment Parity Tests"},
        ]}
        status, run = self.request("POST", "/api/generate", {"job": JOB, "role": "Software Engineering"})
        self.assertEqual(status, 200, run)
        self.assertEqual([bullet["text"] for bullet in run["bullets"][:3]],
                         [records[i]["evidence"] for i in (1, 2, 0)])
        self.assertEqual({item["label"] for item in run["bullets"][3]["project_links"]}, {"GitHub", "Website"})
        self.assertEqual(run["bullets"][3]["display_title"], "Model Serving and Monitoring Dashboard")
        self.assertEqual(run["bullets"][4]["display_title"], "Model Deployment Parity Tests")
        self.assertEqual(self.request("POST", "/api/approve", {"id": run["id"]})[0], 200)
        status, html = self.request("GET", "/print/" + run["id"])
        self.assertEqual(status, 200)
        self.assertLess(html.index("Current role"), html.index("Recent role"))
        self.assertLess(html.index("Recent role"), html.index("Older role"))
        self.assertIn('<a href="https://github.com/example/serve">GitHub</a>', html)
        self.assertIn('<a href="https://serve.example.test">Website</a>', html)
        self.assertIn('<a href="https://github.com/example/parity">GitHub</a>', html)

    def test_profile_blocks_accidental_replacement_and_stale_tabs(self):
        self.setup_profile()
        state = self.request("GET", "/api/state")[1]
        education = "# Education\n## Example University\n- Studying machine learning."
        replacement = {**PROFILE, "career": education, "careerRevision": state["profileRevision"]}
        status, error = self.request("POST", "/api/profile", replacement)
        self.assertEqual((status, error["code"]), (409, "profile_reduction"))
        self.assertEqual(self.request("GET", "/api/state")[1]["profile"]["career"].strip(), PROFILE["career"])
        self.assertEqual(self.request("POST", "/api/profile", {**replacement, "confirmReduction": True})[0], 200)
        old = Path(self.workspace.name) / "career-versions"
        self.assertEqual(next(old.glob("*.md")).read_text().strip(), PROFILE["career"])
        status, error = self.request("POST", "/api/profile", {**replacement, "confirmReduction": True})
        self.assertEqual((status, error["code"]), (409, "profile_conflict"))
        status, problem = self.request("POST", "/api/generate", {"job": JOB, "role": "Software Engineering"})
        self.assertEqual(status, 400)
        self.assertIn("only education", problem["error"])
        self.assertEqual(self.model_calls, [])

    def test_local_auth_and_bad_inputs_are_rejected(self):
        self.assertEqual(self.request("GET", "/api/state", host="local.attacker.test")[0], 403)
        self.assertEqual(self.request("POST", "/api/profile", PROFILE, token=False)[0], 403)
        self.assertEqual(self.request("POST", "/api/profile", {**PROFILE, "portfolio": "javascript:alert(1)"})[0], 400)
        self.setup_profile()
        self.assertEqual(self.request("POST", "/api/generate", {"job": JOB, "url": "https://jobs.test/x"})[0], 400)
        self.assertFalse(self.model_calls)


if __name__ == "__main__":
    unittest.main()
