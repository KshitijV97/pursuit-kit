"""Pass a local resume drafting task to an AI client and save its work for review."""

import argparse
import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def request(base, path, payload=None, token=""):
    headers = {"X-Pursuit-Token": token, "Content-Type": "application/json"} if payload is not None else {}
    data = json.dumps(payload).encode() if payload is not None else None
    try:
        with urlopen(Request(base + path, data=data, headers=headers), timeout=30) as response:
            return json.load(response)
    except HTTPError as exc:
        raise SystemExit(json.load(exc).get("error", "Pursuit Kit could not complete the request.")) from None
    except URLError:
        raise SystemExit("Start Pursuit Kit locally with python3 app.py and try again.") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765, help="Port used by the local Pursuit Kit app")
    commands = parser.add_subparsers(dest="command", required=True)
    context = commands.add_parser("context", help="Print job requirements and relevant evidence as JSON")
    context.add_argument("job", type=Path, help="UTF-8 job description file")
    save = commands.add_parser("save", help="Validate JSON bullets and save a reviewable draft")
    save.add_argument("job", type=Path, help="The same UTF-8 job description file")
    save.add_argument("draft", type=Path, help="JSON file returned by the AI client")
    save.add_argument("--label", default="AI client draft")
    save.add_argument("--role", choices=("Software Engineering", "AI Platform Engineering", "Use job description"),
                      default="Use job description")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Use a port between 1 and 65535.")
    try:
        payload = {"job": args.job.read_text(encoding="utf-8")}
        if args.command == "save":
            payload.update(agentDraft=json.loads(args.draft.read_text(encoding="utf-8")),
                           label=args.label, role=args.role)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        parser.exit(1, f"Could not read the job or draft file. {exc}\n")
    base = f"http://127.0.0.1:{args.port}"
    token = request(base, "/api/state")["token"]
    if args.command == "context":
        print(json.dumps(request(base, "/api/harness/context", payload, token), ensure_ascii=False, indent=2))
    else:
        run = request(base, "/api/generate", payload, token)
        print(f"Saved {len(run['bullets'])} bullets and {len(run.get('issues', []))} flagged proposals.")
        print(f'Open "{run["label"]}" in Resume history at {base}/#history to review and export.')


if __name__ == "__main__":
    main()
