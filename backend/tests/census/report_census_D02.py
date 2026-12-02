"""Build the D02 source report, without importing Django, pytest or test modules.

Run only as a source inspection utility. Live resolver counts and behavioral PASS
results must come from the orchestrator; this renderer cannot certify them.
"""
import ast
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import sys

from tests.census.registry_census_D02 import (ASPECT_EXEMPTIONS, EXEMPTIONS, PROOFS, HERE, Proof,
    assertion_lines, declared_cases)
from tests.census.routes_census_D02 import declarations
from tests.census.source_census_D02 import BACKEND, index

DEFECTS = {
    "CENSUS-D02-1": ("apps.devices.services_adapter_status._append", "except IntegrityError",
        "Changed event type/binding/data/time under an existing device operation UUID is acknowledged as duplicate.",
        "On the exact event uniqueness collision, load the existing device/operation row, compare the canonical request fields, and return 409 operation_conflict on any difference before calling handlers."),
    "CENSUS-D02-2": ("apps.devices.services_adapter_sessions.log_usage", "except IntegrityError",
        "Changed measured usage under an existing operation UUID is acknowledged as duplicate.",
        "Compare binding/session/times/minutes/outcome/error/consumptions with the original immutable usage receipt; 409 operation_conflict on mismatch, with no new audit or charge."),
    "CENSUS-D02-3": ("apps.shop.checkout._prior_order", "return prior, order_payment",
        "Shop replay validates the buyer but ignores changed basket/pickup intent.",
        "Freeze a canonical request fingerprint on ShopOrder and compare it in _prior_order before returning the prior result; mismatch is 409 idempotency_key_reused. Do not hash a newly repriced quote on replay."),
    "CENSUS-D02-4": ("apps.events.badge_prints.record_receipts", "if operation_id in known",
        "Badge receipt replay skips changed print stock/content without a conflict; the station shares this writer.",
        "Load the stored receipt by event/operation UUID, compare registration/method/stock/role/printed_at (and intra-batch duplicates), and reject mismatches atomically with 409 operation_conflict."),
    "CENSUS-D02-5": ("apps.makerspaces.minors.sign_consent", "if replay is not None",
        "Guardian consent replay compares the dependent only, accepting a changed signature on both HTTP surfaces.",
        "Bind the operation receipt to actor, dependent, normalized signed_name, method and accepted terms intent; compare before returning it and raise CommunityError operation_id_reused with status 409 on mismatch."),
    "CENSUS-D02-6": ("apps.maintenance.repairs.optin.telegram_start", "contact.telegram_chat_id, contact.telegram_opted_in_at",
        "A redelivered Telegram technician /start re-stamps consent and appends technician.opted_in again because its code remains live.",
        "Under the existing contact lock, make a repeated same-chat proof return without saving or auditing; preserve the original consent time and bind/consume the proof so it cannot be rebound to another chat."),
    "CENSUS-D02-7": ("apps.makerspaces.guest_pass_issue.replay_pass", "if existing.holder_id",
        "Guest-pass receipts compare holder only, accepting a changed day; the priced desk path also ignores changed product intent.",
        "Persist and compare a canonical issuing intent including holder/day/sponsor/product/actor/operation kind in both free and priced callers; raise GuestPassError operation_id_reused with status 409 before returning any prior pass/payment."),
}


def location(symbol, needle=None):
    source = index()
    module = source.module_for(symbol)
    node = source.symbols[symbol]
    line = node.lineno
    if needle:
        lines = (BACKEND / source.paths[module]).read_text(encoding="utf-8-sig").splitlines()
        line = next(i + 1 for i in range(node.lineno - 1, node.end_lineno) if needle in lines[i])
    return f"backend/{source.paths[module]}:{line}"


def citation(proof, kind):
    if not getattr(proof, kind):
        return "Explicit aspect exemption"
    lines = assertion_lines(proof, kind)
    # Print the response/conflict assertions and the shared effect assertion site.
    tree = ast.parse((HERE / proof.file).read_text(encoding="utf-8-sig"))
    function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == getattr(proof, kind))
    words = ("replay.status_code", "second.status_code") if kind == "replay" else ("conflict.status_code", "refused.status_code", "response.status_code")
    matching = [n.lineno for n in ast.walk(function) if isinstance(n, ast.Assert)
                and any(word in ast.unparse(n) for word in words)]
    return f"backend/tests/census/{proof.file}::{getattr(proof, kind)}:{(matching or lines)[-1]}"


