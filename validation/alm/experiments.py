"""Reprice the tutorial's mortgage book and archive the observations used by MDD-39.

The teaching example performs no validation. This driver rebuilds the policy
under small perturbations, full stresses and independent scrambles. The
offline arithmetic in benchmarks.py uses the resulting data without a wheel.
"""

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import quantsupport as qs

from benchmarks import BUDGET, BUCKETS, CASES, FLOOR, MARGINS, REPORTS, SEED_PAIRS, SENSITIVITIES


def reprice(study: dict[str, Any], paths: int, rate_seed: int = 73,
            sales_seed: int = 41, **shifts: float) -> pd.DataFrame:
    """Rebuild the quote store and all rules with additive changes to the chosen inputs."""
    move = dict.fromkeys((key for key, _, _ in SENSITIVITIES), 0.0)
    assert shifts.keys() <= move.keys()
    move.update(shifts)
    euribor, liquidity = study["euribor"], study["liquidity"]
    quotes = []
    for node in study["snapshot"]["quotes"]["quotes"]:
        curve = "benchmark_shift" if "EURIBOR12m" in node["identifier"] else "liquidity_shift"
        quotes.append(dict(node, mid=node["mid"] + move[curve]))
    model = qs.SimulationConfiguration.from_dict({
        "market_index": "EURIBOR12m", "horizon": "12M", "n_paths": paths, "seed": rate_seed,
        "model": {"Lgm": {
            "lambda": study["rate_model"]["lambda"] + move["mean_reversion"],
            "parameter_source": {"Fixed": {"sigma": study["rate_volatility"] + move["rate_volatility"]}},
        }},
    })
    market = qs.PricingContext(
        qs.QuoteStore.from_dict({"reference_date": REPORTS[0], "quotes": quotes}),
        study["curves"], fixings=study["fixings"], anchor_fixings=True, simulations=[model],
        csa_policy=qs.SingleCurveCSADiscountPolicy(study["eur"], euribor),
    )

    # Registration snapshots the production and prepayment rules on the signed book.
    mortgages = study["mortgages"]
    production = qs.LogNormalOrigination(
        study["monthly_volume"] + move["monthly_volume"],
        study["volume_growth"] + move["volume_growth"],
        study["volume_volatility"] + move["volume_volatility"], sales_seed, frequency="Monthly",
    )
    for key, (share, coupons, margin) in zip(MARGINS, study["offers"], strict=True):
        terms = qs.MakeLoan(
            tenor="25Y", currency=study["eur"], coupons=coupons, payment_frequency="Monthly",
            fixing_frequency="Annual", repayment=study["repayment"],
        )
        price = qs.FTPPricing(euribor, liquidity, margin + move["mortgage_margins"] + move[key])
        production.add_template(share, terms, price)
    mortgages.set_origination(production)
    reviews = [(date, cpr + move["cpr_shift"] + move[f"cpr_q{quarter}"])
               for quarter, (date, cpr) in enumerate(zip(study["quarter_starts"], study["annual_cpr"],
                                                         strict=True), 1)]
    mortgages.set_prepayment_model(
        qs.PrepaymentModelConfiguration.dated_annual_cpr(reviews), qs.DayCounter.Actual365, REPORTS[1:]
    )
    borrowing = qs.MatchedFundingOrigination()
    borrowing.add_template(
        1.0, study["funding_terms"], qs.FTPPricing(euribor, liquidity, move["funding_margin"])
    )
    treasury = qs.Portfolio("Treasury", currency=study["eur"])
    treasury.set_origination(borrowing)
    forecast = qs.ALMSimulation(euribor, REPORTS[-1], reports=REPORTS[:-1], roll_down=[liquidity])
    forecast.add_portfolio(mortgages, keep_trades=False)
    forecast.add_portfolio(treasury, keep_trades=False)
    # Match the tutorial’s observation grid when repricing the recorded path risks.
    forecast.record_fixings(euribor, [REPORTS[0], REPORTS[3]])
    with market:
        return forecast.simulate().earnings.to_frame()


