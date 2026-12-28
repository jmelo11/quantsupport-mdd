"""Focused execution and dependency checks for the two pinned source trees."""

import ast
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path


TEST_COUNTS = {"R": 84, "P": 81, "Y": 6}
PUBLIC_MODULES = {"alm/portfolio": 23, "alm/simulation": 5, "simulations/marketmodel": 3}


def command(folder, *arguments):
    process = subprocess.run(arguments, cwd=folder, text=True, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, check=False)
    if process.returncode:
        raise RuntimeError(f"{arguments} failed\n{process.stdout[-3000:]}")
    return process.stdout


def build_wheel(bindings, destination):
    """Use a fresh import directory. An installed wheel can have the same version number."""
    command(bindings, "maturin", "build", "--locked", "--release", "-i", sys.executable,
            "--out", str(destination))
    wheel, = destination.glob("*.whl")
    package = destination / "site"
    with zipfile.ZipFile(wheel) as archive:
        archive.extractall(package)
    os.environ["PYTHONPATH"] = str(package)
    sys.path[:0] = [str(package), str(bindings / "tests")]
    import quantsupport
    assert Path(quantsupport.__file__).resolve().is_relative_to(package.resolve())
    return wheel


def source_location(repository, folder, name, python=False):
    """Use the declared function rather than line numbers from an unrelated release."""
    if python:
        module, _, function = name.split(".")
        file = repository / folder / f"{module}.py"
        tree = ast.parse(file.read_text())
        line, = [node.lineno for node in ast.walk(tree)
                 if isinstance(node, ast.FunctionDef) and node.name == function]
        return file.relative_to(repository).as_posix(), line
    function = name.split("::")[-1]
    matches = [
        (source.relative_to(repository).as_posix(), number)
        for source in (repository / folder).rglob("*.rs")
        for number, line in enumerate(source.read_text().splitlines(), 1)
        if re.search(r"\bfn\s+" + re.escape(function) + r"\s*\(", line)
    ]
    match, = matches
    return match


def passed_tests(output, expected):
    names = re.findall(r"^test (\S+) \.\.\. ok$", output, re.M)
    assert len(set(names)) == len(names) == expected, output[-1500:]
    assert not re.search(r" [1-9]\d* (failed|ignored|measured)", output)
    return sorted(names)


def public_consumer(engine, work, destination):
    """Compile the real policy and market test bodies as downstream crates.

    Only paths referring to the original crate are qualified differently.
    Use Cargo's reported artifacts, independent of the target directory layout.
    """
    artifacts = command(engine, "cargo", "build", "--locked", "-p", "quantsupport",
                        "--lib", "--message-format=json")
    libraries = []
    for line in artifacts.splitlines():
        if line.startswith("{"):
            event = json.loads(line)
            if event["reason"] == "compiler-artifact":
                libraries.extend(Path(name) for name in event["filenames"])
    library, = [path for path in libraries if path.name == "libquantsupport.rlib"]
    search = sorted({f"-Ldependency={path.parent}" for path in libraries})
    names = []
    for module, count in PUBLIC_MODULES.items():
        source = (engine / f"src/{module}.rs").read_text()
        marker = "#[cfg(test)]\nmod tests"
        assert source.count(marker) == 1
        body = source[source.index(marker):].replace("crate::", "quantsupport::")
        body = body.replace("super::PortfolioRules", "quantsupport::prelude::PortfolioRules")
        standalone = work / (module.split("/")[-1] + ".rs")
        standalone.write_text(body)
        binary = standalone.with_suffix("")
        command(work, "rustc", "--edition=2021", "--test", str(standalone), "--extern",
                f"quantsupport={library}", *search, "-o", str(binary))
        tests = passed_tests(command(work, str(binary)), count)
        names.extend(module.replace("/", "::") + "::" + name for name in tests)
    diagnostic = Path(__file__).with_name("registration_order.rs").resolve()
    binary = work / "registration_order"
    command(work, "rustc", "--edition=2021", str(diagnostic), "--extern",
            f"quantsupport={library}", *search, "-o", str(binary))
    (destination / "registration-order.csv").write_text(command(work, str(binary)))
    return sorted(names)


