"""Interest rate controls against the QuantSupport native pricing engine.

Reference calculations use calendar-day differences and direct discounting.
Independent references use analytic cash flows or Gaussian integration.
Quote recovery and sensitivity controls explicitly reuse observed engine outputs.
"""

import itertools
from datetime import date
from functools import partial
from math import exp, expm1, log, sqrt
from statistics import NormalDist

import numpy as np
import quantsupport as qs
from native_output import values

TODAY = "2026-02-24"
START = "2027-02-24"
DATES = (START, "2027-05-24", "2027-08-24", "2027-11-24", "2028-02-24")
END = DATES[-1]
PRINCIPAL = 1_000_000.0
RATE = 0.04
STRIKE = 0.04
BUMP = 1e-6
ALPHA = 0.1
NORMAL = NormalDist().cdf


def days(start, end):
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def discount(end, rate=RATE):
    return exp(-rate * days(TODAY, end) / 365)


def market(rate=RATE, projection=None, black_vol=None, hw_sigma=None):
    """Build fresh markets so quoted-rate differences do not share engine state."""
    rates = {"SOFR": rate}
    if projection is not None:
        rates["TermSOFR3m"] = projection
    quotes = []
    curves = []
    for index, zero in rates.items():
        labels = [f"ZeroRate_USD_{index}_{tenor}" for tenor in ("0D", "2Y")]
        curves.append(qs.CurveConfiguration(index, labels, "Actual365", "Linear"))
        quotes.extend({"identifier": name, "mid": zero} for name in labels)
    surfaces = []
    if black_vol is not None:
        labels = [
            f"CapletFloorlet_USD_SOFR_3M_{tenor}_Absolute_{strike}_Straddle_Black"
            for tenor in ("3M", "1Y", "2Y")
            for strike in (0.03, 0.04, 0.05)
        ]
        quotes.extend({"identifier": name, "mid": black_vol} for name in labels)
        surfaces.append(
            qs.VolatilitySurfaceConfiguration.from_dict({"market_index": "SOFR", "quotes": labels})
        )
    models = []
    if hw_sigma is not None:
        model = {"HullWhite": {"alpha": ALPHA, "parameter_source": {"Fixed": {"sigma": hw_sigma}}}}
        for family in ("CapletFloorlet", "CapFloor", "EuropeanSwaption"):
            models.append(
                qs.PricerConfiguration.from_dict(
                    {
                        "instrument_type": family,
                        "pricer": "HullWhiteClosedForm",
                        "models": [{"market_index": "SOFR", "model": model}],
                    }
                )
            )
    return qs.PricingContext(
        qs.QuoteStore.from_dict({"reference_date": TODAY, "quotes": quotes}),
        curves,
        volatility_surfaces=surfaces,
        pricer_configurations=models,
        csa_policy=qs.SingleCurveCSADiscountPolicy("USD", "SOFR"),
    )


def evaluate(trade, **settings):
    with market(**settings) as context:
        return context.evaluate(trade, ["Value", "Sensitivities"])


def position(contract, *, short=False, notional=None):
    side = qs.Side.PayShort if short else qs.Side.LongReceive
    return qs.Trade(contract, TODAY, side, notional=notional)


def risk_row(label, trade, settings, field="rate", index="SOFR", unit="USD/bp"):
    """Bump a flat curve by 0.01 bp per side and express the derivative per bp."""

    def value(shift):
        return evaluate(trade, **{**settings, field: settings[field] + shift}).price

    finite_difference = (value(BUMP) - value(-BUMP)) * 1e-4 / (2 * BUMP)
    raw = evaluate(trade, **settings).raw_sensitivities
    slope = sum(delta for key, delta in raw if key.startswith(f"ZeroRate_USD_{index}_"))
    return label, unit, finite_difference, slope * 1e-4, 1e-5 if unit == "USD/bp" else 1e-9