def sensitivity_checks(study: dict[str, Any]) -> pd.DataFrame:
    """Use paired central differences on precisely the paths used by reverse mode."""
    gradient = study["gradient"]
    paths = study["risk_paths"]
    base = study["risk"].income
    directions = {
        "benchmark_shift": gradient.filter(like="curve.EURIBOR12m.").sum(),
        "liquidity_shift": gradient.filter(like="curve.OTHER:EUR-LP.").sum(),
        "rate_volatility": gradient["model.EURIBOR12m.sigma[0]"],
        "mean_reversion": gradient["model.EURIBOR12m.mean_reversion"],
        "monthly_volume": gradient["Mortgages.initial_volume"],
        "volume_growth": gradient["Mortgages.drift"],
        "volume_volatility": gradient["Mortgages.volatility"],
        "funding_margin": gradient["Treasury.template[0].margin"],
        "mortgage_margins": gradient.filter(like="Mortgages.template").sum(),
        "cpr_shift": gradient.filter(like="Mortgages.cpr[").sum(),
    }
    for index, key in enumerate(MARGINS):
        directions[key] = gradient[f"Mortgages.template[{index}].margin"]
    for number, date in enumerate(study["quarter_starts"], 1):
        directions[f"cpr_q{number}"] = gradient[f"Mortgages.cpr[{date}]"]
    displayed = {
        "benchmark_shift": "Euribor curve", "funding_margin": "Funding spread",
        "mortgage_margins": "Mortgage margins", "cpr_shift": "All CPR points",
        "monthly_volume": "Monthly volume", "volume_growth": "Volume growth",
        "volume_volatility": "Sales volatility", "rate_volatility": "Rate volatility",
    }
    checks = []
    for key, shock, amount in SENSITIVITIES:
        step = 10.0 if key == "monthly_volume" else 1e-6
        impact = directions[key] * amount
        if key in displayed:
            assert abs(impact - study["impacts"][displayed[key] + " " + shock]) < 1e-8
        upper = reprice(study, paths, **{key: step}).groupby("scenario").nii.sum().mean()
        lower = reprice(study, paths, **{key: -step}).groupby("scenario").nii.sum().mean()
        checks.append({
            "parameter": key, "shock": shock, "step": step, "paths": paths,
            "AD_EUR": impact, "central_EUR": (upper - lower) * amount / (2 * step),
            "up_EUR": (upper - base) * amount / step, "down_EUR": (base - lower) * amount / step,
            "upper_mean": upper, "lower_mean": lower,
        })
        print(f"  {key} | AD {impact:.8f} | central {checks[-1]['central_EUR']:.8f}", flush=True)
    return pd.DataFrame(checks)


def annual_metrics(rows: pd.DataFrame) -> dict[str, float]:
    """Summarize complete annual paths, with the empirical left quantile and strict shortfalls."""
    totals = rows.groupby("scenario")[["nii", "after_liquidity_and_hedges"]].sum()
    income = totals.nii
    p05 = np.quantile(income, 0.05, method="inverted_cdf")
    return {
        "mean_NII": income.mean(), "p05": p05, "miss_pct": 100 * (income < BUDGET).mean(),
        # A zero in this field denotes an empty set of misses. Report it as N/A.
        "loss_if_miss": BUDGET - income[income < BUDGET].mean() if (income < BUDGET).any() else 0.0,
        "after_LP": totals.after_liquidity_and_hedges.mean(), "clears_floor": int(p05 >= FLOOR),
    }


def stress_runs(study: dict[str, Any]) -> pd.DataFrame:
    """Compare the two tutorial projections and the other four Rust cases at 1,024 paths."""
    metrics = []
    for case, changes in CASES.items():
        if not changes:
            rows = study["earnings"]
        elif "benchmark_shift" in changes:
            # Exercise the user's scenario overlay separately from direct curve rebuilding.
            rows = study["stressed_rows"]
        else:
            rows = reprice(study, study["paths"], **changes)
        values = annual_metrics(rows)
        if not changes or "benchmark_shift" in changes:
            label = "Rates +10 bp" if changes else "Plan"
            shown = study["summary"].loc[label]
            for field, column in (("mean_NII", "Mean NII (€)"), ("p05", "P05 NII (€)"),
                                  ("miss_pct", "Below budget (%)")):
                assert abs(values[field] - shown[column]) < 1e-8
        metrics.append({"case": case, **values, "change": values["mean_NII"] - study["expected_nii"]})
        print(f"  {case} | mean {values['mean_NII']:.2f} | P05 {values['p05']:.2f}", flush=True)
    return pd.DataFrame(metrics)


