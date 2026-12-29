//! Test a rate-sensitive mortgage decision when a purely interim report is inserted.
//! Compare independently rebuilt scenario grids with one common prepared market.

use quantsupport::prelude::{
    ALMResults, ALMSimulation, CashflowType, Compounding, Currency, Date, DayCounter,
    DiscountRequest, FTPPricing, FlatForwardTermStructure, ForwardRateRequest, Frequency,
    LGMMarketModel, LGMRateModel, LoanRepaymentStructure, LoanTrade, MakeLoan, MarketIndex,
    MarketModel, MatchedFundingOrigination, OriginationContext, OriginationRule,
    OriginationSchedule, Period, PeriodEarnings, Portfolio, PreparedScenarios, PricingContext,
    QSError, QuoteStore, RateDefinition, RateObservationProvider, Result, TimeUnit,
};

const PATHS: usize = 32;
const NOTIONAL: f64 = 100_000.0;
const MARGIN: f64 = 0.015;
const RATE_LIMIT: f64 = 0.031;
const BASIS: DayCounter = DayCounter::Actual365;

/// One application for a three-year fixed mortgage on a specified decision date.
struct ThresholdOrigination {
    date: Date,
    mortgage: MakeLoan,
    pricing: FTPPricing,
}

impl OriginationRule for ThresholdOrigination {
    /// Ask for the 90-day discount and all possible coupon dates before approval.
    fn register_market_requirements(&self, schedule: &mut OriginationSchedule<'_>) -> Result<()> {
        schedule.market_requirements_mut().observe_discount(
            self.date,
            DiscountRequest::new(MarketIndex::ESTR, self.date + 90),
        )?;
        schedule.register_template(self.date, &self.mortgage, &self.pricing, None)?;
        Ok(())
    }

    /// Issue only if the simple ACT/365 90-day rate is at most 3.1%.
    fn originate_trades(&self, context: &mut OriginationContext<'_>) -> Result<()> {
        if context.date() != self.date {
            return Ok(());
        }
        let discount = context
            .observed_market()
            .discount_factor(&DiscountRequest::new(MarketIndex::ESTR, self.date + 90))?;
        let rate = (1.0 / discount - 1.0) * 365.0 / 90.0;
        if rate <= RATE_LIMIT {
            context.issue_trade(&self.mortgage, &self.pricing, NOTIONAL, None, false)?;
        }
        Ok(())
    }
}

/// Check as-of visibility before, at and after April's only application.
/// The one-day ESTR rate is a separate control for the dated fixing accessor.
fn check_observations<M: MarketModel<f64>>(
    market: &PreparedScenarios<f64, M>,
    decision: Date,
    overnight: &ForwardRateRequest,
    bookings: &[bool],
) -> Result<()> {
    for (path, &accepted) in bookings.iter().enumerate() {
        let discounts = market.discount_factors(path)?;
        let mut published = None;
        for date in [
            market.opening_date(),
            decision - 1,
            decision,
            market.horizon(),
        ] {
            let prices = market.observations_on(date, &discounts)?;
            if date < decision {
                assert!(matches!(
                    prices.index_fixing(overnight),
                    Err(QSError::InvalidValueErr(_))
                ));
            } else if date == decision {
                let one_day = prices
                    .discount_factor(&DiscountRequest::new(MarketIndex::ESTR, decision + 1))?;
                let rate = prices.index_fixing(overnight)?;
                assert!((rate - (1.0 / one_day - 1.0) * 360.0).abs() < 1e-10);
                published = Some(rate);

                // Recheck the lending cutoff as a price inequality.
                let discount = prices
                    .discount_factor(&DiscountRequest::new(MarketIndex::ESTR, decision + 90))?;
                let lower_price = 1.0 / (1.0 + RATE_LIMIT * 90.0 / 365.0);
                assert_eq!(accepted, discount >= lower_price);
            } else {
                assert_eq!(Some(prices.index_fixing(overnight)?), published);
            }
        }
        assert!(published.is_some());
    }
    Ok(())
}

