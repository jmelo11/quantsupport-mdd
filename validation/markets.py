"""Reproducible, synthetic benchmarks for the QuantSupport market pricers."""

from math import exp, expm1, fsum, log, sqrt
from statistics import NormalDist

import quantsupport as qs

TODAY = qs.Date(2026, 2, 24)
YEAR = TODAY + "1Y"
EUR_USD = qs.MarketIndex.fx_pair("EUR", "USD")
EQUITY = qs.MarketIndex.equity("SPX")
EUR_DISCOUNT = qs.MarketIndex.collateral("EUR", "USD")
NOTIONAL = 1_000_000.0
FX_SPOT = 1.10
USD_RATE = 0.04
EUR_RATE = 0.02
FINANCING = 0.05
PRICE_TOL = 1e-7
RATIO_TOL = 1e-11


def market(
    fx=FX_SPOT,
    equity=100.0,
    volatility=None,
    paths=None,
    seed=42,
    observed=1.14,
    usd=USD_RATE,
    eur=EUR_RATE,
    financing=FINANCING,
):
    """Continuous ACT/365 zero rates. USD is both collateral and reporting currency."""
    quotes, curves, surfaces, simulations, pricers = [], [], [], [], []
    for index, currency, rate in (
        (qs.MarketIndex.SOFR, "USD", usd),
        (EUR_DISCOUNT, "EUR", eur),
        (EQUITY, "USD", financing),
        (qs.MarketIndex.EURIBOR6m, "EUR", 0.03),
        (qs.MarketIndex.TermSOFR3m, "USD", 0.045),
    ):
        labels = [f"ZeroRate_{currency}_{index}_{pillar}" for pillar in ("0D", "2Y")]
        curves.append(qs.CurveConfiguration(index, labels, "Actual365", "Linear"))
        quotes.extend({"identifier": label, "mid": rate} for label in labels)
    fixings = qs.FixingStore()
    if observed is not None:
        fixings.add(EUR_USD, TODAY - "1D", observed)
    if equity is not None:
        fixings.add(EQUITY, TODAY, equity)
    spot_store = qs.FxStore()
    spot_store.add("EUR", "USD", fx)
    if volatility is not None:
        for index, prefix, strikes in (
            ({"Equity": "SPX"}, "EquityCall_USD_SPX", (60, 100, 160)),
            ({"FxPair": {"base": "EUR", "quote": "USD"}}, "FxCall_EURUSD", (0.65, 1.1, 1.65)),
        ):
            labels = [
                f"{prefix}_{expiry}_Absolute_{strike}"
                for expiry in ("6M", "1Y", "2Y")
                for strike in strikes
            ]
            quotes.extend({"identifier": label, "mid": volatility} for label in labels)
            surfaces.append(
                qs.VolatilitySurfaceConfiguration.from_dict(
                    {
                        "market_index": index,
                        "quotes": labels,
                        "smile_type": "Strike",
                        "volatility_type": "Black",
                    }
                )
            )
    if paths:
        simulations.append(
            qs.SimulationConfiguration.from_dict(
                {
                    "market_index": {"Equity": "SPX"},
                    "model": {
                        "BrownianMotion": {"parameter_source": {"Fixed": {"volatility": 0.20}}}
                    },
                    "n_paths": paths,
                    "seed": seed,
                    "horizon": "1Y",
                    "frequency": "Annual",
                    "day_counter": "Actual360",
                }
            )
        )
        pricers.append(
            qs.PricerConfiguration.from_dict(
                {
                    "instrument_type": "EquityEuropeanOption",
                    "pricer": "BlackMonteCarlo",
                }
            )
        )
    return qs.PricingContext(
        qs.QuoteStore.from_dict({"reference_date": str(TODAY), "quotes": quotes}),
        curves,
        fixings=fixings,
        fx=spot_store,
        volatility_surfaces=surfaces,
        simulations=simulations,
        pricer_configurations=pricers,
        csa_policy=qs.SingleCurveCSADiscountPolicy("USD", "SOFR"),
    )


