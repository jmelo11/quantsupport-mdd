//! Measurements for MDD-26. The reference calculations live outside the pricing library.
use quantsupport::{
    math::interpolation::interpolator::Interpolator,
    models::{
        hullwhite::{hullwhitemodel::HullWhite, parameters::hull_white_piecewise_variance},
        montecarloengine::PathGenerator,
    },
    quotes::{
        quote::{Level, Quote, QuoteDetails, QuoteLevels},
        quotestore::QuoteStore,
    },
    rates::yieldtermstructure::discounttermstructure::DiscountTermStructure,
    time::{date::Date, daycounter::DayCounter},
    utils::errors::Result,
};
use std::str::FromStr;

type Curve = DiscountTermStructure<f64>;
const QUOTES: [f64; 3] = [0.21, 0.26, 0.25];

fn measure(name: &str, value: f64) {
    assert!(value.is_finite(), "non-finite measurement {name}");
    println!("{name}\t{value:.17e}");
}

fn flat_curve(rate: f64) -> Result<Curve> {
    let today = Date::new(2026, 1, 15);
    Curve::new(
        vec![today, today + 3650],
        vec![1.0, (-10.0 * rate).exp()],
        DayCounter::Actual365,
        Interpolator::LogLinear,
        true,
    )
}

fn fit(curve: &Curve, quotes: [f64; 3], reversed: bool) -> Result<HullWhite<'_, f64>> {
    let mut store = QuoteStore::new(Date::new(2026, 1, 15));
    let mut ids = Vec::new();
    for (expiry, vol) in ["6M", "1Y", "18M"].into_iter().zip(quotes) {
        let id = format!("CapletFloorlet_USD_SOFR_3M_{expiry}_Absolute_0.04_Straddle_Black");
        store.add_quote(Quote::new(
            QuoteDetails::from_str(&id)?,
            QuoteLevels::with_mid(vol),
        ));
        ids.push(id);
    }
    if reversed {
        ids.reverse();
    }
    let mut model = HullWhite::new(0.1, curve);
    model.calibrate(&ids, &store, curve, Level::Mid)?;
    Ok(model)
}

fn intervals(model: &HullWhite<'_, f64>) -> Vec<f64> {
    model
        .vol_func()
        .unwrap()
        .iter()
        .map(|entry| entry.1)
        .collect()
}

fn basket(curve: &Curve) -> Result<()> {
    let model = fit(curve, QUOTES, false)?;
    let schedule = model.vol_func().unwrap();
    let quality = model.calibration_quality().unwrap();
    for (index, ((start, sigma), record)) in schedule.iter().zip(&quality.records).enumerate() {
        measure(&format!("start{index}"), *start);
        measure(&format!("interval{index}"), *sigma);
        measure(&format!("constant{index}"), record.calibrated_sigma);
        measure(&format!("premium{index}"), record.schedule_price * 1e6);
    }
    let jacobian = schedule.ift_sensitivities().unwrap();
    for (row, entries) in jacobian.iter().enumerate() {
        for (col, value) in entries.iter().enumerate() {
            measure(&format!("jac{row}{col}"), *value);
        }
    }
    for (size, bump) in [("wide", 1e-4), ("narrow", 5e-5)] {
        for col in 0..3 {
            let at = |shift| {
                let mut quotes = QUOTES;
                quotes[col] += shift;
                fit(curve, quotes, false).map(|trial| intervals(&trial))
            };
            let (up, down) = (at(bump)?, at(-bump)?);
            for row in 0..3 {
                measure(
                    &format!("{size}{row}{col}"),
                    (up[row] - down[row]) / (2.0 * bump),
                );
            }
        }
    }
    let reverse = fit(curve, QUOTES, true)?;
    for (index, sigma) in intervals(&reverse).iter().enumerate() {
        measure(&format!("reverse{index}"), *sigma);
    }
    let infeasible = fit(curve, [0.21, 0.26, 0.05], false);
    measure(
        "rejected",
        f64::from(
            infeasible.is_err_and(|e| e.to_string().contains("nonpositive incremental variance")),
        ),
    );

    // Isolate the diffusion across the first knot, eliminating the drift by symmetry.
    let first = quality.records[0].t;
    let shock = |draw: f64| -> Result<f64> {
        let mut path = [0.0];
        model.generate(&[first], &[draw], &mut path)?;
        Ok(path[0])
    };
    measure("knot", (shock(1.0)? - shock(-1.0)?) / (2.0 * first.sqrt()));
    Ok(())
}

