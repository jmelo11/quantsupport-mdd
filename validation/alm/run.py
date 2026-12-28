"""Execute MDD-39 against pinned checkouts, or verify its archived evidence offline."""

import argparse
import csv
import io
import json
import os
import platform
import sys
import tempfile
from contextlib import redirect_stdout
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
from math import isfinite
from pathlib import Path
from runpy import run_path

from benchmarks import (
    convergence_observations, loan_observations, offer_observations,
    reference_cases, reset_observations, study_cases, treasury_observations,
)
from suites import build_wheel, column_mismatches, command, execute_suites, inspect_layers

ROOT = Path(__file__).resolve().parents[2]
STORE = ROOT / "evidence/alm"
ENGINE = ROOT.parent / "quantsupport"
BINDINGS = ROOT.parent / "quantsupport-python"
VERSIONS = {
    "rust": "69fd1c1bc218423b7e976ac27fed22aa4f898dbd",
    "python": "f1ae3cbf6e830c84930fc14a0caa2567f613cc8a",
}
STUDY = BINDINGS / "examples/alm/stochastic_alm.py"
PATH_COUNTS = (4096, 65536)
SEEDS = (73, 101, 211, 307, 401)
CASE_COUNTS = {"A": 8, "B": 14, "C": 6, "D": 8, "E": 10, "F": 10, "G": 8, "H": 6, "I": 7}
TEST_COUNTS = {"R": 46, "X": 5, "P": 66}
HISTORY = {
    "sharing_a_market_grid_does_not_import_another_banks_decisions_or_reports": "Calendar",
    "a_future_swap_reset_cannot_be_supplied_as_a_known_fixing": "Reset",
    "signed_coupons_must_agree_with_the_offer_used_for_projected_earnings": "Offer",
}


def expected_ids(counts):
    return {f"{family}{number:02}" for family, size in counts.items() for number in range(1, size + 1)}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n")


