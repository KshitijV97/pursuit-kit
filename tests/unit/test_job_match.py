import unittest

from app import EVIDENCE_LIMIT, DraftEvidenceError, evidence, model_evidence, validate_draft
from job_match import match_job
from tests.fixtures import sourced


class JobMatchTests(unittest.TestCase):
    def test_google_cloud_is_transferable_to_azure_without_claiming_azure(self):
        note, = evidence("# Work\n## Engineer\n- Built deployment automation for services on Google Cloud.")
        brief, _ = match_job("Requirements:\n- 3 years of experience deploying production services on Azure.", [note])
        self.assertEqual(brief[0]["status"], "adjacent")
        self.assertIn("Transferable cloud experience: Google Cloud", brief[0]["review"])
        with self.assertRaises(DraftEvidenceError):
            validate_draft({"bullets": [sourced(note, "Built deployment automation for services on Azure.")]}, [note])

    def test_matches_exact_technology_and_distinguishes_related_work_and_eligibility(self):
        notes = evidence("# Work\n## Engineer — 2023\n- Built Python services and deployed them on Google Cloud.\n"
                         "- Automated unit tests for deployment.\n"
                         "# Projects\n## Tools\n- Built a Go command-line tool for releases.")
        posting = (
            "About Example Company\nWe operate world-class Rust services.\n"
            "Responsibilities:\n- Build Python services and write automated tests.\n"
            "Who you are\nAn ambitious builder who enjoys difficult problems.\n"
            "Minimum Qualifications:\n- Experience deploying services on AWS.\n"
            "- Must hold a security clearance.\n- Experience working with Snowflake.\n"
            "Preferred Qualifications:\n- Experience with Go or Java.\n"
            "Benefits:\n- Free Python courses and wellness programs.\n"
        )
        brief, ranked = match_job(posting, notes)
        self.assertEqual([(item["priority"], item["status"]) for item in brief], [
            ("Must-have", "adjacent"), ("Must-have", "gap"), ("Must-have", "gap"),
            ("Duty", "direct"), ("Preferred", "direct"),
        ])
        self.assertIn("Confirm eligibility", brief[1]["review"])
        self.assertEqual(brief[0]["evidenceIds"], [notes[0]["id"]])
        self.assertEqual(set(brief[3]["evidenceIds"]), {notes[0]["id"], notes[1]["id"]})
        self.assertTrue(all(item["quote"] in posting for item in brief))
        self.assertEqual(ranked[0]["id"], notes[0]["id"])

    def test_visible_matches_keep_their_evidence_with_a_bounded_candidate_pool(self):
        notes = evidence("# Work\n## Engineer\n" + "\n".join(
            f"- Designed and built a different Java service number {index}." for index in range(EVIDENCE_LIMIT + 8)
        ) + "\n# Projects\n## Test tools\n- Built a Kotlin tool for deployment.")
        brief, ranked = match_job("Required qualifications:\n- Build Java or Kotlin services.", notes)
        candidates = model_evidence(ranked, brief)
        self.assertEqual(len(candidates), EVIDENCE_LIMIT)
        self.assertIn(notes[-1]["id"], [row["id"] for row in candidates])
        self.assertTrue(set(brief[0]["evidenceIds"]) <= {row["id"] for row in candidates})

    def test_production_delivery_matches_when_posting_and_profile_use_different_terms(self):
        records = evidence("# Work\n## Engineer\n- Built a payment portal and launched it for customers.")
        brief, _ = match_job("Responsibilities:\nWrite software that will be used in production.", records)
        self.assertEqual(brief[0]["status"], "direct")
        self.assertEqual(brief[0]["evidenceIds"], [records[0]["id"]])

    def test_different_measure_larger_ownership_and_substitute_tool_are_rejected(self):
        record, = evidence("# Work\n## Engineer\n- Helped test a Python deployment tool used by 4 internal teams.")
        good = sourced(record, "Tested a Python deployment tool used by 4 teams.")
        with self.assertRaises(DraftEvidenceError) as raised:
            validate_draft({"bullets": [
                good, sourced(record, "Reduced incidents by 4."),
                sourced(record, "Led testing of a Python deployment tool."),
                sourced(record, "Tested an AWS deployment tool."),
            ]}, [record])
        self.assertEqual([bullet["text"] for bullet in raised.exception.valid], [good["text"]])
        self.assertEqual([issue["kind"] for issue in raised.exception.issues], ["scope", "scope", "scope"])
        self.assertIn("count team", raised.exception.issues[0]["reason"])
        self.assertIn("supporting role", raised.exception.issues[1]["reason"])
        self.assertIn("AWS", raised.exception.issues[2]["reason"])