fn pricing(curve: &Curve) -> Result<()> {
    let model = HullWhite::new(0.1, curve);
    measure("bond", model.zcb_price(0.04, 0.0, 5.0, 0.01, curve)?);
    measure("theta", model.theta(2.0, 0.01, curve)?);
    let call = model.bond_call_price(1.0, 4.0, 0.9, 0.01, curve)?;
    let put = model.bond_put_price(1.0, 4.0, 0.9, 0.01, curve)?;
    measure("parity", (call - put) * 1e6);
    let caplet = |strike, sigma| model.caplet_price(strike, 1.0, 1.25, sigma, curve);
    let base = caplet(0.04, 0.01)?;
    measure("cap", 1e6 * base);
    measure(
        "floor",
        1e6 * model.floorlet_price(0.04, 1.0, 1.25, 0.01, curve)?,
    );
    measure("high_strike", 1e6 * caplet(0.05, 0.01)?);
    measure("high_vol", 1e6 * caplet(0.04, 0.03)?);
    measure("low_vol", 1e6 * caplet(0.04, 1e-8)?);
    let payments = [(2.0, 1.0), (3.0, 1.0), (4.0, 1.0)];
    measure(
        "payer",
        1e6 * model.swaption_price(0.04, 1.0, &payments, 0.01, curve)?,
    );
    for (key, rate) in [("negative", -0.01), ("high_rate", 0.10)] {
        let stressed = flat_curve(rate)?;
        measure(
            key,
            1e6 * HullWhite::new(0.1, &stressed).caplet_price(rate, 1.0, 1.25, 0.01, &stressed)?,
        );
    }
    let steps = [(0.0, 0.01), (1.0, 0.02)];
    for (key, speed) in [("split", 0.1), ("zero", 0.0)] {
        measure(
            key,
            hull_white_piecewise_variance(speed, &steps, 0.75, 1.25),
        );
    }
    Ok(())
}

fn simulation(curve: &Curve) -> Result<()> {
    let model = HullWhite::new(0.1, curve).with_constant_volatility(0.01);
    for steps in [20, 200, 2000] {
        let times: Vec<_> = (1..=steps).map(|i| 5.0 * i as f64 / steps as f64).collect();
        let mut path = vec![0.0; steps];
        model.generate(&times, &vec![0.0; steps], &mut path)?;
        measure(&format!("mean{steps}"), path[steps - 1]);
        let integral = |rates: &[f64]| {
            let interior: f64 = rates[..steps - 1].iter().sum();
            (5.0 / steps as f64) * (0.5 * (0.04 + rates[steps - 1]) + interior)
        };
        let mean_integral = integral(&path);
        let mut integral_variance = 0.0;
        // A unit innovation at each step gives the linear weight of that draw.
        let mut draws = vec![0.0; steps];
        let mut variance = 0.0;
        let mean = path[steps - 1];
        for index in 0..steps {
            draws[index] = 1.0;
            model.generate(&times, &draws, &mut path)?;
            variance += (path[steps - 1] - mean).powi(2);
            integral_variance += (integral(&path) - mean_integral).powi(2);
            draws[index] = 0.0;
        }
        measure(&format!("variance{steps}"), variance);
        measure(
            &format!("discount{steps}"),
            (-mean_integral + 0.5 * integral_variance).exp(),
        );
    }
    Ok(())
}

fn main() -> Result<()> {
    let curve = flat_curve(0.04)?;
    pricing(&curve)?;
    basket(&curve)?;
    simulation(&curve)
}