def deposits(report):
    def contract(start=TODAY, coupon=0.05, short=False):
        deposit = qs.FixedRateDeposit(
            "DEP",
            start,
            START,
            PRINCIPAL,
            coupon,
            "USD",
            "SOFR",
            day_counter="Actual360",
            compounding="Simple",
        )
        return position(deposit, short=short)

    current = contract()
    seasoned = contract("2025-02-24")
    receipt = PRINCIPAL * (1 + 0.05 * 365 / 360)
    present = receipt * exp(-RATE) - PRINCIPAL
    par = expm1(RATE) * 360 / 365
    report(
        "01",
        "Funding, par rate and settlement",
        "Value USD 1m on 24 Feb 2026 at 5% simple ACT/360, due 24 Feb 2027. "
        "Discount at 4% continuous ACT/365. Deduct funding today, omit it if "
        "advanced one year earlier. Solve for the zero-value coupon by discounting.",
        "The settled case retains two years of interest but only one year of "
        "discounting. Including the advance twice would understate PV by USD 1m.",
        [
            ("Funded today", "USD", present, evaluate(current).price, 1e-6),
            ("Deposit taker", "USD", -present, evaluate(contract(short=True)).price, 1e-6),
            (
                "Funded in 2025",
                "USD",
                (2 * receipt - PRINCIPAL) * exp(-RATE),
                evaluate(seasoned).price,
                1e-6,
            ),
            ("At par coupon", "USD", 0, evaluate(contract(coupon=par)).price, 1e-6),
        ],
    )
    report(
        "01",
        "Rate stress and discount sensitivity",
        "Reprice at flat annual rates of -1% and 10%. Reference PV is the "
        "maturity receipt times the exponential discount factor less funding. "
        "Check the summed curve derivatives at 4% against central bumps of 0.01 bp.",
        "The discount factor may exceed one at negative rates. Both funded "
        "and seasoned positions should lose value as rates increase.",
        [
            *(
                (
                    f"Discount rate {rate:.0%}",
                    "USD",
                    receipt * exp(-rate) - PRINCIPAL,
                    evaluate(current, rate=rate).price,
                    1e-6,
                )
                for rate in (-0.01, 0.1)
            ),
            risk_row("Funded today", current, {"rate": RATE}),
            risk_row("Funded in 2025", seasoned, {"rate": RATE}),
        ],
    )


def quarterly_pv(projection, rate, spread=0.0):
    """Discount each simple ACT/360 forward coupon on the overnight curve."""
    return PRINCIPAL * sum(
        discount(end, rate)
        * (expm1(projection * days(start, end) / 365) + spread * days(start, end) / 360)
        for start, end in itertools.pairwise(DATES)
    )


def swap_trade(basis, quote, short=False):
    if basis:
        contract = qs.BasisSwap(
            "BASIS",
            START,
            END,
            PRINCIPAL,
            "USD",
            "SOFR",
            "TermSOFR3m",
            pay_spread=quote,
            pay_leg_frequency="Quarterly",
            receive_leg_frequency="Quarterly",
        )
    else:
        contract = qs.Swap(
            "SWAP",
            START,
            END,
            PRINCIPAL,
            quote,
            "USD",
            "TermSOFR3m",
            fixed_leg_frequency="Annual",
            floating_leg_frequency="Quarterly",
            day_counter="Actual360",
        )
    return position(contract, short=short)


def swap_reference(basis, rate, projection, quote):
    floating = quarterly_pv(projection, rate)
    if basis:
        return floating - quarterly_pv(rate, rate, quote)
    return PRINCIPAL * quote * 365 / 360 * discount(END, rate) - floating


