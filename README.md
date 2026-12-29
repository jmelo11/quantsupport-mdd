# QuantSupport · Model development documents

ALM MDD-39 v0.4 · Hull–White MDD-26 v0.5 · Base register v0.4 · 29 December 2026 · Draft for independent validation

This repository contains 38 model development documents and one contract specification in English. Each PDF stands on its own. For products with alternative valuation methods, the product and the method together identify the document. MDD-39 identifies its two feature revisions separately. The base papers refer to [QuantSupport revision cf113f7f](https://github.com/jmelo11/quantsupport/tree/cf113f7fb3a077482f9bd4e3616cb0431cce926f).

The inventory covers the 20 trade types in the reference implementation, scripted payments and shared methods for calibration, simulation and risk. The equity futures component records contract terms and computes the notional. CS-23 documents that limited functionality. An institution must obtain a separate pricing and margin methodology before using this product for valuation.

## Asset and liability management

[Net interest income simulation and sensitivities (PDF)](docs/MDD-39-asset-and-liability-management-net-interest-income-simulation-and-sensitivities.pdf) · [Procedures and reproduction](validation/alm/) · [179 checks](evidence/alm/inventory.csv) · [202 named tests](evidence/alm/test-map.csv) · [Executed notebook](https://github.com/jmelo11/quantsupport-python/blob/f628dab25bb511d0f960f7a7495feb8398444835/examples/alm/stochastic_alm.ipynb)

**Does the mortgage plan earn enough after funding?** Treasury borrows or places cash against each signed repayment. The benchmark ends at the earlier of the next fixing and repayment. Liquidity runs to repayment. On the synthetic EUR 12 million book, new production contributes EUR 15,465.84 after liquidity. On 1,024 paths, raising Euribor 10 bp lowers fifth-percentile NII from EUR 119,358 to EUR 110,697. Twenty stressed paths miss the EUR 110,000 budget. At 2,048 paths the stressed fifth percentile is EUR 110,799. Across four fresh seed pairs it clears budget by [EUR 665 to EUR 754](evidence/alm/study/samples.csv).

The walkthrough compares the plan with run-off, separates the cost of funding new production and maps repricing and refinancing at five dates. User code calculates the distribution from the scenario rows. The [validation procedure](validation/alm/experiments.py) runs additional stresses, finite differences and randomizations, retaining [unrounded results](evidence/alm/study/). Sections 18–20 review dependency direction, coupling, simplicity and testability. Sections 22–35 report all 179 final comparisons, the [registration-order correction](evidence/alm/registration-order.csv) and six [earlier regressions](evidence/alm/regressions.txt). The separate one-reset benchmark had [nine breaches at 4,096 paths](evidence/alm/precision.csv) and none at 65,536 with unchanged limits.

All 202 named tests passed locally. The [dated checks](evidence/alm/study/matching.csv) reconcile both ladders before bucketing. The [fixing comparison](evidence/alm/market-review.json) now reconciles coupon amounts and forecast risk. Adding one report left all [lending decisions](evidence/alm/calendar-decisions.csv) unchanged. Use a common set of market requests when comparing policies that need different observations. No official workflow result was available for these revisions at the [recorded query time](evidence/alm/github-actions.json). Live calibration, out-of-time tests and independent validation remain open.

## Hull–White model review

[Hull–White one-factor model (PDF)](docs/MDD-26-hull-white-calibration-instrument-fits-and-piecewise-volatility-reconstruction.pdf) · [38 local results (CSV)](evidence/hullwhite/inventory.csv) · [Official test map (CSV)](evidence/hullwhite/test-map.csv) · [GitHub execution evidence](evidence/hullwhite/github-actions.json)

**33 local checks passed and five failed.** The six existing calibration checks are already in the base register. The [supplement](evidence/hullwhite/results.csv) adds 32 checks. The analytic caplet basket reprices. Five simulation checks fail against the theoretical curve fit and the elapsed volatility interval. Do not rely on the assessed short-rate generator for curve-consistent valuation. See sections 32 and 35 for the evidence and conditions for closure.

The [Rust](https://github.com/jmelo11/quantsupport/actions/runs/51977546427) and [Python](https://github.com/jmelo11/quantsupport-python/actions/runs/51978618589) workflows passed on the reviewed code. These workflows have their own assertions. Neither ran the MDD supplement. Independent model validation remains pending.

## Base validation register

[All 373 tests with decisions (CSV)](evidence/test-inventory.csv) · [Validation register (PDF)](evidence/Validation-register.pdf) · [Full results (CSV)](evidence/validation.csv) · [Run metadata and results (JSON)](evidence/validation.json)

[Contract and boundary results (CSV)](evidence/reasonableness.csv) · [Prior numerical results (CSV)](validation/baseline.csv) · [Executable case catalogue](validation/reasonableness/cases.json)

The two runs produced identical measurements and decisions. **315 of 315 financial comparisons and 58 of 58 contract and boundary checks passed.** The 315 comparisons include the prior 313 checks and two new FX option valuations. The register covers ten test families. Pages 5–23 report numerical results. Pages 24–29 identify the scenario, acceptance criterion and outcome of each additional check. A regression that covers several documents counts once.

| Prior exception | Correction | Observed result |
|---|---|---|
| 04-A2 | Apply the position direction once to both basis swap legs. | The short position moved from USD 3,785.54 to USD −3,785.54. |
| 20-B3 | Pass the ordered currency pair to the native FX option builder. | The call price is available in Python. Its USD 96,717.94 premium agrees with the native result. |
| 26-B2 and 26-B3 | Recover each interval volatility from the increment in mean-reverting factor variance. | One-year and eighteen-month premiums moved from USD 791.74 and 1,039.57 to USD 996.33 and 1,169.17 per million. |

Each financial observation passes when its unrounded absolute error is within the stated limit. Flags have exact expected values. Test 20-B3 records whether the Python call agrees with the native premium within USD 0.0000001. The two new rows test the short call and long put. See the [classification](validation/classification.json) for the primary objective of each row. Review the applicability of untested categories before accepting a coverage gap.

The regression suite covers credit curve feasibility, instrument identifiers, survival interpolation, bond yield and duration, option domains, settlement timing, swaption parity, historical fixings, exchange rate routing, calendars, schedule generation and zero rates. It includes 31 prior failures across 20 findings and 27 passing controls. The baseline uses Rust `32a57a7d` and Python `ed8c7afd`. The current run executes each test once and records failures, including failed subtests. A missing, duplicate or skipped case invalidates the run.

The data are synthetic. Independent quotes, historical testing on observations excluded from calibration, live contract reconciliation and institutional approval remain outstanding. Each document specifies the proposed external sample and escalation procedure. Acceptance criteria in this release are development proposals.

## Document index

The list groups alternatives by product. The document identifiers remain stable across revisions. Identifiers 31–38 separate methods previously covered together. The former guide is incorporated below.

### Rates

| ID | Product or application | Method |
|---|---|---|
| MDD-01 | [Fixed-Rate Deposit](docs/MDD-01-fixed-rate-deposit-discounted-cash-flows.pdf) | Discounted cash flows |
| MDD-02 | [Fixed–Floating Interest Rate Swap](docs/MDD-02-fixed-floating-interest-rate-swap-multi-curve-discounted-cash-flows.pdf) | Multi-curve discounted cash flows |
| MDD-03 | [Overnight Index Swap](docs/MDD-03-overnight-index-swap-daily-rate-aggregation-and-discounting.pdf) | Daily rate aggregation and discounting |
| MDD-04 | [Basis Swap](docs/MDD-04-basis-swap-dual-index-projection-and-discounting.pdf) | Dual-index projection and discounting |
| MDD-05 | [Interest Rate Futures](docs/MDD-05-interest-rate-futures-implied-forward-rate-and-futures-quotation.pdf) | Implied forward rate and futures quotation |
| MDD-06 | [Caplets and Floorlets](docs/MDD-06-caplets-and-floorlets-black-76-model.pdf) | Black–76 model |
| MDD-32 | [Caplets and Floorlets](docs/MDD-32-caplets-and-floorlets-one-factor-hull-white-model.pdf) | One-factor Hull–White model |
| MDD-07 | [Interest Rate Caps and Floors](docs/MDD-07-interest-rate-caps-and-floors-black-76-model.pdf) | Black–76 model |
| MDD-33 | [Interest Rate Caps and Floors](docs/MDD-33-interest-rate-caps-and-floors-one-factor-hull-white-model.pdf) | One-factor Hull–White model |
| MDD-08 | [European Swaption](docs/MDD-08-european-swaption-one-factor-hull-white-model-with-jamshidian-decomposition.pdf) | One-factor Hull–White model with Jamshidian decomposition |

### Fixed income and credit

| ID | Product or application | Method |
|---|---|---|
| MDD-09 | [Fixed-Rate Bond](docs/MDD-09-fixed-rate-bond-discounted-cash-flows-with-a-constant-z-spread.pdf) | Discounted cash flows with a constant Z-spread |
| MDD-10 | [Callable Stepped-Coupon Bond](docs/MDD-10-callable-stepped-coupon-bond-one-factor-hull-white-model-on-a-trinomial-tree.pdf) | One-factor Hull–White model on a trinomial tree |
| MDD-34 | [Callable Stepped-Coupon Bond](docs/MDD-34-callable-stepped-coupon-bond-one-factor-hull-white-model-with-backward-fourier-evolution.pdf) | One-factor Hull–White model with backward Fourier evolution |
| MDD-11 | [Floating-Rate Note](docs/MDD-11-floating-rate-note-index-projection-and-discounted-cash-flows.pdf) | Index projection and discounted cash flows |
| MDD-12 | [Amortizing Loan](docs/MDD-12-amortizing-loan-exogenous-conditional-prepayment-rates.pdf) | Exogenous conditional prepayment rates |
| MDD-38 | [Amortizing Loan](docs/MDD-38-amortizing-loan-refinancing-sensitive-conditional-prepayment-rates.pdf) | Refinancing-sensitive conditional prepayment rates |
| MDD-13 | [Credit Default Swap](docs/MDD-13-credit-default-swap-reduced-form-valuation-with-a-survival-curve.pdf) | Reduced-form valuation with a survival curve |

### Foreign exchange and cross-currency rates

| ID | Product or application | Method |
|---|---|---|
| MDD-16 | [Fixed–Floating Cross-Currency Swap](docs/MDD-16-fixed-floating-cross-currency-swap-collateralized-discounted-cash-flows.pdf) | Collateralized discounted cash flows |
| MDD-17 | [Cross-Currency Basis Swap](docs/MDD-17-cross-currency-basis-swap-dual-index-projection-and-collateralized-discounting.pdf) | Dual-index projection and collateralized discounting |
| MDD-18 | [Deliverable FX Forward](docs/MDD-18-deliverable-fx-forward-covered-interest-parity.pdf) | Covered interest parity |
| MDD-19 | [Non-Deliverable FX Forward](docs/MDD-19-non-deliverable-fx-forward-net-cash-settlement-at-the-reference-fixing.pdf) | Net cash settlement at the reference fixing |
| MDD-20 | [European FX Option](docs/MDD-20-european-fx-option-garman-kohlhagen-model.pdf) | Garman–Kohlhagen model |

### Equity and structured products

| ID | Product or application | Method |
|---|---|---|
| MDD-21 | [Equity Forward](docs/MDD-21-equity-forward-cost-of-carry-with-separate-collateral-discounting.pdf) | Cost of carry with separate collateral discounting |
| MDD-22 | [European Equity Option](docs/MDD-22-european-equity-option-analytical-black-model.pdf) | Analytical Black model |
| MDD-31 | [European Equity Option](docs/MDD-31-european-equity-option-monte-carlo-valuation-with-simulated-equity-prices.pdf) | Monte Carlo valuation with simulated equity prices |
| MDD-24 | [Scripted Contingent Payments](docs/MDD-24-scripted-contingent-payments-pathwise-valuation-with-smoothed-digital-payoffs.pdf) | Pathwise valuation with smoothed digital payoffs |

### Market simulation and valuation adjustments

| ID | Product or application | Method |
|---|---|---|
| MDD-14 | [Joint Market Simulation](docs/MDD-14-joint-market-simulation-linear-gaussian-markov-rates-with-lognormal-asset-prices.pdf) | Linear Gaussian Markov rates with lognormal asset prices |
| MDD-15 | [Credit Valuation Adjustment](docs/MDD-15-credit-valuation-adjustment-counterparty-exposure-and-default-probabilities.pdf) | Counterparty exposure and default probabilities |
| MDD-35 | [Debit Valuation Adjustment](docs/MDD-35-debit-valuation-adjustment-negative-exposure-and-own-default-probabilities.pdf) | Negative exposure and own default probabilities |
| MDD-36 | [Funding Valuation Adjustment](docs/MDD-36-funding-valuation-adjustment-signed-net-exposure-and-funding-spreads.pdf) | Signed net exposure and funding spreads |

### Calibration, market data and risk

| ID | Product or application | Method |
|---|---|---|
| MDD-25 | [Yield Curve Calibration](docs/MDD-25-yield-curve-calibration-multi-curve-bootstrapping-with-newtons-method.pdf) | Multi-curve bootstrapping with Newton’s method |
| MDD-26 | [Hull–White Calibration](docs/MDD-26-hull-white-calibration-instrument-fits-and-piecewise-volatility-reconstruction.pdf) | Instrument fits and piecewise volatility reconstruction |
| MDD-27 | [Market Risk Sensitivities](docs/MDD-27-market-risk-sensitivities-automatic-differentiation-and-implicit-calibration-risk.pdf) | Automatic differentiation and implicit calibration risk |
| MDD-28 | [Survival Curve Calibration](docs/MDD-28-survival-curve-calibration-piecewise-constant-hazard-rates-from-cds-par-spreads.pdf) | Piecewise constant hazard rates from CDS par spreads |
| MDD-29 | [Implied Volatility Surface](docs/MDD-29-implied-volatility-surface-bilinear-interpolation-in-quoted-volatility.pdf) | Bilinear interpolation in quoted volatility |
| MDD-37 | [Swaption Volatility Cube](docs/MDD-37-swaption-volatility-cube-trilinear-interpolation-in-quoted-volatility.pdf) | Trilinear interpolation in quoted volatility |
| MDD-30 | [Forward Market Scenarios](docs/MDD-30-forward-market-scenarios-deterministic-evolution-of-market-inputs.pdf) | Deterministic evolution of market inputs |

### Balance sheet management

| ID | Product or application | Method |
|---|---|---|
| MDD-39 | [Asset and Liability Management](docs/MDD-39-asset-and-liability-management-net-interest-income-simulation-and-sensitivities.pdf) | Net interest income simulation and sensitivities |

### Contract specification

| ID | Product or application | Method |
|---|---|---|
| CS-23 | [Equity Futures](docs/CS-23-equity-futures-contract-terms-and-notional-reconciliation.pdf) | Contract terms and notional reconciliation |

## Reading a model document

The [model development standard](src/standard/README.md) defines 47 sections and a maximum of 30 pages including annexes. MDD-26 has 26 pages and 16 mathematical subsections. MDD-39 has 30 pages and eight mathematical subsections. The PDF bookmarks link to every heading. NA indicates an inapplicable item with a reason. NOT EXECUTED indicates an applicable test without execution evidence.

The remaining papers use the earlier outline below.

| Page | Sections |
|---|---|
| 1 | 1. Purpose and intended use · 2. Economic description · 3. Scope of implementation · 4. Model assumptions |
| 2 | 5. Mathematical specification · 6. Worked example |
| 3 | 7. Inputs and data quality controls · 8. Conventions · 9. Calculation procedure · 10. Sensitivities and interpretation |
| 4 | 11. Limitations and mitigating controls · 12. Implementation tests · 13. Ongoing monitoring · 14. Implementation references |
| 5 | 15. Financial reasonableness tests |
| 6 | 16. Interpretation and independent checks · 17. Proposed external validation |
| 7 | 18. Regression and acceptance review |

In the earlier outline, the source revision on page 1 identifies the engine reviewed. Page 2 includes further reading for theoretical context. The tests and source paths on page 4 link to the specific version of the implementation. GitHub access to the underlying code may be required.

### Common methods and dependencies

| Application | Relevant papers | Key control |
|---|---|---|
| Deposits, swaps and rate futures | 25, 27, 30 | Separate coupon accrual, index annualization and curve time. |
| Rate options | 25–27, 29, 37 | Check the model, strike convention, quote units and whether calibration is available for that product. |
| Fixed income and credit | 25–28 | Distinguish the settlement amount, price per 100, accrued interest and the monetary position value. |
| Multi-currency trades | 18–20, 25, 27, 29 | Check FX direction, collateral, fixing date and settlement currency. |
| Equity options | 21, 22, 29, 31 | Reconcile financing, dividends and payment discounting. For Monte Carlo, verify exact expiry coverage. |
| Loans | 12, 25, 28, 38 | Reconcile scheduled principal, voluntary prepayment and credit loss separately. |
| Bank earnings | 12, 27, 38, 39 | Aggregate NII within paths, reconcile funding and check the maturity ladder after each policy change. |
| Exposure and valuation adjustments | 14, 15, 24, 28, 35, 36 | Identify the netting set, collateral, positive exposure, negative exposure and signed funding requirement. |

### Units and terminology

A day-count convention determines the year fraction between two dates. A coupon accrual period, a rate observation period and the interval used to discount a payment can differ. The fixing date determines which rate is used. The payment date determines when the obligation settles.

An annual rate of 4% is 0.04 in decimal units. A one-basis-point change to a decimal interest rate or CDS spread is 0.0001. A volatility percentage point is 0.01 in relative decimal volatility. Record the shock size, quote units, pricing currency and recalibration policy when comparing risks. Report separately the CVA, DVA and FVA sign conventions before aggregating adjustments.

## Validation and governance

The quantitative illustrations use hypothetical data. They support implementation review. Product approval, jurisdiction-specific compliance, market representativeness and performance on a live portfolio require evidence from the adopting institution. The proposed controls and monitoring procedures have not been independently approved.

| Review | Proposed responsible function | Required evidence before use |
|---|---|---|
| Product and use | Model owner | Record the legal entity, jurisdiction, permitted portfolios, materiality, excluded trades and model version. |
| Conceptual soundness | Independent model validation | Reconstruct payoffs from confirmations and review the valuation measure, assumptions and limitations. |
| Price verification | Valuation control | Compare with independent quotes or a second implementation. Report bias and absolute errors by liquidity and maturity. |
| Market sensitivities | Market risk | Reprice with several positive and negative shock sizes. Freeze contractual terms and rebuild the specified market dependencies. |
| Numerical stability | Development and validation | Vary the discretization, path count and calibration tolerances. Distinguish sampling uncertainty from numerical error. |
| Stress tests | Model risk | Assess missing observations, adverse rates, volatility jumps and loss of market liquidity where applicable. |
| Decision and monitoring | Approval authority | Set acceptance thresholds before testing. Record the decision, approved restrictions, escalation route and next review date. |

Preserve the market snapshot and isolate affected trades when an approved tolerance is breached. Review inputs and conventions before modifying a model. Quantify portfolio effects, escalate unresolved exceptions and restrict use until issues are resolved. Material changes to inputs, conventions or algorithms require a comparison on identical data and a new assessment of use.

## Source and build

Edit MDD-39 in [src/alm](src/alm/) and [tools/alm.py](tools/alm.py). Edit MDD-26 in [src/hullwhite](src/hullwhite/) and its model-specific generator in [tools/hullwhite.py](tools/hullwhite.py). The two papers use [shared assembly and table checks](tools/standard.py) and [the standard outline](src/standard/sections.txt). The other papers and the base inventory use the JSON files in src/. The shared LaTeX preamble and generated articles are in latex/. Do not edit the generated articles directly. Each PDF is typeset entirely by pdfLaTeX with Latin Modern text and mathematics. The validation register is a separate index of numerical results.

A single paper can be built directly with a TeX Live installation that includes the recommended LaTeX packages, latex-extra, Latin Modern, TikZ and latexmk. For example, from the repository root run

~~~bash
cd latex
latexmk -pdf -interaction=nonstopmode -halt-on-error MDD-06-caplets-and-floorlets-black-76-model.tex
~~~

For the complete set use Python 3.12 and pdfLaTeX. The Python dependency is used to inspect and verify the resulting documents.

~~~bash
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 tools/examples.py
python3 tools/hullwhite.py
python3 tools/build.py
python3 tools/register.py
python3 tools/inventory.py
python3 tools/verify.py
~~~

To regenerate only the Black and Hull–White optionlet papers, run

~~~bash
python3 tools/build.py 06 32
~~~

## Evidence and reproduction

### Verify or repeat the ALM supplement

Verify the published results and test the decision procedure without a native build. For a new run follow [the ALM instructions](validation/alm/README.md) with the two checkouts named there. These revisions differ from the base register.

~~~bash
python3 validation/alm/run.py --verify
python3 -m unittest discover -s validation/alm -p test_validation.py
python3 tools/build.py 39
python3 tools/verify.py
~~~

### Verify or repeat the Hull–White supplement

Recompute reference prices and decisions from the archived [measurements](evidence/hullwhite/measurements.tsv) without a Rust checkout. Then build and verify the paper.

~~~bash
python3 validation/hullwhite/run.py --verify
python3 tools/hullwhite.py
python3 tools/build.py 26
python3 tools/verify.py
~~~

For a fresh measurement use a separate working copy with the clean Rust checkout below and run `python3 validation/hullwhite/run.py`. The driver compiles the [native example](validation/native/examples/hullwhite.rs), writes the [run manifest](evidence/hullwhite/run.json) and returns 3 for a completed run with exceptions. This edition produced five exceptions. Archive verification returns 0 when inputs, calculations and decisions reconcile, including failed cases. Review changed findings before building a new edition.

The original six rows use the base run below. The [separate external prices](validation/hullwhite/external.csv) are fixed observations for the comparison in section 26. The source and dependencies of the engine and bindings are unchanged.

### Run the base financial comparisons

The validation code is in [validation/](validation/). The Python driver builds the pinned bindings in a temporary directory, runs the companion Rust program and compares outputs against reference calculations. Each result identifies the responsible Python function. The [native measurements](evidence/native.tsv) retain the Rust values used by the tests. The JSON report records source digests, exact revisions and tool versions.

Place both clean Git checkouts alongside this repository. Access to their source and Cargo dependencies is required to rerun the tests. The recorded environment was Linux x86-64, CPython 3.12.14 and Rust 1.101.0.

| Directory relative to this repository | Required commit |
|---|---|
| `../quantsupport` | `cf113f7fb3a077482f9bd4e3616cb0431cce926f` |
| `../quantsupport-python` | `b270290c36b34856fa15c81f3c981b32b8792442` |

With the virtual environment above active, run

~~~bash
python3 -m pip install -r validation/requirements.txt
python3 -m unittest discover -s validation -p test_register.py
python3 validation/run.py
~~~

Exit status 0 indicates that all comparisons passed. Exit status 3 means the run completed and preserved exceptions in the CSV and JSON files. Both runs of this release returned 0. The numerical results, regression decisions and native measurements were identical across runs. Investigate other errors before using saved reports. The five unit tests above verify the decision rule and inventory checks separately.

### Reproduce the supporting evidence

The Rust test run passed all 961 library tests. The base manifest cites 75 distinct tests. MDD-26 separately maps 20 model tests and four integration tests to their jobs. One joint exposure test is relevant to both CVA and DVA. A separate calculation reproduced all 39 published results in the 38 worked examples. The digital payoff example contains two results. Rounded approximations allow half a unit of the last displayed decimal plus a floating-point tolerance of 0.000000001. These checks are excluded from the financial and regression counts.

- [Rust test output](evidence/rust-test-run.txt) and [sorted manifest](evidence/passed.txt)
- [Pinned source files and test locations](evidence/references.json)
- [Worked example calculations](evidence/examples.txt)

After a completed run, review the exceptions, update the analysis if needed and regenerate the papers.

~~~bash
cargo test --manifest-path ../quantsupport/Cargo.toml --locked -p quantsupport --lib > evidence/rust-test-run.txt 2>&1
python3 tools/evidence.py --engine ../quantsupport --log evidence/rust-test-run.txt
python3 tools/examples.py > evidence/examples.txt
python3 tools/hullwhite.py
python3 tools/build.py
python3 tools/register.py
python3 tools/inventory.py
python3 tools/verify.py
~~~

The verifier checks source digests, recalculates pass and fail decisions from full-precision values and reconciles every CSV row with the JSON report. It checks the rounded measurements and decisions in the register and each standalone PDF. It also checks the applicable outline, LaTeX source, hyperlinks and monochrome rendering. MDD-26 has additional checks for the page limit, all 63 bookmarks, every reported local decision and the official test links. The MDD-39 verifier separately checks the two feature revisions, the 55 bookmarks, the 126 printed decisions, the retained precision exceptions and all 156 test links. Successfully verifying a report means that it faithfully records its results. Open exceptions still require investigation.