def render(audit_path):
    source, rows = index(), declarations()
    groups = defaultdict(list)
    for row in rows:
        groups[row.key].append(row)
    missing = set(groups) - set(PROOFS) - set(EXEMPTIONS)
    assert set(declared_cases()) == set(PROOFS)
    text = ["# CENSUS-D02: Idempotency and retries", "",
        f"Source observation: {datetime.now(timezone.utc).isoformat(timespec='seconds')}. Decisions 499, 572 and 573.", "",
        "**Status: INCOMPLETE / GAP. This is a fail-closed census plus seeded regressions, not universal D02 certification.** "
        "No test, git, Docker, dev stack, application startup or provider call was run. Python parsed/compiled source and generated this report only. "
        "Live resolver counts, runtime PASS/XFAIL/XPASS results and performance remain for the orchestrator.", "",
        "## Enumeration and drift", "",
        f"The AST index reads **{len(source.trees)}** non-migration product Python files under backend/apps and backend/config. "
        f"It discovers **{len(rows)}** candidate URL declarations, **{len(groups)}** distinct owner/method contracts, "
        f"**{len(PROOFS)}** seeded contracts, **{len(EXEMPTIONS)}** whole-operation exclusions, and **{len(missing)}** contracts without cases. "
        "Candidates are conservative, rather than a claim that every discovered schema reference is an accepted operation key.", "",
        "source_census_D02.py follows imported/re-exported input serializers, serializer inheritance, nested schema values, "
        "Idempotency-Key/OpenAPI request declarations, replay promises and view mixins. OpenAPI operation_id metadata is excluded. "
        "routes_census_D02.py reads path/re_path, concatenated/f-string prefixes, explicit viewset action maps and router registrations. "
        "The runtime census additionally walks the full Django resolver and DRF action maps, preserving aliases/namespaces, runtime serializer fields "
        "and decorated function views. Webhook URL/class candidates are included even without operation_id. DELETE commands are also retained.", "",
        "test_coverage_census_D02.py::test_every_discovered_operation_has_both_required_behavioral_cases fails with every missing key; "
        "coverage debt is never xfail-marked. The other guards reject new aliases sharing old names, retired cases/exemptions, missing "
        "conflict witnesses/reasons and unresolved dynamic templates. A source-only appendix below names every current candidate. "
        "The live resolver can add further contracts; it has intentionally not been executed in this lane.", "",
        "| Product app | Declared candidate mounts | Contracts | Seeded | Excluded | Missing cases |",
        "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for app in sorted({row.owner.split('.')[1] for row in rows}):
        keys = {key for key in groups if key.split('.')[1] == app}
        text.append(f"| {app} | {sum(len(groups[key]) for key in keys)} | {len(keys)} | {len(keys & PROOFS.keys())} | {len(keys & EXEMPTIONS.keys())} | {len(keys & missing)} |")
    text += ["", "## Behavioral assertions and exact effects", "",
        "The new tests use real HTTP handlers, permissions, services and provider signatures. Module fixtures seed once inside a "
        "module rollback transaction; each parameter rolls back its writes. They do not rewind migrations. "
        "effects_census_D02.py hashes the count and complete raw contents of every managed product model and auto-created M2M, "
        "including money, stock, audit, encrypted data and outboxes; unchanged() also compares the exact on_commit callback identities "
        "so a retry cannot silently queue another email/task. Direct outbound urllib/requests/SMTP calls are counted and must be exactly zero, even if a handler swallows their exception. "
        "This proves persistent/queued effects in seeded scenarios, not worker execution or every provider branch.", "",
        "A signed device retry uses a fresh authentication nonce. The sole effect exclusion is devices.DeviceRequestNonce; "
        "the adapter tests separately assert exactly two admitted nonce rows for the first request plus retry. No authority or domain table is excluded.", "",
        "| Contract | Same request response/effect witness | Changed body witness | Product defect |",
        "| --- | --- | --- | --- |"]
    for key, proof in PROOFS.items():
        text.append(f"| `{key}` | {citation(proof, 'replay')} | {citation(proof, 'conflict')} | {proof.defect or 'None identified by source review'} |")
    text += ["", "Shared exact effect assertion: " + citation(Proof(
        "effects_census_D02.py", "unchanged", "", ()), "replay") + ". "
        "The preceding assertion in that helper also refuses extra on_commit callbacks.", "",
        "| Additional branch | Exact assertion witness |", "| --- | --- |"]
    for file, function in (("test_webhooks_census_D02.py", "test_telegram_private_start_redelivery_links_the_account_exactly_once"),
                           ("test_webhooks_census_D02.py", "test_telegram_technician_start_redelivery_is_an_exact_noop"),
                           ("test_messaging_census_D02.py", "test_stop_redelivery_never_duplicates_protection_or_reconsents")):
        proof = Proof(file, function, "", ())
        text.append(f"| {function} | {citation(proof, 'replay')} |")
    text += ["", "Additional scenario witnesses: Telegram private account-link and technician proof tests share the webhook; "
        "Twilio inbound STOP tests cover both platform and tenant mounts. Stripe completion/async success, Razorpay order.paid/payment.captured, "
        "email bounce/complaint, free/priced guest permits and zero/debt shop orders are parameterized separately. "
        "All refusal assertions specify status and code. Discovery tests exercise inheritance, re-exports, nested inputs, header-only keys and URL prefixes.", "",
        "## Exemptions and reasons", "", "Whole-operation exclusions (only these five keys leave the coverage obligation):", "",
        "| Key | Checkable reason |", "| --- | --- |"]
    text += [f"| `{key}` | {reason} |" for key, reason in EXEMPTIONS.items()]
    text += ["", "Aspect exclusions retain their same-request replay obligation:", "", "| Key/aspect | Reason |", "| --- | --- |"]
    text += [f"| `{key}` | {reason} |" for key, reason in ASPECT_EXEMPTIONS.items()]
    text += ["", "## Product defects: strict xfails, product unchanged", "",
        "These are source-confirmed defects, not observed runtime failures. The strict assertions remain; the owning product lane must fix them. "
        "Ten parameter instances across seven defect IDs are strict xfails. Missing fixtures remain ordinary census failures.", "",
        "| Xfail ID | Product location | Defect | Exact requested fix |", "| --- | --- | --- | --- |"]
    for key, (symbol, needle, problem, fix) in DEFECTS.items():
        text.append(f"| {key} | {location(symbol, needle)} | {problem} | {fix} |")
    text += ["", "**Proposed vocabulary for review:** 409 operation_conflict for adapter/badge content collisions follows the existing "
        "event-command vocabulary; shop retains idempotency_key_reused, consent/guest permits retain operation_id_reused. "
        "No product decision or ledger entry was edited.", "", "## CX9 reconciliation: area x C-column", "",
        "**No universal CX9 cell is discharged.** C1 requires all applicable dimensions, and even D02 remains incomplete. "
        "The table credits only named source-level scenarios; it never promotes a whole area from a few examples. "
        "C2/C3/C4/C5/C6/C7 retain their existing obligations; money/audit/chat witnesses are partial D02 evidence only.", "",
        "| Area | CX9 cell | D02 credit from this census | Discharged |", "| --- | --- | --- | --- |"]
    credits = {"devices": "Signed event/usage replay; conflicts held by D02-1/2; other device operations missing.",
        "events": "Credential rotate/revoke and short-link replay; badge conflict held by D02-4; many event commands missing.",
        "membership": "Free/priced passes and two guardian surfaces; conflicts held by D02-5/7; other commands missing.",
        "member_accounts": "Guardian owner signature; saved-detail commands missing.",
        "staff_admin": "Guardian recording and pass desk only; all other applicable commands require reconciliation.",
        "shop": "Zero/debt orders replay once; changed baskets/pickup held by D02-3.",
        "payments": "Signed Stripe/Razorpay settlement redelivery; Connect/hosting callbacks and other keyed commands missing.",
        "payments_ledger": "Settlement plus pass/shop debt preserved on replay; payout commands missing.",
        "notifications": "Bounce, SMS/Meta status and STOP redelivery; native/other provider handlers missing.",
        "email": "Signed generic bounce/complaint replay; native provider webhook missing.",
        "sms": "Platform/tenant status and STOP replay; other producer/worker retries are outside these seeds.",
        "whatsapp": "Platform/tenant Meta status replay; canonical Meta/Twilio installation handlers missing.",
        "telegram": "Callback inertness/account proof; technician redelivery held by D02-6."}
    import re
    areas = re.findall(r"^\| \*\*([a-z_]+)\*\*", audit_path.read_text(encoding="utf-8-sig"), flags=re.M)[:50]
    for area in areas:
        text.append(f"| {area} | G-{area}-C1 (D02 only) | {credits.get(area, 'No complete D02 behavioral reconciliation for this area; retain GAP.')} | No |")
    text += ["", "## Files and limitations", "",
        "Only new *_census_D02.py files in backend/tests/census and this report are written. Product files and other lanes are untouched. "
        "The source AST and all new files were parsed/compiled without executing tests. Runtime validity, exact resolver totals and speed are unverified. "
        "The required program-wide proof remains unfinished: add genuine fixtures/HTTP witnesses for every GAP below, "
        "then fix strict product defects in the owning lane and run the full census. This lane has not discharged the requested universal dimension.", "",
        "| New file under backend/tests/census | Responsibility |", "| --- | --- |"]
    responsibilities = {
        "source": "AST import/serializer/schema/mixin index.", "routes": "Static URL/router discovery plus live resolver join.",
        "registry": "Explicit behavioral witness and exemption ledger.", "effects": "All-product row fingerprints and queued callback comparison.",
        "fixtures": "Module rollback seeds and zero-network assertion.", "report": "Source-only report generation.",
        "test_coverage": "Missing-operation, alias, exemption and dynamic-template drift assertions.",
        "test_discovery": "Nested/inherited serializers, schema metadata and URL expression regressions.",
        "test_adapter": "Signed event/usage replay and strict changed-content defects.",
        "test_shop": "Free/debt order replay, stock/money/outbox preservation and key conflicts.",
        "test_events": "Badge receipts, short links, credential rotate/revoke and conflicts.",
        "test_guardian": "Staff/member guardian signature replay and changed-signature conflict.",
        "test_guest_passes": "Free/priced staff permits, one debt and changed-day conflict.",
        "test_webhooks": "Signed Stripe/Razorpay/bounce and Telegram callback/account/technician redelivery.",
        "test_messaging": "Platform/tenant SMS and Meta status plus STOP redelivery.",
    }
    for path in sorted(HERE.glob("*_census_D02.py")):
        text.append(f"| {path.name} | {responsibilities[path.stem.removesuffix('_census_D02')]} |")
    text += ["",
        "## Code-derived complete candidate appendix", "",
        "CASE means a written behavioral witness, not runtime PASS or complete branch certification. DEFECT means strict xfail. "
        "GAP means missing behavioral coverage, never an exemption. Templates/names here are local declarations; runtime aliases are checked separately.", "",
        "| Owner:method | URL name(s) | Handler source | Status |", "| --- | --- | --- | --- |"]
    for key, mounts in sorted(groups.items()):
        owner, verb = key.rsplit(":", 1)
        module, node = source.handler(owner, verb.lower())
        where = f"backend/{source.paths[module]}:{node.lineno}" if node else "runtime/generated handler"
        status = "EXCLUDED" if key in EXEMPTIONS else PROOFS[key].defect or "CASE" if key in PROOFS else "GAP"
        text.append(f"| `{key}` | {', '.join(sorted({row.name for row in mounts}))} | {where} | {status} |")
    return "\n".join(text) + "\n"


if __name__ == "__main__":
    # Explicit output/audit paths avoid host-specific paths inside the census.
    Path(sys.argv[1]).write_text(render(Path(sys.argv[2])), encoding="utf-8")
