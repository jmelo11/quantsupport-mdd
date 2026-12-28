# Reproduce MDD-39

[Model development document](../../docs/MDD-39-asset-and-liability-management-net-interest-income-simulation-and-sensitivities.pdf) · [Test decisions](../../evidence/alm/inventory.csv) · [Named execution map](../../evidence/alm/test-map.csv) · [Run manifest](../../evidence/alm/run.json) · [Executed notebook](https://github.com/jmelo11/quantsupport-python/blob/f1ae3cbf6e830c84930fc14a0caa2567f613cc8a/examples/alm/stochastic_alm.ipynb)

These are local development checks on synthetic data. The paper covers the uses and restrictions in sections 3 and 36–41. Independent validation, empirical forecasting performance and approval remain pending. The [GitHub Actions query](../../evidence/alm/github-actions.json) records the head revisions, events and observation time. No workflow result for either head was visible then.

## Check the archive

Run these commands from the MDD repository root with Python 3.12 and assertions enabled. Both use the standard library only.

~~~bash
python3 validation/alm/run.py --verify
python3 -m unittest discover -s validation/alm -p test_validation.py -v
~~~

Verification checks the archived file list, the SHA-256 digests in the manifest, the two code revisions, the test census and source URLs. It recomputes analytical values, control decisions and both sample-size panels from the saved measurements and nine study tables. It requires an exact match to the CSV decisions. The digests detect accidental drift relative to the manifest. Use a trusted repository revision for provenance.

The ten tests of the validation code are separate from the model results. They include corrupted inputs, missing upstream tests, column swaps, inconsistent quote decisions and a single failing scramble. The checks use temporary copies. They leave the archive intact.

## Measure the feature from source

Use separate sibling checkouts from those for the base register. The revision is essential because a released wheel with the same version can have a different API.

| Sibling | Revision |
|---|---|
| `../quantsupport` | [`69fd1c1bc218423b7e976ac27fed22aa4f898dbd`](https://github.com/jmelo11/quantsupport/tree/69fd1c1bc218423b7e976ac27fed22aa4f898dbd) |
| `../quantsupport-python` | [`f1ae3cbf6e830c84930fc14a0caa2567f613cc8a`](https://github.com/jmelo11/quantsupport-python/tree/f1ae3cbf6e830c84930fc14a0caa2567f613cc8a) |

The measured platform used Linux x86-64, CPython 3.12.14, Cargo and Rust 1.101.0. Install a native toolchain with Python development headers. Cargo must have access to the locked crates and Git revisions, either online or in its cache. With the two source trees clean, run

~~~bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r validation/alm/requirements.txt
RAYON_NUM_THREADS=3 RUST_TEST_THREADS=2 MPLBACKEND=Agg python validation/alm/run.py
diff -u evidence/alm/inventory.csv build/alm/replay/inventory.csv
diff -u evidence/alm/precision.csv build/alm/replay/precision.csv
diff -u evidence/alm/test-map.csv build/alm/replay/test-map.csv
~~~

The [driver](run.py) builds the pinned Python extension with Maturin in the dev profile, imports it from a fresh directory, executes the focused [suites](suites.py) and runs the [independent calculations](benchmarks.py) and [bank example](https://github.com/jmelo11/quantsupport-python/blob/f1ae3cbf6e830c84930fc14a0caa2567f613cc8a/examples/alm/stochastic_alm.py). All actual observations come from the specified API revisions. The independent formulas use arithmetic outside the engine. A first build can be much slower than a cached run. Timestamps, wheel digests and platform metadata can differ across builds. Investigate numerical drift at full precision before accepting a new edition.

The default location is `build/alm/replay`. Only `--archive` replaces the published local measurements. The prior Rust failure excerpt and GitHub query are separately collected historical records. The verifier exits successfully when the final criteria pass, even with the disclosed initial exceptions. A failed final criterion or an incomplete, altered or inconsistent record produces a nonzero exit.

For an independent kernel execution of the notebook, follow the [Python example instructions](https://github.com/jmelo11/quantsupport-python/blob/f1ae3cbf6e830c84930fc14a0caa2567f613cc8a/examples/alm/README.md). H06 compares the exact standard output of the script with the saved output of the already executed notebook. It also checks that the notebook records executed cells, contains its plot and has no error output. The readable [transcript](../../evidence/alm/study.txt) trims trailing spaces after the comparison.

To build and inspect the paper use the root `requirements.txt` and the TeX Live setup in the [build instructions](../../README.md#source-and-build). Run `python3 tools/build.py 39` and `python3 tools/verify.py`. The 373-entry base register retains its own original evidence.

## How to read each decision

Use `id` in the [inventory](../../evidence/alm/inventory.csv) to locate a table in the paper. Each row gives the objective, unit, reference, observation, original procedure and section. The signed error is observation less reference. The absolute limit is inclusive and applied before rounding. Relative error is the absolute error divided by the absolute reference, or `NA` at zero. A flag equals one for true, zero for false. A quote exceeding a business limit should be rejected. A correctly rejected quote is a passing software test.

The following register supplies the shared financial rationale, procedure and interpretation. All fixtures use EUR and Actual/365 unless the particular upstream test explicitly varies the convention. The short ledgers run from 15 January to 15 July 2026 with a 15 April decision. They use 90 and 91 days. Rates and shares are decimal. A basis point is 0.0001 and a percentage point is 0.01.

| Family | Economic question and failure risk | Inputs, reference and procedure | Expected interpretation and limits |
|---|---|---|---|
| A01–A08 | Does runoff change only future exposure? A misplaced review can lose principal or double-count accrual. | EUR 100,000 bullet at 4%, April CPR of 19%, 0% or 100%. Use exact conditional survival and differentiate interest on the retained balance. Add two reports without changing the contractual ledger. | Scheduled interest precedes runoff. Full payoff pays the accrued balance once. The limit of EUR 1e-7 permits summation error while detecting even sub-cent posting errors. |
| B01–B14 | Does treasury borrow the residual with the correct sign and recognize exposure only when debt resets? | EUR 1m receiving loan at 5%, EUR 700k paying deposit at 2%, EUR 300k gap. Set simple discounts at 2% then −1%, 2.5% and 6.5%, LP 0.5%, margin 10 bp. Use a hand ledger, weights 20/50/30 and EUR 15,000 budget. Compare locked 6M and rolling 3M, then inject NaN, zero and negative discounts. | Rising resets hurt the 3M bank. The locked plan is flat. Detect every rejected grid and the original adverse path exactly. Allow EUR 1e-7 and 1e-12 in probability to accommodate arithmetic only. |
| C01–C06 | Does the quoted coupon imply the principal dates and shares used to price it? | For a two-year French loan use two exact annual periods, a continuous 2.5% or −1% zero, a 0.5% liquidity zero and 1.5% margin. Bisect the two-instalment equation independently for 64 steps. | Rates and principal fractions must recover par to 1e-11, above the solver tolerance and far below one bp. |
| D01–D08 | Would the sign or unit of a hedge or commercial response be wrong? | On the 3M plan use paired, fixed-seed central differences. Perturb annual decimals by 1 bp and production by EUR 100. Scale to 1 bp, 1 pp or EUR 10,000 as labeled. | Require agreement within EUR 0.01 per displayed shock. This checks local mean NII only. Test a binding gap separately with P62. |
| E01–E10 | Can an independent reader reproduce the downside and rollover from path totals? | Sort each tenor, select rank 26, count strict misses and average only their losses. Add the desk attribution and reconcile July debt to the opening gap. | Same EUR 1e-7 and 1e-12 percentage tolerances as the deterministic controls. A different path selection or double-counted desk would be material. Engine paths are shared. |
| F01–F10 | Does numerical noise change the term decision? | Compare 512 paths with 4,096 at seed 73. Separately compute the mean and standard error of paired policy differences over scrambles 101, 211, 307 and 401. | EUR 20 on means is 2% of the cost limit. EUR 2,000 on P05 and 2 pp on miss frequency are inside the original quote's cushion. EUR 500 on conditional loss is well below the estimated protection. Use EUR 1e-9 for the arithmetic of the standard error. |
| G01–G08 | Does the decision use cost, downside and miss limits together? | Independently apply the limits to 0, 1, 2 and 10 bp surcharges. Increase ESTR 100 bp with retention at 60%. Count breaches on four fresh scrambles. | Exact flag or count. The first two quotes meet the main-run limits. The joint shock breaks the miss limit under both policies. One extra bp is unstable on the repeats. |
| H01–H06 | Would infrastructure imports, reversed dependencies, schema drift or a stale example escape review? | Inspect selected sources and mappings, recompile test bodies as external consumers and match script and saved notebook stdout hashes. | Exact counts or flag. A source scan cannot establish cohesion. Review the change examples in section 19. |
| I01–I07 | Does the stochastic engine reproduce a known earnings distribution? | Use B's positions, flat continuous 2.5% benchmark and 0.5% LP, with zero and 1% absolute volatility and mean reversion 0 or 0.03. Compare the reciprocal conditional discount to the analytical lognormal law using both Euler and integrated variances. | EUR 1e-7 for deterministic identities, EUR 0.02 on the paired mean, EUR 2 on P05 for the simulated grid and EUR 5 including the time-step effect. The tail limit is about 0.5% of the roughly EUR 370 dispersion. Keep the worst absolute error across the five seeds. |

## Architecture and source evidence

The [test map](../../evidence/alm/test-map.csv) records the actual upstream function names, revisions and line links. The 46 Rust library tests include 43 ALM tests and three market-interface tests. Five more exercise the public Rust examples. The 66 Python tests exercise the bindings. All passed, with no focused skips. The 18 external replays repeat R17–R31 and R44–R46 using only public imports. These are a subset of the 117 named tests.

The [source record](../../evidence/alm/architecture.json) covers the 22 ALM Rust files and 196 files under `core`, `instruments`, `math`, `models`, `pricers` and `simulations`. The rule inspects text preceding the first test-only attribute, ignoring line comments. It searches for named infrastructure tokens, reverse ALM references and function bodies in ALM module indexes. See `inspect_layers` in [suites.py](suites.py) for the exact patterns. It can miss aliases, macros, later declarations and transitive dependencies. H03 independently checks the snake-case label and variant of each of the 19 data-frame columns against the native order.

## Exceptions and remediation

- [Earlier Rust run](../../evidence/alm/regressions.txt) on [db444044](https://github.com/jmelo11/quantsupport/tree/db44404469f03cd2ce78899f19a82ee9e1069219) with new test bodies. R28 observed four trades where two were due. R12 accepted a future swap fixing. R35 accepted a different signed loan coupon. The [fix](https://github.com/jmelo11/quantsupport/commit/69fd1c1bc218423b7e976ac27fed22aa4f898dbd) uses the policy's own dates, rejects future resets at admission and checks coupons and principal terms against the quote. The final offer test also covers a changed repayment schedule and a deposit rate mismatch.
- [Precision history](../../evidence/alm/precision.csv) retains all 70 observations for I01–I07. At 4,096 paths I04 and I06 missed on seeds 73, 101, 211 and 401. I07 missed on 73. Repeating the same five seeds, including 307, at 65,536 paths resolved all nine sample exceptions without changing the limits. The analytical EUR 2.26 time-step effect remains.
- Other supplement IDs have no paired prior run. `NA` means no prior assertion. No official or independent result is inferred from a local pass. The [raw observations](../../evidence/alm/measurements.json), [study exports](../../evidence/alm/study/) and [traceability matrix](../../evidence/alm/inventory.csv) allow review of every reported comparison.
