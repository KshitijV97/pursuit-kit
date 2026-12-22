import io
import json
import socket
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

import app
from app import (CAREER_TEMPLATE, ENDPOINT, GO_API, MODEL, DraftEvidenceError, UserError, check_go_key,
                 evidence, extract_file, fetch_job, generate_go, validate_draft)
from tests.fixtures import JOB, OUTPUT, PROFILE, file_data, sourced


class TestEvidence(unittest.TestCase):
    def test_wrapped_pdf_bullets_survive_section_headers_and_keep_their_wording(self):
        raw = ("EXPERIENCE\n▪ Built an event-driven scheduler for a\n"
               "  payment platform, including automated tests.\n"
               "PROJECTS\n• Built a dashboard for failed\n  releases.\n"
               "EDUCATION\nExample University\n")
        self.assertEqual(list(app.resume_bullet_options(raw).values()), [
            "Built an event-driven scheduler for a payment platform, including automated tests.",
            "Built a dashboard for failed releases.",
        ])

    def test_wording_gate_preserves_valid_i_o_and_reports_vague_or_first_person_claims(self):
        record, = evidence("# Work\n## Engineer\n- Reduced SQL I/O by using covering indexes.")
        good = sourced(record, "Reduced I/O by using covering indexes.")
        bad = sourced(record, "I was responsible for cutting-edge SQL optimization.")
        with self.assertRaises(DraftEvidenceError) as raised:
            validate_draft({"bullets": [good, bad]}, [record])
        self.assertEqual([bullet["text"] for bullet in raised.exception.valid], [good["text"]])
        self.assertEqual(raised.exception.issues[0]["kind"], "language")
        flagged, = evidence("# Work\n## Engineer\n- Used a paid provider. **[CONFIRM]** cost.")
        self.assertFalse(app.draft_eligible(flagged))

    def test_student_posting_preserves_the_latest_degree_with_a_full_bullet_budget(self):
        records = evidence(
            "# Education\n## Bachelor of Engineering — 2017 – 2021\n- Graduated with distinction.\n"
            "## Master of Engineering — 2025 – 2027 (expected)\n- Coursework in distributed systems."
        )
        work = evidence("# Work\n" + "\n".join(
            f"## Engineer {group}\n" + "\n".join(f"- Delivered billing improvement {n}." for n in range(4))
            for group in range(6)
        ))
        full = [{"section": "Experience", "text": row["evidence"], "source": row} for row in work]
        actual = app.complete_core_sections(full, [*work, *records], "Software Engineer Intern")
        self.assertEqual(len(actual), app.MAX_BULLETS)
        self.assertEqual(actual[-1]["source"], records[-1])
        self.assertTrue(actual[-1]["from_profile"])

    def test_safe_list_confirmation_survives_a_line_move_but_expires_after_a_note_edit(self):
        career = "# Work\n## Engineer\n- Built a Python service for invoice validation."
        original, = evidence(career)
        imported = "▪ Built a Python invoice validation service."
        key, = app.resume_bullet_options(imported)
        reference = {"id": "example", "name": "Safe list", "content": imported, "confirmations": {
            key: {"text": "Built a Python invoice validation service.", "source": original},
        }}
        for profile, count in (("\n" + career, 1), (career.replace("invoice", "transaction"), 0)):
            with self.subTest(count=count):
                kept, skipped = app.select_reusable_bullets(
                    "Python invoice validation", "Software Engineering", evidence(profile), [], "", [reference],
                )
                self.assertEqual(len(kept), count)
                self.assertEqual(skipped, 1 - count)

    def test_surplus_model_proposals_do_not_discard_valid_bullets(self):
        records = evidence(PROFILE["career"])
        valid = sourced(records[0], "Built a Python scheduler for 3 services.")
        extra = sourced(records[0], "Invented a Python scheduler for 200 services.")
        self.assertEqual(len(validate_draft({"bullets": [valid] * app.MAX_BULLETS + [extra]}, records)), 1)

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
        prompt = json.loads(seen[0].data)["messages"][0]["content"]
        self.assertIn("marketable for this specific role within the limits of the recorded evidence", prompt)
        self.assertIn("Use the posting's terminology only where", prompt)

    @patch("app.build_opener")
    def test_inference_denial_is_not_mistaken_for_an_entitlement_error(self, build):
        opener = build.return_value
        opener.open.side_effect = HTTPError(ENDPOINT, 403, "Forbidden", {},
                                             io.BytesIO(b'{"error":{"message":"private upstream text"}}'))
        with self.assertRaisesRegex(UserError, "denied permission to generate.*Models"):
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



