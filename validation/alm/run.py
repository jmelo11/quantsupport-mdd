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
    language_cases, market_cases, registration_cases, reporting_cases,
)
from suites import (
    PUBLIC_MODULES, TEST_COUNTS, build_wheel, column_mismatches, command, execute_suites, inspect_layers,
)

ROOT = Path(__file__).resolve().parents[2]
STORE = ROOT / "evidence/alm"
ENGINE = ROOT.parent / "quantsupport"
BINDINGS = ROOT.parent / "quantsupport-python"
VERSIONS = {
    "rust": "e19eb6cf2bfe537d796dd4c91cbb4505e39ffc93",
    "python": "f628dab25bb511d0f960f7a7495feb8398444835",
}
STUDY = BINDINGS / "examples/alm/stochastic_alm.py"
PATH_COUNTS = (4096, 65536)
SEEDS = (73, 101, 211, 307, 401)
CASE_COUNTS = {
    "A": 8, "B": 14, "C": 6, "D": 17, "E": 10, "F": 10, "G": 10, "H": 11,
    "I": 7, "J": 4, "K": 24, "L": 13, "M": 45,
}
PROCEDURES = sorted(path for path in (ROOT / "validation/alm").iterdir()
                    if path.suffix in {".py", ".rs", ".txt"})
HISTORY = {
    "trading_on_another_desk_cannot_reopen_an_opening_savings_campaign": "Desk calendar",
    "sharing_a_market_grid_does_not_import_another_banks_decisions_or_reports": "Calendar",
    "a_future_swap_reset_cannot_be_supplied_as_a_known_fixing": "Reset",
    "signed_coupons_must_agree_with_the_offer_used_for_projected_earnings": "Offer",
    "offsetting_portfolios_preserve_one_cent_in_either_registration_order": "Dated cancellation",
    "test_offsetting_wholesale_balance_does_not_create_rounding_trades": "Wholesale cancellation",
}


def prior_failure(row):
    """Match the unqualified test names in Rust and Python execution records."""
    return HISTORY.get(row["test"].split("::")[-1].split(".")[-1])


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
    assert len({row["test"] for row in tests}) == len(tests) == sum(TEST_COUNTS.values())
    assert {row["id"] for row in tests} == expected_ids(TEST_COUNTS)
    for row in tests:
        assert row["suite"] == {"R": "Rust", "P": "Python", "Y": "Binding"}[row["id"][0]]
        finding = prior_failure(row)
        assert row["prior"] == ("FAIL" if finding else "NA")
        assert row["finding"] == (finding or "NA")
        key = "python" if row["suite"] in {"Python", "Binding"} else "rust"
        repo = "quantsupport-python" if key == "python" else "quantsupport"
        assert row["revision"] == VERSIONS[key] and row["status"] == "PASS"
        url = f"https://github.com/jmelo11/{repo}/blob/{VERSIONS[key]}/{row['path']}#L{row['line']}"
        assert row["url"] == url
    assert {row["finding"] for row in tests if row["prior"] == "FAIL"} == set(HISTORY.values())
    assert len(layers["measure_order"]) == len(layers["data_frame_columns"]) == 21
    assert layers["alm_files"] == 22 and layers["shared_files"] == 197 and layers["pricing_files"] == 9
    yield "H01", 33, "Prohibited framework references in ALM", "files", 0, 0, len(layers["framework_references"])
    yield "H02", 33, "Reverse references in shared Rust modules", "files", 0, 0, len(layers["reverse_references"])
    mismatches = column_mismatches(layers["measure_order"], layers["data_frame_columns"])
    yield "H03", 33, "Inconsistent reporting column assignments", "count", 0, 0, mismatches
    yield "H04", 33, "Implementations in ALM module indexes", "files", 0, 0, len(layers["module_implementations"])
    replayed = {row["id"] for row in tests if row["external_replay"] == "PASS"}
    prefixes = tuple(module.replace("/", "::") + "::tests::" for module in PUBLIC_MODULES)
    required = {row["id"] for row in tests if row["test"].startswith(prefixes)}
    assert replayed <= required and len(required) == sum(PUBLIC_MODULES.values())
    yield "H05", 33, "Public consumer replays", "count", len(required), 0, len(replayed)
    measurements = json.loads((directory / "measurements.json").read_text())
    reports = measurements["stdout_sha256"]
    yield "H06", 33, "Notebook and script reporting parity", "flag", 1, 0, int(
        reports["script"] == reports["notebook"]
    )
    yield "H07", 33, "Binding pricing imports of ALM", "files", 0, 0, len(layers["pricing_to_alm"])
    sources = measurements["study_source_sha256"]
    yield "H08", 33, "Script and notebook source parity", "flag", 1, 0, int(
        sources["script"] == sources["notebook"]
    )
    assert layers["checked_files"] == 36
    yield "H09", 33, "Parent, prelude, renamed or glob imports", "files", 0, 0, len(layers["ambiguous_imports"])
    yield "H10", 33, "Exposed named struct fields", "files", 0, 0, len(layers["exposed_fields"])
    yield "H11", 33, "Restricted visibility in ALM", "files", 0, 0, len(layers["restricted_visibility"])


