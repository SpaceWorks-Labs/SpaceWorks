"""Report whether each requested production component served the released revision."""

import os
from pathlib import Path


def component_status(result, configured, verified):
    if result == "cancelled":
        return "Failed (cancelled)"
    if result == "failure":
        return "Failed"
    if result not in {"success", "skipped"}:
        return "Failed (unknown result)"
    if not configured:
        return "Not configured / not verified"
    if result == "success" and verified:
        return "Verified"
    return "Skipped / not verified"


def main():
    server = component_status(
        os.environ["SERVER_RESULT"],
        os.environ["SERVER_CONFIGURED"] == "true",
        os.environ["SERVER_VERIFIED"] == "true",
    )
    frontend = component_status(
        os.environ["FRONTEND_RESULT"],
        os.environ["FRONTEND_CONFIGURED"] == "true",
        verified=True,
    )
    failed = any(status.startswith("Failed") for status in (server, frontend))
    if failed:
        overall = "Failed"
    elif server == frontend == "Verified":
        overall = "Verified"
    else:
        overall = "Not verified"
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
        summary.write(
            f"Deployment: {overall}\n\n"
            f"Production server: {server}\n\n"
            f"Hosted frontend: {frontend}\n"
        )
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