class InputAndStorageTests(unittest.TestCase):
    def test_text_preserves_unicode_and_refuses_non_text_and_oversized_payloads(self):
        self.assertEqual(app.text("  Montréal  ", 20, "City"), "Montréal")
        for value in (None, "ab\0c", "over budget"):
            with self.subTest(value=value), self.assertRaisesRegex(UserError, "City must be text"):
                app.text(value, 5, "City")
        self.assertEqual(app.string_field({}, "contact", 30), "")
        with self.assertRaisesRegex(UserError, "Name"):
            app.string_field({"name": 10}, "name", 30)

    def test_link_validation_preserves_public_form_and_rejects_unsafe_or_credentialed_urls(self):
        self.assertEqual(app.safe_link(""), "")
        self.assertEqual(app.safe_link("https://example.test/a?b=c"), "https://example.test/a?b=c")
        for url in ("javascript:alert(1)", "https://u:p@example.test", "https://bad host", "https://[::oops"):
            with self.subTest(url=url), self.assertRaises(UserError):
                app.safe_link(url)

    def test_atomic_write_creates_parent_and_replaces_the_previous_file_without_leaving_a_temp(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "private" / "career.md"
            app.atomic_write(path, "Original\n")
            app.atomic_write(path, "Updated\n")
            self.assertEqual(path.read_text(), "Updated\n")
            self.assertEqual(list(path.parent.iterdir()), [path])
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_library_round_trips_json_and_only_lists_items_in_the_requested_collection(self):
        with tempfile.TemporaryDirectory() as directory:
            library = app.Library(Path(directory))
            self.assertEqual(library.read("missing.json", {"empty": True}), {"empty": True})
            self.assertEqual(library.profile()["career"], CAREER_TEMPLATE)
            library.write("references/template.json", {"name": "Sample template"})
            library.write("runs/sample.json", {"label": "Sample draft"})
            self.assertEqual(library.list_items("references"), [{"name": "Sample template"}])
            self.assertEqual(library.read("runs/sample.json"), {"label": "Sample draft"})

    def test_profile_saves_separate_contact_fields_and_archives_the_original_notes_using_their_revision(self):
        with tempfile.TemporaryDirectory() as directory:
            library = app.Library(Path(directory))
            first = library.save_profile(PROFILE)
            self.assertEqual(first, app.career_revision(PROFILE["career"] + "\n"))
            self.assertNotEqual(first, app.career_revision("different career notes"))
            updated = {**PROFILE, "career": PROFILE["career"] + "\n- Reviewed changes for production.", "careerRevision": first}
            latest = library.save_profile(updated)
            self.assertNotEqual(latest, first)
            self.assertEqual(library.profile()["contact"], "alex@example.test")
            self.assertEqual(library.profile()["career"].strip(), updated["career"])
            self.assertEqual((library.root / "career-versions" / (first + ".md")).read_text().strip(), PROFILE["career"])
            with self.assertRaisesRegex(app.ProfileConflict, "changed since"):
                library.save_profile(updated)

    def test_text_upload_accepts_bom_and_refuses_binary_and_empty_or_scanned_sources(self):
        self.assertEqual(extract_file(file_data("job.TXT", b"\xef\xbb\xbfRun tests"), 100), "Run tests")
        for name, content, explanation in (
            ("job.txt", b"\xff", "UTF-8"),
            ("job.txt", b" ", "No text was found"),
            ("job.exe", b"program", "Choose a TXT"),
            ("job.docx", b"bad zip", "Word document could not be read"),
            ("job.txt", b"a" * 30, "at most 20"),
        ):
            with self.subTest(name=name, explanation=explanation), self.assertRaisesRegex(UserError, explanation):
                extract_file(file_data(name, content), 20)
        with self.assertRaisesRegex(UserError, "could not be read|Could not read"):
            extract_file({"name": "job.txt", "data": "%%%!"}, 100)

    @patch("app.subprocess.run")
    @patch("app.shutil.which")
    def test_pdf_upload_requires_poppler_and_uses_the_real_extractor_contract(self, which, run):
        upload = file_data("job.pdf", b"%PDF-synthetic")
        which.return_value = None
        with self.assertRaisesRegex(UserError, "needs pdftotext"):
            extract_file(upload, 100)
        which.return_value = "/usr/bin/pdftotext"
        run.return_value = subprocess.CompletedProcess([], 0, stdout=b"Build a scheduler\f")
        self.assertEqual(extract_file(upload, 100), "Build a scheduler")
        self.assertEqual(run.call_args.kwargs["input"], b"%PDF-synthetic")
        run.side_effect = subprocess.TimeoutExpired("pdftotext", 12)
        with self.assertRaisesRegex(UserError, "Could not extract"):
            extract_file(upload, 100)


class JobLinkTests(unittest.TestCase):
    def test_html_parser_keeps_headings_and_job_content_and_discards_navigation_and_scripts(self):
        parser = app.PageText()
        parser.feed("<header>Navigation</header><main><h1>Platform Engineer</h1>"
                    "<p>Build  tools</p><script>tracking()</script><p>Own deployments</p></main>")
        lines = [line.strip() for line in "".join(parser.parts).splitlines() if line.strip()]
        self.assertEqual(lines, ["Platform Engineer", "Build tools", "Own deployments"])

    def test_dns_accepts_public_addresses_but_fails_closed_if_resolution_errors(self):
        with patch("app.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("8.8.8.8", 443))]):
            self.assertEqual(str(app.public_addresses("public.example.test")[0]), "8.8.8.8")
        with patch("app.socket.getaddrinfo", side_effect=socket.gaierror()), self.assertRaisesRegex(UserError, "find that site"):
            app.public_addresses("unavailable.example.test")
        with self.assertRaisesRegex(UserError, "public HTTPS"):
            fetch_job("http://example.test/jobs")

    @patch("app.http.client.HTTPSConnection")
    @patch("app.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("8.8.8.8", 443))])
    def test_public_job_fetch_follows_relative_redirects_and_returns_only_readable_posting_content(self, dns, connect):
        from email.message import Message
        redirect = Mock(status=302)
        redirect.getheader.return_value = "/jobs/engineering"
        headers = Message()
        headers["Content-Type"] = "text/html; charset=utf-8"
        body = Mock(status=200, headers=headers)
        body.read.return_value = ("<nav>Cookie settings</nav><main><h1>Engineering</h1><p>" + JOB + "</p></main>").encode()
        connect.return_value.getresponse.side_effect = [redirect, body]
        self.assertEqual(fetch_job("https://example.test/start"), "Engineering\n" + JOB)
        self.assertEqual([call.args[1] for call in connect.return_value.request.call_args_list], ["/start", "/jobs/engineering"])
        self.assertEqual(dns.call_count, 2, "Redirects must be checked against DNS again")

    def test_provider_redirect_handler_never_forwards_the_bearer_key_elsewhere(self):
        from urllib.request import Request
        handler = app.NoRedirect()
        response = handler.redirect_request(Request(app.ENDPOINT), None, 302, "Moved", {}, "https://other.test")
        self.assertIsNone(response)


class ResumeAssemblyTests(unittest.TestCase):
    def test_mixed_skills_and_courses_do_not_use_up_skill_slots(self):
        records = evidence("# Skills and certifications\n- Deployment essentials — LinkedIn Learning\n"
                           "- **Python** — built service tooling\n**Certifications**\n"
                           "- Cloud Architect — Example Institute\n- Testing basics — Udemy\n"
                           "## Technical skills\n- **Go** — built backend APIs")
        self.assertEqual([app.section_for_source(row) for row in records],
                         ["Courses", "Skills", "Certifications", "Courses", "Skills"])
        self.assertEqual([row["source"]["line"] for row in app.profile_sections(records)], [3, 8])

    def test_course_classification_respects_work_and_overrides_incorrect_draft_section(self):
        course, certificate, work = evidence(
            "# Skills\n## LinkedIn Learning\n- Running a continuous delivery pipeline\n"
            "## Certifications\n- Cloud Developer — Example Institute\n"
            "# Work experience\n## Engineer\n- Integrated LinkedIn Learning with employee accounts.")
        self.assertEqual(app.section_for_source(certificate), "Certifications")
        self.assertEqual(app.section_for_source(work), "Experience")
        proposal = {**sourced(course, course["evidence"]), "section": "Skills"}
        self.assertEqual(validate_draft({"bullets": [proposal]}, [course])[0]["section"], "Courses")

    def test_section_lookup_recognizes_career_headings_and_leaves_unknown_sections_for_the_model(self):
        cases = [("Professional experience", "Example", "Experience"),
                 ("Open-source projects", "Example", "Projects"),
                 ("Hackathons", "Example", "Hackathons"), ("", "Example University", "Education"),
                 ("Skills", "", "Skills"), ("Certifications", "", "Certifications"),
                 ("Imported notes", "Personal", None)]
        for category, heading, result in cases:
            with self.subTest(category=category, heading=heading):
                self.assertEqual(app.section_for_source({"category": category, "heading": heading}), result)

    def test_project_metadata_joins_saved_title_and_links_with_the_project_not_the_next_heading(self):
        notes = evidence("# Projects\n## Lab\n- Built a release dashboard.\n- Resume title: Release Dashboard"
                         "\n- GitHub: github.com/example/lab\n- Website: https://lab.example.test"
                         "\n## Other\n- Built a second dashboard.\n- Website: https://other.example.test")
        self.assertIsNone(app.project_metadata(notes[0]), "Regular accomplishments remain available to the model")
        self.assertEqual(app.project_metadata(notes[1])[1], "Resume title")
        details = app.project_details(notes)
        self.assertEqual(details[("Projects", "Projects", "Lab")], {
            "title": "Release Dashboard", "links": {"https://github.com/example/lab": "GitHub", "https://lab.example.test": "Website"},
        })
        selected = [{"section": "Projects", "text": notes[0]["evidence"], "source": notes[0], "project_title": "Made up title"}]
        bullet = app.attach_project_details(selected, notes)[0]
        self.assertEqual(bullet["display_title"], "Release Dashboard")
        self.assertEqual([item["label"] for item in bullet["project_links"]], ["GitHub", "Website"])

    def test_experience_orders_current_relevant_roles_first_and_undated_roles_last(self):
        titles = ["Role without a date", "Earlier — Jun 2021 – Sep 2022", "Current — January 2025 – Present",
                  "Middle — Oct 2022 – Sep 2024"]
        bullets = [{"section": "Experience", "source": {"heading": title}} for title in titles]
        self.assertEqual(app.experience_dates(titles[0]), (0, 0))
        self.assertEqual([bullet["source"]["heading"] for bullet in app.ordered_resume_bullets(bullets)],
                         [titles[i] for i in (2, 3, 1, 0)])

    def test_metric_tokens_keep_units_and_omit_digits_from_technology_names_and_links(self):
        self.assertEqual(app.numeric_literals("F1 measured 0.943 on 5,000 results, with a 12 % drop and 2× gain (github.com/u97/r)."),
                         {"0.943": "0.943", "5000": "5,000", "12%": "12 %", "2x": "2×"})

    def test_ambiguous_excerpt_does_not_guess_an_employer(self):
        records = evidence("# Work\n## First\n- Identical details in the short record.\n## Second\n- Identical details in the short record.")
        lookup = {r["id"]: r for r in records}
        phrase = "Identical details in the short record."
        self.assertIsNone(app.resolve_source(records, lookup, "unknown", phrase))
        self.assertEqual(app.resolve_source(records, lookup, records[1]["id"], phrase)["heading"], "Second")
        self.assertIsNone(app.resolve_source(records, lookup, records[0]["id"], "details"))

    def test_coverage_keeps_required_experience_and_projects_inside_the_bullet_budget(self):
        notes = evidence("# Work\n## Engineer\n" + "\n".join(f"- Delivered useful work item {i}." for i in range(16))
                         + "\n# Projects\n## Demo\n- Built a scheduler for the developer platform.")
        generated = [{"section": "Experience", "text": item["evidence"], "source": item} for item in notes[:-1]]
        result = app.complete_core_sections(generated, notes, JOB)
        self.assertEqual(len(result), app.BULLETS_PER_GROUP + 1)
        self.assertEqual(result[-1]["section"], "Projects")
        self.assertTrue(result[-1]["from_profile"])
        self.assertEqual(result[-1]["text"], "Built a scheduler for the developer platform.")

    def test_adds_directly_matched_notes_without_filling_space_with_unrelated_work(self):
        notes = evidence(
            "# Work\n## Engineer\n"
            "- Built a platform for validating billing events before release.\n"
            "- Built a Python scheduler to replay failed payment callbacks.\n"
            "## Previous role\n- Led a migration of the public marketing site's CMS."
        )
        selected = [{"section": "Experience", "source": row, "text": row["evidence"]} for row in notes]
        result = app.complete_core_sections(selected, notes, JOB)
        self.assertEqual(len(result), 3)
        notes.append({**notes[-1], "id": "ev_additional",
                      "evidence": "Built a reconciler to compare payment events with ledger entries."})
        notes.append({**notes[-1], "id": "ev_unrelated",
                      "evidence": "Updated digital signage software in the building lobby."})
        result = app.complete_core_sections(selected, notes, JOB, matched_ids={notes[-2]["id"]})
        self.assertEqual([item["source"]["id"] for item in result], [row["id"] for row in notes[:-1]])

    def test_html_escapes_claims_and_contact_text_and_links_only_the_expected_destinations(self):
        run = {"contact": {**PROFILE, "name": "<script>candidate</script>", "contact": "x & y"},
               "bullets": [{"section": "Projects", "text": "Used https://example.test/study?x=1&y=2",
                            "source": {"heading": "Example > Test"}}]}
        rendered = app.resume_html(run)
        self.assertIn("&lt;script&gt;candidate&lt;/script&gt;", rendered)
        self.assertIn("x &amp; y", rendered)
        self.assertIn("Example &gt; Test", rendered)
        self.assertIn('href="https://example.test/study?x=1&amp;y=2"', rendered)


class GoSafetyTests(unittest.TestCase):
    def test_saved_credential_takes_precedence_and_authentication_is_separate_from_payload(self):
        with patch.dict("os.environ", {"OPENCODE_GO_API_KEY": " fallback "}, clear=True):
            self.assertEqual(app.chosen_go_key({"key": "saved"}), "saved")
            self.assertEqual(app.chosen_go_key({}), "fallback")
        self.assertEqual(app.go_headers("fixture"), {"Authorization": "Bearer fixture", "User-Agent": "PursuitKit/1.0"})

    def test_go_errors_explain_authentication_and_limits_without_showing_response_content(self):
        for status, explanation in ((401, "rejected this key"), (429, "usage allowance"), (503, "temporarily unavailable")):
            error = HTTPError(app.ENDPOINT, status, "error", {}, io.BytesIO(b'{"error":"raw private output"}'))
            message = str(app.go_error(error))
            self.assertIn(explanation, message)
            self.assertNotIn(str(status), message)
            self.assertNotIn("raw private output", message)

    def test_reference_style_returns_structure_only_and_never_copies_reference_claims(self):
        reference = "Experience\n- Confidential company claim\n- Shipped something\nProjects"
        self.assertEqual(app.reference_style(reference), {
            "sections": ["Experience", "Projects"], "bullet_count": 2, "average_bullet_words": 4,
        })
        self.assertEqual(app.reference_style(""), {})

    @patch("app.build_opener")
    def test_provider_timeout_or_bad_draft_cannot_return_an_approvable_resume(self, opener):
        request = opener.return_value.open
        request.side_effect = URLError("unavailable")
        with self.assertRaisesRegex(UserError, "Could not reach"):
            generate_go("key", MODEL, JOB, [], "", "Software Engineering")
        request.side_effect = None
        request.return_value = io.BytesIO(b'{"choices":[{"finish_reason":"length"}]}')
        with self.assertRaisesRegex(UserError, "did not finish"):
            generate_go("key", MODEL, JOB, [], "", "Software Engineering")
        request.return_value = io.BytesIO(b'{"choices":[]}')
        with self.assertRaisesRegex(UserError, "did not return a usable"):
            generate_go("key", MODEL, JOB, [], "", "Software Engineering")


class RequestHandlerTests(unittest.TestCase):
    def setUp(self):
        self.workspace = tempfile.TemporaryDirectory()
        self.addCleanup(self.workspace.cleanup)
        self.root = Path(self.workspace.name)
        with patch("app.ThreadingHTTPServer") as server:
            app.new_server(8787, self.root, model_call=Mock(return_value=(OUTPUT, {})))
        address, handler_cls = server.call_args.args
        self.assertEqual(address, ("127.0.0.1", 8787))
        self.handler = object.__new__(handler_cls)
        self.handler.server = Mock(server_port=8787)
        self.handler.headers = {"Host": "127.0.0.1:8787"}
        self.handler.wfile = io.BytesIO()
        for method in ("send_response", "send_header", "end_headers"):
            setattr(self.handler, method, Mock())

    def test_get_serves_a_workspace_and_json_responses_do_not_cache_or_allow_cross_origin_frames(self):
        self.handler.path = "/api/state"
        self.handler.do_GET()
        self.handler.send_response.assert_called_with(200)
        response = json.loads(self.handler.wfile.getvalue())
        self.assertEqual(response["runs"], [])
        self.assertIn("token", response)
        self.handler.send_header.assert_any_call("Cache-Control", "no-store")
        policy = dict(call.args for call in self.handler.send_header.call_args_list)["Content-Security-Policy"]
        self.assertIn("frame-ancestors 'none'", policy)

    def test_handler_rejects_other_hosts_and_ignores_access_logging(self):
        self.handler.headers = {"Host": "outside.example.test"}
        self.assertFalse(self.handler.same_host())
        self.handler.send_response.assert_called_with(403)
        with patch("app.BaseHTTPRequestHandler.log_message") as base_logger:
            self.handler.log_message("%s", "private posting")
            base_logger.assert_not_called()

    def test_post_refuses_an_untrusted_token_and_create_run_requires_a_profile(self):
        self.handler.do_POST()
        self.handler.send_response.assert_called_with(403)
        with self.assertRaisesRegex(UserError, "Save your name"):
            self.handler.create_run({"job": JOB, "role": "Software Engineering"})