def csv_text(records):
    output = io.StringIO()
    writer = csv.DictWriter(output, records[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    return output.getvalue()


def architecture_cases(directory):
    layers = json.loads((directory / "architecture.json").read_text())
    with (directory / "test-map.csv").open(newline="") as stream:
        tests = list(csv.DictReader(stream))
    assert len({row["test"] for row in tests}) == len(tests) == 117
    assert {row["id"] for row in tests} == expected_ids(TEST_COUNTS)
    for row in tests:
        assert row["suite"] == {"R": "Rust", "P": "Python", "X": "Example"}[row["id"][0]]
        finding = HISTORY.get(row["test"].split("::")[-1])
        assert row["prior"] == ("FAIL" if finding else "NA")
        assert row["finding"] == (finding or "NA")
        key = "python" if row["suite"] == "Python" else "rust"
        repo = "quantsupport-python" if key == "python" else "quantsupport"
        assert row["revision"] == VERSIONS[key] and row["status"] == "PASS"
        url = f"https://github.com/jmelo11/{repo}/blob/{VERSIONS[key]}/{row['path']}#L{row['line']}"
        assert row["url"] == url
    assert {row["finding"] for row in tests if row["prior"] == "FAIL"} == set(HISTORY.values())
    assert len(layers["measure_order"]) == len(layers["data_frame_columns"]) == 19
    assert layers["alm_files"] == 22 and layers["shared_files"] == 196
    yield "H01", 33, "Prohibited framework references in ALM", "files", 0, 0, len(layers["framework_references"])
    yield "H02", 33, "Reverse references in shared Rust modules", "files", 0, 0, len(layers["reverse_references"])
    mismatches = column_mismatches(layers["measure_order"], layers["data_frame_columns"])
    yield "H03", 33, "Inconsistent reporting column assignments", "count", 0, 0, mismatches
    yield "H04", 33, "Implementations in ALM module indexes", "files", 0, 0, len(layers["module_implementations"])
    replayed = {row["id"] for row in tests if row["external_replay"] == "PASS"}
    required = {f"R{number:02}" for number in (*range(17, 32), 44, 45, 46)}
    assert replayed <= required
    yield "H05", 33, "Public consumer replays", "count", 18, 0, len(replayed)
    reports = json.loads((directory / "measurements.json").read_text())["stdout_sha256"]
    yield "H06", 33, "Notebook and script reporting parity", "flag", 1, 0, int(
        reports["script"] == reports["notebook"]
    )


def decision(key, section, test, unit, reference, limit, observed):
    """Use absolute limits at full precision. Report relative error only against nonzero references."""
    difference = observed - reference
    error = abs(difference)
    relative = error / abs(reference) if reference else None
    if not all(isfinite(value) for value in (reference, observed, limit, error, relative or 0)) or limit < 0:
        raise ValueError(f"{key} requires finite inputs and errors and a nonnegative limit")
    return {
        "id": key, "section": section, "test": test, "unit": unit,
        "reference": reference, "observed": observed, "signed_error": difference,
        "absolute_error": error, "relative_error": relative if relative is not None else "NA",
        "limit": limit, "result": "PASS" if error <= limit else "FAIL",
        "source": "validation/alm/" + {
            "A": "benchmarks.py#loan_observations", "B": "benchmarks.py#treasury_observations",
            "C": "benchmarks.py#offer_observations", "F": "benchmarks.py#convergence_observations",
            "H": "run.py#architecture_cases", "I": "benchmarks.py#reset_observations",
        }.get(key[0], "benchmarks.py#study_cases"),
        "procedure": key[0], "prior_result": "NA",
    }


def compare(directory):
    """Retain every coarse comparison and the worst error over all five refined scrambles."""
    raw = json.loads((directory / "measurements.json").read_text())
    fixed = [case for case in reference_cases() if not case[0].startswith("I")]
    assert set(raw["contracts"]) == {case[0] for case in fixed}
    rows = [decision(*case, raw["contracts"][case[0]]) for case in fixed]
    rows.extend(decision(*case) for case in study_cases(directory, raw["convergence"]))
    rows.extend(decision(*case) for case in architecture_cases(directory))
    detail = []
    assert set(raw["reset"]) == {str(count) for count in PATH_COUNTS}
    for case in reference_cases():
        if not case[0].startswith("I"):
            continue
        worst = []
        for count in PATH_COUNTS:
            panel = raw["reset"][str(count)]
            assert set(panel) == {str(seed) for seed in SEEDS}
            results = []
            for seed in SEEDS:
                row = decision(*case, panel[str(seed)][case[0]])
                results.append(row)
                detail.append({"paths": count, "seed": seed, **row})
            worst.append(max(results, key=lambda row: row["absolute_error"]))
        first, refined = worst
        rows.append(dict(refined, prior_result=first["result"]))
    assert len(detail) == 70 and len(rows) == 77
    assert {row["id"] for row in rows} == expected_ids(CASE_COUNTS)
    return rows, detail


def verify(directory):
    metadata = json.loads((directory / "run.json").read_text())
    assert metadata["source"] == VERSIONS
    assert set(metadata["procedure_sha256"]) == {
        path.relative_to(ROOT).as_posix() for path in (ROOT / "validation/alm").glob("*.py")
    }
    assert {path.relative_to(directory).as_posix() for path in directory.rglob("*")
            if path.is_file() and path.name != "run.json"} == set(metadata["evidence_sha256"])
    for base, key in [(directory, "evidence_sha256"), (ROOT, "procedure_sha256")]:
        for name, checksum in metadata[key].items():
            assert digest(base / name) == checksum, name
    rows, detail = compare(directory)
    assert (directory / "precision.csv").read_text() == csv_text(detail)
    for count in PATH_COUNTS:
        misses = [f"{r['id']}/{r['seed']}" for r in detail if r["paths"] == count and r["result"] == "FAIL"]
        print(f"One-reset diagnostics at {count} paths, breaches by test/seed {misses}")
    assert (directory / "inventory.csv").read_text() == csv_text(rows)
    failures = [row["id"] for row in rows if row["result"] == "FAIL"]
    print(f"{len(rows) - len(failures)}/{len(rows)} supplement checks passed. Failures {failures}")
    print("117 named tests, including 18 repeated as external consumers. See test-map.csv.")
    return failures


def execute(directory):
    for key, path in [("rust", ENGINE), ("python", BINDINGS)]:
        assert command(path, "git", "rev-parse", "HEAD").strip() == VERSIONS[key], path
        assert not command(path, "git", "status", "--porcelain", "--untracked-files=no").strip(), path
    for name in ("Cargo.toml", "Cargo.lock"):
        assert VERSIONS["rust"] in (BINDINGS / name).read_text()

    directory.mkdir(exist_ok=True, parents=True)
    (directory / "study").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        work = Path(temporary)
        print("Building the pinned Python extension and running focused suites.", flush=True)
        wheel = build_wheel(BINDINGS, work)
        tests = execute_suites(ENGINE, BINDINGS, VERSIONS, work)
        for row in tests:
            finding = HISTORY.get(row["test"].split("::")[-1])
            row.update(finding=finding or "NA", prior="FAIL" if finding else "NA")
        (directory / "test-map.csv").write_text(csv_text(tests))
        write_json(directory / "architecture.json", inspect_layers(ENGINE, BINDINGS))
        print("Running contract controls, the decision study and path-count refinements.", flush=True)
        contracts = loan_observations() | treasury_observations() | offer_observations()
        os.environ["ALM_OUTPUT_DIR"] = str(work / "study")
        os.environ["MPLBACKEND"] = "Agg"
        capture = io.StringIO()
        with redirect_stdout(capture):
            study = run_path(str(STUDY))
        for output in (work / "study").glob("*.csv"):
            (directory / "study" / output.name).write_bytes(output.read_bytes())
        assert len(list((directory / "study").glob("*.csv"))) == 9
        rendered = "\n".join(line.rstrip() for line in capture.getvalue().splitlines()) + "\n"
        (directory / "study.txt").write_text(rendered)
        notebook = json.loads(STUDY.with_suffix(".ipynb").read_text())
        assert notebook["metadata"]["execution_environment"]["matches_runner"]
        cells = [cell for cell in notebook["cells"] if cell["cell_type"] == "code"]
        assert all(cell["execution_count"] is not None for cell in cells)
        outputs = [out for cell in cells for out in cell["outputs"]]
        assert not any(out["output_type"] == "error" for out in outputs)
        assert any("image/png" in out.get("data", {}) for out in outputs)
        saved = "".join("".join(out["text"]) for out in outputs if out.get("name") == "stdout")
        print("Checking the analytical one-reset distribution at both path counts.", flush=True)
        write_json(directory / "measurements.json", {
            "stdout_sha256": {"script": sha256(capture.getvalue().encode()).hexdigest(),
                              "notebook": sha256(saved.encode()).hexdigest()},
            "contracts": contracts, "convergence": convergence_observations(study),
            "reset": {count: {seed: reset_observations(count, seed) for seed in SEEDS}
                      for count in PATH_COUNTS},
        })
        rows, detail = compare(directory)
        (directory / "inventory.csv").write_text(csv_text(rows))
        (directory / "precision.csv").write_text(csv_text(detail))
        wheel_name = wheel.name
        wheel_digest = digest(wheel)

    inputs = [STUDY, STUDY.with_suffix(".ipynb"), *sorted((STUDY.parent / "data").glob("*.csv"))]
    # Keep the run identity separate from the human-readable MDD edition.
    write_json(directory / "run.json", {
        "utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": VERSIONS, "run_type": "local development", "python": platform.python_version(),
        "platform": platform.system() + " " + platform.machine(),
        "packages": {name: version(name) for name in ("numpy", "pandas", "matplotlib", "maturin")},
        "rustc": command(ENGINE, "rustc", "--version").strip(),
        "cargo": command(ENGINE, "cargo", "--version").strip(),
        "wheel": wheel_name, "wheel_sha256": wheel_digest,
        "study_sha256": {file.relative_to(BINDINGS).as_posix(): digest(file) for file in inputs},
        "procedure_sha256": {path.relative_to(ROOT).as_posix(): digest(path)
                             for path in sorted((ROOT / "validation/alm").glob("*.py"))},
        "evidence_sha256": {path.relative_to(directory).as_posix(): digest(path)
                            for path in sorted(directory.rglob("*")) if path.is_file() and path.name != "run.json"},
    })


def main():
    if not __debug__:
        raise RuntimeError("Run without -O so validation assertions are enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true", help="Check the published register without native code")
    mode.add_argument("--archive", action="store_true", help="Replace the published local execution evidence")
    options = parser.parse_args()
    destination = STORE if options.verify or options.archive else ROOT / "build/alm/replay"
    if not options.verify:
        execute(destination)
    if verify(destination):
        sys.exit(1)


if __name__ == "__main__":
    main()
