//! Price an in-progress SOFR swap before and after a weekend fixing shock.
use super::measure;
use quantsupport::prelude::*;

const NOTIONAL: f64 = 1_000_000.0;

fn price(friday_rate: Option<f64>) -> Result<EvaluationResults> {
    let friday = Date::new(2026, 1, 2);
    let monday = Date::new(2026, 1, 5);
    let wednesday = Date::new(2026, 1, 7);

    // One year of 4% continuously compounded ACT/365, quoted as a simple deposit.
    let mut store = QuoteStore::new(monday);
    let deposit = "FixedRateDeposit_USD_SOFR_1Y";
    store.add_quote(Quote::new(
        deposit.parse()?,
        QuoteLevels::with_mid(0.04_f64.exp_m1() * 360.0 / 365.0),
    ));
    let curve = CurveConfiguration::new(
        MarketIndex::SOFR,
        DayCounter::Actual365,
        Interpolator::LogLinear,
        true,
        vec![deposit.into()],
    );
    let mut fixings = FixingStore::default();
    // Keep an older observation to detect unintended carry-forward of stale data.
    fixings.add_fixing(&MarketIndex::SOFR, Date::new(2025, 12, 31), 0.025);
    if let Some(rate) = friday_rate {
        fixings.add_fixing(&MarketIndex::SOFR, friday, rate);
    }
    let mut context = PricingContext::new()
        .with_quote_store(store)
        .with_curve_configurations(vec![curve])
        .with_fixing_store(fixings);
    context.initialize()?;
    let swap = MakeOvernightIndexSwap::<Recorded>::new(
        MarketIndex::SOFR,
        monday,
        Period::new(5, TimeUnit::Days),
        0.04,
    )
    .with_start_date(friday)
    .with_maturity_date(wednesday)
    .with_notional(NOTIONAL)
    .build()?;
    let trade = OvernightIndexSwapTrade::new(swap, monday, NOTIONAL, Side::LongReceive);
    let pricer = DiscountedCashflowPricer::<
        OvernightIndexSwap<Recorded>,
        OvernightIndexSwapTrade<Recorded>,
    >::new();
    pricer.evaluate(&trade, &[Request::Value, Request::FairRate(0)], &context)
}

pub fn run() {
    let base = price(Some(0.03)).expect("SOFR swap with Friday fixing");
    let stressed = price(Some(0.05)).expect("SOFR swap with shocked Friday fixing");
    measure("ois.base", base.price().expect("SOFR present value"));
    measure("ois.fair_rate", base.fair_rate().expect("SOFR par rate"));
    measure("ois.stress", stressed.price().expect("SOFR stressed value"));
    let rejected = match price(None) {
        Err(err) => matches!(err.root_cause(), QSError::NotFoundErr(message)
            if message.contains("fixing") && message.contains("2026-01-02")),
        Ok(_) => false,
    };
    measure("ois.require_fixing", f64::from(rejected));
}