def xccy(fixed=True, domestic=0.035, foreign=0.002):
    terms = {
        "identifier": "XCCY",
        "start_date": YEAR,
        "maturity_date": TODAY + "2Y",
        "domestic_currency": "USD",
        "foreign_currency": "EUR",
        "domestic_notional": 1.1 * NOTIONAL,
        "foreign_notional": NOTIONAL,
        "domestic_leg_frequency": "Annual",
        "foreign_leg_frequency": "Annual",
    }
    if fixed:
        return qs.FixFloatCrossCurrencySwap(
            **terms,
            fixed_rate=domestic,
            floating_index="EURIBOR6m",
            spread=foreign,
            day_counter="Actual360",
            compounding="Simple",
            rate_frequency="Annual",
        )
    return qs.CrossCurrencySwap(
        **terms,
        domestic_market_index="TermSOFR3m",
        foreign_market_index="EURIBOR6m",
        domestic_spread=domestic,
        foreign_spread=foreign,
    )


def rejected_price(action, expected_message):
    """Count only a documented input rejection. Propagate unrelated exceptions."""
    try:
        action()
    except qs.QuantSupportError as error:
        if expected_message not in str(error):
            raise
        return 1
    return 0


def cross_currency(report, fixed):
    """One-period swap with separate collateral and projection curves."""
    domestic = 0.035 if fixed else 0.0
    domestic_return = domestic * 365 / 360 if fixed else expm1(0.045)
    foreign_return = expm1(0.03) + 0.002 * 365 / 360
    usd_coupon = 1.1 * NOTIONAL * domestic_return
    eur_coupon = -NOTIONAL * foreign_return
    usd_value = (1.1 * NOTIONAL + usd_coupon) * exp(-0.08) - 1.1 * NOTIONAL * exp(-0.04)
    eur_value = NOTIONAL * exp(-0.02) + (eur_coupon - NOTIONAL) * exp(-0.04)
    reference = usd_value + FX_SPOT * eur_value

    with market() as ctx:
        swap = xccy(fixed, domestic)
        long = ctx.evaluate(qs.Trade(swap, TODAY), ["Value", "Sensitivities", "Cashflows"])
        coupons = long.cashflows[long.cashflows["type"].str.endswith("Coupon")]
        receipts = coupons.set_index("currency")["amount"]
        short = ctx.evaluate(qs.Trade(swap, TODAY, "PayShort")).price
        domestic_bump = ctx.evaluate(qs.Trade(xccy(fixed, domestic + 0.0001), TODAY)).price
        foreign_bump = ctx.evaluate(qs.Trade(xccy(fixed, domestic, 0.0021), TODAY)).price
    with market(fx=0.88) as stressed:
        lower_fx = stressed.evaluate(qs.Trade(swap, TODAY)).price

    code = "16" if fixed else "17"
    coupon_definition = "USD fixed at 3.5%" if fixed else "USD Term SOFR 3M projected at 4.5%"
    report(
        code,
        "Independent two-leg reconstruction",
        "Value on 24 Feb 2026. Pay USD 1.1m for EUR 1m at year one and reverse at year two. "
        f"Use one ACT/360 coupon per leg. Receive {coupon_definition} and pay EURIBOR 6M "
        "projected at 3% plus 20 bp. Project from annual discount ratios. Use continuous "
        "ACT/365 USD 4% and EUR 2% discounting with 1.10 USD per EUR.",
        "Signed coupons isolate projection and accrual. Discount each exchange in its own "
        "currency before converting. An incorrect initial exchange can distort the value "
        "even when both coupons are correct.",
        [
            ("USD coupon", "USD", usd_coupon, receipts["USD"], PRICE_TOL),
            ("EUR coupon", "EUR", eur_coupon, receipts["EUR"], PRICE_TOL),
            ("Domestic receiver", "USD", reference, long.price, PRICE_TOL),
            ("Domestic payer", "USD", -reference, short, PRICE_TOL),
        ],
    )
    report(
        code,
        "Coupon shocks and exchange rate stress",
        "Raise each coupon margin separately by 1 bp, using the fixed coupon rate for a fixed leg. "
        "Compare the PV change with the signed discounted accrual. Check automatic spot delta "
        "against the EUR leg PV and cut spot by 20% to 0.88 with all curves fixed.",
        "A positive foreign margin increases the payment. The spot shock is a translation "
        "test with static curves. It does not measure collateral basis movements or principal resets.",
        [
            (
                "USD rate +1 bp",
                "USD",
                110 * 365 / 360 * exp(-0.08),
                domestic_bump - long.price,
                PRICE_TOL,
            ),
            (
                "EUR margin +1 bp",
                "USD",
                -110 * 365 / 360 * exp(-0.04),
                foreign_bump - long.price,
                PRICE_TOL,
            ),
            ("Spot delta", "EUR", eur_value, dict(long.raw_sensitivities)["EUR/USD"], PRICE_TOL),
            ("Spot down 20%", "USD", usd_value + 0.88 * eur_value, lower_fx, PRICE_TOL),
        ],
    )


