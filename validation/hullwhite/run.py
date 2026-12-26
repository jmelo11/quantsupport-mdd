"""Reproduce the MDD-26 supplement or verify its archived measurements without Rust."""

import argparse
import csv
import io
import json
import platform
import subprocess
from datetime import UTC, datetime
from hashlib import sha256
from math import exp, expm1, fsum, isfinite, pi, sqrt
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STORE = ROOT / "evidence/hullwhite"
ENGINE = ROOT.parent / "quantsupport"
SHA = "cf113f7fb3a077482f9bd4e3616cb0431cce926f"
INPUTS = [
    "validation/hullwhite/run.py",
    "validation/native/examples/hullwhite.rs",
    "validation/native/Cargo.toml",
    "validation/native/Cargo.lock",
    "validation/hullwhite/external.csv",
    "evidence/hullwhite/github-actions.json",
    "evidence/native.tsv",
    "evidence/validation.csv",
    "validation/baseline.csv",
]
NOTIONAL = 1_000_000
SPEED = 0.10
RATE = 0.04
SIGMA = 0.01


def integral(function, start, end, panels=512):
    """Composite Simpson rule. Split at every volatility or payoff discontinuity first."""
    assert panels > 0 and panels % 2 == 0
    step = (end - start) / panels
    interior = fsum(
        (2 if i % 2 == 0 else 4) * function(start + i * step) for i in range(1, panels)
    )
    return step * (function(start) + interior + function(end)) / 3


def variance_kernel(start, end):
    return integral(lambda t: exp(-2 * SPEED * (end - t)), start, end)


def bond_loading(years):
    return -expm1(-SPEED * years) / SPEED


def payer_value(years, strike=RATE, rate=RATE, sigma=SIGMA, panels=4096):
    """Integrate the positive swap value under the 1Y forward measure, without bond puts."""
    stdev = sigma * sqrt(variance_kernel(0, 1))
    bonds = []
    previous = 1
    for maturity in years:
        loading = bond_loading(maturity - 1) * stdev
        coupon = strike * (maturity - previous) + int(maturity == years[-1])
        bonds.append((coupon * exp(-rate * (maturity - 1) - 0.5 * loading**2), loading))
        previous = maturity

    def swap(z):
        return 1 - fsum(weight * exp(-loading * z) for weight, loading in bonds)

    low, high = -10.0, 10.0
    assert swap(low) < 0 < swap(high)
    for _ in range(60):
        middle = (low + high) / 2
        if swap(middle) > 0:
            high = middle
        else:
            low = middle
    expected = integral(lambda z: max(swap(z), 0) * exp(-z * z / 2), high, 10, panels)
    return NOTIONAL * exp(-rate) * expected / sqrt(2 * pi)


def read_measures(text):
    rows = [line.split("\t") for line in text.splitlines()]
    result = {key: float(value) for key, value in rows}
    assert len(result) == len(rows) and all(map(isfinite, result.values()))
    return result


