"""Publish the acceptance verdicts to a GitHub Project owned by a user."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess

from scripts.acceptance import empty_report

FIELD = "Pursuit Kit regression"
OPTIONS = {"Passed": "GREEN", "Failed": "RED", "Not run": "GRAY"}


def graphql(query, variables):
    operation = query.split()[1].split("(")[0]
    result = subprocess.run(
        ["gh", "api", "graphql", "--input", "-"], capture_output=True, text=True,
        input=json.dumps({"query": query, "variables": variables}), timeout=30,
    )
    try:
        payload = json.loads(result.stdout)
    except ValueError:
        payload = {}
    errors = payload.get("errors", [])
    if not (result.returncode or errors):
        return payload["data"]

    error_types = {error.get("type") for error in errors}
    if "INSUFFICIENT_SCOPES" in error_types:
        detail = "the token needs the project write scope"
    elif "(HTTP 401)" in result.stderr:
        detail = "GitHub rejected the token"
    elif error_types & {"FORBIDDEN", "NOT_FOUND"} or "(HTTP 403)" in result.stderr:
        detail = "check that the token's account can edit the personal Project"
    else:
        detail = "GitHub rejected the GraphQL operation"
    raise RuntimeError(f"{operation} failed: {detail}.")


def read_report(path):
    report = empty_report()
    if not path.is_file():
        return report
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return report
    if not isinstance(saved, dict):
        return report
    for key, entry in report.items():
        measured = saved.get(key, {})
        if (isinstance(measured, dict) and isinstance(measured.get("status"), str)
                and measured["status"] in OPTIONS
                and type(measured.get("tests")) is int and measured["tests"] > 0):
            entry.update(status=measured["status"], tests=measured["tests"])
    return report


def markdown_summary(report, run_url):
    rows = ["## MVP regression results", "", "| Criterion | Status | Checks run |", "| --- | --- | ---: |"]
    for token, entry in report.items():
        rows.append(f"| {token} — {entry['title']} | {entry['status']} | {entry['tests']} |")
    return "\n".join(rows + ["", f"[Workflow run]({run_url})", ""])


def get_project(owner, number, request=graphql):
    data = request("""
      query FindProject($owner:String!, $number:Int!) {
        user(login:$owner) { projectV2(number:$number) {
          id
          field(name:"Pursuit Kit regression") {
            __typename
            ... on ProjectV2SingleSelectField { id options { id name } }
          }
        } }
      }
    """, {"owner": owner, "number": number})
    project = (data.get("user") or {}).get("projectV2")
    if not project:
        raise RuntimeError("The GitHub Project is missing or the token cannot access it.")
    return project


def get_field(project, request=graphql):
    field = project.get("field")
    if not field:
        options = [{"name": name, "color": color, "description": f"Acceptance checks: {name.lower()}."}
                   for name, color in OPTIONS.items()]
        field = request("""
          mutation CreateStatusField($input:CreateProjectV2FieldInput!) {
            createProjectV2Field(input:$input) {
              projectV2Field { __typename ... on ProjectV2SingleSelectField { id options { id name } } }
            }
          }
        """, {"input": {"projectId": project["id"], "dataType": "SINGLE_SELECT", "name": FIELD,
                         "singleSelectOptions": options}})["createProjectV2Field"]["projectV2Field"]
    options = {option["name"]: option["id"] for option in field.get("options", [])}
    if not field.get("id") or not OPTIONS.keys() <= options.keys():
        raise RuntimeError(f"The existing {FIELD} field needs Passed, Failed and Not run options.")
    return field["id"], options


def list_drafts(project_id, request=graphql):
    items = {}
    cursor = None
    while True:
        connection = request("""
          query ListDraftCards($id:ID!, $cursor:String) {
            node(id:$id) { ... on ProjectV2 {
              items(first:100, after:$cursor) {
                nodes { id content { ... on DraftIssue { id title } } }
                pageInfo { hasNextPage endCursor }
              }
            } }
          }
        """, {"id": project_id, "cursor": cursor})["node"]["items"]
        for item in connection["nodes"]:
            content = item.get("content") or {}
            match = re.match(r"^Pursuit Kit (AC\d+) — ", content.get("title", ""))
            if match:
                items.setdefault(match[1], (item["id"], content["id"]))
        if not connection["pageInfo"]["hasNextPage"]:
            return items
        cursor = connection["pageInfo"]["endCursor"]


def update_project(owner, number, report, run_url, request=graphql):
    project = get_project(owner, number, request)
    project_id = project["id"]
    field, options = get_field(project, request)
    existing = list_drafts(project_id, request)
    for token, entry in report.items():
        title = f"Pursuit Kit {token} — {entry['title']}"
        body = f"Latest result: **{entry['status']}** ({entry['tests']} checks run).\n\n[Workflow run]({run_url})"
        if token in existing:
            item, draft = existing[token]
            request("""
              mutation UpdateDraftCard($id:ID!, $title:String!, $body:String!) {
                updateProjectV2DraftIssue(input:{draftIssueId:$id, title:$title, body:$body}) { draftIssue { id } }
              }
            """, {"id": draft, "title": title, "body": body})
        else:
            item = request("""
              mutation AddDraftCard($project:ID!, $title:String!, $body:String!) {
                addProjectV2DraftIssue(input:{projectId:$project, title:$title, body:$body}) { projectItem { id } }
              }
            """, {"project": project_id, "title": title, "body": body})["addProjectV2DraftIssue"]["projectItem"]["id"]
        request("""
          mutation SetCardStatus($project:ID!, $item:ID!, $field:ID!, $status:String!) {
            updateProjectV2ItemFieldValue(input:{projectId:$project, itemId:$item, fieldId:$field,
              value:{singleSelectOptionId:$status}}) { projectV2Item { id } }
          }
        """, {"project": project_id, "item": item, "field": field, "status": options[entry["status"]]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--run-url", required=True)
    parser.add_argument("--summary-only", action="store_true")
    args = parser.parse_args()
    report = read_report(args.report)
    if args.summary_only:
        summary = markdown_summary(report, args.run_url)
        if path := os.getenv("GITHUB_STEP_SUMMARY"):
            with open(path, "a", encoding="utf-8") as out:
                out.write(summary)
        else:
            print(summary)
        return
    number = os.getenv("MVP_PROJECT_NUMBER", "")
    owner = os.getenv("MVP_PROJECT_OWNER", "")
    if not (number.isdecimal() and owner and os.getenv("GH_TOKEN")):
        raise SystemExit("Project reporting needs MVP_PROJECT_NUMBER and the MVP_PROJECT_TOKEN Actions secret. See the internal testing guide in your project vault.")
    try:
        update_project(owner, int(number), report, args.run_url)
    except RuntimeError as exc:
        raise SystemExit(f"Could not update GitHub Projects. {exc} See the internal testing guide in your project vault.") from None
    except (OSError, subprocess.SubprocessError, KeyError, ValueError) as exc:
        raise SystemExit(f"Could not update GitHub Projects ({type(exc).__name__}). See the internal testing guide in your project vault.") from None
    print(f"Updated {len(report)} acceptance results in GitHub Projects.")


if __name__ == "__main__":
    main()