def study_sources(script, cells):
    """Hash the paired Python and Markdown cells, omitting only the Colab bootstrap."""
    script_cells = []
    for block in script.split("# %%")[1:]:
        marker, text = block.split("\n", 1)
        if marker.strip() == "[markdown]":
            body = "\n".join(line.removeprefix("#").removeprefix(" ") for line in text.strip().splitlines())
            script_cells.append(("markdown", body.strip()))
        else:
            assert not marker.strip()
            script_cells.append(("code", text.strip()))
    assert len([cell for cell in cells if cell["id"] == "colab-setup"]) == 1
    notebook_cells = [(cell["cell_type"], "".join(cell["source"]).strip())
                      for cell in cells if cell["id"] != "colab-setup"]
    assert script_cells and notebook_cells
    return {name: sha256(json.dumps(source).encode()).hexdigest()
            for name, source in [("script", script_cells), ("notebook", notebook_cells)]}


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
            "J": "benchmarks.py#registration_cases", "K": "benchmarks.py#reporting_cases",
            "L": "benchmarks.py#language_cases", "M": "benchmarks.py#market_cases",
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
    earlier = {case[0]: decision(*case)["result"]
               for case in registration_cases(directory, "registration-prior.csv")}
    for case in registration_cases(directory, "registration-order.csv"):
        rows.append(dict(decision(*case), prior_result=earlier[case[0]]))
    rows.extend(decision(*case) for case in reporting_cases(directory))
    rows.extend(decision(*case) for case in language_cases(directory))
    rows.extend(decision(*case) for case in market_cases(directory))
    assert len(detail) == 70 and len(rows) == sum(CASE_COUNTS.values())
    assert {row["id"] for row in rows} == expected_ids(CASE_COUNTS)
    return rows, detail


def verify(directory):
    metadata = json.loads((directory / "run.json").read_text())
    assert metadata["source"] == VERSIONS
    assert set(metadata["procedure_sha256"]) == {
        path.relative_to(ROOT).as_posix() for path in PROCEDURES
    }
    assert {path.relative_to(directory).as_posix() for path in directory.rglob("*")
            if path.is_file() and path.name != "run.json"} == set(metadata["evidence_sha256"])
    for base, key in [(directory, "evidence_sha256"), (ROOT, "procedure_sha256")]:
        for name, checksum in metadata[key].items():
            assert digest(base / name) == checksum, name
    for name in ("market.json", "mortgages.json"):
        key = f"examples/alm/data/{name}"
        assert metadata["study_sha256"][key] == metadata["rust_example_sha256"][key]
    assert digest(directory / "study/market.json") == metadata["study_sha256"]["examples/alm/data/market.json"]
    rows, detail = compare(directory)
    assert (directory / "precision.csv").read_text() == csv_text(detail)
    for count in PATH_COUNTS:
        misses = [f"{r['id']}/{r['seed']}" for r in detail if r["paths"] == count and r["result"] == "FAIL"]
        print(f"One-reset diagnostics at {count} paths, breaches by test/seed {misses}")
    assert (directory / "inventory.csv").read_text() == csv_text(rows)
    failures = [row["id"] for row in rows if row["result"] == "FAIL"]
    print(f"{len(rows) - len(failures)}/{len(rows)} supplement checks passed. Failures {failures}")
    print(f"{sum(TEST_COUNTS.values())} named tests, including {sum(PUBLIC_MODULES.values())} "
          "repeated as external consumers. See test-map.csv.")
    return failures