def execute_suites(engine, bindings, versions, work, destination):
    """Reject missing, duplicate, skipped and failed tests in the pinned inventories."""
    native = command(engine, "cargo", "test", "--locked", "-p", "quantsupport", "--lib",
                     "--", "alm::", "pricers::ftp::pricing::tests::", "simulations::marketmodel::tests::",
                     "simulations::projectionschedule::tests::", "simulations::ratemarket::tests::",
                     "simulations::scenariomarket::tests::", "math::compensatedsum::tests::")
    adapter = command(bindings, "cargo", "test", "--locked", "--lib", "--", "alm::")
    annual = command(engine, "cargo", "run", "--release", "--locked", "--quiet", "-p", "alm")
    (destination / "rust-study.txt").write_text(annual)
    python = command(bindings, sys.executable, "-m", "unittest", "discover", "-s", "tests",
                     "-p", "test_alm*.py", "-v")
    # Unittest emits the first docstring line between the qualified name and status.
    py_names = sorted(re.findall(r"^test_\w+ \((test_alm\S+)\)(?:\n[^\n]*)? \.\.\. ok$", python, re.M))
    assert len(set(py_names)) == len(py_names) == TEST_COUNTS["P"], python[-1000:]
    assert f"Ran {TEST_COUNTS['P']} tests" in python and "\nOK\n" in python, python[-1000:]
    matched = public_consumer(engine, work, destination)
    core_names = passed_tests(native, TEST_COUNTS["R"])
    assert set(matched).issubset(core_names)
    table = []
    for prefix, suite, names, folder, repo in [
        ("R", "Rust", core_names, "src", engine),
        ("P", "Python", py_names, "tests", bindings),
        ("Y", "Binding", passed_tests(adapter, TEST_COUNTS["Y"]), "src/alm", bindings),
    ]:
        revision = versions["python" if repo == bindings else "rust"]
        for number, name in enumerate(names, 1):
            area = folder
            if prefix == "R":
                area += "/" + name.split("::", 1)[0]
            file, line = source_location(repo, area, name, prefix == "P")
            table.append({
                "id": f"{prefix}{number:02}", "suite": suite, "test": name, "status": "PASS",
                "external_replay": "PASS" if name in matched else "NA",
                "path": file, "line": line, "revision": revision,
                "url": f"https://github.com/jmelo11/{repo.name}/blob/{revision}/{file}#L{line}",
            })
    return table


def production_prefix(path):
    """Screen imports and references preceding the test module, excluding line comments."""
    prefix = path.read_text().split("#[cfg(test)]")[0]
    return re.sub(r"//[^\n]*", "", prefix)


def column_mismatches(measures, columns):
    """Match both the Rust ordering and each exported snake_case data frame name."""
    expected = [[re.sub(r"(?<!^)(?=[A-Z])", "_", measure).lower(), measure] for measure in measures]
    return sum(left != list(right) for left, right in zip(expected, columns, strict=True))


def inspect_layers(engine, bindings):
    """Pair dependency scans with the column names from the installed extension."""
    from alm_fixtures import lending_plan, market

    core = engine / "src"
    alm = {file.relative_to(engine).as_posix(): production_prefix(file)
           for file in sorted((core / "alm").rglob("*.rs"))}
    shared = {
        file.relative_to(engine).as_posix(): production_prefix(file)
        for folder in ("core", "instruments", "math", "models", "pricers", "simulations")
        for file in sorted((core / folder).rglob("*.rs"))
    }
    blocked = re.compile(
        r"\b(?:pyo3|pandas|sqlx|diesel|rusqlite|postgres|tokio|reqwest|axum|egui|PyObject|PyResult|Python)\b"
        r"|std::(?:fs|net|process)::"
    )
    backwards = re.compile(r"\balm\s*(?:::|;|,|\})|\b(?:ALMSimulation|PortfolioRules|EarningsCube|ALMMeasure)\b")
    imports = sorted({root for text in alm.values() for root in re.findall(r"^\s*use (\w+)::", text, re.M)})
    native = alm["src/alm/reporting/earningscube.rs"].split("monetary_measures! {")[1].split("}")[0]
    declaration = re.findall(r'^\s*(\w+)\s*=>\s*"(\w+)",', native, re.M)
    measures = [variant for variant, _ in declaration]
    adapter = production_prefix(bindings / "src/alm/reporting/earningscube.rs")
    assert "ALMMeasure::COLUMNS" in adapter
    with market():
        exported = list(lending_plan().simulate(paths=1).earnings.to_frame().columns)
    assert exported[:3] == ["scenario", "date", "portfolio"]
    assert exported[-2:] == ["nii", "after_liquidity_and_hedges"]
    native_names = {name: variant for variant, name in declaration}
    columns = [[name, native_names.get(name, "MISSING")] for name in exported[3:-2]]
    assert len(measures) == len(native_names) == len(columns) == 21
    pricing = {file.relative_to(bindings).as_posix(): production_prefix(file)
               for file in sorted((bindings / "src/pricing").rglob("*.rs"))}
    adapter_backwards = re.compile(r"\balm\s*(?:::|;|,|\})|\bPortfolioInputs\b")
    return {
        "alm_files": len(alm), "shared_files": len(shared), "import_roots": imports,
        "framework_references": [file for file, text in alm.items() if blocked.search(text)],
        "reverse_references": [file for file, text in shared.items() if backwards.search(text)],
        "pricing_files": len(pricing),
        "pricing_to_alm": [file for file, text in pricing.items() if adapter_backwards.search(text)],
        "measure_order": measures, "data_frame_columns": columns,
        "module_implementations": [
            file for file, text in alm.items() if file.endswith("mod.rs") and re.search(r"\b(?:impl|fn)\b", text)
        ],
    }