def sample_runs(study: dict[str, Any], stresses: pd.DataFrame) -> pd.DataFrame:
    """Repeat the decision with larger samples and paired, independent randomizations."""
    observations = []
    pairs = [(73, 41, count) for count in (128, 512, 1024, 2048)]
    pairs.extend((rates, sales, 1024) for rates, sales in SEED_PAIRS)
    for rates, sales, paths in pairs:
        for shift in (0, 10):
            if (rates, sales, paths) == (73, 41, 1024):
                selection = stresses.iloc[-1 if shift else 0]
                metrics = selection.drop(["case", "change"]).to_dict()
            else:
                rows = reprice(study, paths, rates, sales, benchmark_shift=shift * 1e-4)
                metrics = annual_metrics(rows)
            print(f"  rates {rates}, sales {sales}, {paths} paths, +{shift} bp | "
                  f"mean {metrics['mean_NII']:.2f} | P05 {metrics['p05']:.2f}", flush=True)
            observations.append({
                "paths": paths, "rate_seed": rates, "volume_seed": sales, "shift_bp": shift, **metrics
            })
    return pd.DataFrame(observations)


def exposure_tables(study: dict[str, Any]) -> dict[str, pd.DataFrame]:
    """Recover gross and net ladders and check every path before averaging or bucketing."""
    selected = study["downside_path"]
    tables = {}
    diagnostics, residuals = [], []
    for label, field in [("repricing", "mortgage_ir"), ("funding", "mortgage_due")]:
        table = study[field]
        assert list(table.columns) == list(BUCKETS)
        tables[label + "_mortgages"] = (table * 1e6).rename_axis("date").reset_index()
    for instant in study["reports"]:
        bands = study["cube"].liquidity_bands(report_date=instant.date())
        dates = [instant + pd.DateOffset(months=n) for n in (1, 3, 6, 12, 24, 60, 120, 240, 360)]
        assert bands.maturity.min() > instant and bands.maturity.max() <= dates[-1]
        exact = bands.groupby(["scenario", "maturity", "measure"]).amount.sum().unstack(fill_value=0)
        principal = exact.contractual_inflow - exact.contractual_outflow
        # The longest opening loan has one instalment left on each 15th
        # through January 2056. One additional mortgage expires tomorrow.
        expected = pd.date_range(instant, "2056-01-15", freq=pd.DateOffset(months=1))[1:]
        if instant == study["reports"][0]:
            expected = expected.insert(0, instant + pd.Timedelta(days=1))
        assert exact.index.equals(pd.MultiIndex.from_product([range(study["paths"]), expected]))
        assert np.isfinite(exact.to_numpy()).all()
        residuals.append({
            "date": instant, "paths": study["paths"], "observations": len(exact),
            "max_funding": principal.abs().max(), "max_repricing": exact.repricing_gap.abs().max(),
        })
        if instant not in study["checkpoints"]:
            continue
        bands["bucket"] = pd.DatetimeIndex(dates).searchsorted(bands.maturity, side="left")
        earnings = study["earnings"].loc[study["earnings"].date == instant]
        for gross in (True, False):
            flows = bands.loc[bands.portfolio == "Mortgages"] if gross else bands
            rows = earnings.loc[earnings.portfolio == "Mortgages"] if gross else earnings
            grouped = flows.groupby(["scenario", "bucket", "measure"]).amount.sum().unstack(fill_value=0)
            closing = rows.groupby("scenario")[["loans", "deposits"]].sum()
            net = grouped.contractual_inflow - grouped.get("contractual_outflow", 0.0)
            for label, amounts in (("repricing", grouped.repricing_gap), ("funding", net)):
                totals = amounts.unstack(fill_value=0).reindex(columns=range(9), fill_value=0.0)
                assert totals.index.tolist() == list(range(study["paths"]))
                if not gross:
                    column = "IR (€)" if label == "repricing" else "Funding (€)"
                    assert abs(study["largest_gap"].at[instant, column] - totals.abs().max().max()) < 1e-7
                for sample, values in [("mean", totals.mean()), ("selected", totals.loc[selected])]:
                    diagnostics.append({
                        "date": instant, "measure": label if gross else "net_" + label, "sample": sample,
                        "max_balance_error": (totals.sum(axis=1) - closing.loans + closing.deposits).abs().max(),
                        **dict(zip(BUCKETS, values, strict=True))
                    })
    tables["buckets"] = pd.DataFrame(diagnostics)
    tables["matching"] = pd.DataFrame(residuals)
    return tables


