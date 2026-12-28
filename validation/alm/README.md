# Reproduce MDD-39

[Model development document](../../docs/MDD-39-asset-and-liability-management-net-interest-income-simulation-and-sensitivities.pdf) · [Test decisions](../../evidence/alm/inventory.csv) · [Named execution map](../../evidence/alm/test-map.csv) · [Run manifest](../../evidence/alm/run.json) · [Executed notebook](https://github.com/jmelo11/quantsupport-python/blob/b825036d37806d4b695ef1fd88745bb1e5f2f97f/examples/alm/stochastic_alm.ipynb)

These are local development checks on synthetic data. The paper covers the uses and restrictions in sections 3 and 36–41. Independent validation, empirical forecasting performance and approval remain pending. The [GitHub Actions query](../../evidence/alm/github-actions.json) records the head revisions, events and observation time. No workflow result for either head was visible then.

## Check the archive

Run these commands from the MDD repository root with Python 3.12 and assertions enabled. Both use the standard library only.

~~~bash
python3 validation/alm/run.py --verify
python3 -m unittest discover -s validation/alm -p test_validation.py -v
~~~

Verification checks the archived file list, the SHA-256 digests in the manifest, the two code revisions, the test census and source URLs. It recomputes analytical values, control decisions and both sample-size panels from the saved measurements and the 16 retained tables plus the market snapshot. It requires an exact match to the CSV decisions. The digests detect accidental drift relative to the manifest. Use a trusted repository revision for provenance.

The 29 tests of the validation code are separate from the model results. They include corrupted inputs, missing upstream tests, column swaps, a changed percentile, a funding bucket, a missing maturity, an unbalanced date, a benchmark adjustment, inconsistent shock units and one-sided changes, inconsistent decision flags, a misclassified opening reset, an incorrect year-end borrowing increment, altered LP and funding rates, a changed fixing, a single failing scramble and an omitted desk order. The checks use temporary copies. They leave the archive intact.

## Measure the feature from source

Use separate sibling checkouts from those for the base register. The revisions matter because a released wheel with the same version can have a different API.

| Sibling | Revision |
|---|---|
| `../quantsupport` | [`8b4235c24df73c01ed31851cacd6e1b1f23905a0`](https://github.com/jmelo11/quantsupport/tree/8b4235c24df73c01ed31851cacd6e1b1f23905a0) |
| `../quantsupport-python` | [`b825036d37806d4b695ef1fd88745bb1e5f2f97f`](https://github.com/jmelo11/quantsupport-python/tree/b825036d37806d4b695ef1fd88745bb1e5f2f97f) |

The measured platform used Linux x86-64, CPython 3.12.14, Cargo and Rust 1.101.0. Install a native toolchain with Python development headers. Cargo must have access to the locked crates and Git revisions, either online or in its cache. With the two source trees clean, run

~~~bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r validation/alm/requirements.txt
test -f ../quantsupport/Cargo.lock || (cd ../quantsupport && cargo generate-lockfile)
export RAYON_NUM_THREADS=3 RUST_TEST_THREADS=2 CARGO_PROFILE_RELEASE_CODEGEN_UNITS=16
python validation/alm/run.py
diff -u evidence/alm/inventory.csv build/alm/replay/inventory.csv
diff -u evidence/alm/precision.csv build/alm/replay/precision.csv
diff -u evidence/alm/test-map.csv build/alm/replay/test-map.csv
diff -u evidence/alm/registration-order.csv build/alm/replay/registration-order.csv
diff -qr evidence/alm/study build/alm/replay/study
~~~

The Rust library leaves its workspace lockfile untracked. Generate it only for a fresh checkout. The bindings track their own lockfile with the specific Rust revision. A relocated CPython installation may also require its base library directory on both `LIBRARY_PATH` and `LD_LIBRARY_PATH`.

The [driver](run.py) builds the pinned Python extension with Maturin in the release profile, imports it from a fresh directory, executes the focused [suites](suites.py) and runs the [independent calculations](benchmarks.py) and [bank example](https://github.com/jmelo11/quantsupport-python/blob/b825036d37806d4b695ef1fd88745bb1e5f2f97f/examples/alm/stochastic_alm.py). All actual observations come from the specified API revisions. The independent formulas use arithmetic outside the engine. A first build can be much slower than a cached run. Timestamps, wheel digests and platform metadata can differ across builds. Investigate numerical drift at full precision before accepting a new edition.

The default location is `build/alm/replay`. If this directory contains a study from an earlier edition, move it aside before running the new study so that the tables stay separate. Only `--archive` replaces the published local measurements. The prior Rust failure excerpt, earlier registration-order results and GitHub query are separately collected historical records. The verifier exits successfully when the final criteria pass, even with the disclosed initial exceptions. A failed final criterion or an incomplete, altered or inconsistent record produces a nonzero exit.

The tutorial runs the 100-mortgage book, a run-off projection and a 10 bp Euribor stress on 1,024 paths. A separate 128-path run measures local inputs. The example creates no external charts or result files. The [experiments](experiments.py) consume the tutorial's results and keep the 16 tables within `study/`. They reprice 17 input directions on both sides, check six full scenarios and repeat the decision with different sample sizes and four fresh pairs of seeds. The [path totals](../../evidence/alm/study/nii_paths.csv) and [cone](../../evidence/alm/study/nii_cone.csv) let reviewers recalculate every monthly rank.

Allow several GB of memory for the 1,024-path case and more for the 2,048-path comparison. A 16 GB Linux environment was used. The procedure runs the two large cases sequentially. The library returns the earnings on each path. The examples and benchmarks choose their own weights, ranks, budget comparisons and standard errors.

For an independent kernel execution of the notebook, follow the [Python example instructions](https://github.com/jmelo11/quantsupport-python/blob/b825036d37806d4b695ef1fd88745bb1e5f2f97f/examples/alm/README.md). H06 compares the exact standard output of the script with the saved output of the already executed notebook. H08 compares the source of every paired code and Markdown cell, excluding the Colab setup. The runner requires consecutive execution counts, all six plots and no errors. It checks the number of figures in both forms. There is no pixel comparison. The readable [transcript](../../evidence/alm/study.txt) trims trailing spaces after the comparison.

To build and inspect the paper use the root `requirements.txt` and the TeX Live setup in the [build instructions](../../README.md#source-and-build). Run `python3 tools/build.py 39` and `python3 tools/verify.py`. The 373-entry base register retains its own original evidence.

## How to read each decision

Use `id` in the [inventory](../../evidence/alm/inventory.csv) to locate a table in the paper. Each row gives the objective, unit, reference, observation, original procedure and section. The signed error is observation less reference. The absolute limit is inclusive and applied before rounding. Relative error is the absolute error divided by the absolute reference, or `NA` at zero. A flag equals one for true, zero for false. A simulation can breach its business floor while the calculation meets its numerical specification.

The following register supplies the shared financial rationale, procedure and interpretation. The mortgage bank projects 15 January 2026 to 15 January 2027 in EUR. Interest uses ACT/360, while zero curves, production and prepayment use ACT/365. The separate short ledgers run from 15 January to 15 July 2026 with a 15 April decision. They use 90 and 91 days. Rates and shares are decimal. A basis point is 0.0001 and a percentage point is 0.01.

| Family | Economic question and failure risk | Inputs, reference and procedure | Expected interpretation and limits |
|---|---|---|---|
| A01–A08 | Does runoff change only future exposure? A misplaced review can lose principal or double-count accrual. | EUR 100,000 bullet at 4%, April CPR of 19%, 0% or 100%. Use exact conditional survival and differentiate interest on the retained balance. Add two reports without changing the contractual ledger. | Scheduled interest precedes runoff. Full payoff pays the accrued balance once. The limit of EUR 1e-7 permits summation error while detecting even sub-cent posting errors. |
| B01–B14 | Does treasury borrow the residual with the correct sign and recognize exposure only when debt resets? | EUR 1m receiving loan at 5%, EUR 700k paying deposit at 2%, EUR 300k gap. Set simple discounts at 2% then −1%, 2.5% and 6.5%, LP 0.5%, margin 10 bp. Use a hand ledger, weights 20/50/30 and EUR 15,000 budget. Compare locked 6M and rolling 3M, then inject NaN, zero and negative discounts. | Rising resets hurt the 3M bank. The locked plan is flat. Detect every rejected grid and the original adverse path exactly. Allow EUR 1e-7 and 1e-12 in probability to accommodate arithmetic only. |
| C01–C06 | Does the quoted coupon imply the principal dates and shares used to price it? | For a two-year French loan use two exact annual periods, a continuous 2.5% or −1% zero, a 0.5% liquidity zero and 1.5% margin. Bisect the two-instalment equation independently for 64 steps. | Rates and principal fractions must recover par to 1e-11, above the solver tolerance and far below one bp. |
| D01–D17 | Are the earnings sensitivities scaled and signed correctly? | Reprice on each side at 128 paths with common seeds, using a step of 0.000001 for annual decimals or EUR 10 for monthly sales. Check the two curves, rate model, lognormal inputs, funding spread, mortgage margins and four CPR levels, including parallel changes. | Compare the scaled central and reverse derivative to EUR 0.0001. Check both one-sided contributions. For the signed crossing at zero see P81. |
| E01–E10 | Can a reviewer reproduce the downside? | Rank complete annual paths, identify rank 52 of 1,024, count strict misses and average only their losses. Recompute plan and stress statistics and reconcile the mean after LP. | Use EUR 1e-8 for cash, 1e-8 percentage points for miss frequency and an exact path ID. A miss count of zero makes conditional loss undefined. The archive stores zero for that empty sample. |
| F01–F10 | Does sampling move the decision? | Compare numeric and recorded mean at 128 paths. Repeat at 512, 1,024 and 2,048. Use fresh rate and volume seeds (101, 43), (211, 47), (307, 53) and (401, 59) to estimate the standard errors of each mean and the paired change. | The development thresholds for 1,024 vs 2,048 are EUR 500 in the mean, EUR 5,000 on P05 and 3 percentage points on misses. Check the standard error calculation to EUR 1e-8. More samples are needed near a business limit. |
| G01–G10 | Do full shifts agree with the local exposure, and does the floor conclusion hold? | Reprice volume, CPR, sales volatility, absolute rate volatility and Euribor at 1,024 paths. Compare signed changes to the local estimates. Check all four fresh pairs for lower P05 and compare the two main sample sizes to the EUR 50,000 floor. | Allow EUR 10 for differences between the smaller local and full repricing runs, EUR 1,000 for the maximum fresh mean difference from the 2,048-path estimate, and require exact flags. |
| H01–H08 | Would infrastructure imports, reversed dependencies, schema drift or a stale example escape review? | Inspect selected sources and mappings, recompile test bodies as external consumers and compare script and saved notebook text and source hashes. Include binding pricing modules in the dependency scan. | Exact counts or flag. A source scan cannot establish cohesion. Review the change examples in section 19. |
| I01–I07 | Does the stochastic engine reproduce a known earnings distribution? | Use B's positions, flat continuous 2.5% benchmark and 0.5% LP, with zero and 1% absolute volatility and mean reversion 0 or 0.03. Compare the reciprocal conditional discount to the analytical lognormal law using both Euler and integrated variances. | EUR 1e-7 for deterministic identities, EUR 0.02 on the paired mean, EUR 2 on P05 for the simulated grid and EUR 5 including the time-step effect. The tail limit is about 0.5% of the roughly EUR 370 dispersion. Keep the worst absolute error across the five seeds. |
| J01–J04 | Can registration order affect lending or funding? | Run two rules over all six permutations of a regular desk, an optional desk and treasury. Use the independent annuity in section 33 for seven days of interest. | Both rules must issue and finance EUR 150,000 and earn EUR 48.621169476 within EUR 1e-8. Retain the worst deviation. |
| K01–K24 | Do the rates, cash flows and maturity maps reconcile? | Check 13 monthly means, 65 empirical quantiles, every terminal path, CPR cash, gross volumes, every 30/20/50 allocation, the waterfall, rates, opening and subsequent conversions, incremental debt and both maps. Rebuild 100 balances, interest and opening ladders. Price every opening term and benchmark adjustment independently. Test net principal and repricing at each exact maturity on every path before aggregation. | Allow EUR 1e-7 for sums and dated gaps and EUR 1e-6 for aggregated maps. Rate discrepancies are bounded by 1e-11 and offer identities by 1e-12. Preserve the one-day maturity and exclude future resets from current accruals. |
| L01–L12 | Do the Rust and Python workflows agree? | Compare all six CLI scenarios, run-off and conditional loss, selected-path debt rates and LP, new coupons and 180 selected-path buckets across the gross and net maps with Python values. | Half the final printed unit for each field. For the maps, EUR 500 is half of 0.001 million. L08 divides each monthly discrepancy by its own half-unit before taking the maximum. These implementations share the Rust engine. |

## Architecture and source evidence

The [test map](../../evidence/alm/test-map.csv) records the actual upstream function names, revisions and line links. The 85 Rust library tests include 60 ALM tests, two compensated-sum tests, seven FTP tests, three market-interface tests, seven schedule tests, four rate-market tests and two scenario-access tests. Six tests exercise native binding code and 82 exercise the Python API. The 32 external replays repeat R18–R41, R56–R60 and R70–R72 using only public imports. These are a subset of the 173 named tests.

The [source record](../../evidence/alm/architecture.json) covers the 21 ALM Rust files and 197 files under `core`, `instruments`, `math`, `models`, `pricers` and `simulations`. H07 also covers nine pricing files in the bindings. The rule inspects text preceding the first test-only attribute, ignoring line comments. It searches for named infrastructure tokens, reverse ALM references and function bodies in ALM module indexes. See `inspect_layers` in [suites.py](suites.py) for the exact patterns. It can miss aliases, macros, later declarations and transitive dependencies. H03 independently checks the snake-case label and variant of each of the 21 data-frame columns exported by the live wheel against the native order. The [earlier inspection](https://github.com/jmelo11/quantsupport-mdd/blob/49e71dee46b84bf3a13161bc4430ae6b9241550f/evidence/alm/architecture.json) used a second hand-maintained mapping.

## Scope of the funding claim

The matched rule applies after customer decisions. At each date it borrows against positive net principal receipts and invests against negative ones. A benchmark-only adjustment moves repricing to the next unpublished fixing without exchanging principal or charging LP twice. A prepayment changes the remaining exposure while existing wholesale contracts keep their terms. The simulation rejects a material residual after matching. Rolling funding intentionally leaves term mismatches.

The implementation uses compensated summation and a relative rounding allowance. A signed amount up to 16 times machine epsilon times the gross exposure is removed from the issue calculation while its derivative is retained. The dated calculation includes benchmark-only notionals in gross exposure. The final principal check allows 256 times machine epsilon times gross principal. With EUR 200 million gross and double precision these limits are about EUR 0.00000071 and EUR 0.00001137. Both are well below the one-cent difference tested in R35. For much larger books, compare the allowance with the minimum meaningful ticket size. These internal limits are distinct from the absolute acceptance criteria in the study.

For the supplied book, [K23 and K24](../../evidence/alm/study/matching.csv) cover 4,713,472 combinations of path, reporting date and maturity. At opening, the longest loan has 360 payments remaining and one other loan matures the next day. At subsequent reports there are 359 down to 348 monthly maturities per path. The procedure requires all dates, computes both gaps before averaging and saves the largest absolute residual of each type per report. The maps show mortgage exposures before Treasury. Zero residual notional alone does not establish zero NII sensitivity, tradability, liquidity capacity or a complete interest-rate hedge.

## Open market review

[Two comparisons](market_review.py) use the same release wheel and yield a [separate transcript](../../evidence/alm/market-review.txt). The unresolved differences are excluded from the count of passing acceptance criteria.

- A EUR 100,000 floating bullet with a 6% fixing published today accrues EUR 6,083.33 in ALM. The loan pricer projects EUR 2,275.50. At zero rate volatility the two agree if the publication is absent. A published zero also differs from a missing fixing. Agree an as-of policy before reconciling valuation and projected interest.
- A report on 16 March leaves all 32 fixed-volume bookings unchanged. At 1% volatility, rebuilding the native grid with the same seed changes one path’s NII by up to EUR 104.64. At zero volatility there is no difference. Use common observations for paired decisions. This comparison alone cannot establish bias.

## Exceptions and remediation

- [Earlier Rust run](../../evidence/alm/regressions.txt) on [db444044](https://github.com/jmelo11/quantsupport/tree/db44404469f03cd2ce78899f19a82ee9e1069219) with new test bodies. The calendar test (now R38) observed four trades where two were due. R12 accepted a future swap fixing. The offer test (now R46) accepted a different signed loan coupon. The [fix](https://github.com/jmelo11/quantsupport/commit/69fd1c1bc218423b7e976ac27fed22aa4f898dbd) uses the policy's own dates, rejects future resets at admission and checks coupons and principal terms against the quote. The final offer test also covers a changed repayment schedule and a deposit rate mismatch.
- [Order failure](../../evidence/alm/registration-prior.csv) on [69fd1c1](https://github.com/jmelo11/quantsupport/tree/69fd1c1bc218423b7e976ac27fed22aa4f898dbd). Three permutations caused the optional desk to see a new customer loan and skip its EUR 50,000 commitment. J01 passed and J02–J04 failed. The [current result](../../evidence/alm/registration-order.csv) shows identical lending, debt and NII in all 12 cases. Every customer desk sees the same settled commitments and principal movements. Treasury funds the combined result.
- [Precision history](../../evidence/alm/precision.csv) retains all 70 observations for I01–I07. At 4,096 paths I04 and I06 missed on seeds 73, 101, 211 and 401. I07 missed on 73. Repeating the same five seeds, including 307, at 65,536 paths resolved all nine sample exceptions without changing the limits. The analytical EUR 2.26 time-step effect remains.
- **Reset-day amortization.** In development the April ladder used the previous payment until the next accrual. On one short test path it showed EUR 9,661.80 instead of EUR 9,672.31 due in May. P43 compares the April forecast with all three observed May repayments. R44 checks the same timing on a signed mortgage. The fix recasts on the reset date before funding decisions and closing reports.
- **Dated cancellation.** A EUR 100,000,010 liability exactly covers 1,000 loans of EUR 100,000.01 received on the same day. The earlier [Rust](https://github.com/jmelo11/quantsupport/tree/d07fca527965db9a9704806d9a34ab95f0cb241d) and [Python](https://github.com/jmelo11/quantsupport-python/tree/d8f21c8214b1a490a654d7c52f7598273f186975) builds issued a rounding trade on this book or its reverse. See the [failure excerpts](../../evidence/alm/regressions.txt). R35 and P25 now require an empty ledger at zero in either order. R35 also requires a real one-cent difference on either side to trigger funding in the correct direction. The sums for funding decisions, exact maturities and reports retain rounding corrections. No cash, rate or comparison tolerance was relaxed.
- Other supplement IDs have no paired prior run. `NA` means no prior assertion. No official or independent result is inferred from a local pass. The [raw observations](../../evidence/alm/measurements.json), [study exports](../../evidence/alm/study/) and [traceability matrix](../../evidence/alm/inventory.csv) allow review of every reported comparison.
