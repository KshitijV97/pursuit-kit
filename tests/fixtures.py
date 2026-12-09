import base64

from app import evidence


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