def fx_trade(strike=1.09, fixing=None, settlement=None, side="LongReceive"):
    contract = qs.FxForward(
        "FX",
        YEAR,
        "EUR",
        "USD",
        forward_price=strike,
        fixing_date=fixing,
        settlement_currency=settlement,
    )
    return qs.Trade(contract, TODAY - "1M", side, notional=NOTIONAL)


def forwards(report):
    fair = FX_SPOT * exp(USD_RATE - EUR_RATE)
    present_value = NOTIONAL * (fair - 1.09) * exp(-USD_RATE)
    with market() as ctx:
        base = ctx.evaluate(fx_trade(), ["Value", "FairRate", "Sensitivities"])
        par = ctx.evaluate(fx_trade(strike=fair)).price
        short = ctx.evaluate(fx_trade(side="PayShort")).price
        missing = qs.FxForward("POINTS", YEAR, "EUR", "USD", forward_points=0.01)
        rejected = rejected_price(
            lambda: ctx.evaluate(qs.Trade(missing, TODAY)), "contractual outright"
        )
    with market(fx=0.88) as ctx:
        stress = ctx.evaluate(fx_trade()).price
    with market(usd=-0.01) as ctx:
        negative = ctx.evaluate(fx_trade()).price
    report(
        "18",
        "Covered interest parity",
        "Buy EUR 1m against USD on 24 Feb 2027 at 1.09. On 24 Feb 2026 spot is 1.10 USD per EUR. "
        "Discount EUR at 2% and USD at 4%, continuous ACT/365. Use the ratio of discount factors "
        "for the outright and discount both currency legs separately for PV.",
        "The par strike is computed independently. A zero value at par and reversed sale price "
        "check strike application, settlement direction and position size.",
        [
            ("Fair outright", "USD/EUR", fair, base.fair_rate, RATIO_TOL),
            ("Buyer", "USD", present_value, base.price, PRICE_TOL),
            ("Par contract", "USD", 0.0, par, PRICE_TOL),
            ("Seller", "USD", -present_value, short, PRICE_TOL),
        ],
    )
    report(
        "18",
        "Spot, negative rates and missing terms",
        "Compare spot delta with the discounted EUR notional. Revalue at 0.88 USD per EUR "
        "or a USD rate of -1%, changing one input at a time. Submit 0.01 points without a "
        "contractual outright or original dealing spot. A rejection scores 1.",
        "Locked strike and market forward must remain distinct. The rate stress checks "
        "discount factors above one. The missing strike must block valuation.",
        [
            (
                "Spot delta",
                "EUR",
                NOTIONAL * exp(-0.02),
                dict(base.raw_sensitivities)["EUR/USD"],
                PRICE_TOL,
            ),
            (
                "Spot down 20%",
                "USD",
                NOTIONAL * (0.88 * exp(-0.02) - 1.09 * exp(-0.04)),
                stress,
                PRICE_TOL,
            ),
            (
                "USD rate at -1%",
                "USD",
                NOTIONAL * (1.10 * exp(-0.02) - 1.09 * exp(0.01)),
                negative,
                PRICE_TOL,
            ),
            ("Points alone rejected", "flag", 1, rejected, 0),
        ],
    )