/// Check real signed Treasury tickets and accrued spread, indexed by path.
fn verify_booking(results: &ALMResults, decision: Date) -> Result<Vec<bool>> {
    let mut accepted = vec![false; PATHS];
    let mut funded = vec![false; PATHS];
    let mut liquidity = [0.0; PATHS];
    for trade in results.trades() {
        assert_eq!(trade.date(), decision);
        assert_eq!(trade.principal(), NOTIONAL);
        let bookings = match trade.portfolio() {
            "Applications" => {
                assert_eq!(trade.side(), quantsupport::prelude::Side::LongReceive);
                liquidity[trade.path()] = trade.liquidity_premium();
                &mut accepted
            }
            "Treasury" => {
                assert_eq!(trade.side(), quantsupport::prelude::Side::ShortPay);
                &mut funded
            }
            _ => panic!("Unexpected portfolio"),
        };
        assert!(!bookings[trade.path()]);
        bookings[trade.path()] = true;
    }
    assert_eq!(funded, accepted);
    for (path, &approved) in accepted.iter().enumerate() {
        let rows = results.earnings().scenario(path)?;
        let income: f64 = rows.iter().map(PeriodEarnings::nii).sum();
        let after_lp: f64 = rows
            .iter()
            .map(PeriodEarnings::after_liquidity_and_hedges)
            .sum();
        // Customer interest includes LP. Reported NII deducts the term benchmark.
        // Deducting external LP separately leaves the margin over 91 actual days.
        let exposure = if approved {
            NOTIONAL * 91.0 / 365.0
        } else {
            0.0
        };
        let expected = exposure * (MARGIN + liquidity[path]);
        assert!(
            (income - expected).abs() < 1e-8,
            "Actual {income}, expected {expected}"
        );
        assert!((after_lp - exposure * MARGIN).abs() < 1e-8);
    }
    Ok(accepted)
}

