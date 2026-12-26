"""Recompute the numerical results in the MDD example equations.

Run with Python 3.10+ and the standard library. The inputs below transcribe the
illustrative scenarios independently of the Rust engine. Only the displayed
results are read from the JSON. This checks arithmetic, not model validation.
"""
import json
import math
from pathlib import Path
import re
from statistics import NormalDist, mean

ROOT = Path(__file__).resolve().parents[1]
NORMAL = NormalDist()


def black_call(forward, strike, total_volatility):
    """Undiscounted Black call with volatility scaled by the square root of time."""
    d1 = math.log(forward / strike) / total_volatility + total_volatility / 2
    return forward * NORMAL.cdf(d1) - strike * NORMAL.cdf(d1 - total_volatility)


def hull_white_bond_volatility(fixing, maturity, alpha=0.10, sigma=0.01):
    loading = -math.expm1(-alpha * (maturity - fixing)) / alpha
    state_variance = -math.expm1(-2 * alpha * fixing) / (2 * alpha)
    return sigma * loading * math.sqrt(state_variance)


def rate_examples():
    deposit_fraction = 182 / 360
    redemption = 100_000 * (1 + 0.05 * deposit_fraction)
    fixed_interest = 1_000_000 * 0.04 * 5 / 360
    compounded = (1 + 0.03 * 3 / 360) * 1.0002
    implied_rate = (1.011875 - 1) / (90 / 360)
    first_caplet = 0.99 * max(0.05 - 0.04, 0)
    second_caplet = 0.975 * black_call(0.04, 0.04, 0.20 * math.sqrt(0.25))
    caplet_vol = hull_white_bond_volatility(1, 1.5)
    coupon_bond = 1.025 * 0.95 / 0.975
    caplet_put = black_call(coupon_bond, 1, caplet_vol) + 1 - coupon_bond
    atm_floor = sum(
        0.96 / 1.01**i * black_call(1, 1, hull_white_bond_volatility(t, t + 0.25))
        for i, t in enumerate([1.0, 1.25])
    )
    # A one-payment payer swaption is a put on the underlying coupon bond.
    forward_bond = 1.04 * 0.93 / 0.9672
    bond_put = black_call(forward_bond, 1, 0.01) + 1 - forward_bond
    return {
        "01": redemption / (1 + 0.03 * deposit_fraction) - 100_000,
        "02": 1_000_000 * 0.96 * (0.045 - 0.04),
        "03": (fixed_interest - 1_000_000 * (compounded - 1)) * 0.9995,
        "04": 10_000_000 * (90 / 360) * 0.99 * (0.043 - 0.04 - 10e-4),
        "05": 100 * (1 - implied_rate),
        "06": 1_000_000 * 0.25 * 0.95 * black_call(0.04, 0.04, 0.20),
        "07": 1_000_000 * 0.25 * (first_caplet + second_caplet),
        "08": 1_000_000 * 0.9672 * bond_put,
        "32": 1_000_000 * 0.975 * caplet_put,
        "33": 1_000_000 * atm_floor,
    }


def credit_examples():
    term_rate = math.expm1(0.03 * 92 / 365) / (92 / 360)
    monthly_prepayment = 1 - (1 - 0.12) ** (1 / 12)
    default_probability = 1 - 0.98
    protection = (1 - 0.40) * default_probability
    premium = 0.04 * (90 / 360) * (0.98 + default_probability / 2)
    # With zero mean reversion the LGM maturity loading equals maturity.
    state, variance = 0.01, 0.01**2
    bond_exponent = -(2 - 1) * state - (2**2 - 1**2) * variance / 2
    exposures = [100_000, -40_000]
    positive_exposure = mean(max(value, 0) for value in exposures)
    negative_exposure = mean(max(-value, 0) for value in exposures)
    annual_prepayment = min(0.40, 0.02 + 4 * max(0.06 - 0.04, 0))
    return {
        "09": (100 + 100 * 0.05) * math.exp(-(0.03 + 100e-4)),
        "10": 2 + min(104, 100 * 101 / 100),
        "11": 1_000 * (term_rate + 100e-4) * 31 / 360,
        "12": (100_000 - 1_000) * monthly_prepayment,
        "13": 1_000_000 * 0.98 * (protection - premium),
        "14": 0.96 / 0.98 * math.exp(bond_exponent),
        "15": 0.96 * positive_exposure * default_probability * (1 - 0.40),
        "34": 2 + min(0.98 * 100, 101),
        "35": 0.96 * negative_exposure * default_probability * (1 - 0.40),
        "36": 0.96 * 0.005 * mean(exposures),
        "38": 99_000 * (1 - (1 - annual_prepayment)**(1 / 12)),
    }