def non_deliverable(report):
    past = TODAY - "1D"
    future = TODAY + "6M"
    forward = FX_SPOT * exp(0.02 * 181 / 365)

    def usd(fixing):
        return NOTIONAL * (fixing - 1.09) * exp(-0.04)

    def eur(fixing):
        return NOTIONAL * (fixing - 1.09) / fixing * exp(-0.02) * 1.10

    with market() as ctx:
        historical = ctx.evaluate(
            fx_trade(fixing=past, settlement="USD"), ["Value", "Sensitivities"]
        )
        today = ctx.evaluate(fx_trade(fixing=TODAY, settlement="USD")).price
        projected = ctx.evaluate(fx_trade(fixing=future, settlement="USD"), ["Value", "FairRate"])
        eur_fixed = ctx.evaluate(fx_trade(fixing=past, settlement="EUR")).price
        eur_float = ctx.evaluate(fx_trade(fixing=future, settlement="EUR")).price
        incomplete = rejected_price(
            lambda: fx_trade(fixing=past), "both fixing_date and settlement_currency"
        )
    report(
        "19",
        "Fixing date versus settlement date",
        "Buy EUR 1m at 1.09 with USD payment on 24 Feb 2027. On 24 Feb 2026 use 1.10 spot, "
        "a 1.14 fixing yesterday and continuous ACT/365 rates of 2% EUR and 4% USD. Project "
        "today at spot and the six-month fixing over 181 days by interest parity. Discount all payments for one year.",
        "The fixing determines the cash amount while delivery determines discounting. "
        "Mixing these dates changes the six-month result even when the final payment date is correct.",
        [
            ("Observed yesterday", "USD", usd(1.14), historical.price, PRICE_TOL),
            ("Fixing today", "USD", usd(1.10), today, PRICE_TOL),
            ("Six-month fixing", "USD/EUR", forward, projected.fair_rate, RATIO_TOL),
            ("Six-month fixing PV", "USD", usd(forward), projected.price, PRICE_TOL),
        ],
    )
    report(
        "19",
        "Settlement conversion and fixing risk",
        "Switch settlement to EUR. Divide the USD payoff by its fixing, discount at 2% and "
        "translate at current spot. Inspect spot sensitivity after a USD payoff fixes. Omit "
        "settlement currency with a specified fixing date. A rejection scores 1.",
        "A fixed USD amount has no EUR/USD exposure in USD reporting. The conversion tests "
        "distinguish the observed fixing from the reporting spot.",
        [
            ("Fixed EUR settlement", "USD", eur(1.14), eur_fixed, PRICE_TOL),
            ("Future EUR settlement", "USD", eur(forward), eur_float, PRICE_TOL),
            (
                "USD delta after fixing",
                "EUR",
                0.0,
                dict(historical.raw_sensitivities)["EUR/USD"],
                PRICE_TOL,
            ),
            ("Partial terms rejected", "flag", 1, incomplete, 0),
        ],
    )


def black_benchmark(spot, strike, carry, volatility, size, call=True):
    """Discount truncated lognormal moments using Python's independent normal CDF."""
    years = 365 / 360
    deviation = volatility * sqrt(years)
    forward = spot * exp(carry)
    discount = exp(-USD_RATE)
    sign = 1 if call else -1
    d1 = log(forward / strike) / deviation + deviation / 2
    d2 = d1 - deviation
    normal = NormalDist()
    probability = normal.cdf(sign * d2)
    first = forward * normal.cdf(sign * d1)
    second = forward**2 * exp(deviation**2) * normal.cdf(sign * (d1 + deviation))
    unit_price = sign * (first - strike * probability)
    variance = second - 2 * strike * first + strike**2 * probability - unit_price**2
    return {
        "price": size * discount * unit_price,
        "delta": size * discount * sign * first / spot,
        "vega": size * discount * forward * normal.pdf(d1) * sqrt(years),
        "stdev": size * discount * sqrt(variance),
    }