fn main() -> Result<()> {
    println!("volatility,path,discount,original,extra,base_first,extra_first");
    let opening = Date::new(2026, 1, 15);
    let interim = Date::new(2026, 3, 16);
    let decision = Date::new(2026, 4, 15);
    let horizon = Date::new(2026, 7, 15);
    let context = PricingContext::new()
        .with_quote_store(QuoteStore::new(opening))
        .with_base_currency(Currency::EUR);
    let liquidity = MarketIndex::Other("EUR-LP".into());
    let mortgage = MakeLoan::default()
        .with_currency(Currency::EUR)
        .with_maturity_tenor(Period::new(3, TimeUnit::Years))
        .with_repayment_structure(LoanRepaymentStructure::Bullet)
        .with_payment_frequency(Frequency::Annual)
        .with_coupons(vec![CashflowType::fixed(0.0, BASIS)]);
    let mut original = ALMSimulation::new(&context, horizon)?;
    let mut revised = ALMSimulation::new(&context, horizon)?;
    revised.add_report(interim)?;
    for simulation in [&mut original, &mut revised] {
        simulation.add_report(decision)?;
        let applications = Portfolio::<LoanTrade>::empty("Applications".into())?;
        simulation
            .add_portfolio(applications)?
            .set_origination(ThresholdOrigination {
                date: decision,
                mortgage: mortgage.clone(),
                pricing: FTPPricing::new(MarketIndex::ESTR, liquidity.clone(), MARGIN)?,
            })?;
        let mut matched = MatchedFundingOrigination::new();
        matched.add_template(
            1.0,
            mortgage.clone(),
            FTPPricing::new(MarketIndex::ESTR, liquidity.clone(), 0.0)?,
        )?;
        let treasury = Portfolio::<LoanTrade>::empty("Treasury".into())?;
        simulation
            .add_portfolio(treasury)?
            .set_origination(matched)?;
    }
    let overnight = ForwardRateRequest::published_on_or_before(&MarketIndex::ESTR, decision)?;
    let rates = RateDefinition::new(BASIS, Compounding::Continuous, Frequency::Annual);
    let benchmark = FlatForwardTermStructure::new(opening, 0.03, rates);
    let premium = FlatForwardTermStructure::new(opening, 0.004, rates);
    for volatility in [0.0, 0.01] {
        let new_market = || {
            let mut model = LGMMarketModel::new(Currency::EUR, MarketIndex::ESTR, opening, BASIS)
                .with_n_paths(PATHS)
                .with_seed(73);
            model.add_curve_model(
                MarketIndex::ESTR,
                LGMRateModel::new(0.03, volatility, &benchmark),
            );
            model.add_curve_model(liquidity.clone(), LGMRateModel::new(0.03, 0.0, &premium));
            model
        };
        let mut base_schedule = original.market_requirements()?;
        base_schedule.observe_fixing(&overnight)?;
        let mut split_schedule = revised.market_requirements()?;
        split_schedule.observe_fixing(&overnight)?;
        let earlier = base_schedule.prepare(&context, new_market())?;
        let later = split_schedule.prepare(&context, new_market())?;
        let original_result = original.simulate(&earlier)?;
        let revised_result = revised.simulate(&later)?;
        let base = verify_booking(&original_result, decision)?;
        let split = verify_booking(&revised_result, decision)?;
        assert_eq!(original_result.earnings().reports(), &[decision, horizon]);
        assert_eq!(
            revised_result.earnings().reports(),
            &[interim, decision, horizon]
        );
        assert_eq!(
            original_result.trades().len(),
            revised_result.trades().len()
        );
        for (ticket, other) in original_result.trades().iter().zip(revised_result.trades()) {
            assert_eq!(ticket.customer_rate(), other.customer_rate());
            assert_eq!(ticket.benchmark(), other.benchmark());
            assert_eq!(ticket.liquidity_premium(), other.liquidity_premium());
        }
        check_observations(&earlier, decision, &overnight, &base)?;
        check_observations(&later, decision, &overnight, &split)?;
        assert_eq!(base, split, "interim report changed approvals");
        assert_eq!(earlier.model_dates(), later.model_dates());
        assert!(!earlier.model_dates().contains(&interim));
        for path in 0..PATHS {
            assert_eq!(
                earlier.discount_factors(path)?,
                later.discount_factors(path)?
            );
        }
        if volatility == 0.0 {
            assert!(base.iter().all(|&issued| issued));
        } else {
            assert!(base.iter().any(|&issued| issued) && base.iter().any(|&issued| !issued));
        }
        let mut merged = Vec::new();
        // Both policies read the very same market. They retain their own reporting calendars.
        for (first, second) in [(&original, &revised), (&revised, &original)] {
            let mut schedule = first.market_requirements()?;
            schedule.merge_requirements(second.market_requirements()?)?;
            schedule.observe_fixing(&overnight)?;
            let shared = schedule.prepare(&context, new_market())?;
            let left = original.simulate(&shared)?;
            let right = revised.simulate(&shared)?;
            assert_eq!(left.earnings().reports(), &[decision, horizon]);
            assert_eq!(right.earnings().reports(), &[interim, decision, horizon]);
            let acceptances = verify_booking(&left, decision)?;
            assert_eq!(base, acceptances);
            assert_eq!(acceptances, verify_booking(&right, decision)?);
            merged.push(acceptances.clone());
            check_observations(&shared, decision, &overnight, &acceptances)?;
            assert_eq!(left.trades().len(), right.trades().len());
            for (loan, other) in left.trades().iter().zip(right.trades()) {
                assert_eq!(loan.path(), other.path());
                assert_eq!(loan.portfolio(), other.portfolio());
                assert_eq!(loan.maturity(), other.maturity());
                assert_eq!(loan.customer_rate(), other.customer_rate());
                assert_eq!(loan.benchmark(), other.benchmark());
                assert_eq!(loan.liquidity_premium(), other.liquidity_premium());
            }
        }
        for path in 0..PATHS {
            let discounts = earlier.discount_factors(path)?;
            let market = earlier.observations_on(decision, &discounts)?;
            let discount =
                market.discount_factor(&DiscountRequest::new(MarketIndex::ESTR, decision + 90))?;
            println!(
                "{volatility},{path},{discount},{},{},{},{}",
                u8::from(base[path]),
                u8::from(split[path]),
                u8::from(merged[0][path]),
                u8::from(merged[1][path])
            );
        }
    }
    Ok(())
}