def swaps(report, basis):
    key = "04" if basis else "02"
    quoted = 0.001 if basis else 0.05
    projection = 0.045
    settings = {"rate": RATE, "projection": projection}

    trade = partial(swap_trade, basis, quote=quoted)
    reference = partial(swap_reference, basis, quote=quoted)
    fair_quote = -reference(**settings, quote=0) / (
        reference(**settings, quote=1) - reference(**settings, quote=0)
    )
    instrument = trade()
    base = evaluate(instrument, **settings).price
    description = (
        "Pay SOFR plus 10 bp and receive 3M Term SOFR, both quarterly."
        if basis
        else "Receive 5% fixed annually and pay 3M Term SOFR quarterly."
    )
    direction = [
        (
            "API side reversal",
            "USD",
            -reference(**settings),
            evaluate(trade(short=True), **settings).price,
            1e-6,
        )
    ]
    if basis:
        # The public Trade.side contract promises direction reversal. The
        # named basis legs are also inverted explicitly to isolate this risk.
        reversed_legs = qs.BasisSwap(
            "REVERSED",
            START,
            END,
            PRINCIPAL,
            "USD",
            "TermSOFR3m",
            "SOFR",
            receive_spread=quoted,
        )
        direction.append(
            (
                "Reverse named legs",
                "USD",
                -reference(**settings),
                evaluate(position(reversed_legs), **settings).price,
                1e-6,
            )
        )
    report(
        key,
        "Cash flows and par repricing",
        "Value USD 1m on 24 Feb 2026 for 24 Feb 2027 to 24 Feb 2028. "
        + description
        + " Use ACT/360 coupons, flat continuous ACT/365 rates "
        "of 4% for SOFR discounting and 4.5% for Term SOFR. Project each "
        "coupon from discount ratios. Solve the par quote by linearity.",
        (
            "The Python API specifies reversal by Trade.side. PayShort leaves "
            "the named legs unchanged here. Reversing the legs and moving the spread "
            "reverses PV. Treat this as a booking risk and reconcile trade direction."
            if basis
            else "A 1 bp rise in the fixed coupon increases PV by the fixed annuity times "
            "0.0001. Exchanging leg directions should reverse the entire PV."
        ),
        [
            ("Base value", "USD", reference(**settings), base, 1e-6),
            *direction,
            (
                "Par spread" if basis else "Par coupon",
                "USD",
                0,
                evaluate(trade(quote=fair_quote), **settings).price,
                1e-6,
            ),
            (
                "Contract quote +1 bp",
                "USD",
                reference(**settings, quote=quoted + 1e-4) - reference(**settings),
                evaluate(trade(quote=quoted + 1e-4), **settings).price - base,
                1e-6,
            ),
        ],
    )
    swap_risk(report, key, instrument, reference, settings)


def swap_risk(report, key, instrument, reference, settings):
    basis = key == "04"
    report(
        key,
        "Curve separation and stress",
        "Raise the Term SOFR projection rate to 8%, then separately set both "
        "rates to 4%. Compare against direct discounting. At base levels, "
        "rebuild each curve at plus and minus 0.01 bp. Compare central differences "
        "with the sum of automatic derivatives for each curve.",
        (
            "The SOFR shock changes both the pay coupons and the discount factors. "
            "The Term SOFR shock changes only the received coupons."
            if basis
            else "The discount shock changes the weights of both legs. A higher "
            "Term SOFR projection raises the floating payments owed by the receiver."
        ),
        [
            (
                "Projection at 8%",
                "USD",
                reference(RATE, 0.08),
                evaluate(instrument, projection=0.08).price,
                1e-6,
            ),
            (
                "Equal curves",
                "USD",
                reference(RATE, RATE),
                evaluate(instrument, projection=RATE).price,
                1e-6,
            ),
            risk_row("SOFR", instrument, settings),
            risk_row("3M Term SOFR", instrument, settings, "projection", "TermSOFR3m"),
        ],
    )