def fx_options(report):
    """Cover native FX analytics and exercise the binding separately."""
    from native_output import values

    call = black_benchmark(1.10, 1.10, 0.02, 0.20, NOTIONAL)
    put = black_benchmark(1.10, 1.10, 0.02, 0.20, NOTIONAL, call=False)
    stress = black_benchmark(0.88, 1.10, 0.02, 0.40, NOTIONAL, call=False)
    parity = NOTIONAL * 1.10 * (exp(-0.02) - exp(-0.04))
    report(
        "20",
        "Native FX option valuation and risk",
        "On 24 Feb 2026 price one-year EUR 1m options at spot and strike 1.10 USD per EUR, "
        "Black volatility 20% and continuous ACT/365 EUR and USD rates of 2% and 4%. "
        "Use ACT/360 for volatility. Compare Rust values and automatic derivatives "
        "with independent truncated lognormal moments and analytic Greeks.",
        "Call minus put must reproduce the deliverable forward. Delta measures USD change per "
        "unit of spot. Vega is scaled to one volatility percentage point.",
        [
            ("Call", "USD", call["price"], values["fx.call"], PRICE_TOL),
            ("Put", "USD", put["price"], values["fx.put"], PRICE_TOL),
            ("Call minus put", "USD", parity, values["fx.call"] - values["fx.put"], PRICE_TOL),
            ("Call delta", "EUR", call["delta"], values["fx.delta"], PRICE_TOL),
            ("Call vega", "USD/pt", call["vega"] / 100, values["fx.vega"] / 100, PRICE_TOL),
        ],
    )

    with market(volatility=0.20) as ctx:
        option = qs.FxOption("FX", YEAR, 1.10, "Call", "EUR", "USD")
        try:
            premium = ctx.evaluate(qs.Trade(option, TODAY, notional=NOTIONAL)).price
        except qs.QuantSupportValueError as exc:
            if exc.code != "missing_value" or "Value not set error: FX pair" not in str(exc):
                raise
            accessible = 0
            issue = (
                "The Python trade builder omits the FX pair. Pricing stops with a missing "
                "FX pair error before entering the native pricer. Block Python use pending "
                "repair and a successful price reconciliation."
            )
        else:
            accessible = int(abs(premium - values["fx.call"]) <= PRICE_TOL)
            issue = (
                "The binding must return the same premium as the Rust call within USD 0.0000001. "
                "Block use if the interface check fails."
            )
    report(
        "20",
        "Extreme markets and integration",
        "Set volatility to zero for the call and compare with discounted intrinsic value. "
        "Reprice the put at 0.88 spot and 40% volatility. Separately require the Python "
        "API to reproduce the native base call within USD 0.0000001. Score 1 for a match.",
        issue,
        [
            ("Zero volatility call", "USD", max(parity, 0), values["fx.zero"], PRICE_TOL),
            ("Stressed put", "USD", stress["price"], values["fx.stress"], PRICE_TOL),
            ("Python price available", "flag", 1, accessible, 0),
        ],
    )