def execute(directory):
    for key, path in [("rust", ENGINE), ("python", BINDINGS)]:
        assert command(path, "git", "rev-parse", "HEAD").strip() == VERSIONS[key], path
        assert not command(path, "git", "status", "--porcelain", "--untracked-files=no").strip(), path
    for name in ("Cargo.toml", "Cargo.lock"):
        assert VERSIONS["rust"] in (BINDINGS / name).read_text()

    directory.mkdir(exist_ok=True, parents=True)
    (directory / "study").mkdir(exist_ok=True)
    # These are retained observations about past revisions. A replay cannot
    # infer their outcome or past workflow visibility from current sources.
    if directory != STORE:
        for record in (
            "registration-prior.csv", "market-prior.txt", "publication-prior.txt",
            "decisions-prior.txt", "regressions.txt", "github-actions.json",
        ):
            (directory / record).write_bytes((STORE / record).read_bytes())
    with tempfile.TemporaryDirectory() as temporary:
        work = Path(temporary)
        print("Building the pinned Python extension and running focused suites.", flush=True)
        wheel = build_wheel(BINDINGS, work)
        tests = execute_suites(ENGINE, BINDINGS, VERSIONS, work, directory)
        for row in tests:
            finding = prior_failure(row)
            row.update(finding=finding or "NA", prior="FAIL" if finding else "NA")
        (directory / "test-map.csv").write_text(csv_text(tests))
        write_json(directory / "architecture.json", inspect_layers(ENGINE, BINDINGS))
        print("Running contract controls, the decision study and path-count refinements.", flush=True)
        from market_review import market_observations
        write_json(directory / "market-review.json", market_observations())
        contracts = loan_observations() | treasury_observations() | offer_observations()
        os.environ["MPLBACKEND"] = "Agg"
        # Numerical dependencies and the extension are needed only for a live run.
        from experiments import collect_evidence
        import matplotlib.pyplot as plt

        capture = io.StringIO()
        with redirect_stdout(capture):
            study = run_path(str(STUDY))
        assert len(plt.get_fignums()) == 6
        plt.close("all")
        rendered = "\n".join(line.rstrip() for line in capture.getvalue().splitlines()) + "\n"
        (directory / "study.txt").write_text(rendered)
        notebook = json.loads(STUDY.with_suffix(".ipynb").read_text())
        assert notebook["metadata"]["execution_environment"]["matches_runner"]
        cells = [cell for cell in notebook["cells"] if cell["cell_type"] == "code"]
        assert [cell["execution_count"] for cell in cells] == list(range(1, len(cells) + 1))
        outputs = [out for cell in cells for out in cell["outputs"]]
        assert not any(out["output_type"] == "error" for out in outputs)
        assert sum("image/png" in out.get("data", {}) for out in outputs) == 6
        saved = "".join("".join(out["text"]) for out in outputs if out.get("name") == "stdout")
        additional = collect_evidence(study, directory / "study")
        assert len(list((directory / "study").glob("*.csv"))) == 16
        (directory / "study/market.json").write_bytes((STUDY.parent / "data/market.json").read_bytes())
        print("Checking the analytical one-reset distribution at both path counts.", flush=True)
        write_json(directory / "measurements.json", {
            "stdout_sha256": {"script": sha256(capture.getvalue().encode()).hexdigest(),
                              "notebook": sha256(saved.encode()).hexdigest()},
            "study_source_sha256": study_sources(STUDY.read_text(), notebook["cells"]),
            "contracts": contracts, "convergence": convergence_observations(additional),
            "reset": {count: {seed: reset_observations(count, seed) for seed in SEEDS}
                      for count in PATH_COUNTS},
        })
        rows, detail = compare(directory)
        (directory / "inventory.csv").write_text(csv_text(rows))
        (directory / "precision.csv").write_text(csv_text(detail))
        wheel_name = wheel.name
        wheel_digest = digest(wheel)

    inputs = [STUDY, STUDY.with_suffix(".ipynb"), *sorted((STUDY.parent / "data").glob("*.json"))]
    native = ENGINE / "examples/alm"
    rust_inputs = [native / "src/main.rs", *sorted((native / "data").glob("*.json"))]
    for name in ("market.json", "mortgages.json"):
        assert digest(native / "data" / name) == digest(STUDY.parent / "data" / name)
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
        "rust_example_sha256": {file.relative_to(ENGINE).as_posix(): digest(file) for file in rust_inputs},
        "prior_registration_revision": "69fd1c1bc218423b7e976ac27fed22aa4f898dbd",
        "procedure_sha256": {path.relative_to(ROOT).as_posix(): digest(path)
                             for path in PROCEDURES},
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
