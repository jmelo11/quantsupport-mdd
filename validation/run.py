"""Rebuild both interfaces, measure every model and preserve failed observations."""

import csv
import inspect
import json
import os
import platform
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from hashlib import sha256
from importlib import import_module
from importlib.metadata import version
from math import isfinite
from pathlib import Path
from zipfile import ZipFile

import regressions

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUTPUT = ROOT / "evidence"
ENGINE = ROOT.parent / "quantsupport"
BINDING = ROOT.parent / "quantsupport-python"
ENGINE_SHA = "cf113f7fb3a077482f9bd4e3616cb0431cce926f"
BINDING_SHA = "4c3f0dfbd60634fb48c2dd19f7bb82d88a17aac0"
MODULES = ("rates", "bonds", "markets", "adjustments", "curves")


def command(*args, cwd=ROOT):
    return subprocess.check_output(args, cwd=cwd, text=True).strip()


def require_revision(folder, target):
    if command("git", "rev-parse", "HEAD", cwd=folder) != target or command(
        "git", "status", "--porcelain", "--untracked-files=no", cwd=folder
    ):
        raise RuntimeError(f"Expected clean checkout {target} in {folder}")


def hashes():
    paths = [
        *HERE.glob("*.py"),
        *HERE.glob("reasonableness/*.py"),
        HERE / "reasonableness/cases.json",
        OUTPUT / "reasonableness.csv",
        HERE / "classification.json",
        HERE / "baseline.csv",
        HERE / "requirements.txt",
        *HERE.glob("native/src/*.rs"),
        HERE / "native/Cargo.toml",
        HERE / "native/Cargo.lock",
        OUTPUT / "native.tsv",
    ]
    return {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in sorted(paths)}


def build_interfaces(destination):
    require_revision(ENGINE, ENGINE_SHA)
    require_revision(BINDING, BINDING_SHA)
    if ENGINE_SHA not in (BINDING / "Cargo.toml").read_text():
        raise ValueError("The binding must point to the documented engine.")
    command(
        "maturin",
        "build",
        "--locked",
        "--interpreter",
        sys.executable,
        "--out",
        destination,
        cwd=BINDING,
    )
    (wheel,) = destination.glob("*.whl")
    with ZipFile(wheel) as package:
        package.extractall(destination)
    sys.path.insert(0, str(destination))
    import quantsupport

    if not Path(quantsupport.__file__).is_relative_to(destination):
        raise RuntimeError("The loaded module does not match the wheel built for this test")
    data = command(
        "cargo",
        "run",
        "--locked",
        "--manifest-path",
        HERE / "native/Cargo.toml",
        "--target-dir",
        ROOT / "build/native",
    )
    output = OUTPUT / "native.tsv"
    output.write_text(data + "\n")
    os.environ["MDD_NATIVE"] = str(output)
    return wheel.name


def measure(label, unit, expected, actual, tolerance):
    expected, actual, tolerance = map(float, (expected, actual, tolerance))
    if (
        not label
        or not unit
        or tolerance < 0
        or not all(map(isfinite, (expected, actual, tolerance)))
    ):
        raise ValueError(f"Invalid observation for {label}")
    error = actual - expected
    if not isfinite(error):
        raise ValueError(f"Error overflow for {label}")
    return {
        "test": label,
        "unit": unit,
        "reference": expected,
        "observed": actual,
        "signed_error": error,
        "absolute_error": abs(error),
        "limit": tolerance,
        "result": "PASS" if abs(error) <= tolerance else "FAIL",
    }


class Register:
    def __init__(self):
        self.by_model = {}
        self.classification = json.loads((HERE / "classification.json").read_text())

    def add(self, key, title, setup, interpretation, rows):
        groups = self.by_model.setdefault(key, [])
        if any(group["title"] == title for group in groups) or not rows:
            raise ValueError(f"Duplicate or empty group for {key}")
        caller = inspect.currentframe().f_back
        path = Path(caller.f_code.co_filename).relative_to(ROOT)
        group_id = key + "-" + chr(65 + len(groups))
        tests = [dict(id=f"{group_id}{n}", **measure(*row)) for n, row in enumerate(rows, 1)]
        for test in tests:
            label, family = self.classification.pop(test["id"])
            if label != test["test"]:
                raise ValueError(f"Classification needs review for {test['id']}")
            test["category"] = family
        if len({t["test"] for t in tests}) != len(tests):
            raise ValueError(f"Duplicate test for {key}")
        groups.append(
            {
                "id": group_id,
                "title": title,
                "setup": setup,
                "interpretation": interpretation,
                "source": f"{path}#{caller.f_code.co_name}",
                "rows": tests,
            }
        )

    def export(self, environment):
        if self.classification:
            raise ValueError(f"Missing test IDs: {sorted(self.classification)}")
        models = {
            r["id"]: r
            for path in (ROOT / "src").glob("*.json")
            for r in json.loads(path.read_text())
        }
        if set(self.by_model) != set(models):
            raise ValueError(f"Inventory mismatch: {set(models) ^ set(self.by_model)}")
        rows = []
        for key in sorted(models):
            model = models[key]
            groups = self.by_model[key]
            if len(groups) != 2 or sum(len(g["rows"]) for g in groups) < 5:
                raise ValueError(f"Insufficient evidence for {key}")
            for group in groups:
                for test in group["rows"]:
                    rows.append(
                        dict(
                            document=("CS-" if key == "23" else "MDD-") + key,
                            product=model["title"],
                            method=model["engine"],
                            group=group["title"],
                            run_date=environment["date"],
                            engine=ENGINE_SHA[:10],
                            bindings=BINDING_SHA[:10],
                            **test,
                            design=group["setup"],
                            interpretation=group["interpretation"],
                            source=group["source"],
                        )
                    )
        data = {"run": environment, "models": dict(sorted(self.by_model.items()))}
        (OUTPUT / "validation.json").write_text(
            json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
        )
        with (OUTPUT / "validation.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0].keys(), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        exceptions = [t for t in rows if t["result"] == "FAIL"]
        print(
            f"{len(models)} documents, {len(rows)} comparisons, {len(rows) - len(exceptions)} pass, {len(exceptions)} fail"
        )
        for t in exceptions:
            print(
                t["id"],
                t["test"],
                t["reference"],
                t["observed"],
                t["unit"],
                "absolute limit",
                t["limit"],
            )
        return 3 if exceptions else 0


def main():
    register = Register()
    with tempfile.TemporaryDirectory() as work:
        wheel = build_interfaces(Path(work))
        for module in MODULES:
            import_module(module).run(register.add)
        regression_code = regressions.run(OUTPUT, register.by_model)
        report_code = register.export(
            {
                "date": datetime.now(UTC).date().isoformat(),
                "engine": ENGINE_SHA,
                "bindings": BINDING_SHA,
                "wheel": wheel,
                "python": platform.python_version(),
                "platform": platform.system() + " " + platform.machine(),
                "numpy": version("numpy"),
                "pandas": version("pandas"),
                "rust": command("rustc", "--version"),
                "maturin": command("maturin", "--version"),
                "files": hashes(),
            }
        )
        return regression_code or report_code


if __name__ == "__main__":
    sys.exit(main())