def equity_forward(report):
    forward = 100 * exp(FINANCING)
    discount = exp(-USD_RATE)
    expected = discount * (forward - 100)
    instrument = qs.EquityForward("EQUITY", EQUITY, YEAR, 100.0, "USD")
    trade = qs.Trade(instrument, TODAY)
    with market() as ctx:
        base = ctx.evaluate(trade, ["Value", "FairRate", "Sensitivities"])
        par = qs.EquityForward("PAR", EQUITY, YEAR, forward, "USD")
        par_value = ctx.evaluate(qs.Trade(par, TODAY)).price
        sold = ctx.evaluate(qs.Trade(instrument, TODAY, "PayShort", notional=10)).price
    with market(equity=70.0) as ctx:
        selloff = ctx.evaluate(trade).price
    with market(equity=None) as ctx:
        missing = rejected_price(lambda: ctx.evaluate(trade), "not found in fixings data")
    risk = dict(base.raw_sensitivities)
    report(
        "21",
        "Cash and carry with separate curves",
        "On 24 Feb 2026 use USD 100 spot and strike, no dividends and one year to delivery. "
        "Apply 5% continuous financing to spot. Discount the difference between the resulting "
        "forward and strike at the collateral rate of 4%. Both rates use ACT/365.",
        "Separate financing and collateral rates distinguish carry from discounting. "
        "The ten-unit short reverses the buyer and scales the value.",
        [
            ("Fair forward", "USD", forward, base.fair_rate, RATIO_TOL),
            ("One-unit buyer", "USD", expected, base.price, RATIO_TOL),
            ("Par value", "USD", 0.0, par_value, RATIO_TOL),
            ("Ten-unit seller", "USD", -10 * expected, sold, RATIO_TOL),
        ],
    )
    report(
        "21",
        "Differentiation and spot dependency",
        "Sum pillar derivatives along each curve. For a one-year tenor, a unit financing-rate "
        "change has derivative equal to the discounted forward and the collateral derivative "
        "is minus PV. Reduce spot to USD 70, then omit it. A rejection scores 1.",
        "Delta equals the financing growth factor times the collateral discount. "
        "The omission test guards against using stale or implicit spot observations.",
        [
            ("Spot delta", "units", exp(0.01), risk["EQ:SPX"], RATIO_TOL),
            (
                "Financing +1 bp, linear",
                "USD",
                forward * discount * 0.0001,
                sum(v for k, v in risk.items() if "USD_EQ:" in k) * 0.0001,
                RATIO_TOL,
            ),
            (
                "Collateral +1 bp, linear",
                "USD",
                -expected * 0.0001,
                sum(v for k, v in risk.items() if "USD_SOFR" in k) * 0.0001,
                RATIO_TOL,
            ),
            ("Spot down 30%", "USD", discount * (70 * exp(0.05) - 100), selloff, RATIO_TOL),
            ("Missing spot rejected", "flag", 1, missing, 0),
        ],
    )


def equity_option(payoff="Call", expiry=YEAR):
    return qs.Trade(qs.EquityOption("SPX", EQUITY, expiry, 100.0, payoff), TODAY)


def equity_analytics(report):
    call = black_benchmark(100, 100, 0.05, 0.20, 1.0)
    put = black_benchmark(100, 100, 0.05, 0.20, 1.0, call=False)
    forward_pv = exp(-0.04) * 100 * expm1(0.05)
    with market(volatility=0.20) as ctx:
        buy = ctx.evaluate(equity_option(), ["Value", "Sensitivities"])
        sell = ctx.evaluate(equity_option("Put")).price
        risk = dict(buy.raw_sensitivities)
    with market(volatility=0.0) as ctx:
        zero_call = ctx.evaluate(equity_option()).price
        zero_put = ctx.evaluate(equity_option("Put")).price
    with market(volatility=0.60, equity=70.0) as ctx:
        stress_put = ctx.evaluate(equity_option("Put")).price
    report(
        "22",
        "Independent Black benchmark and parity",
        "Price one unit, 24 Feb 2026 to 24 Feb 2027, at USD 100 spot and strike, zero dividends, "
        "5% continuous financing and 4% collateral discounting on ACT/365. Use ACT/360 for "
        "20% Black volatility. Compute truncated lognormal moments with the Python normal CDF.",
        "Parity tests the distinct financing and discounting curves. Analytic delta and "
        "vega test derivatives with strike held fixed. One volatility point is 0.01.",
        [
            ("Call", "USD", call["price"], buy.price, RATIO_TOL),
            ("Put", "USD", put["price"], sell, RATIO_TOL),
            ("Call minus put", "USD", forward_pv, buy.price - sell, RATIO_TOL),
            ("Call delta", "units", call["delta"], risk["EQ:SPX"], RATIO_TOL),
            (
                "Call vega",
                "USD/pt",
                call["vega"] / 100,
                risk["EquityCall_USD_SPX_1Y_Absolute_100"] / 100,
                RATIO_TOL,
            ),
        ],
    )
    report(
        "22",
        "Deterministic limit and market stress",
        "Set all volatility quotes to zero and compare against forward intrinsic value, "
        "discounted at 4%. Then cut spot to USD 70 and raise volatility to 60%, retaining "
        "the strike and expiry of the base put.",
        "With zero volatility, carry gives the call a positive value at spot equal to "
        "strike. The joint stress checks a large downside move at elevated volatility.",
        [
            ("Zero volatility call", "USD", forward_pv, zero_call, RATIO_TOL),
            ("Zero volatility put", "USD", 0.0, zero_put, RATIO_TOL),
            (
                "Stressed put",
                "USD",
                black_benchmark(70, 100, 0.05, 0.60, 1.0, False)["price"],
                stress_put,
                RATIO_TOL,
            ),
        ],
    )