def compare(values):
    rows = []

    def check(key, name, unit, reference, observed, limit, section):
        assert all(map(isfinite, (reference, observed, limit))) and limit >= 0
        error = abs(observed - reference)
        rows.append(
            {
                "id": key,
                "test": name,
                "unit": unit,
                "reference": reference,
                "observed": observed,
                "absolute_error": error,
                "relative_error": error / abs(reference) if reference else "NA",
                "limit": limit,
                "result": "PASS" if error <= limit else "FAIL",
                "section": section,
            }
        )

    discount = lambda time: exp(-RATE * time)
    fra = NOTIONAL * (discount(1) - 1.01 * discount(1.25))
    check("T1", "Initial bond", "DF", discount(5), values["bond"], 1e-10, 23)
    check(
        "T2",
        "Flat-curve drift",
        "rate/year",
        SPEED * RATE + SIGMA**2 * variance_kernel(0, 2),
        values["theta"],
        1e-9,
        23,
    )
    check(
        "T3",
        "Bond parity",
        "USD",
        NOTIONAL * (discount(4) - 0.9 * discount(1)),
        values["parity"],
        1e-7,
        23,
    )
    check("T4", "FRA parity", "USD", fra, values["cap"] - values["floor"], 1e-7, 23)
    for key, name, flag in [
        ("F1", "Higher strike", 0 < values["high_strike"] < values["cap"]),
        ("F2", "Higher volatility", values["high_vol"] > values["cap"] > 0),
    ]:
        check(key, name, "flag", 1, int(flag), 0, 24)
    check("A1", "Caplet", "USD", payer_value([1.25]), values["cap"], 1e-5, 25)
    check(
        "A2", "Payer swaption", "USD", payer_value([2, 3, 4]), values["payer"], 1e-5, 25
    )

    native = read_measures((ROOT / "evidence/native.tsv").read_text())
    with (ROOT / "validation/hullwhite/external.csv").open() as stream:
        external = list(csv.DictReader(stream))
    assert [row["case"] for row in external] == ["6M", "1Y", "18M"]
    previous_time = previous_variance = 0.0
    for i, record in enumerate(external):
        expiry = native[f"hw.expiry{i}"]
        sigma = native[f"hw.sigma{i}"]
        assert abs(float(record["expiry"]) - expiry) < 1e-14
        assert abs(float(record["payment"]) - native[f"hw.end{i}"]) < 1e-14
        assert abs(float(record["equivalent_sigma"]) - sigma) < 1e-15
        assert sigma == values[f"constant{i}"] and previous_time == values[f"start{i}"]
        assert abs(values[f"premium{i}"] - native[f"hw.schedule{i}"] * NOTIONAL) < 1e-8
        check(
            f"X{i + 1}",
            record["case"] + " put",
            "USD",
            float(record["reference_usd"]),
            values[f"premium{i}"],
            1e-6,
            26,
        )
        variance = sigma**2 * variance_kernel(0, expiry)
        inherited = exp(-2 * SPEED * (expiry - previous_time)) * previous_variance
        interval = sqrt((variance - inherited) / variance_kernel(previous_time, expiry))
        check(
            f"V{i + 1}",
            record["case"] + " interval",
            "vol",
            interval,
            values[f"interval{i}"],
            1e-12,
            27,
        )
        previous_time, previous_variance = expiry, variance

    for key, size in [("J1", "wide"), ("J2", "narrow")]:
        difference = max(
            abs(values[f"jac{i}{j}"] - values[f"{size}{i}{j}"])
            for i in range(3)
            for j in range(3)
        )
        check(key, size.title() + " bump", "vol/quote", 0, difference, 5e-5, 28)
    check("L1", "Vanishing volatility", "USD", max(fra, 0), values["low_vol"], 1e-6, 29)
    check(
        "L2",
        "Zero reversion",
        "variance",
        0.25 * (0.01**2 + 0.02**2),
        values["zero"],
        1e-15,
        29,
    )
    split = integral(lambda t: 0.01**2 * exp(-0.2 * (1.25 - t)), 0.75, 1.0)
    split += 0.02**2 * variance_kernel(1.0, 1.25)
    check("L3", "Knot crossing", "variance", split, values["split"], 1e-15, 29)
    for key, name, rate in [("S1", "negative", -0.01), ("S2", "high_rate", 0.10)]:
        check(
            key,
            name.replace("_", " ").title(),
            "USD",
            payer_value([1.25], rate, rate),
            values[name],
            1e-5,
            30,
        )
    check("S3", "Infeasible quotes", "flag", 1, values["rejected"], 0, 30)
    exact_variance = SIGMA**2 * variance_kernel(0, 5)
    exact_mean = RATE + 0.5 * (SIGMA * bond_loading(5)) ** 2
    for i, steps in enumerate([20, 200, 2000], 1):
        check(
            f"N{i}",
            f"{steps} steps",
            "variance",
            exact_variance,
            values[f"variance{steps}"],
            exact_variance * 0.5 / steps,
            31,
        )
        check(
            f"D{i}",
            f"{steps} steps",
            "rate",
            exact_mean,
            values[f"mean{steps}"],
            1e-6,
            32,
        )
    check(
        "N4",
        "Integration refinement",
        "USD",
        payer_value([2, 3, 4]),
        payer_value([2, 3, 4], panels=2048),
        1e-6,
        31,
    )
    check("D4", "Discount factor", "DF", discount(5), values["discount2000"], 1e-5, 32)
    check("K1", "First knot", "vol", values["interval0"], values["knot"], 1e-12, 32)
    maximum = max(abs(values[f"interval{i}"] - values[f"reverse{i}"]) for i in range(3))
    check("G1", "Reverse input order", "vol", 0, maximum, 0, 33)
    assert len(rows) == len({row["id"] for row in rows})
    return sorted(rows, key=lambda row: (row["section"], row["id"]))


def render(rows):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


def hashes():
    return {
        path: sha256((ROOT / path).read_bytes()).hexdigest()
        for path in [
            *INPUTS,
            "evidence/hullwhite/measurements.tsv",
            "evidence/hullwhite/results.csv",
        ]
    }


def command(*args, cwd=ROOT):
    return subprocess.check_output(args, cwd=cwd, text=True).strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Reconcile archived tests, no model execution",
    )
    options = parser.parse_args()
    measured = STORE / "measurements.tsv"
    results = STORE / "results.csv"
    manifest = STORE / "run.json"
    if options.verify:
        meta = json.loads(manifest.read_text())
        assert meta["engine"] == SHA and hashes() == meta["files"]
        rows = compare(read_measures(measured.read_text()))
        assert render(rows) == results.read_text()
    else:
        if command("git", "rev-parse", "HEAD", cwd=ENGINE) != SHA or command(
            "git", "status", "--porcelain", cwd=ENGINE
        ):
            raise RuntimeError(f"Clean engine checkout required at {SHA}")
        data = command(
            "cargo",
            "run",
            "--locked",
            "--manifest-path",
            "validation/native/Cargo.toml",
            "--target-dir",
            "build/native",
            "--example",
            "hullwhite",
        )
        rows = compare(read_measures(data))
        measured.write_text(data + "\n")
        results.write_text(render(rows))
        meta = {
            "utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "engine": SHA,
            "python": platform.python_version(),
            "rust": command("rustc", "--version"),
            "system": platform.system(),
            "machine": platform.machine(),
            "files": hashes(),
        }
        manifest.write_text(json.dumps(meta, indent=2) + "\n")
    failed = [row["id"] for row in rows if row["result"] == "FAIL"]
    print(f"{len(rows)} supplemental tests, {len(failed)} exceptions {failed}")
    if failed and not options.verify:
        raise SystemExit(3)


if __name__ == "__main__":
    main()
