"""Mask, pseudonymize and enrich the raw SPS study export (tools/export_sps_study.ps1).

Writes the pipeline input to data_sps/raw/transcripts/sps_study.jsonl and an aggregate
manifest (no transcript content) to data_sps/study/manifest.json.
"""
import argparse
import json
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))
from app.services.sps.study import prepare_study  # noqa: E402

SPS_DIR = ROOT / "data_sps"


def load_salt(path: Path) -> str:
    # One salt per workspace keeps pseudonyms stable across re-runs; it lives with the raw export.
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_hex(32), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=SPS_DIR / "_private" / "study_export.jsonl")
    parser.add_argument("--output", type=Path, default=SPS_DIR / "raw" / "transcripts" / "sps_study.jsonl")
    parser.add_argument("--manifest", type=Path, default=SPS_DIR / "study" / "manifest.json")
    parser.add_argument("--salt-file", type=Path, default=SPS_DIR / "_private" / "pseudonym_salt.txt")
    parser.add_argument("--target", type=int, default=10_000)
    parser.add_argument("--seed", default="ci-study-v1")
    parser.add_argument("--min-turns", type=int, default=6)
    parser.add_argument("--outcome-days", type=int, default=7)
    args = parser.parse_args()

    with args.input.open(encoding="utf-8-sig") as handle:
        raw_rows = [json.loads(line) for line in handle if line.strip()]
    records, manifest = prepare_study(
        raw_rows,
        salt=load_salt(args.salt_file),
        seed=args.seed,
        target=args.target,
        min_turns=args.min_turns,
        outcome_days=args.outcome_days,
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    args.manifest.parent.mkdir(parents=True, exist_ok=True)
    args.manifest.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest, indent=2))
    print(f"Wrote {len(records)} calls to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