def equity_monte_carlo(report):
    """Use ex ante standard errors from the exact discounted payoff variance."""
    statistics = {
        name: black_benchmark(100, 100, 0.05, 0.20, 1.0, call=name == "Call")
        for name in ("Call", "Put")
    }
    premium_checks = []
    prices = {}
    for count in (4096, 65536):
        with market(paths=count) as ctx:
            for name, reference in statistics.items():
                prices[name] = ctx.evaluate(equity_option(name)).price
                premium_checks.append(
                    (
                        f"{name}, {count:,} paths",
                        "USD",
                        reference["price"],
                        prices[name],
                        4 * reference["stdev"] / sqrt(count),
                    )
                )
            if count == 65536:
                terminals = ctx.simulation(EQUITY).paths()[str(YEAR)].tolist()
                off_grid = rejected_price(
                    lambda: ctx.evaluate(equity_option(expiry=TODAY + "6M")),
                    "no observation at expiry",
                )
    discount = exp(-USD_RATE)
    path_call = discount * fsum(max(spot - 100, 0) for spot in terminals) / len(terminals)
    mean_spot = fsum(terminals) / len(terminals)
    with market(paths=65536) as ctx:
        repeated = ctx.evaluate(equity_option()).price

    # Replicate each path budget independently of the seed used for the base prices.
    errors_by_size = {}
    standardized = []
    for count in (4096, 65536):
        errors = []
        for seed in range(101, 117):
            with market(paths=count, seed=seed) as ctx:
                error = ctx.evaluate(equity_option()).price - statistics["Call"]["price"]
                errors.append(error)
                standardized.append(abs(error) * sqrt(count) / statistics["Call"]["stdev"])
        errors_by_size[count] = sqrt(fsum(error**2 for error in errors) / len(errors))
    premium_checks.append(("Worst call error", "std. err.", 0.0, max(standardized), 4.0))
    report(
        "31",
        "Sampling error versus exact premiums",
        "Use one step from 24 Feb 2026 to 24 Feb 2027, USD 100 spot and strike, "
        "continuous ACT/365 financing 5% and collateral 4%, no dividends, ACT/360 volatility 20%. "
        "Limit seed 42 prices to four exact standard errors from lognormal moments. "
        "Repeat calls with seeds 101 to 116 at both sizes and test the largest standardized error.",
        f"Across 16 seeds, call root mean square error drops from USD {errors_by_size[4096]:.4f} "
        f"to USD {errors_by_size[65536]:.4f}. Theory predicts a fourfold reduction. "
        "The runs at the two sizes share draws for each seed.",
        premium_checks,
    )
    report(
        "31",
        "Payoff reconstruction and simulation grid",
        "Use 65,536 terminal prices. Compare mean spot with the carry forward within four "
        "lognormal standard errors. Average discounted positive payoffs and check parity "
        "on the same paths. Repeat the seed in a fresh market. A rejected six-month expiry "
        "outside the annual grid scores 1.",
        "Payoff reconstruction separates valuation error from simulation error. "
        "A repeatable seed is useful for regression testing. The engine requires an actual observation at expiry.",
        [
            (
                "Mean terminal spot",
                "USD",
                100 * exp(0.05),
                mean_spot,
                4 * 100 * exp(0.05) * sqrt(expm1(0.20**2 * 365 / 360) / 65536),
            ),
            ("Rebuilt call", "USD", path_call, prices["Call"], RATIO_TOL),
            (
                "Pathwise parity",
                "USD",
                discount * (mean_spot - 100),
                prices["Call"] - prices["Put"],
                RATIO_TOL,
            ),
            ("Repeated call", "USD", prices["Call"], repeated, 0.0),
            ("Off-grid expiry rejected", "flag", 1, off_grid, 0),
        ],
    )


