import re
import tempfile
import unittest
from pathlib import Path
from threading import Event, Thread
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from app import Library, UserError, new_server
from tests.fixtures import JOB, sourced


class BrowserAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browser = playwright.chromium.launch()
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.calls = []
        self.page_errors = []
        self.proposal = "Built a Python scheduler for 3 services."
        self.model_gate = None
        self.checked_key = []
        self.shortened = []
        checker = patch("app.check_go_key", side_effect=self.fake_key_check)
        checker.start()
        self.addCleanup(checker.stop)
        self.server = new_server(0, self.root, model_call=self.fake_model, job_fetch=self.fake_job_link,
                                 shorten_call=self.fake_shortener)
        self.addCleanup(self.server.server_close)
        thread = Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        context = self.browser.new_context()
        context.route("**/*", lambda request: request.continue_()
                      if request.request.url.startswith(self.base + "/") else request.abort())
        self.addCleanup(context.close)
        self.page = context.new_page()
        self.page.set_default_timeout(5000)
        self.page.on("pageerror", lambda error: self.page_errors.append(str(error)))

    def fake_model(self, key, model, job, records, reference, role, reused=(), brief=(), local_sections=()):
        self.calls.append({"key": key, "job": job, "reference": reference, "role": role, "brief": brief})
        if self.model_gate is not None:
            self.model_gate.wait(10)
        if isinstance(self.proposal, UserError):
            raise self.proposal
        scheduler = next(record for record in records if "Built a scheduler" in record["evidence"])
        return {"bullets": [sourced(scheduler, self.proposal)]}, {"prompt_tokens": 40, "completion_tokens": 12}

    def fake_key_check(self, key):
        self.checked_key.append(key)
        return ["weekly"] if key == "fixture-key" else []

    def fake_shortener(self, key, model, wording, source):
        self.shortened.append((wording, source["evidence"]))
        return "Built a Python scheduler for 3 services."

    def fake_job_link(self, url):
        if url != "https://example.test/jobs/platform":
            raise AssertionError("The entered job URL did not reach the configured reader.")
        return JOB

    def save_profile_and_key(self):
        self.page.goto(self.base)
        expect(self.page.get_by_text("Save your career profile and Go key", exact=False)).to_be_visible()
        self.page.get_by_role("link", name="Career profile").click()
        expect(self.page).to_have_url(self.base + "/profile")
        self.page.get_by_label("Name", exact=True).fill("Alex Example")
        self.page.get_by_label("Contact line").fill("alex@example.test")
        self.page.get_by_label("Career notes (Markdown)").fill(
            "# Work experience\n## Example Engineer — Jun 2022 – Present\n"
            "- Built a scheduler for 3 services using Python.\n"
            "# Projects\n## Build Monitor\n- Resume title: Release Monitoring Dashboard\n"
            "- Built a dashboard for tracking production rollout status.\n"
            "- GitHub: https://github.com/example/releases\n- Website: https://releases.example.test\n"
        )
        self.page.get_by_role("button", name="Save profile").click()
        expect(self.page.get_by_text("Career profile saved.")).to_be_visible()
        self.page.get_by_role("link", name="New resume").click()
        expect(self.page.get_by_text("Saved career evidence:", exact=False)).to_be_visible()
        self.page.get_by_role("button", name="Settings", exact=True).click()
        expect(self.page.get_by_role("dialog", name="Settings")).to_be_visible()
        self.page.get_by_label("OpenCode Go API key").fill("fixture-key")
        self.page.get_by_role("button", name="Save settings").click()
        expect(self.page.get_by_text("Settings saved.", exact=True)).to_be_visible()
        self.page.keyboard.press("Escape")
        expect(self.page.get_by_role("dialog")).to_be_hidden()

    def test_career_sources_compare_and_persist(self):
        self.save_profile_and_key()
        self.page.goto(self.base + "/profile")
        self.page.get_by_role("button", name="Add a source").click()
        self.page.get_by_label("Source label").fill("Earlier CV")
        self.page.get_by_label("Excerpts for this role").fill("Built a scheduler for 4 services using Python.")
        self.page.get_by_role("button", name="Compare sources").click()
        card = self.page.locator("#review-list")
        expect(card).to_contain_text("Which version")
        expect(self.page.locator("#profile-preview")).not_to_contain_text("scheduler")
        card.get_by_role("button", name="Use this").last.click()
        expect(self.page.locator("#profile-preview")).to_contain_text("4 services")
        self.page.reload()
        expect(self.page.locator("#decisions-label")).to_contain_text("1")
        expect(self.page.locator("#profile-preview")).to_contain_text("4 services")
        expect(self.page.locator("#career")).to_have_value(re.compile(".*3 services.*", re.S))
        self.page.get_by_text("Edit career facts", exact=True).click()
        self.page.get_by_label("Search career facts").fill("track")
        self.page.locator("#editable textarea").fill("Built a dashboard to track production releases.")
        self.page.get_by_role("button", name="Save change", exact=True).click()
        expect(self.page.locator("#profile-preview")).to_contain_text("track production releases")

    def test_clone_to_pdf_workflow_lists_the_draft_and_keeps_project_links_after_approval(self):
        self.save_profile_and_key()
        self.page.get_by_label("Company and role").fill("Example Platform")
        self.page.get_by_label("Job description", exact=True).fill(JOB)
        self.page.get_by_role("button", name="Generate draft").click()
        expect(self.page.get_by_role("heading", name="Review resume")).to_be_visible()
        expect(self.page.get_by_text("Built a scheduler for 3 services using Python.", exact=True)).to_be_visible()
        expect(self.page.get_by_role("link", name="Open printable resume")).to_be_hidden()
        self.page.get_by_role("button", name="Approve resume").click()
        link = self.page.get_by_role("link", name="Print or save PDF for Example Platform")
        with self.page.expect_popup() as info:
            link.click()
        printable = info.value
        expect(printable.get_by_role("heading", name="Release Monitoring Dashboard")).to_be_visible()
        expect(printable.get_by_role("link", name="https://github.com/example/releases", exact=True)).to_have_attribute(
            "href", "https://github.com/example/releases")
        expect(printable.get_by_text("1 page · US Letter")).to_be_visible()
        pdf = printable.pdf(prefer_css_page_size=True)
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertIn(b"https://releases.example.test", pdf)
        self.page.reload()
        expect(self.page.get_by_role("button", name="Open Example Platform")).to_be_visible()
        self.assertEqual(self.page_errors, [])

    def test_edits_shortens_restores_and_exports_a_revised_resume(self):
        self.save_profile_and_key()
        original = "Built a scheduler using Python that handles scheduling for 3 services."
        shortened = "Built a Python scheduler for 3 services."
        self.proposal = original
        self.page.get_by_label("Company and role").fill("Platform draft")
        self.page.get_by_label("Job description", exact=True).fill(JOB)
        self.page.get_by_role("button", name="Generate draft").click()
        expect(self.page.get_by_role("heading", name="Review resume")).to_be_visible()
        self.page.get_by_role("button", name="Edit bullet 1", exact=True).click()
        editor = self.page.locator(".bullet-editor")
        expect(editor.get_by_label("Bullet wording")).to_have_value(original)
        expect(editor.get_by_text("Built a scheduler for 3 services using Python.", exact=True)).to_be_visible()
        editor.get_by_role("button", name="Suggest shorter wording").click()
        expect(editor.get_by_label("Bullet wording")).to_have_value(shortened)
        expect(self.page.locator("#review-bullet-0").get_by_text(original, exact=True)).to_be_visible()
        editor.get_by_role("button", name="Save bullet").click()
        expect(self.page.locator("#review-bullet-0").get_by_text(shortened, exact=True)).to_be_visible()
        self.page.get_by_role("button", name="Restore original bullet 1").click()
        expect(self.page.locator("#review-bullet-0").get_by_text(original, exact=True)).to_be_visible()
        self.page.get_by_role("button", name="Edit bullet 1", exact=True).click()
        editor.get_by_label("Bullet wording").fill(shortened)
        editor.get_by_role("button", name="Save bullet").click()
        expect(editor).to_have_count(0)
        expect(self.page.locator("#review-bullet-0").get_by_text(shortened, exact=True)).to_be_visible()
        self.page.get_by_role("button", name="Remove bullet 2", exact=True).click()
        expect(self.page.get_by_text("Removed from this draft.", exact=True)).to_be_visible()
        self.page.get_by_role("button", name="Restore bullet 2", exact=True).click()
        expect(self.page.get_by_text("Removed from this draft.", exact=True)).to_have_count(0)
        self.page.get_by_role("button", name="Remove bullet 2", exact=True).click()
        expect(self.page.get_by_text("Removed from this draft.", exact=True)).to_be_visible()
        self.page.get_by_role("button", name="Approve resume").click()
        with self.page.expect_popup() as info:
            self.page.get_by_role("link", name="Open printable resume").click()
        printable = info.value
        expect(printable.get_by_text(shortened, exact=True)).to_be_visible()
        expect(printable.get_by_text(original, exact=True)).to_have_count(0)
        expect(printable.get_by_role("heading", name="Projects")).to_have_count(0)
        self.assertTrue(printable.pdf(prefer_css_page_size=True).startswith(b"%PDF-"))
        self.page.get_by_role("button", name="Create editable copy").click()
        expect(self.page.get_by_role("button", name="Approve resume")).to_be_visible()
        expect(self.page.get_by_role("button", name="Open revised copy of Platform draft")).to_be_visible()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.shortened, [(original, "Built a scheduler for 3 services using Python.")])
        self.assertEqual(self.page_errors, [])

    def test_matches_job_requirements_before_drafting_and_links_held_evidence(self):
        self.save_profile_and_key()
        field = self.page.get_by_label("Job description", exact=True)
        field.fill("Required qualifications:\n- Experience with Python services.\n- Experience with Snowflake.")
        self.page.get_by_role("button", name="Match requirements").click()
        expect(self.page.get_by_role("heading", name="Job requirements and evidence")).to_be_visible()
        expect(self.page.get_by_text("R1 · Must-have · Direct evidence", exact=False)).to_be_visible()
        expect(self.page.get_by_text("R2 · Must-have · No evidence found", exact=False)).to_be_visible()
        self.page.get_by_text("R1 · Must-have · Direct evidence", exact=False).click()
        expect(self.page.locator("#job-requirement-R1").get_by_role("link")).to_have_attribute(
            "href", "/profile?line=3#career")
        self.assertEqual(self.calls, [])
        self.page.get_by_label("Comment for R1").fill("Focus on reliability.")
        self.page.get_by_label("Draft action for R1").select_option("prioritize")
        self.page.get_by_role("button", name="Generate draft").click()
        expect(self.page.get_by_role("heading", name="Review resume")).to_be_visible()
        expect(self.page.get_by_role("link", name="R1 · Must-have")).to_be_visible()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]["brief"][0]["comment"], "Focus on reliability.")
        expect(self.page.get_by_label("Comment for R1")).to_have_value("Focus on reliability.")
        self.page.get_by_label("Comment for R1").fill("Mention the scheduler.")
        self.page.get_by_role("button", name="Apply feedback and regenerate").click()
        expect(self.page.get_by_text("Draft ready for review.", exact=True)).to_be_visible()
        self.assertEqual(self.calls[-1]["brief"][0]["comment"], "Mention the scheduler.")
        self.assertEqual(self.page_errors, [])

    def test_generation_errors_focus_the_top_and_explain_what_to_do(self):
        self.save_profile_and_key()
        self.model_gate = Event()
        self.addCleanup(self.model_gate.set)
        self.proposal = UserError("OpenCode Go is limiting requests. Open Settings → Test Go key to check your usage allowance. Wait for the limit to reset before trying again.")
        self.page.get_by_label("Job description", exact=True).fill(JOB)
        self.page.get_by_role("button", name="Generate draft").click()
        expect(self.page.get_by_text("Drafting and checking evidence", exact=True)).to_be_visible()
        expect(self.page.get_by_role("button", name="Generating draft…")).to_be_disabled()
        self.model_gate.set()
        alert = self.page.get_by_role("alert")
        expect(alert).to_be_focused()
        expect(alert).to_contain_text("Wait for the limit to reset")
        expect(alert).not_to_contain_text("429")
        expect(self.page.get_by_role("button", name="Generate draft")).to_be_enabled()

    def test_reuses_approved_history_and_the_safe_list_in_a_new_printable_resume(self):
        self.save_profile_and_key()
        self.page.get_by_label("Company and role").fill("Prior platform job")
        self.page.get_by_label("Job description", exact=True).fill(JOB)
        self.page.get_by_role("button", name="Generate draft").click()
        self.page.get_by_role("button", name="Approve resume").click()
        self.page.get_by_role("button", name="Reuse Prior platform job for a new job").click()
        expect(self.page.get_by_label("Start from an approved resume")).to_be_focused()

        self.page.get_by_text("Add a reference", exact=True).click()
        self.page.get_by_label("Reference name").fill("My safe resume")
        self.page.get_by_label("Paste reference text").fill("- Built a dashboard for tracking production rollout status.")
        self.page.get_by_label("Add this resume to my safe list").check()
        self.page.get_by_role("button", name="Save reference").click()
        self.page.get_by_label("Use my safe list").check()
        self.page.get_by_label("Company and role").fill("Next platform job")
        self.page.get_by_label("Job description", exact=True).fill(JOB + " Maintain the rollout dashboard.")
        self.page.get_by_role("button", name="Generate draft").click()
        expect(self.page.get_by_text("Reused 2 bullets.", exact=True)).to_be_visible()
        expect(self.page.get_by_text("Reused from safe-list resume: My safe resume", exact=True)).to_be_visible()
        expect(self.page.get_by_text("Reused from approved resume: Prior platform job", exact=True)).to_be_visible()
        expect(self.page.get_by_role("link", name="Open printable resume")).to_be_hidden()
        self.page.get_by_role("button", name="Approve resume").click()
        with self.page.expect_popup() as info:
            self.page.get_by_role("link", name="Open printable resume").click()
        printable = info.value
        expect(printable.get_by_text("Built a Python scheduler for 3 services.", exact=True)).to_be_visible()
        expect(printable.get_by_role("link", name="https://github.com/example/releases", exact=True)).to_have_attribute(
            "href", "https://github.com/example/releases")
        self.assertTrue(printable.pdf(prefer_css_page_size=True).startswith(b"%PDF-"))
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.page_errors, [])

    def test_link_and_file_job_inputs_and_optional_reference_reach_the_same_drafting_flow(self):
        self.save_profile_and_key()
        self.page.get_by_text("Add a reference", exact=True).click()
        self.page.get_by_label("Reference name").fill("Example Style")
        self.page.get_by_label("Or upload a reference").set_input_files({
            "name": "reference.txt", "mimeType": "text/plain", "buffer": b"Experience\n- Clear, short phrasing.",
        })
        self.page.get_by_role("button", name="Save reference").click()
        expect(self.page.get_by_text("Reference saved.", exact=True)).to_be_visible()
        self.page.get_by_label("Reference resume", exact=True).select_option(label="Example Style")
        self.page.get_by_label("Job description source").select_option("link")
        self.page.get_by_label("Job URL", exact=True).fill("https://example.test/jobs/platform")
        self.page.get_by_role("button", name="Generate draft").click()
        expect(self.page.get_by_text("Draft ready for review.")).to_be_visible()
        self.assertEqual(self.calls[-1]["job"], JOB)
        self.assertEqual(self.calls[-1]["reference"], "Experience\n- Clear, short phrasing.")
        self.page.get_by_label("Company and role").fill("Uploaded job fixture")
        self.page.get_by_label("Job description source").select_option("file")
        self.page.get_by_label("Job description file").set_input_files({
            "name": "posting.txt", "mimeType": "text/plain", "buffer": b"Maintain a distributed system.",
        })
        self.page.get_by_role("button", name="Generate draft").click()
        expect(self.page.locator("#review-label")).to_have_text("Uploaded job fixture")
        self.assertEqual(self.calls[-1]["job"], "Maintain a distributed system.")
        self.page.get_by_role("button", name="Remove Example Style").click()
        expect(self.page.get_by_text("No references saved yet.")).to_be_visible()

    def test_confirms_wrapped_wording_and_keeps_verified_bullets_after_a_mixed_result(self):
        self.save_profile_and_key()
        self.page.get_by_text("Add a reference", exact=True).click()
        self.page.get_by_label("Reference name").fill("Approved example")
        self.page.get_by_label("Paste reference text").fill(
            "EXPERIENCE\n▪ Built a Python scheduler that runs\n  across 3 services.\nEDUCATION"
        )
        self.page.get_by_label("Add this resume to my safe list").check()
        self.page.get_by_role("button", name="Save reference").click()
        self.page.get_by_role("button", name="Confirm evidence for Approved example").click()
        review = self.page.get_by_role("dialog", name="Confirm evidence for Approved example")
        expect(review.get_by_label("Wording to reuse")).to_have_value("Built a Python scheduler that runs across 3 services.")
        review.get_by_label("Career note").select_option(index=1)
        expect(review.locator("#safe-note")).to_contain_text("Built a scheduler for 3 services using Python.")
        review.get_by_label("I confirm this note supports", exact=False).check()
        review.get_by_role("button", name="Confirm evidence", exact=True).click()
        expect(review.get_by_text("Confirmed. The wording is available for future drafts.")).to_be_visible()
        review.get_by_role("button", name="Close").click()
        self.proposal = "Built a Python scheduler for 47 services."
        self.page.get_by_label("Use my safe list").check()
        self.page.get_by_label("Job description", exact=True).fill(JOB)
        self.page.get_by_role("button", name="Generate draft").click()
        expect(self.page.get_by_text("Missing from the cited note: 47.")).to_be_visible()
        expect(self.page.get_by_text("Built a Python scheduler that runs across 3 services.", exact=True)).to_be_visible()
        expect(self.page.get_by_role("button", name="Approve resume")).to_be_disabled()
        self.page.reload()
        self.page.get_by_role("button", name="Open Use job description").click()
        expect(self.page.get_by_role("button", name="Approve resume")).to_be_disabled()
        self.page.get_by_role("button", name="Discard proposal 1").click()
        self.page.get_by_role("button", name="Approve resume").click()
        with self.page.expect_popup() as info:
            self.page.get_by_role("link", name="Open printable resume").click()
        expect(info.value.get_by_text("Built a Python scheduler that runs across 3 services.", exact=True)).to_be_visible()
        expect(info.value.get_by_text("47 services", exact=False)).to_have_count(0)
        self.assertTrue(info.value.pdf(prefer_css_page_size=True).startswith(b"%PDF-"))
        self.assertEqual(self.page_errors, [])

    def test_missing_number_opens_the_exact_profile_note_and_a_verified_edit_allows_a_retry(self):
        self.save_profile_and_key()
        self.proposal = "Built a Python scheduler for 4 services."
        self.page.get_by_label("Job description", exact=True).fill(JOB)
        self.page.get_by_role("button", name="Generate draft").click()
        expect(self.page.get_by_text("Missing from the cited note: 4.")).to_be_visible()
        expect(self.page.get_by_role("alert")).to_be_focused()
        self.page.get_by_role("link", name="Review bullet 1").click()
        expect(self.page.locator("#proposal-1")).to_be_focused()
        with self.page.expect_popup() as info:
            self.page.get_by_role("link", name="Edit this note", exact=False).click()
        editor = info.value
        expect(editor.get_by_text("Review the selected note.", exact=False)).to_be_visible()
        notes = editor.get_by_label("Career notes (Markdown)")
        self.assertEqual(notes.evaluate("(input) => input.value.slice(input.selectionStart, input.selectionEnd)"),
                         "- Built a scheduler for 3 services using Python.")
        notes.fill(notes.input_value().replace("3 services", "4 services"))
        editor.get_by_role("button", name="Save profile").click()
        expect(editor.get_by_text("Career profile saved.")).to_be_visible()
        editor.close()
        expect(self.page.get_by_label("Job description", exact=True)).to_have_value(JOB)
        self.page.get_by_role("button", name="Generate draft").click()
        expect(self.page.get_by_role("heading", name="Review resume")).to_be_visible()
        expect(self.page.get_by_role("heading", name="Review draft evidence")).to_be_hidden()

    def test_settings_tests_saved_credentials_and_hides_the_key_when_the_dialog_reopens(self):
        self.save_profile_and_key()
        self.page.get_by_role("button", name="Settings", exact=True).click()
        self.page.get_by_role("button", name="Test Go key").click()
        expect(self.page.get_by_text("Go key accepted. Usage limit reached: weekly.")).to_be_visible()
        self.assertEqual(self.checked_key, ["fixture-key"])
        expect(self.page.get_by_label("OpenCode Go API key")).to_have_value("")
        self.page.get_by_role("button", name="Close").click()
        expect(self.page.get_by_role("dialog")).to_be_hidden()

    def test_print_pdf_fits_dense_resume_in_two_pages_and_refuses_to_truncate_a_longer_one(self):
        saved = Library(self.root)
        contact = {"name": "Alex Example", "contact": "alex@example.test"}
        detail = ("Built a dependable release pipeline with reusable tooling, health checks, clear ownership, and alerts for platform teams. "
                  "Maintained production dashboards, documented triage and recovery, and used feedback from service owners to improve the onboarding experience.")
        def role(index):
            heading = ("Lead for delivery, monitoring, developer productivity, application resilience, and cloud migration "
                       f"for product team {index + 1} in a software organization — Jan {1950 + index} – Dec {1951 + index}")
            return {"section": "Experience", "text": detail, "source": {"heading": heading}}
        for identifier, count in (("a" * 32, 16), ("b" * 32, 50)):
            saved.write(f"runs/{identifier}.json", {"id": identifier, "contact": contact, "approved": True,
                                                    "bullets": [role(i) for i in range(count)]})
        self.page.goto(self.base + "/print/" + "a" * 32)
        expect(self.page.get_by_text("2 pages · US Letter")).to_be_visible()
        expect(self.page.locator("#resume li")).to_have_count(16)
        pdf = self.page.pdf(prefer_css_page_size=True)
        self.assertEqual(len(re.findall(rb"/Type\s*/Page\b", pdf)), 2, "The exported PDF itself must have two pages")
        expect(self.page.locator("h3").first).to_contain_text("team 16")
        self.page.goto(self.base + "/print/" + "b" * 32)
        expect(self.page.get_by_text("This resume is longer than two pages", exact=False)).to_be_visible()
        expect(self.page.get_by_role("button", name="Print / Save PDF")).to_be_disabled()
