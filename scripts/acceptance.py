"""Run stable acceptance cases and report a result for each criterion."""
import argparse
import json
from pathlib import Path
import unittest


API = "tests.integration.test_api.TestWorkflow."
BROWSER = "tests.integration.test_browser.BrowserAcceptance."
CRITERIA = {
    "AC01": ("Save profile, draft, review, approve and reopen from history", [
        BROWSER + "test_clone_to_pdf_workflow_lists_the_draft_and_keeps_project_links_after_approval",
    ]),
    "AC02": ("Accept job text, public links and uploads and reuse reference style", [
        API + "test_profile_references_three_job_inputs_and_approval",
        BROWSER + "test_link_and_file_job_inputs_and_optional_reference_reach_the_same_drafting_flow",
    ]),
    "AC03": ("Reject unsupported numbers and let the owner correct the cited note", [
        API + "test_generation_reports_every_unsupported_number_and_saves_only_after_correction",
        BROWSER + "test_missing_number_opens_the_exact_profile_note_and_a_verified_edit_allows_a_retry",
    ]),
    "AC04": ("Keep work and projects, sort by date, and embed saved project titles and links", [
        API + "test_education_only_output_cannot_drop_work_or_projects_from_saved_profile",
        API + "test_export_uses_project_titles_and_links_and_sorts_experience_independently_of_model_order",
    ]),
    "AC05": ("Protect saved career notes from accidental replacement and stale saves", [
        API + "test_profile_blocks_accidental_replacement_and_stale_tabs",
    ]),
    "AC06": ("Separate profile and settings, protect local requests, and check keys without revealing them", [
        API + "test_profile_has_its_own_page_and_settings_is_a_dialog_on_both_pages",
        API + "test_local_auth_and_bad_inputs_are_rejected",
        BROWSER + "test_settings_tests_saved_credentials_and_hides_the_key_when_the_dialog_reopens",
    ]),
    "AC07": ("Print valid PDFs within the two-page limit and retain all approved content", [
        BROWSER + "test_print_pdf_fits_dense_resume_in_two_pages_and_refuses_to_truncate_a_longer_one",
    ]),
    "AC08": ("Reuse approved resumes and safe-list wording with current evidence", [
        API + "test_approved_history_reuses_a_verbatim_bullet_after_its_note_moves",
        API + "test_unrelated_jobs_and_changed_notes_do_not_reuse_history",
        API + "test_safe_list_uses_only_marked_references_and_identifies_skipped_wording",
        BROWSER + "test_reuses_approved_history_and_the_safe_list_in_a_new_printable_resume",
        BROWSER + "test_confirms_wrapped_wording_and_keeps_verified_bullets_after_a_mixed_result",
    ]),
    "AC09": ("Match job requirements to career evidence locally before drafting", [
        API + "test_job_match_precedes_drafting_and_keeps_gaps_separate_from_claims",
        BROWSER + "test_matches_job_requirements_before_drafting_and_links_held_evidence",
    ]),
    "AC10": ("Apply requirement feedback, reconcile profile facts, and surface clear errors", [
        API + "test_reconciles_separate_skills_and_education_notes_without_model_citations",
        API + "test_requirement_comments_and_actions_persist_and_change_what_the_model_sees",
        BROWSER + "test_generation_errors_focus_the_top_and_explain_what_to_do",
    ]),
    "AC11": ("Edit, shorten, remove, restore, and safely approve individual bullets", [
        API + "test_revisions_keep_approved_originals_and_reject_stale_edits_and_approval",
        API + "test_repairs_one_proposal_with_the_selected_note_and_keeps_other_bullets",
        BROWSER + "test_edits_shortens_restores_and_exports_a_revised_resume",
    ]),
    "AC12": ("Import a client-written draft without an API key and export approved Word content", [
        API + "test_external_draft_uses_no_provider_key_and_exports_approved_word_content",
    ]),
    "AC13": ("Compare career sources and keep changed facts out of stale drafts", [
        API + "test_changed_career_evidence_blocks_approval_and_updates_client_context",
        BROWSER + "test_career_sources_compare_and_persist",
    ]),
}
SANITY = (
    CRITERIA["AC01"][1][0],
    CRITERIA["AC03"][1][0],
    CRITERIA["AC04"][1][0],
    CRITERIA["AC08"][1][-1],
    CRITERIA["AC09"][1][-1],
    CRITERIA["AC10"][1][-1],
    CRITERIA["AC11"][1][-1],
    CRITERIA["AC12"][1][0],
    *CRITERIA["AC13"][1],
)


def empty_report():
    return {key: {"title": title, "status": "Not run", "tests": 0} for key, (title, _) in CRITERIA.items()}


def write_report(path, report):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def run_cases(names):
    return unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromNames(names))


def regression(path):
    report = empty_report()
    write_report(path, report)
    for key, (_, cases) in CRITERIA.items():
        print(f"\n{key} — {report[key]['title']}", flush=True)
        result = run_cases(cases)
        status = "Failed" if not result.wasSuccessful() else "Not run" if result.skipped or not result.testsRun else "Passed"
        report[key].update(tests=result.testsRun, status=status)
        write_report(path, report)
    return 0 if all(case["status"] == "Passed" for case in report.values()) else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("sanity", "regression", "init"))
    parser.add_argument("--report", type=Path, default=Path("test-results/acceptance.json"))
    args = parser.parse_args()
    if args.mode == "init":
        write_report(args.report, empty_report())
        return 0
    if args.mode == "sanity":
        result = run_cases(SANITY)
        return 0 if result.wasSuccessful() and result.testsRun and not result.skipped else 1
    return regression(args.report)


if __name__ == "__main__":
    raise SystemExit(main())