def ois_implied_rate(tenor, quote):
    """Recover a par rate from curve discount factors without a native OIS pricer."""
    observations = [
        {"identifier": "FixedRateDeposit_EUR_ESTR_1D", "mid": 0.02},
        {"identifier": f"OIS_EUR_ESTR_{tenor}", "mid": quote},
    ]
    quotes = qs.QuoteStore.from_dict({"reference_date": TODAY, "quotes": observations})
    curve = qs.CurveConfiguration("ESTR", quotes.identifiers(), "Actual365", "Linear")
    policy = qs.SingleCurveCSADiscountPolicy("EUR", "ESTR")
    with qs.PricingContext(quotes, [curve], csa_policy=policy) as context:
        factor = context.curve("ESTR").discount_factor
        start = "2026-02-26"
        payments = ["2027-02-26"]
        if tenor == "2Y":
            payments.append("2028-02-28")  # Anniversary falls on Saturday.
        annuity = sum(
            days(previous, payment) * factor(payment) / 360
            for previous, payment in zip([start] + payments, payments)
        )
        return (factor(start) - factor(payments[-1])) / annuity


def overnight(report):
    """Combine the realized weekend fixing and the two remaining projected days."""

    def reference(fixing):
        growth = (1 + fixing * 3 / 360) * exp(RATE * 2 / 365) - 1
        amount = PRINCIPAL * (0.04 * 5 / 360 - growth)
        return amount * exp(-RATE * 4 / 365), growth * 360 / 5

    price, par = reference(0.03)
    report(
        "03",
        "Weekend fixing and future observations",
        "Value a USD 1m SOFR swap on Monday 5 Jan 2026 covering 2 to 7 Jan. "
        "Receive 4% ACT/360, paid on 9 Jan. Compound Friday's 3% fixing over "
        "three days with two projected days. Use flat 4% continuous ACT/365. "
        "Repeat with a 5% fixing and then leave only 2.5% on 31 Dec 2025. "
        "One denotes a dated missing-fixing error.",
        "The weekend accrues at the published rate. Replacing it with a "
        "projection would remove the observed rate exposure and conceal "
        "a missing historical input.",
        [
            ("Base value", "USD", price, values["ois.base"], 1e-6),
            ("Par rate", "bp", par * 1e4, values["ois.fair_rate"] * 1e4, 1e-6),
            ("Friday fixing at 5%", "USD", reference(0.05)[0], values["ois.stress"], 1e-6),
            ("Missing fixing rejected", "flag", 1, values["ois.require_fixing"], 0),
        ],
    )
    report(
        "03",
        "Compounded overnight quote recovery",
        "Bootstrap EUR curves on 24 Feb 2026 from a 2% overnight deposit "
        "and one ESTR swap. Effective 26 Feb 2026, annual ACT/360, no payment "
        "lag. Under single-curve projection, daily discount ratios telescope. "
        "Divide the start less end discount factor by the fixed annuity.",
        "The two-year case rolls the last payment to Monday 28 Feb 2028. "
        "Negative quotes test accumulation below one. Rebuild the curve at "
        "3.01% to measure transmission of a 1 bp shock.",
        [
            *(
                (
                    f"{tenor} at {quote:.1%}",
                    "bp",
                    quote * 1e4,
                    ois_implied_rate(tenor, quote) * 1e4,
                    1e-5,
                )
                for tenor, quote in [("1Y", -0.005), ("2Y", 0.03), ("2Y", 0.08)]
            ),
            (
                "2Y quote +1 bp",
                "bp",
                1,
                (ois_implied_rate("2Y", 0.0301) - ois_implied_rate("2Y", 0.03)) * 1e4,
                1e-5,
            ),
        ],
    )