def rate_tables(study: dict[str, Any]) -> dict[str, pd.DataFrame]:
    """Collect original accruals and balances for the mean and for the selected downside path."""
    result = {}
    selected = study["downside_path"]
    sales = study["sales"]
    tables = []
    for sample in ("mean", "selected"):
        book = pd.DataFrame(index=study["reports"])
        for name, rows in (("plan", study["earnings"]), ("runoff", study["existing_rows"])):
            if sample == "selected":
                rows = rows.loc[rows.scenario == selected]
            loans = rows.loc[rows.portfolio == "Mortgages"].groupby("date").mean(numeric_only=True)
            debt = rows.loc[rows.portfolio == "Treasury"].groupby("date").mean(numeric_only=True)
            for column in ["loans", "originations", "redemptions", "ordinary_prepayment", "income"]:
                book[f"{name}_{column}"] = loans[column]
            book[f"{name}_debt"] = debt.deposits - debt.loans
            book[f"{name}_gross_debt"] = debt.deposits
            book[f"{name}_invested"] = debt.loans
            book[f"{name}_adjustment"] = debt.benchmark_adjustment
            book[f"{name}_debt_spread"] = -debt.income
            book[f"{name}_benchmark"] = debt.benchmark_funding
            book[f"{name}_lp"] = debt.liquidity_premium
        issued = sales if sample == "mean" else sales.loc[sales.scenario == selected]
        book["offered_interest"] = (issued.principal * issued.customer_rate).groupby(issued.date).sum()
        if sample == "mean":
            book["offered_interest"] /= study["paths"]
        book["sample"] = sample
        tables.append(book.rename_axis("date").reset_index())
    result["monthly_book"] = pd.concat(tables, ignore_index=True)
    plotted = pd.concat([study["client_rates"].add_prefix("client_"),
                         study["funding_rates"].add_prefix("funding_"),
                         study["lp_rates"].add_prefix("lp_")], axis=1)
    result["rates"] = plotted.rename_axis("date").reset_index()
    return result


def production_table(study: dict[str, Any]) -> pd.DataFrame:
    """Check all issue-level allocations and cash balances before averaging by date."""
    sales = study["sales"]
    group = ["date", "scenario"]
    amounts = sales.pivot(index=group, columns="template_index", values="principal")
    assert len(amounts) == 12 * study["paths"] and list(amounts.columns) == [0, 1, 2]
    assert (amounts > 0).all().all()
    shares = amounts.div(amounts.sum(axis=1), axis=0)
    loans = study["lending"].set_index(group).sort_index()
    debt = study["funding"].set_index(group).sort_index()
    stock = loans.loans.groupby(level="scenario").shift(1)
    totals = pd.DataFrame(index=amounts.index)
    totals["sales"] = amounts.sum(axis=1)
    for index, name in enumerate(("floating", "fixed", "mixed")):
        totals[name] = amounts[index]
    totals["sales_error"] = totals.sales - loans.originations
    totals["allocation_error"] = (shares - [0.30, 0.20, 0.50]).abs().max(axis=1)
    totals["stock_error"] = loans.loans - stock + loans.redemptions + loans.ordinary_prepayment - loans.originations
    totals["funding_error"] = debt.deposits - debt.loans - loans.loans
    totals["prepaid"] = loans.ordinary_prepayment
    totals["eligible"] = stock - loans.redemptions
    errors = [name for name in totals if name.endswith("_error")]
    monthly = totals.drop(columns=errors).groupby(level="date").mean()
    monthly[errors] = totals[errors].abs().groupby(level="date").max()
    monthly["expected_sales"] = study["plan"]["Expected sales (EUR)"]
    monthly["annual_cpr"] = study["plan"]["Annual CPR (%)"] / 100
    return monthly.reset_index()


