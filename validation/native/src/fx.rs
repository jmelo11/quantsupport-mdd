//! Exercise the native EUR/USD option pricer independently of the Python constructor.
use quantsupport::{prelude::*, volatility::volatilityindexing::F64Key};
use std::{cell::RefCell, collections::HashMap, rc::Rc};

struct EurUsdMarket {
    today: Date,
    data: MarketData,
}

impl MarketDataProvider for EurUsdMarket {
    fn evaluation_date(&self) -> Date {
        self.today
    }

    fn handle_request(&self, _: &MarketDataRequest) -> Result<MarketData> {
        Ok(self.data.clone())
    }
}

fn market(today: Date, index: MarketIndex, spot: f64, vol: f64) -> EurUsdMarket {
    let mut store = ConstructedElementStore::default();
    let rate = RateDefinition::new(
        DayCounter::Actual365,
        Compounding::Continuous,
        Frequency::Annual,
    );
    for (name, value) in [
        (MarketIndex::Collateral(Currency::EUR, Currency::USD), 0.02),
        (MarketIndex::SOFR, 0.04),
    ] {
        let curve = FlatForwardTermStructure::new(today, Recorded::from(value), rate)
            .with_pillar_label(name.to_string());
        store.discount_curves_mut().insert(
            name.clone(),
            DiscountCurveElement::new(name, Rc::new(RefCell::new(curve))),
        );
    }
    let mut points = std::collections::BTreeMap::new();
    let mut labels = Vec::new();
    for days in [365, 730] {
        let mut row = std::collections::BTreeMap::new();
        for strike in [0.65, 1.10, 1.65] {
            row.insert(F64Key::new(strike), Recorded::from(vol));
            labels.push(format!("vol_{days}_{strike}"));
        }
        points.insert(Period::new(days, TimeUnit::Days), row);
    }
    let surface = InterpolatedVolatilitySurface::new(
        today,
        index.clone(),
        points,
        VolatilityType::Black,
        SmileType::Strike,
    )
    .with_labels(&labels);
    store.volatility_surfaces_mut().insert(
        index.clone(),
        VolatilitySurfaceElement::new(index, Rc::new(RefCell::new(surface))),
    );
    let mut fx = FxStore::new();
    fx.add_fx_rate(Currency::EUR, Currency::USD, Recorded::new(spot));
    EurUsdMarket {
        today,
        data: MarketData::new(HashMap::new(), store).with_fx_store(fx),
    }
}

fn price(kind: EuroOptionType, spot: f64, vol: f64) -> Result<EvaluationResults> {
    let today = Date::new(2026, 2, 24);
    let pair = FxPair::new(Currency::EUR, Currency::USD)?;
    let option = MakeFxEuropeanOption::default()
        .with_identifier("EURUSD".into())
        .with_expiry_date(Date::new(2027, 2, 24))
        .with_option_type(kind)
        .with_strike(1.10)
        .with_base_currency(Currency::EUR)
        .with_quote_currency(Currency::USD)
        .with_pair(pair)
        .build()?;
    let trade = FxEuropeanOptionTrade::new(option, today, 1_000_000., Side::LongReceive);
    let mut pricer = FxEuropeanOptionPricer::new();
    pricer.set_discount_policy(Box::new(SingleCurveCSADiscountPolicy::new(
        MarketIndex::SOFR,
        Currency::USD,
    )));
    pricer.evaluate(
        &trade,
        &[Request::Value, Request::Sensitivities],
        &market(today, MarketIndex::FxPair(pair), spot, vol),
    )
}

pub fn fx_options() {
    use EuroOptionType::{Call, Put};
    for (key, kind, spot, vol) in [
        ("call", Call, 1.1, 0.2),
        ("put", Put, 1.1, 0.2),
        ("zero", Call, 1.1, 0.0),
        ("stress", Put, 0.88, 0.4),
    ] {
        let price = price(kind, spot, vol).expect("EUR/USD option valuation");
        println!("fx.{key}\t{}", price.price().expect("premium"));
        if key == "call" {
            let risk = price.sensitivities().expect("currency risk");
            for (name, label) in [("delta", "EUR/USD"), ("vega", "vol_365_1.1")] {
                let position = risk
                    .instrument_keys()
                    .iter()
                    .position(|k| k == label)
                    .expect(label);
                println!("fx.{name}\t{}", risk.exposure()[position]);
            }
        }
    }
}