def futures(report):
    def trade(contracts=1, reference=96.0):
        instrument = qs.RateFutures("FUT", START, DATES[1], reference, "SOFR")
        return qs.Trade(instrument, TODAY, num_contracts=contracts)

    def quote(rate):
        return 100 * (1 - expm1(rate * 89 / 365) * 360 / 89)

    instrument = trade()
    report(
        "05",
        "Quotation across rate regimes",
        "Value on 24 Feb 2026 for 24 Feb to 24 May 2027. For 89 days, derive "
        "the ACT/360 SOFR forward from flat continuous ACT/365 rates, then "
        "subtract 100 times the forward from 100. Contract reference price is 96.",
        "The model returns price points. A negative implied forward gives "
        "a quote above 100. This check excludes futures convexity and margin.",
        [
            (f"Rate {rate:.1%}", "points", quote(rate), evaluate(instrument, rate=rate).price, 1e-9)
            for rate in (-0.005, 0, RATE, 0.10)
        ],
    )
    report(
        "05",
        "Quote units and curve exposure",
        "Use the 4% curve. Change the number of contracts and the original "
        "reference price separately. Rebuild under a 1 bp rate increase. Compare "
        "automatic curve risk to a central 0.01 bp bump per side.",
        "The contract count and original execution price affect monetary "
        "profit and loss. They should leave the current market quotation unchanged.",
        [
            ("Ten contracts", "points", quote(RATE), evaluate(trade(10)).price, 1e-9),
            (
                "Reference price 90",
                "points",
                quote(RATE),
                evaluate(trade(reference=90)).price,
                1e-9,
            ),
            (
                "Zero rate +1 bp",
                "points",
                quote(RATE + 1e-4) - quote(RATE),
                evaluate(instrument, rate=RATE + 1e-4).price - evaluate(instrument).price,
                1e-9,
            ),
            risk_row("SOFR", instrument, {"rate": RATE}, unit="points/bp"),
        ],
    )


def hw_bond_volatility(start, end, sigma, denominator):
    expiry = days(TODAY, start) / denominator
    duration = -expm1(-ALPHA * days(start, end) / denominator) / ALPHA
    variance = -expm1(-2 * ALPHA * expiry) / (2 * ALPHA)
    return sigma * duration * sqrt(variance)


def optionlet_reference(start, end, strike, sigma, hull_white, floor):
    """Price a call on an annualized forward or a put on a zero coupon bond."""
    accrual = days(start, end) / 360
    forward = expm1(RATE * days(start, end) / 365) / accrual
    sign = -1 if floor else 1
    if not sigma:
        unit = max(0.0, sign * (forward - strike)) * accrual * discount(end)
    elif hull_white:
        first = discount(start)
        second = (1 + strike * accrual) * discount(end)
        volatility = hw_bond_volatility(start, end, sigma, 360)
        upper = log(first / second) / volatility + volatility / 2
        lower = upper - volatility
        unit = sign * (first * NORMAL(sign * upper) - second * NORMAL(sign * lower))
    else:
        volatility = sigma * sqrt(days(TODAY, start) / 360)
        upper = log(forward / strike) / volatility + volatility / 2
        lower = upper - volatility
        unit = (
            discount(end)
            * accrual
            * sign
            * (forward * NORMAL(sign * upper) - strike * NORMAL(sign * lower))
        )
    return PRINCIPAL * unit


def option_trade(strip, floor=False, basis="Actual360", strike=STRIKE):
    if strip:
        return position(
            qs.CapFloor(
                "STRIP",
                START,
                END,
                strike,
                PRINCIPAL,
                "USD",
                "SOFR",
                "Floor" if floor else "Cap",
                frequency="Quarterly",
                day_counter=basis,
            )
        )
    return position(
        qs.CapletFloorlet(
            "OPTION",
            START,
            START,
            DATES[1],
            DATES[1],
            strike,
            "USD",
            "SOFR",
            "Floorlet" if floor else "Caplet",
            day_counter=basis,
        ),
        notional=PRINCIPAL,
    )


def option_reference(periods, hull_white, floor=False, *, volatility, strike=STRIKE):
    return sum(
        optionlet_reference(start, end, strike, volatility, hull_white, floor)
        for start, end in periods
    )


