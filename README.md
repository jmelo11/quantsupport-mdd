# QuantSupport · Model development documents

Version 0.2 · 26 December 2026 · Draft for independent validation

This repository contains 37 model development documents and one contract specification in English. Each PDF stands on its own. For products with alternative valuation methods, the product and the method together identify the document. The code links refer to [QuantSupport revision 32a57a7d](https://github.com/jmelo11/quantsupport/tree/32a57a7d1b445c1809a982e68e9ef58b55e3a3fe).

The inventory covers the 20 trade types in the reference implementation, scripted payments and shared methods for calibration, simulation and risk. The equity futures component records contract terms and computes the notional. CS-23 documents that limited functionality. An institution must obtain a separate pricing and margin methodology before using this product for valuation.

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

### Contract specification

| ID | Product or application | Method |
|---|---|---|
| CS-23 | [Equity Futures](docs/CS-23-equity-futures-contract-terms-and-notional-reconciliation.pdf) | Contract terms and notional reconciliation |

## Reading a model document

Each paper uses the same numbered outline. The PDF bookmarks navigate to individual sections.

| Page | Sections |
|---|---|
| 1 | 1. Purpose and intended use · 2. Economic description · 3. Scope of implementation · 4. Model assumptions |
| 2 | 5. Mathematical specification · 6. Worked example |
| 3 | 7. Inputs and data quality controls · 8. Conventions · 9. Calculation procedure · 10. Sensitivities and interpretation |
| 4 | 11. Limitations and mitigating controls · 12. Implementation tests · 13. Ongoing monitoring · 14. Implementation references |

The source revision on page 1 identifies the engine reviewed. Each paper defines the symbols and financial conventions it uses. Page 2 includes further reading for theoretical context. The tests and source paths on page 4 link to the specific version of the implementation. GitHub access to the underlying code may be required.

### Common methods and dependencies

| Application | Relevant papers | Key control |
|---|---|---|
| Deposits, swaps and rate futures | 25, 27, 30 | Separate coupon accrual, index annualization and curve time. |
| Rate options | 25–27, 29, 37 | Check the model, strike convention, quote units and whether calibration is available for that product. |
| Fixed income and credit | 25–28 | Distinguish the settlement amount, price per 100, accrued interest and the monetary position value. |
| Multi-currency trades | 18–20, 25, 27, 29 | Check FX direction, collateral, fixing date and settlement currency. |
| Equity options | 21, 22, 29, 31 | Reconcile financing, dividends and payment discounting. For Monte Carlo, verify exact expiry coverage. |
| Loans | 12, 25, 28, 38 | Reconcile scheduled principal, voluntary prepayment and credit loss separately. |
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

The directory src/ contains the financial specification and examples in JSON. The shared LaTeX preamble and individual article sources are in latex/. The Python builder writes the individual article sources from the records. Make persistent content changes in the JSON before regenerating. Each PDF is typeset entirely by pdfLaTeX with Latin Modern text and mathematics. There is no combined PDF.

A single paper can be built directly with a TeX Live installation that includes the recommended LaTeX packages, latex-extra, Latin Modern and latexmk. For example, from the repository root run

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
python3 tools/build.py
python3 tools/verify.py
~~~

To regenerate only the Black and Hull–White optionlet papers, run

~~~bash
python3 tools/build.py 06 32
~~~

## Evidence and reproduction

The sorted test manifest contains 930 passing Rust library tests. The papers cite 75 distinct tests. One joint exposure test is relevant to both CVA and DVA. The example checker independently recalculates 39 results in 38 examples. The digital payoff example contains two results. Rounded approximations allow half a unit of the last displayed decimal plus a floating-point tolerance of 0.000000001.

- [Rust test manifest](evidence/passed.txt)
- [Pinned source files and test locations](evidence/references.json)
- [Numerical comparison report](evidence/examples.txt)

To regenerate the reference map, use a clean checkout of the exact Rust revision specified above. The example below assumes that the checkout is in the adjoining quantsupport directory.

~~~bash
mkdir -p build
cargo test --manifest-path ../quantsupport/Cargo.toml --locked -p quantsupport --lib > build/rust.log 2>&1
python3 tools/evidence.py --engine ../quantsupport --log build/rust.log
python3 tools/examples.py > evidence/examples.txt
python3 tools/build.py
python3 tools/verify.py
~~~

The verification script checks the inventory and the fourteen PDF bookmarks, matches the LaTeX sources to the financial specifications, renders all pages in color to confirm that the output is monochrome, and checks each source and test hyperlink against its expected target. Before updating the pinned revision, review the inventory, conventions, assumptions, worked examples and test coverage against the new implementation.