def reporting_tables(study: dict[str, Any]) -> dict[str, pd.DataFrame]:
    """Capture each plotted statistic and the lower-level inputs to the offline comparisons."""
    outcomes = pd.DataFrame({
        "nii_plan": study["annual_nii"], "nii_stress": study["stressed_nii"],
        "nii_runoff": study["existing_rows"].groupby("scenario").nii.sum(),
        "income": study["lending"].groupby("scenario").income.sum(),
        "benchmark": study["funding"].groupby("scenario").benchmark_funding.sum(),
        "adjustment": study["funding"].groupby("scenario").benchmark_adjustment.sum(),
        "debt_spread": -study["funding"].groupby("scenario").income.sum(),
        "lp": study["funding"].groupby("scenario").liquidity_premium.sum(),
        "after_lp": study["earnings"].groupby("scenario").after_liquidity_and_hedges.sum(),
    })
    paths = study["cumulative"].T * 1000
    paths.columns = REPORTS
    cone = pd.DataFrame(study["percentiles"].T * 1000, columns=["P05", "P25", "P50", "P75", "P95"])
    cone.insert(0, "date", REPORTS)
    cone["Mean"] = paths.mean(axis=0).to_numpy()
    cone["selected"] = paths.loc[study["downside_path"]].to_numpy()
    contracts = study["contracts"].copy()
    contracts["switch"] = [
        (pd.Timestamp(row.origination) + pd.DateOffset(months=row.fixed_months)).date().isoformat()
        if row.profile == "Mixed" else "" for row in contracts.itertuples()
    ]
    deals = study["issues"]
    error = deals.customer_rate - deals.benchmark - deals.liquidity_premium - deals.margin
    selected_rates = study["downside_rates"]
    assert selected_rates.index.strftime("%Y-%m-%d").tolist() == [REPORTS[0], REPORTS[3]]
    stats = pd.DataFrame([{
        "ad_paths": study["risk_paths"], "ad_income": study["risk"].income,
        "downside_path": study["downside_path"], "already_indexed": study["already_indexed"],
        "conversions": study["conversions"], "extra_debt": study["extra_debt"],
        "max_quote_error": error.abs().max(),
        "opening_reset": selected_rates.iloc[0], "april_reset": selected_rates.iloc[1],
        "sales_count": len(study["sales"]), "reported_runoff": study["stock"].nii.sum(),
        "extra_nii": study["growth"].nii.sum(), "extra_lp": study["growth"].liquidity_premium.sum(),
    }])
    waterfall = pd.DataFrame({"component": study["labels"], "EUR": study["amounts"] * 1000})
    return {
        "mortgages": contracts, "controls": stats, "scenarios": outcomes.reset_index(),
        "nii_paths": paths.reset_index(), "nii_cone": cone, "production": production_table(study),
        "waterfall": waterfall, **rate_tables(study), **exposure_tables(study),
    }


def collect_evidence(study: dict[str, Any], directory: Path) -> pd.DataFrame:
    """Retain the complete tutorial and explicitly separate its validation reruns."""
    assert study["dates"] == REPORTS and study["paths"] == 1024 and study["risk_paths"] == 128
    assert study["budget"] == BUDGET and list(study["buckets"]) == list(BUCKETS)
    tables = reporting_tables(study)
    for name, table in tables.items():
        table.to_csv(directory / f"{name}.csv", index=False, date_format="%Y-%m-%d")
    # Release the full dated ladder before running up to 2,048 new paths.
    # Repricing needs the original signed contracts, curves and assumptions.
    del study["cube"], study["bands"]
    print("Checking 17 local shocks at 128 paths.", flush=True)
    sensitivities = sensitivity_checks(study)
    sensitivities.to_csv(directory / "sensitivities.csv", index=False)
    print("Repricing the six annual cases from the Rust walkthrough.", flush=True)
    stresses = stress_runs(study)
    stresses.to_csv(directory / "stresses.csv", index=False)
    print("Measuring path-count and randomization effects.", flush=True)
    samples = sample_runs(study, stresses)
    samples.to_csv(directory / "samples.csv", index=False)
    return samples