def rate_options(report, hull_white, strip):
    key = ("33" if strip else "32") if hull_white else ("07" if strip else "06")
    periods = tuple(itertools.pairwise(DATES)) if strip else ((START, DATES[1]),)
    sigma = 0.01 if hull_white else 0.25
    volatility_field = "hw_sigma" if hull_white else "black_vol"
    settings = {volatility_field: sigma, "rate": RATE}

    trade = partial(option_trade, strip)
    reference = partial(option_reference, periods, hull_white, volatility=sigma)
    bought = trade()
    cap = evaluate(bought, **settings)
    floor = evaluate(trade(floor=True), **settings).price
    parity = PRINCIPAL * sum(
        discount(start) - (1 + STRIKE * days(start, end) / 360) * discount(end)
        for start, end in periods
    )
    tenor = "four quarters to 24 Feb 2028" if strip else "one period to 24 May 2027"
    method = (
        "Price each bond option with 0.1 annual mean reversion and 1% short-rate volatility."
        if hull_white
        else "Price each forward option by Black with 25% lognormal volatility."
    )
    report(
        key,
        "Independent price and parity",
        "Value USD 1m on 24 Feb 2026. Start 24 Feb 2027, " + tenor + ". "
        "Use flat 4% continuous ACT/365 SOFR, 4% strike, ACT/360 coupon and "
        "model times. " + method + " Compare the net option value to floating "
        "coupons less fixed coupons.",
        "A contractual ACT/365 override scales the payoff by 360/365. It "
        "leaves the SOFR projection convention and fixing horizon unchanged.",
        [
            ("Cap" if strip else "Caplet", "USD", reference(), cap.price, 1e-6),
            ("Floor" if strip else "Floorlet", "USD", reference(True), floor, 1e-6),
            ("Parity portfolio", "USD", parity, cap.price - floor, 1e-6),
            (
                "ACT/365 coupon",
                "USD",
                reference() * 360 / 365,
                evaluate(trade(basis="Actual365"), **settings).price,
                1e-6,
            ),
        ],
    )
    option_stress(report, key, settings, trade, reference, cap)


def option_stress(report, key, settings, trade, reference, cap):
    hull_white = "hw_sigma" in settings
    volatility_field = "hw_sigma" if hull_white else "black_vol"
    sigma = settings[volatility_field]
    bought = trade()
    shocked_vol = sigma * 3
    rows = [
        (
            "Zero volatility, floor",
            "USD",
            reference(True, volatility=0),
            evaluate(trade(floor=True), **{volatility_field: 0}).price,
            1e-6,
        ),
        (
            "Triple volatility",
            "USD",
            reference(volatility=shocked_vol),
            evaluate(bought, **{volatility_field: shocked_vol}).price,
            1e-6,
        ),
        (
            "Strike 3%",
            "USD",
            reference(strike=0.03),
            evaluate(trade(strike=0.03), **settings).price,
            1e-6,
        ),
        risk_row("SOFR", bought, settings),
    ]
    if not hull_white:
        vega = sum(
            delta for key, delta in cap.raw_sensitivities if key.startswith("CapletFloorlet_")
        )
        difference = (
            evaluate(bought, black_vol=sigma + BUMP).price
            - evaluate(bought, black_vol=sigma - BUMP).price
        )
        rows.append(
            ("Surface vega", "USD/vol pt", difference * 0.01 / (2 * BUMP), vega * 0.01, 1e-4)
        )
    report(
        key,
        "Volatility limits and market risk",
        "Check intrinsic floor value at zero volatility. For the upside payoff, "
        "triple volatility and separately lower the strike to 3%. At base, test "
        "automatic derivatives with central shifts of 0.000001 applied in parallel "
        + (
            "to both SOFR nodes."
            if hull_white
            else "to SOFR nodes and then volatility quotes. A volatility point is 0.01."
        ),
        (
            "Volatility is a fixed parameter. Curve risk excludes parameter "
            "recalibration. Triple volatility tests bond option dispersion."
            if hull_white
            else "A parallel shift tests aggregate vega. Separate node errors can "
            "offset, so this test alone cannot validate a smile interpolation rule."
        ),
        rows,
    )


