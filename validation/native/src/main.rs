//! Measurements that need the Rust API. Python evaluates the acceptance criteria.
mod fx;
mod overnight;
use quantsupport::{
    ad::{CompiledFunction, DerivativeOrder, ImplicitDerivatives},
    core::{makeinstrument::MakeInstrument, trade::Side},
    currencies::currency::Currency,
    indices::marketindex::MarketIndex,
    instruments::equity::{futures::FuturesTrade, makefutures::MakeFutures},
    math::interpolation::interpolator::Interpolator,
    models::{
        hullwhite::hullwhitemodel::HullWhite,
        lgm::lgmcomponents::{LgmEquityModel, LgmFxModel, LgmRateModel},
    },
    quotes::{
        quote::{Level, Quote, QuoteDetails, QuoteLevels},
        quotestore::QuoteStore,
    },
    rates::yieldtermstructure::discounttermstructure::DiscountTermStructure,
    time::{date::Date, daycounter::DayCounter},
    xva::aggregator::{CvaAggregator, DvaAggregator, FvaAggregator, XvaAggregator},
};
use std::str::FromStr;

fn measure(label: &str, value: f64) {
    println!("{label}\t{value:.17e}");
}

fn credit_adjustments() {
    let today = Date::new(2025, 1, 2);
    let dates = [today, today + 365, today + 730, today + 1095];
    for (name, spread, recovery, amount, paths, discounted) in [
        ("base", 0.02, 0.4, 100000.0, 1, false),
        ("zero", 0.0, 0.4, 100000.0, 1, false),
        ("opposite", 0.02, 0.4, -100000.0, 1, false),
        ("stress", 0.12, 0.4, 100000.0, 1, false),
        ("recovery", 0.02, 0.15, 100000.0, 1, false),
        ("paths", 0.02, 0.4, 100000.0, 8, false),
        ("discount", 0.02, 0.4, 100000.0, 1, true),
        ("bumped", 0.0201, 0.4, 100000.0, 1, false),
    ] {
        let dfs = if discounted {
            vec![1.0, 0.97, 0.94, 0.90]
        } else {
            vec![1.0; 4]
        };
        let cva = CvaAggregator::new(spread, recovery, paths, today, &dates)
            .with_system_discounts(dfs.clone());
        let dva =
            DvaAggregator::new(spread, recovery, paths, today, &dates).with_system_discounts(dfs);
        measure(
            &format!("cva.{name}"),
            cva.aggregate_path(&[amount; 4], &dates),
        );
        measure(
            &format!("dva.{name}"),
            dva.aggregate_path(&[-amount; 4], &dates),
        );
    }
}

fn funding_adjustments() {
    let today = Date::new(2025, 1, 2);
    let dates = [today, today + 365, today + 730, today + 1095];
    for (name, amount, spread, paths) in [
        ("base", 100000.0, 0.005, 1),
        ("opposite", -100000.0, 0.005, 1),
        ("zero", 100000.0, 0.0, 1),
        ("stress", 100000.0, 0.04, 1),
        ("paths", 100000.0, 0.005, 8),
        ("bumped", 100000.0, 0.0051, 1),
    ] {
        let agg = FvaAggregator::new(spread, paths);
        measure(
            &format!("fva.{name}"),
            agg.aggregate_path(&[amount; 4], &dates),
        );
    }
    let signed = [0.0, 100000.0, -50000.0, 25000.0];
    let profile = FvaAggregator::from_spreads(vec![0.0, 0.005, 0.010, 0.012], 1);
    measure("fva.net", profile.aggregate_path(&signed, &dates));
    measure(
        "fva.discount",
        profile
            .with_system_discounts(vec![1.0, 0.97, 0.94, 0.90])
            .aggregate_path(&signed, &dates),
    );
}

fn contract_terms() {
    let today = Date::new(2025, 1, 2);
    let terms = MakeFutures::default()
        .with_identifier("US-EQ".into())
        .with_market_index(MarketIndex::Equity("SPX".into()))
        .with_currency(Currency::USD);
    measure(
        "futures.no_expiry",
        f64::from(terms.clone().with_futures_price(5200.0).build().is_err()),
    );
    let expiring = terms.with_expiry_date(today + 180);
    measure("futures.no_price", f64::from(expiring.build().is_err()));
    for (name, count, size, price, side) in [
        ("base", 3.0, Some(50.0), 5200.0, Side::LongReceive),
        ("short", 3.0, Some(50.0), 5200.0, Side::PayShort),
        ("default", 3.0, None, 5200.0, Side::LongReceive),
        ("zero", 0.0, Some(50.0), 5200.0, Side::LongReceive),
        ("bumped", 3.0, Some(50.0), 5201.0, Side::LongReceive),
    ] {
        let mut builder = expiring.clone().with_futures_price(price);
        if let Some(size) = size {
            builder = builder.with_contract_size(size);
        }
        let trade = FuturesTrade::new(builder.build().unwrap(), today, count, side);
        measure(&format!("futures.{name}"), trade.notional());
    }
}

