"""Measure claim-checker accuracy against hand-written labels.

    cd backend
    python -m eval.run_eval            # needs GEMINI_API_KEY in backend/.env

Add repositories to eval/claims.labels.json. Decide each "expected" verdict by reading the code
yourself, before running this. Include claims you know are false.
"""

import asyncio
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile

from app.core.constants import is_sensitive_filename
from app.schemas.claims import ClaimReport, ExtractedClaim
from app.services.claim_service import _SKIP_NAMES, _SKIP_SUFFIXES, check_claims
from app.services.file_security import safe_extract_zip
from app.services.github_import import fetch_github_archive

LABELS = Path(__file__).with_name("claims.labels.json")


def load_files(url: str) -> dict[str, str]:
    _repo, archive = asyncio.run(fetch_github_archive(url, 25 * 1024 * 1024))
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        kept = safe_extract_zip(archive.file.read(), root, max_file_count=500).kept_files
        return {
            f.rel_path: (root / f.rel_path).read_text(encoding="utf-8", errors="replace")
            for f in kept
            if not is_sensitive_filename(f.rel_path)
            and Path(f.rel_path).name.lower() not in _SKIP_NAMES
            and not f.rel_path.lower().endswith(_SKIP_SUFFIXES)
        }


def check_entry(entry: dict) -> ClaimReport:
    claims = [ExtractedClaim(claim=c["claim"]) for c in entry["claims"]]
    return check_claims(load_files(entry["repo"]), claims)


def main() -> None:
    results: list[tuple[str, str]] = []
    rejected = cited = 0
    entries = json.loads(LABELS.read_text(encoding="utf-8"))
    with ThreadPoolExecutor(max_workers=3) as pool:
        reports = list(pool.map(check_entry, entries))
    for entry, report in zip(entries, reports):
        print(f"\n{entry['repo']}")
        rejected += report.rejected_citations
        for label, finding in zip(entry["claims"], report.findings):
            cited += len(finding.evidence)
            results.append((label["expected"], finding.verdict))
            mark = "ok   " if label["expected"] == finding.verdict else "WRONG"
            print(f"  {mark} expected {label['expected']:<13} got {finding.verdict:<20} {finding.claim}")

    correct = sum(expected == got for expected, got in results)
    said_verified = [expected for expected, got in results if got == "verified"]
    print(f"\nAccuracy: {correct}/{len(results)} ({correct / len(results):.0%})")
    if said_verified:
        right = Counter(said_verified)["verified"]
        print(f"When it says Verified, it is right: {right}/{len(said_verified)}")
    if cited + rejected:
        print(f"Quotes found in the code: {cited}/{cited + rejected}")


if __name__ == "__main__":
    main()