def gaussian_swaption(receiver, sigma, intervals):
    """Integrate the full payoff under the expiry forward measure using Simpson's rule."""
    z = np.linspace(-10.0, 10.0, intervals + 1)
    bond = np.zeros_like(z)
    for start, end in itertools.pairwise(DATES):
        weight = STRIKE * days(start, end) / 360 + (end == END)
        vol = hw_bond_volatility(START, end, sigma, 365)
        bond += weight * discount(end) / discount(START) * np.exp(-vol * z - 0.5 * vol**2)
    intrinsic = np.maximum(0.0, bond - 1 if receiver else 1 - bond)
    weighted = intrinsic * np.exp(-0.5 * z**2) / sqrt(2 * np.pi)
    integral = (
        (weighted[0] + weighted[-1] + 4 * weighted[1:-1:2].sum() + 2 * weighted[2:-1:2].sum())
        * 20
        / (3 * intervals)
    )
    return float(PRINCIPAL * discount(START) * integral)


def swaptions(report):
    def trade(receiver=False):
        option = qs.EuropeanSwaption(
            "SWO",
            START,
            END,
            STRIKE,
            PRINCIPAL,
            "USD",
            "SOFR",
            "Receiver" if receiver else "Payer",
            fixed_leg_frequency="Quarterly",
            day_counter="Actual360",
        )
        return position(option)

    settings = {"hw_sigma": 0.01, "rate": RATE}
    payer = evaluate(trade(), **settings).price
    receiver = evaluate(trade(True), **settings).price
    fixed_annuity = sum(
        days(start, end) * discount(end) / 360 for start, end in itertools.pairwise(DATES)
    )
    swap_pv = PRINCIPAL * (discount(START) - discount(END) - STRIKE * fixed_annuity)
    reference = gaussian_swaption(False, 0.01, 32000)
    report(
        "08",
        "Direct integration versus decomposition",
        "On 24 Feb 2026 price a USD 1m 1Y into 1Y option at 4%, quarterly ACT/360. "
        "Use 4% continuous ACT/365 SOFR, mean reversion 0.1 and sigma 1%. "
        "Integrate the entire payoff under the expiry forward measure over "
        "ten standard deviations each side with 32,000 Simpson intervals.",
        "Direct Gaussian integration avoids the critical rate solver. The "
        "grid change compares the payer integral with 16,000 intervals. Payer "
        "less receiver must replicate the forward swap.",
        [
            ("Payer", "USD", reference, payer, 0.01),
            ("Receiver", "USD", gaussian_swaption(True, 0.01, 32000), receiver, 0.01),
            ("Payer minus receiver", "USD", swap_pv, payer - receiver, 1e-6),
            ("Grid change", "USD", 0, reference - gaussian_swaption(False, 0.01, 16000), 0.01),
        ],
    )
    report(
        "08",
        "Intrinsic values and model stress",
        "At zero short-rate volatility, use the positive part of each signed "
        "forward swap value. Reprice the payer at 3% sigma against the Gaussian "
        "integral. Compare base automatic SOFR risk with a central 0.01 bp bump.",
        "In the deterministic limit only one side exercises. The test uses "
        "a common discount and projection curve and fixed model parameters.",
        [
            (
                "Payer at zero sigma",
                "USD",
                max(0.0, swap_pv),
                evaluate(trade(), hw_sigma=0.0).price,
                1e-6,
            ),
            (
                "Receiver at zero sigma",
                "USD",
                max(0.0, -swap_pv),
                evaluate(trade(True), hw_sigma=0.0).price,
                1e-6,
            ),
            (
                "Payer at 3% sigma",
                "USD",
                gaussian_swaption(False, 0.03, 32000),
                evaluate(trade(), hw_sigma=0.03).price,
                0.01,
            ),
            risk_row("SOFR", trade(), settings),
        ],
    )


def run(report):
    deposits(report)
    swaps(report, basis=False)
    overnight(report)
    swaps(report, basis=True)
    futures(report)
    for hull_white in (False, True):
        for strip in (False, True):
            rate_options(report, hull_white, strip)
    swaptions(report)