fn flat_curve(today: Date, rate: f64) -> DiscountTermStructure<f64> {
    DiscountTermStructure::new(
        vec![today, today + 3650],
        vec![1.0, (-10.0 * rate).exp()],
        DayCounter::Actual365,
        Interpolator::LogLinear,
        true,
    )
    .unwrap()
}

fn simulation() {
    let today = Date::new(2025, 1, 2);
    let usd = flat_curve(today, 0.04);
    let eur = flat_curve(today, 0.02);
    let rates = LgmRateModel::new_piecewise(0.05, vec![(0.0, 0.01), (1.0, 0.014)], &usd).unwrap();
    let foreign = LgmRateModel::new(0.05, 0.01, &eur);
    let fx = LgmFxModel::new(&rates, &foreign, 0.12, 1.10, 0.25);
    let equity = LgmEquityModel::new(&rates, 0.20, 100.0, 0.01, -0.25);
    measure("lgm.p0", rates.P_discount(0.0, 5.0, 0.0).unwrap());
    measure("lgm.par", rates.P_discount(2.0, 2.0, 0.03).unwrap());
    measure("lgm.variance", rates.zeta(3.0));
    measure("lgm.zero", LgmRateModel::new(0.0, 0.01, &usd).zeta(3.0));
    for n in [12, 120, 1200] {
        let step = 3.0 / n as f64;
        let variance: f64 = (0..n)
            .map(|k| {
                rates
                    .evolve_domestic_factor_euler(k as f64 * step, 0.0, step, step.sqrt())
                    .powi(2)
            })
            .sum();
        measure(&format!("lgm.euler{n}"), variance);
    }
    measure(
        "lgm.fx",
        fx.evolve_fx_spot_log_euler(0.0, 1.10, 0.0, 0.0, 0.25, 0.5)
            .unwrap(),
    );
    measure(
        "lgm.spot",
        equity
            .evolve_spot_log_euler(0.0, 100.0, 0.0, 0.25, -0.5)
            .unwrap(),
    );
}

fn calibration() {
    let today = Date::new(2026, 1, 15);
    let curve = flat_curve(today, 0.04);
    let mut quotes = QuoteStore::new(today);
    let mut ids = Vec::new();
    for (expiry, vol) in [("6M", 0.21), ("1Y", 0.26), ("18M", 0.25)] {
        let id = format!("CapletFloorlet_USD_SOFR_3M_{expiry}_Absolute_0.04_Straddle_Black");
        quotes.add_quote(Quote::new(
            QuoteDetails::from_str(&id).unwrap(),
            QuoteLevels::with_mid(vol),
        ));
        ids.push(id);
    }
    let mut model = HullWhite::new(0.1, &curve);
    model.calibrate(&ids, &quotes, &curve, Level::Mid).unwrap();
    for (i, record) in model
        .calibration_quality()
        .unwrap()
        .records
        .iter()
        .enumerate()
    {
        for (key, value) in [
            ("target", record.market_price),
            ("fit", record.model_price),
            ("schedule", record.schedule_price),
            ("sigma", record.calibrated_sigma),
            ("expiry", record.t),
            ("end", record.big_t),
            ("forward", record.forward_rate),
        ] {
            measure(&format!("hw.{key}{i}"), value);
        }
    }
}

fn implicit_risk() {
    // Calibrated state x solves x^2=q. Observation x^3+qx has curvature in q.
    let f = CompiledFunction::try_trace_with_order(&[2.0, 4.0], DerivativeOrder::Second, |v| {
        Ok::<_, &str>(vec![v[0] * v[0] - v[1], v[0].powf(3.0) + v[0] * v[1]])
    })
    .unwrap();
    let risk = ImplicitDerivatives::evaluate(&f, &[2.0, 4.0], 1).unwrap();
    measure("risk.dx", risk.state_jacobian()[0]);
    measure("risk.dxx", risk.state_hessians().unwrap()[0]);
    measure("risk.dv", risk.jacobian()[0]);
    measure("risk.dvv", risk.hessians().unwrap()[0]);
    measure(
        "risk.singular",
        f64::from(ImplicitDerivatives::evaluate(&f, &[0.0, 0.0], 1).is_err()),
    );
}

fn main() {
    overnight::run();
    fx::fx_options();
    credit_adjustments();
    funding_adjustments();
    contract_terms();
    simulation();
    calibration();
    implicit_risk();
}
