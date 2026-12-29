//! Exercise the public ALM API in all six portfolio registration orders.
//! The fixed-volume control and the conditional rule share one flat market.
//! Compare the resulting principal and seven-day accruals in benchmarks.py.
use quantsupport::prelude::*;

const REGULAR_AMOUNT: f64 = 100_000.0;
const OPTIONAL_AMOUNT: f64 = 50_000.0;
const GAP_LIMIT: f64 = 50_000.0;

/// A custom customer policy issues if the observed bank funding gap is below a limit.
struct GapLimitedOrigination {
    issue_date: Date,
    loan: MakeLoan,
    pricing: FTPPricing,
}

impl OriginationRule for GapLimitedOrigination {
    fn register_market_requirements(&self, schedule: &mut OriginationSchedule<'_>) -> Result<()> {
        schedule.register_template(self.issue_date, &self.loan, &self.pricing, None)?;
        Ok(())
    }

    fn originate_trades(&self, context: &mut OriginationContext<'_>) -> Result<()> {
        if self.issue_date == context.date() && context.funding_gap() < GAP_LIMIT {
            context.issue_trade(&self.loan, &self.pricing, OPTIONAL_AMOUNT, None, false)?;
        }
        Ok(())
    }
}

#[derive(Clone, Copy, PartialEq, Debug)]
enum Desk {
    Regular,
    Optional,
    Treasury,
}

use Desk::{Optional, Regular, Treasury};

const ORDERS: [[Desk; 3]; 6] = [
    [Regular, Optional, Treasury],
    [Regular, Treasury, Optional],
    [Treasury, Regular, Optional],
    [Optional, Regular, Treasury],
    [Optional, Treasury, Regular],
    [Treasury, Optional, Regular],
];

struct Projection {
    lending: f64,
    borrowing: f64,
    net_interest_income: f64,
}

/// Start with an empty bank, settle a month of production and accrue seven days.
fn simulate_order(registration: [Desk; 3], use_gap_limit: bool) -> Result<Projection> {
    let today = Date::new(2026, 1, 15);
    let issue_date = Date::new(2026, 2, 15);
    let horizon = issue_date + 7;
    let basis = DayCounter::Actual365;
    let liquidity_curve = MarketIndex::Other("EUR-LP".into());
    let context = PricingContext::new()
        .with_quote_store(QuoteStore::new(today))
        .with_base_currency(Currency::EUR);
    let mut simulation = ALMSimulation::new(&context, horizon)?;

    let loan = MakeLoan::default()
        .with_currency(Currency::EUR)
        .with_maturity_tenor(Period::new(2, TimeUnit::Years))
        .with_payment_frequency(Frequency::Monthly)
        .with_repayment_structure(LoanRepaymentStructure::Bullet)
        .with_coupons(vec![CashflowType::fixed(0.0, basis)]);
    let customer_pricing = FTPPricing::new(MarketIndex::ESTR, liquidity_curve.clone(), 0.015)?;
    for desk in registration {
        let rules = simulation.add_portfolio(Portfolio::mixed(format!("{desk:?}"))?)?;
        match desk {
            Treasury => {
                let mut funding = RollingFundingOrigination::new();
                let pricing = FTPPricing::new(MarketIndex::ESTR, liquidity_curve.clone(), 0.002)?;
                funding.add_template(1.0, loan.clone(), pricing)?;
                rules.set_origination(funding)?;
            }
            Optional if use_gap_limit => {
                rules.set_origination(GapLimitedOrigination {
                    issue_date,
                    loan: loan.clone(),
                    pricing: customer_pricing.clone(),
                })?;
            }
            Regular | Optional => {
                let amount = if desk == Regular {
                    REGULAR_AMOUNT
                } else {
                    OPTIONAL_AMOUNT
                };
                let mut production = FixedVolumeOrigination::new(amount);
                production.add_template(1.0, loan.clone(), customer_pricing.clone())?;
                rules.set_origination(production)?;
            }
        }
    }

    let rates = RateDefinition::new(basis, Compounding::Continuous, Frequency::Annual);
    let benchmark = FlatForwardTermStructure::new(today, 0.03, rates);
    let premium = FlatForwardTermStructure::new(today, 0.004, rates);
    let mut model = LGMMarketModel::new(Currency::EUR, MarketIndex::ESTR, today, basis)
        .with_n_paths(1)
        .with_seed(73);
    model.add_curve_model(MarketIndex::ESTR, LGMRateModel::new(0.03, 0.0, &benchmark));
    model.add_curve_model(liquidity_curve, LGMRateModel::new(0.03, 0.0, &premium));
    let scenarios = simulation.market_requirements()?.prepare(&context, model)?;
    let results = simulation.simulate(&scenarios)?;

    let mut lending = 0.0;
    let mut borrowing = 0.0;
    for row in results.trades() {
        assert_eq!(row.date(), issue_date);
        if row.portfolio() == "Treasury" {
            borrowing += row.principal();
        } else {
            lending += row.principal();
        }
    }
    let names = registration.map(|desk| format!("{desk:?}"));
    assert_eq!(results.earnings().portfolios(), names);
    let net_interest_income = results
        .earnings()
        .period(0, horizon)?
        .iter()
        .map(|period| period.nii())
        .sum();
    Ok(Projection {
        lending,
        borrowing,
        net_interest_income,
    })
}

/// Emit the observed outcomes before applying any financial acceptance limits.
fn main() -> Result<()> {
    println!("rule,first,second,third,lending_eur,borrowing_eur,seven_day_nii_eur");
    for use_gap_limit in [false, true] {
        let policy = if use_gap_limit {
            "gap_limited"
        } else {
            "fixed"
        };
        for registration in ORDERS {
            let [first, second, third] = registration;
            let projection = simulate_order(registration, use_gap_limit)?;
            println!(
                "{policy},{first:?},{second:?},{third:?},{},{},{}",
                projection.lending, projection.borrowing, projection.net_interest_income
            );
        }
    }
    Ok(())
}
