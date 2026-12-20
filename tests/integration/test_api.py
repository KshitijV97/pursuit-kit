import io
import json
import tempfile
import unittest
import zipfile
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from app import evidence, new_server
from tests.fixtures import JOB, OUTPUT, PROFILE, file_data, sourced


class TestWorkflow(unittest.TestCase):
    def setUp(self):
        self.workspace = tempfile.TemporaryDirectory()
        self.model_calls = []
        self.fetch_calls = []
        self.output = OUTPUT

        def writer(key, model, job, career, reference, role, reused=(), brief=(), local_sections=()):
            self.model_calls.append((key, model, job, career, reference, role))
            self.reused_by_model = reused
            self.brief_by_model = brief
            self.local_sections_by_model = local_sections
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
            contents = response.read()
            if response.headers.get_content_type() == "application/json":
                contents = json.loads(contents)
            elif response.headers.get_content_type().startswith("text/"):
                contents = contents.decode()
            return response.status, contents
        finally:
            conn.close()

    def setup_profile(self):
        self.assertEqual(self.request("POST", "/api/profile", PROFILE)[0], 200)
        self.assertEqual(self.request("POST", "/api/settings", {"model": "glm-5.3-flash", "key": "fake-key"})[0], 200)

    def test_changed_career_evidence_blocks_approval_and_updates_client_context(self):
        self.setup_profile()
        status, draft = self.request("POST", "/api/generate", {
            "job": JOB, "role": "Software Engineering", "agentDraft": OUTPUT,
        })
        self.assertEqual(status, 200)
        _, view = self.request("POST", "/api/career", {"action": "review"})
        fact = next(f for f in view["editable"] if "scheduler" in f["selected"])
        status, view = self.request("POST", "/api/career", {
            "action": "resolve", "revision": view["revision"], "id": fact["id"],
            "value": "Built a scheduler for 7 services using Python.",
        })
        self.assertEqual(status, 200)
        _, context = self.request("POST", "/api/harness/context", {"job": JOB})
        self.assertIn("7 services", context["evidence"][0]["evidence"])
        payload = {"id": draft["id"], "revision": 0}
        self.assertEqual(self.request("POST", "/api/approve", payload)[0], 400)
        self.assertEqual(self.request("POST", "/api/career", {
            "action": "undo", "revision": view["revision"], "id": fact["id"],
        })[0], 200)
        self.assertEqual(self.request("POST", "/api/approve", payload)[0], 200)
        self.assertEqual(self.model_calls, [])

    def test_external_draft_uses_no_provider_key_and_exports_approved_word_content(self):
        career = PROFILE["career"] + "\n- Built a dashboard to track failed production releases."
        self.assertEqual(self.request("POST", "/api/profile", {**PROFILE, "career": career})[0], 200)
        status, context = self.request("POST", "/api/harness/context", {"job": JOB})
        self.assertEqual(status, 200)
        self.assertTrue(context["evidence"])
        dashboard = context["evidence"][-1]
        proposed = {"bullets": [*OUTPUT["bullets"], sourced(dashboard, dashboard["evidence"])]}
        status, run = self.request("POST", "/api/generate", {
            "job": JOB, "role": "Software Engineering", "agentDraft": proposed,
        })
        self.assertEqual(status, 200, run)
        self.assertEqual(self.model_calls, [])
        route = "/docx/" + run["id"]
        self.assertEqual(self.request("GET", route)[0], 409)
        status, run = self.request("POST", "/api/runs/bullet", {
            "id": run["id"], "revision": run["revision"], "index": 1, "action": "remove",
        })
        self.assertEqual(status, 200, run)
        self.assertEqual(self.request("POST", "/api/approve", {"id": run["id"], "revision": run["revision"]})[0], 200)
        status, data = self.request("GET", route)
        self.assertEqual(status, 200)
        with zipfile.ZipFile(io.BytesIO(data)) as document:
            xml = document.read("word/document.xml").decode()
            self.assertIn(run["bullets"][0]["text"], xml)
            self.assertNotIn(run["bullets"][1]["text"], xml)
            self.assertIn('w:val="ListBullet"', xml)
            self.assertIn("linkedin.com/in/example", document.read("word/_rels/document.xml.rels").decode())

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
            self.assertEqual(self.request("POST", "/api/approve", {"id": draft["id"], "revision": 0})[0], 200)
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

    def test_job_match_precedes_drafting_and_keeps_gaps_separate_from_claims(self):
        self.setup_profile()
        job = {"job": "Required qualifications:\n- Experience with Python services.\n"
                      "- Experience writing Rust services.", "role": "Software Engineering"}
        status, preview = self.request("POST", "/api/job-match", job)
        self.assertEqual(status, 200, preview)
        self.assertEqual(self.model_calls, [])
        self.assertEqual([item["status"] for item in preview["requirements"]], ["direct", "adjacent"])
        self.assertIn("Rust", preview["requirements"][1]["review"])
        status, run = self.request("POST", "/api/generate", job)
        self.assertEqual(status, 200, run)
        self.assertEqual(run["requirements"], preview["requirements"])
        self.assertEqual(len(self.model_calls), 1)
        self.assertEqual(self.brief_by_model[0]["evidenceIds"], [run["bullets"][0]["source"]["id"]])
        self.assertIn("R1", run["bullets"][0]["requirementIds"])
        self.assertNotIn("Rust", run["bullets"][0]["text"])

    def test_reconciles_separate_skills_and_education_notes_without_model_citations(self):
        career = PROFILE["career"] + (
            "\n# Skills\n- **Infrastructure** — Terraform, Docker, Kubernetes.\n"
            "- **Languages** — Python, React, TypeScript.\n"
            "# Education\n## Master of Engineering — Example University — Sep 2026 – May 2028 (expected)\n"
            "- Coursework in applied machine learning."
        )
        self.assertEqual(self.request("POST", "/api/profile", {**PROFILE, "career": career})[0], 200)
        self.assertEqual(self.request("POST", "/api/settings", {"model": "glm-5.3-flash", "key": "fake"})[0], 200)
        rows = evidence(career)
        self.output = {"bullets": OUTPUT["bullets"] + [
            {**sourced(rows[1], "Skills: React, TypeScript, Terraform, Docker, Kubernetes."), "section": "Skills"},
            {"section": "Education", "id": "wrong", "source_excerpt": "An unmatched degree and coursework excerpt.",
             "text": "Master of Engineering, Class of 2028; coursework in applied machine learning."},
        ]}
        job = {"job": "Responsibilities:\n- Build Python services using Terraform.", "role": "Software Engineering"}
        status, run = self.request("POST", "/api/generate", job)
        self.assertEqual(status, 200, run)
        self.assertFalse(run.get("issues"))
        self.assertEqual(self.local_sections_by_model, {"Skills", "Education"})
        education = next(b for b in run["bullets"] if b["section"] == "Education")
        self.assertIn("May 2028 (expected)", education["source"]["heading"])
        self.assertEqual(education["text"], "Coursework in applied machine learning.")
        self.assertEqual({b["text"] for b in run["bullets"] if b["section"] == "Skills"},
                         {"Infrastructure · Terraform, Docker, Kubernetes.", "Languages · Python, React, TypeScript."})

    def test_requirement_comments_and_actions_persist_and_change_what_the_model_sees(self):
        career = PROFILE["career"] + "\n- Built Terraform modules for network automation."
        self.assertEqual(self.request("POST", "/api/profile", {**PROFILE, "career": career})[0], 200)
        self.assertEqual(self.request("POST", "/api/settings", {"model": "glm-5.3-flash", "key": "fake"})[0], 200)
        job = {"job": "Requirements:\n- Experience building Python services.\n- Experience writing Terraform modules.",
               "role": "Software Engineering"}
        _, preview = self.request("POST", "/api/job-match", job)
        first, second = preview["requirements"]
        feedback = [
            {"id": first["id"], "quote": first["quote"], "action": "prioritize", "comment": "Lead with the scheduler."},
            {"id": second["id"], "quote": second["quote"], "action": "omit", "comment": "Leave Terraform out."},
        ]
        status, run = self.request("POST", "/api/generate", {**job, "requirementPreferences": feedback})
        self.assertEqual(status, 200, run)
        self.assertEqual(self.brief_by_model[0]["comment"], "Lead with the scheduler.")
        self.assertEqual([item["id"] for item in self.brief_by_model], [first["id"], second["id"]])
        self.assertEqual(self.brief_by_model[1]["action"], "omit")
        self.assertNotIn("Terraform", json.dumps(self.model_calls[-1][3]))
        self.assertEqual(run["requirements"][1]["action"], "omit")
        saved = self.request("GET", f'/api/runs/{run["id"]}')[1]
        self.assertEqual(saved["requirements"][0]["comment"], "Lead with the scheduler.")
        self.assertEqual(self.request("POST", "/api/generate", {
            **job, "requirementPreferences": [{**feedback[0], "quote": "An old job"}],
        })[0], 400)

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

    def test_approved_history_reuses_a_verbatim_bullet_after_its_note_moves(self):
        career = PROFILE["career"] + "\n- Improved a PostgreSQL backup and recovery process."
        self.assertEqual(self.request("POST", "/api/profile", {**PROFILE, "career": career})[0], 200)
        self.assertEqual(self.request("POST", "/api/settings", {"model": "glm-5.3-flash", "key": "fake"})[0], 200)
        job = {"job": JOB + " Own PostgreSQL backup and recovery.", "role": "Software Engineering"}
        _, prior = self.request("POST", "/api/generate", {**job, "label": "Prior job"})
        old_id = prior["id"]
        self.assertEqual(self.request("POST", "/api/generate", {**job, "reuseHistory": old_id})[0], 400)
        self.assertEqual(self.request("POST", "/api/approve", {"id": old_id, "revision": 0})[0], 200)
        self.assertEqual(self.request("POST", "/api/profile", {
            **PROFILE, "career": "\n".join(career.splitlines()[:2] + [""] + career.splitlines()[2:]),
            "careerRevision": self.request("GET", "/api/state")[1]["profileRevision"],
        })[0], 200)
        current = evidence(self.request("GET", "/api/state")[1]["profile"]["career"])
        self.output = {"bullets": []}
        status, reused = self.request("POST", "/api/generate", {**job, "reuseHistory": "recommended", "label": "New job"})
        self.assertEqual(status, 200, reused)
        self.assertFalse(reused["approved"])
        self.assertEqual(reused["label"], "New job")
        self.assertEqual(reused["reuse"], {"kept": 2, "unverified": 0})
        kept = next(bullet for bullet in reused["bullets"] if bullet["text"] == prior["bullets"][0]["text"])
        self.assertEqual(kept["source"], current[0])
        self.assertEqual(kept["reused"], {"kind": "history", "id": old_id, "label": "Prior job"})
        self.assertEqual(len(self.model_calls), 1)
        old = self.request("GET", f"/api/runs/{old_id}")[1]
        self.assertTrue(old["approved"])
        self.assertEqual(old["bullets"], prior["bullets"])
        self.assertEqual(self.request("GET", f'/print/{reused["id"]}')[0], 409)

    def test_safe_list_uses_only_marked_references_and_identifies_skipped_wording(self):
        career = PROFILE["career"] + (
            "\n- Automated PostgreSQL backup and recovery."
            "\n# Projects\n## Releases\n- Built a Python rollout dashboard."
        )
        self.assertEqual(self.request("POST", "/api/profile", {**PROFILE, "career": career})[0], 200)
        self.assertEqual(self.request("POST", "/api/settings", {"model": "glm-5.3-flash", "key": "fake"})[0], 200)
        for payload in (
            {"name": "My original", "content": "- Built a scheduler for 3 services using Python.\n"
                                               "- Invented Jordan's Python payment gateway."},
            {"name": "My second resume", "safeForReuse": True,
             "file": file_data("resume.md", b"- Automated PostgreSQL backup and recovery.")},
            {"name": "Style only", "content": "- Built a Python rollout dashboard."},
        ):
            self.assertEqual(self.request("POST", "/api/references", payload)[0], 200)
        state = self.request("GET", "/api/state")[1]
        refs = {item["name"]: item for item in state["references"]}
        self.assertFalse(refs["My original"]["safeForReuse"])
        self.assertTrue(refs["My second resume"]["safeForReuse"])
        self.assertNotIn("Invented Jordan", json.dumps(state))
        original_id = refs["My original"]["id"]
        self.assertEqual(self.request("POST", "/api/references/reuse", {"id": original_id, "safeForReuse": True})[0], 200)
        row = evidence(career)[-1]
        self.output = {"bullets": [{**sourced(row, row["evidence"]), "section": "Projects"}]}
        status, run = self.request("POST", "/api/generate", {
            "job": JOB + " Maintain PostgreSQL backup.", "role": "Software Engineering", "reuseSafeList": True,
        })
        self.assertEqual(status, 200, run)
        self.assertEqual(run["reuse"], {"kept": 2, "unverified": 1})
        self.assertEqual({bullet["reused"]["label"] for bullet in self.reused_by_model}, {"My original", "My second resume"})
        self.assertNotIn("reused", run["bullets"][-1])
        self.assertNotIn("Invented Jordan", json.dumps(run))
        self.assertEqual(self.request("POST", "/api/references/reuse", {"id": original_id, "safeForReuse": False})[0], 200)
        status, run = self.request("POST", "/api/generate", {
            "job": JOB + " Maintain PostgreSQL backup.", "role": "Software Engineering", "reuseSafeList": True,
        })
        self.assertEqual(status, 200, run)
        self.assertEqual(run["reuse"], {"kept": 1, "unverified": 0})

    def test_unrelated_jobs_and_changed_notes_do_not_reuse_history(self):
        self.setup_profile()
        job = {"job": JOB, "role": "Software Engineering"}
        _, prior = self.request("POST", "/api/generate", job)
        self.assertEqual(self.request("POST", "/api/approve", {"id": prior["id"], "revision": 0})[0], 200)
        status, unrelated = self.request("POST", "/api/generate", {
            **job, "job": "Design network firewall policies and operate Linux routers.", "reuseHistory": prior["id"],
        })
        self.assertEqual(status, 200, unrelated)
        self.assertEqual(unrelated["reuse"], {"kept": 0, "unverified": 0})
        updated = PROFILE["career"].replace("3 services", "2 services")
        self.assertEqual(self.request("POST", "/api/profile", {
            **PROFILE, "career": updated, "careerRevision": self.request("GET", "/api/state")[1]["profileRevision"],
        })[0], 200)
        self.output = {"bullets": [sourced(evidence(updated)[0], "Built a Python scheduler for 2 services.")]}
        status, stale = self.request("POST", "/api/generate", {**job, "reuseHistory": prior["id"]})
        self.assertEqual(status, 200, stale)
        self.assertEqual(stale["reuse"], {"kept": 0, "unverified": 1})
        self.assertNotIn("3 services", stale["bullets"][0]["text"])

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
        self.assertEqual(self.request("POST", "/api/approve", {"id": run["id"], "revision": 0})[0], 200)
        status, html = self.request("GET", "/print/" + run["id"])
        self.assertEqual(status, 200)
        self.assertLess(html.index("Current role"), html.index("Recent role"))
        self.assertLess(html.index("Recent role"), html.index("Older role"))
        self.assertIn('<a href="https://github.com/example/serve">https://github.com/example/serve</a>', html)
        self.assertIn('<h3><a href="https://serve.example.test">Model Serving and Monitoring Dashboard</a></h3>', html)
        self.assertIn('<a href="https://github.com/example/parity">https://github.com/example/parity</a>', html)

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

    def test_revisions_keep_approved_originals_and_reject_stale_edits_and_approval(self):
        self.setup_profile()
        status, draft = self.request("POST", "/api/generate", {"job": JOB, "role": "Software Engineering"})
        self.assertEqual(status, 200, draft)
        spec = {"id": draft["id"], "revision": 0}
        status, original = self.request("POST", "/api/approve", spec)
        self.assertEqual(status, 200, original)
        print_original = self.request("GET", "/print/" + draft["id"])[1]
        self.assertEqual(self.request("POST", "/api/runs/bullet", {
            **spec, "action": "remove", "index": 0,
        })[0], 409)
        status, copy = self.request("POST", "/api/runs/revise", {**spec, "revision": original["revision"]})
        self.assertEqual(status, 200, copy)
        self.assertFalse(copy["approved"])
        self.assertEqual(copy["revisedFrom"], draft["id"])
        spec = {"id": copy["id"], "revision": copy["revision"], "index": 0}
        source_id = copy["bullets"][0]["source"]["id"]
        status, rejected = self.request("POST", "/api/runs/bullet", {
            **spec, "action": "save", "sourceId": source_id, "text": "Built a Python scheduler for 5 services.",
        })
        self.assertEqual(status, 400, rejected)
        self.assertIn("5", rejected["error"])
        edited_text = "Built a scheduler in Python for 3 services."
        change = {**spec, "action": "save", "sourceId": source_id, "text": edited_text}
        status, edited = self.request("POST", "/api/runs/bullet", change)
        self.assertEqual(status, 200, edited)
        self.assertEqual(self.request("POST", "/api/runs/bullet", change)[0], 409)
        self.assertEqual(self.request("POST", "/api/approve", spec)[0], 409)
        status, removed = self.request("POST", "/api/runs/bullet", {**spec, "revision": edited["revision"], "action": "remove"})
        self.assertEqual(status, 200, removed)
        self.assertTrue(removed["bullets"][0]["removed"])
        self.assertEqual(self.request("POST", "/api/approve", {**spec, "revision": removed["revision"]})[0], 400)
        status, restored = self.request("POST", "/api/runs/bullet", {**spec, "revision": removed["revision"], "action": "restore"})
        self.assertEqual(status, 200, restored)
        self.assertEqual(restored["bullets"][0]["text"], edited_text)
        self.assertEqual(self.request("GET", "/print/" + copy["id"])[0], 409)
        self.assertEqual(self.request("POST", "/api/approve", {**spec, "revision": restored["revision"]})[0], 200)
        self.assertIn(edited_text, self.request("GET", "/print/" + copy["id"])[1])
        self.assertEqual(self.request("GET", "/print/" + draft["id"])[1], print_original)

    def test_repairs_one_proposal_with_the_selected_note_and_keeps_other_bullets(self):
        career = PROFILE["career"] + "\n- Migrated a deployment pipeline to Jenkins."
        self.assertEqual(self.request("POST", "/api/profile", {**PROFILE, "career": career})[0], 200)
        self.assertEqual(self.request("POST", "/api/settings", {"model": "glm-5.3-flash", "key": "fake"})[0], 200)
        records = evidence(career)
        self.output = {"bullets": OUTPUT["bullets"] + [sourced(records[1], "Migrated 7 deployment pipelines to Jenkins.")]}
        status, run = self.request("POST", "/api/generate", {"job": JOB, "role": "Software Engineering"})
        self.assertEqual(status, 200, run)
        original = run["bullets"][0]
        spec = {"id": run["id"], "revision": 0, "proposal": run["issues"][0]["bullet"]}
        status, editor = self.request("POST", "/api/runs/bullet-editor", spec)
        self.assertEqual(status, 200, editor)
        self.assertEqual(editor["sourceId"], records[1]["id"])
        status, updated = self.request("POST", "/api/runs/bullet", {
            **spec, "action": "save", "sourceId": records[1]["id"], "text": "Moved a deployment pipeline to Jenkins.",
        })
        self.assertEqual(status, 200, updated)
        self.assertEqual(updated["issues"], [])
        self.assertEqual(updated["bullets"][0], original)
        self.assertTrue(any(b.get("edited") for b in updated["bullets"]))
        self.assertEqual(len(self.model_calls), 1)

    def test_local_auth_and_bad_inputs_are_rejected(self):
        self.assertEqual(self.request("GET", "/api/state", host="local.attacker.test")[0], 403)
        self.assertEqual(self.request("POST", "/api/profile", PROFILE, token=False)[0], 403)
        self.assertEqual(self.request("POST", "/api/profile", {**PROFILE, "portfolio": "javascript:alert(1)"})[0], 400)
        self.setup_profile()
        self.assertEqual(self.request("POST", "/api/generate", {"job": JOB, "url": "https://jobs.test/x"})[0], 400)
        self.assertFalse(self.model_calls)


if __name__ == "__main__":
    unittest.main()
