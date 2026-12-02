"""Source-only snapshot writer; never imports Django, pytest, or product modules.

Run explicitly during census maintenance. Tests never regenerate their manifest.
"""
from pathlib import Path

from outbound_inventory_census_D06 import inventory


def main():
    sites = inventory()
    root = Path(__file__).resolve().parent
    lines = ['"""Frozen AST observation; new/removed calls require a reviewed D06 case."""',
             "OBSERVED_SITES = {"]
    for site in sites:
        lines.append(f"    {site.key!r}: {site.kind!r},")
    lines.append("}")
    (root / "observed_sites_census_D06.py").write_text("\n".join(lines) + "\n", encoding="utf-8")
    lines = ['"""Only concrete non-network and protocol-body exceptions are admitted."""',
             "EXEMPTIONS = {"]
    for site in sites:
        if site.kind == "local_sdk":
            if site.callee.endswith("get_paginator"):
                reason = "Constructs a local paginator; its paginate network calls remain independent obligations."
            else:
                reason = "Computes a local signature with configured credentials; remote use is a separate HTTP/SDK site."
            lines.append(f"    {site.key!r}: {reason!r},")
    lines.extend(["}", "", "FAULT_EXEMPTIONS = {"])
    for site in sites:
        if (site.path, site.owner) in {
                ("apps/integrations/webhooks.py", "_post_to_target"),
                ("apps/integrations/mail_providers/sendgrid.py", "EmailBackend.send_messages")}:
            reason = ("Room webhook acceptance is status-only; Slack may reply plain 'ok', Discord may reply no body."
                      if site.path.endswith("webhooks.py") else
                      "SendGrid acceptance is HTTP 202 with an optional message-id header; no JSON response body contract.")
            lines.append(f"    ({site.key!r}, 'malformed'): {reason!r},")
    lines.append("}")
    (root / "exemptions_census_D06.py").write_text("\n".join(lines) + "\n", encoding="utf-8")
    from collections import Counter
    print("AST sites:", len(sites), dict(Counter(s.kind for s in sites)), flush=True)


if __name__ == "__main__":
    main()