def market_examples():
    equity_forward = 100 * 0.98 / 0.95
    terminal_payoffs = [max(spot - 50, 0) for spot in (37, 42, 58, 63)]
    spot, strike, width = 100.0, 100.0, 1.0
    trigger = spot - strike
    digital_weight = min(1.0, max(0.0, trigger / width + 0.5))
    return {
        "16": 1_040_000 - 920_000 * 1.10,
        "17": (1_001_000 - 998_000) / 1_500_000,
        "18": 1_000_000 * (1.10 * 0.98 - 1.11 * 0.96),
        "19": 1_000_000 * (1.125 - 1.10) * 0.998,
        "20": 100_000 * 0.97 * black_call(1.10 * 0.97 / 0.97, 1.10, 0.20),
        "21": 250 * 0.96 * (equity_forward - 101),
        "22": 10 * 0.96 * black_call(50, 50, 0.30),
        "31": 10 * 0.96 * mean(terminal_payoffs),
        "23": 4 * 50 * 5_200,
        "24": (1_000 if spot > strike else 0, 1_000 * digital_weight),
    }


def calibration_examples():
    fixed_leg = 0.025 * 0.5 * (0.99 + 0.975)
    first_coupon = 0.02 * 0.5 * 0.99
    normal_at_the_money = 0.01 * math.sqrt(1) * NORMAL.pdf(0)
    discount_factor = 1 / (1 + 0.04 * 0.5)
    loss_given_default = 1 - 0.40
    half_premium = 0.012 / 2
    return {
        "25": (fixed_leg - first_coupon) / (0.5 * 0.975),
        "26": 1_000_000 * 0.96 * 0.25 * normal_at_the_money,
        "27": -1_000_000 * 0.5 * discount_factor**2 * 1e-4,
        "28": (loss_given_default - half_premium) / (loss_given_default + half_premium),
        "29": mean((mean((0.18, 0.20)), mean((0.22, 0.24)))),
        "30": 0.93 / 0.98,
        # Symmetric coordinates around (0.75, 3, 0.035) on an affine test grid.
        "37": mean(
            0.20 + 0.02 * expiry + 0.01 * tenor + 0.001 * strike
            for expiry in (0.5, 1.0)
            for tenor in (1, 5)
            for strike in (0.02, 0.05)
        ),
    }


def equations():
    by_id = {}
    for path in sorted((ROOT / "src").glob("*.json")):
        for record in json.loads(path.read_text(encoding="utf-8")):
            key = record["id"]
            if key in by_id:
                raise ValueError(f"Duplicate document {key} in {path.name}")
            by_id[key] = record["example"]["eq"]
    return by_id


def published_results(equation):
    """Read terminal numbers only, including both payoff amounts in MDD 24."""
    normalized = equation.replace(r"\,", "").replace("{,}", ".")
    normalized = re.sub(r"\\mathrm\{[A-Z]{3}\}", "", normalized)
    matches = re.findall(
        r"(\\approx|\\simeq|=)\s*(-?\d+(?:\.\d+)?)"
        r"(?=\s*(?:\\ )?\s*(?:$|,\s*\\qquad))",
        normalized,
    )
    return matches


def main():
    calculated = rate_examples() | credit_examples() | market_examples() | calibration_examples()
    published = equations()
    mismatch = set(calculated) ^ set(published)
    if mismatch:
        raise ValueError(f"Missing examples or documents for {sorted(mismatch)}")

    print("Doc.      Recomputed      Published   Absolute error   Tolerance   Status")
    failures = []
    count = 0
    for key, result in sorted(calculated.items()):
        numbers = result if isinstance(result, tuple) else (result,)
        targets = published_results(published[key])
        if len(targets) != len(numbers):
            raise ValueError(f"Check results for document {key} in {published[key]}")
        for position, (value, (operator, reference)) in enumerate(zip(numbers, targets), 1):
            decimals = len(reference.partition(".")[2])
            rounding = 0.5 * 10**-decimals if operator != "=" else 0.0
            # Allow for binary arithmetic, including cancellation in signed flows.
            tolerance = rounding + 1e-9
            error = abs(value - float(reference))
            passed = error <= tolerance
            if not passed:
                failures.append(key)
            count += 1
            status = "OK" if passed else "ERROR"
            label = f"{key}.{position}" if len(numbers) > 1 else key
            row = f"{value:16.9f}  {reference:>13}  {error:15.7g}  {tolerance:10.4g}   {status}"
            print(label.ljust(4) + row)
    print("Rounded approximations allow half a unit in the last displayed decimal place.")
    print("All comparisons allow an additional absolute floating-point error of 1e-9.")
    if failures:
        raise SystemExit(f"Mismatched results in documents {failures}")
    print(f"{count} results checked in {len(calculated)} worked examples.")


if __name__ == "__main__":
    main()
