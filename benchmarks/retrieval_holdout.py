"""Compare the real retrieval APIs on author-labelled synthetic cases."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

FIXTURE = Path(__file__).resolve().parent / "fixtures/retrieval-holdout.json"
K = 5


def package_digest(source: Path) -> str:
    digest = hashlib.sha256()
    files = sorted(
        (path for path in (source / "statelore").rglob("*") if path.is_file() and "__pycache__" not in path.parts),
        key=lambda path: path.relative_to(source).as_posix(),
    )
    for path in files:
        name = path.relative_to(source).as_posix().encode()
        digest.update(name + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def snapshot(source: Path, target: Path) -> str:
    if not (source / "statelore/__main__.py").is_file():
        raise ValueError(f"Expected a StateLore source directory at {source}")
    before = package_digest(source)
    shutil.copytree(source / "statelore", target / "statelore", ignore=shutil.ignore_patterns("__pycache__"))
    if before != package_digest(target) or before != package_digest(source):
        raise RuntimeError("The StateLore source changed while copying the benchmark snapshot")
    return before


def write_store(data: dict, root: Path) -> dict:
    from statelore.model import Confidence, KnowledgeRecord, RecordKind, RecordStatus
    from statelore.store import MemoryStore

    root.mkdir()
    store = MemoryStore(root / "store", "retrieval-holdout")
    store.init()
    rows = list(enumerate(data["records"]))
    random.Random(data["seed"]).shuffle(rows)  # noqa: S311 - deterministic fixture order
    for index, row in rows:
        status = RecordStatus(row.get("status", "active"))
        timestamp = f"2026-02-01T00:{index:02d}:00Z"
        record = KnowledgeRecord(
            id=row["id"],
            kind=RecordKind(row["kind"]),
            status=status,
            confidence=Confidence.OBSERVED,
            title=row["title"],
            body=row["body"],
            topic=row["id"],
            created_at=timestamp,
            updated_at=timestamp,
            supersedes=row.get("supersedes", []),
        )
        directory = store.archive_records_dir if status == RecordStatus.ARCHIVED else store.records_dir
        (directory / f"{record.id}.md").write_bytes(record.to_markdown().encode())
    return {"records": len(rows)}


def retrieve(data: dict, root: Path) -> dict:
    from statelore import __version__
    from statelore.brief import build_brief
    from statelore.git_info import GitState
    from statelore.store import MemoryStore

    store = MemoryStore(root / "store", "retrieval-holdout")
    git = GitState(available=False, is_repo=False)
    cases = []
    for case in data["cases"]:
        brief = build_brief(store, root, query=case["query"], max_chars=6000, max_records=K, git_state=git)
        if brief.load_errors:
            raise RuntimeError(f"Fixture load errors in {case['id']}: {brief.load_errors}")
        search = store.search_records(query=case["query"], limit=K)
        cases.append(
            {
                "id": case["id"],
                "brief": [record.id for record in brief.active_records],
                "search": [record.id for record, _ in search],
            }
        )
    return {"version": __version__, "cases": cases}


def worker(role: str, source: Path, fixture: Path, root: Path) -> None:
    import statelore

    if Path(statelore.__file__).resolve().parent != (source / "statelore").resolve():
        raise RuntimeError("The worker imported a package outside its pinned source snapshot")
    handler = write_store if role == "_write" else retrieve
    print(json.dumps(handler(json.loads(fixture.read_text(encoding="utf-8")), root)))


def run_worker(role: str, source: Path, fixture: Path, root: Path) -> dict:
    env = {key: value for key, value in os.environ.items() if not key.startswith(("PYTHON", "STATELORE_"))}
    env.update(PYTHONPATH=str(source), PYTHONUTF8="1", STATELORE_HOME=str(root / "isolated-statelore-home"))
    result = subprocess.run(
        [sys.executable, "-B", str(Path(__file__).resolve()), role, str(source), str(fixture), str(root)],
        cwd=root.parent,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    if result.returncode or result.stderr:
        raise RuntimeError(f"{role} failed ({result.returncode}): {result.stderr}")
    return json.loads(result.stdout)


def score(cases: list[dict], rows: list[dict], surface: str, ineligible: set[str]) -> dict:
    positives = []
    abstained = []
    for case, row in zip(cases, rows, strict=True):
        expected = set(case["relevant"])
        ranked = row[surface]
        if row["id"] != case["id"] or len(ranked) > K or len(ranked) != len(set(ranked)):
            raise ValueError("Unexpected retrieval case id, result count, or duplicate record")
        forbidden = sorted(ineligible.intersection(ranked))
        if expected:
            recall = len(expected.intersection(ranked)) / len(expected)
            first = next((rank for rank, record_id in enumerate(ranked, start=1) if record_id in expected), None)
            positives.append((recall, 1 / first if first else 0))
        else:
            abstained.append(not ranked)
        row[f"{surface}_ineligible"] = forbidden
    return {
        "positive_queries": len(positives),
        "recall_at_5": statistics.mean(recall for recall, _ in positives),
        "mrr_at_5": statistics.mean(rr for _, rr in positives),
        "no_match_queries": len(abstained),
        "correct_abstentions": sum(abstained),
        "abstention_rate": statistics.mean(abstained),
        "queries_with_ineligible_hits": sum(bool(row[f"{surface}_ineligible"]) for row in rows),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-src", type=Path, required=True, help="Pinned StateLore 0.2.0 archive's src directory")
    parser.add_argument("--candidate-src", type=Path, required=True, help="Candidate src directory to snapshot")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    fixture_bytes = FIXTURE.read_bytes()
    data = json.loads(fixture_bytes)
    record_ids = {row["id"] for row in data["records"]}
    ineligible = {row["id"] for row in data["records"] if row.get("status", "active") != "active"}
    ineligible.update(record_id for row in data["records"] for record_id in row.get("supersedes", []))
    case_ids = {case["id"] for case in data["cases"]}
    if len(record_ids) != len(data["records"]) or len(case_ids) != len(data["cases"]):
        raise ValueError("Duplicate fixture record or case IDs")
    if any(set(case["relevant"]) - (record_ids - ineligible) for case in data["cases"]):
        raise ValueError("Relevance labels must refer to eligible fixture records")

    output = {
        "fixture_sha256": hashlib.sha256(fixture_bytes).hexdigest(),
        "seed": data["seed"],
        "label_origin": data["label_origin"],
        "records": len(record_ids),
        "case_count": len(case_ids),
        "k": K,
        "runs": {},
    }
    with tempfile.TemporaryDirectory(prefix="statelore-holdout-") as directory:
        root = Path(directory)
        frozen = root / "fixture.json"
        frozen.write_bytes(fixture_bytes)
        baseline, candidate = root / "baseline-src", root / "candidate-src"
        baseline_digest = snapshot(args.baseline_src.resolve(), baseline)
        candidate_digest = snapshot(args.candidate_src.resolve(), candidate)
        corpus = root / "corpus"
        written = run_worker("_write", baseline, frozen, corpus)
        if written["records"] != len(record_ids):
            raise RuntimeError("Unexpected materialized fixture size")
        for name, source, digest in (("baseline", baseline, baseline_digest), ("candidate", candidate, candidate_digest)):
            run_root = root / name
            shutil.copytree(corpus, run_root)
            results = run_worker("_retrieve", source, frozen, run_root)
            output["runs"][name] = {
                "source_package_sha256": digest,
                **results,
                "metrics": {surface: score(data["cases"], results["cases"], surface, ineligible) for surface in ("brief", "search")},
            }
    args.out.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    for name, result in output["runs"].items():
        print(f"{name} {result['version']} {json.dumps(result['metrics'])}")


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] in {"_write", "_retrieve"}:
        worker(sys.argv[1], *(Path(value) for value in sys.argv[2:]))
    else:
        main()