def digital_value(ctx, level, width=None):
    """Value a digital payment using either automatic or explicit smoothing."""
    code = f"note = 0; level = {level}; "
    if width is None:
        code += (
            'if level > 100 { note pays 1000 on "2027-02-24"; } '
            'else { note pays 0 on "2027-02-24"; }'
        )
    else:
        code += f'note pays fif(level - 100, 1000, 0, {width}) on "2027-02-24";'
    script = {
        "name": "DIGITAL",
        "currency": "USD",
        "result_variable": "note",
        "events": [{"date": str(TODAY), "code": code}],
        "models": [
            {
                "market_index": "SOFR",
                "model": {"Lgm": {"lambda": 0.05, "parameter_source": {"Fixed": {"sigma": 0.0}}}},
            }
        ],
    }
    return ctx.evaluate_script(script, n_paths=2, seed=917)["note"]


def scripted_digital(report):
    def row(ctx, level, fraction, width=None):
        return (
            f"Level {level:g}",
            "USD",
            1000 * fraction * exp(-0.04),
            digital_value(ctx, level, width),
            RATIO_TOL,
        )

    with market() as ctx:
        explicit = [
            row(ctx, level, weight, 1)
            for level, weight in (
                (99.0, 0.0),
                (99.75, 0.25),
                (100.0, 0.50),
                (100.25, 0.75),
                (101.0, 1.0),
            )
        ]
        automatic = [
            row(ctx, level, weight)
            for level, weight in (
                (98.0, 0.0),
                (99.5, 0.25),
                (100.0, 0.5),
                (100.5, 0.5 + 0.5 / 2.01),
            )
        ]
        invalid = rejected_price(lambda: digital_value(ctx, 100, 0), "positive smoothing width")
        automatic.append(("Zero width rejected", "flag", 1, invalid, 0))
    report(
        "24",
        "Fixed-width digital payment",
        "On 24 Feb 2026 set deterministic levels around 100. Pay USD 1,000 in one year "
        "using the explicit smoothing function with width 1. Use continuous ACT/365 SOFR "
        "at 4% and LGM with zero volatility and mean reversion 0.05, two paths, seed 917. "
        "Discount the independent linear weights 0, 0.25, 0.5, 0.75 and 1.",
        "At the trigger the smoothed payment is USD 500 before discounting. The contractual "
        "strict inequality would pay zero. Never use a smoothed value to determine settlement.",
        explicit,
    )
    report(
        "24",
        "Automatic smoothing and invalid width",
        "Evaluate the same digital using an ordinary greater-than conditional. The default width "
        "is 2% of the larger of the level and 100. The linear weight is one half plus the "
        "level difference divided by width, clipped to the unit interval. A rejected explicit "
        "width of zero scores 1.",
        "The adaptive width reaches 2.01 at 100.5, slightly reducing the upper payment. "
        "These deterministic probes test the branch and discounting, leaving stochastic "
        "exercise rules and calibrated market dynamics outside their scope.",
        automatic,
    )


def run(report):
    cross_currency(report, fixed=True)
    cross_currency(report, fixed=False)
    forwards(report)
    non_deliverable(report)
    fx_options(report)
    equity_forward(report)
    equity_analytics(report)
    equity_monte_carlo(report)
    scripted_digital(report)
