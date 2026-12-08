use engine::*;
use proptest::prelude::*;

const LISTING8: &str = include_str!("../../risk/limits.toml");

proptest! {
    #![proptest_config(ProptestConfig::with_cases(1_000_000))]

    // No accepted order ever crosses a limit.
    #[test]
    fn accepted_orders_never_cross_limits(
        qty in -1e6f64..1e6, price in 0.0f64..1e5,
        gross in 0.0f64..2e7, equity in 1.0f64..1e7,
        max_order in 0.0f64..1e7, max_gross in 0.0f64..3.0, halted: bool)
    {
        let o = Order { qty, price };
        let b = Book { gross, equity };
        let l = Limits { max_order, max_gross, halted };
        if pre_trade(&o, &b, &l).is_ok() {
            let n = qty.abs() * price;
            prop_assert!(!halted);
            prop_assert!(n <= max_order);
            prop_assert!(gross + n <= max_gross * equity);
        }
    }

    // Halted always rejects, whatever the order.
    #[test]
    fn halted_always_rejects(qty in -1e9f64..1e9, price in 0.0f64..1e9) {
        let l = Limits { max_order: f64::MAX, max_gross: f64::MAX, halted: true };
        let b = Book { gross: 0.0, equity: 1.0 };
        prop_assert_eq!(pre_trade(&Order { qty, price }, &b, &l), Err(Reject::Halted));
    }

    // Any breach of Listing 8 halts new orders.
    #[test]
    fn breach_halts(eq in 1.0f64..1e7, dr in -0.5f64..0.5, dd in -0.9f64..0.0,
                    age in 0u32..10, kill: bool) {
        let c = RiskConfig::from_toml(LISTING8).unwrap();
        let s = State { equity: eq, daily_return: dr, drawdown: dd,
                        data_age_bars: age, kill_file_present: kill };
        let breach = kill || dd <= -0.15 || dr <= -0.02 || age > 2;
        prop_assert_eq!(limits_for(&c, &s).halted, breach);
    }
}

#[test]
fn loads_listing_8() {
    let c = RiskConfig::from_toml(LISTING8).unwrap();
    assert_eq!(c.max_strategy_weight, 0.30);
    assert_eq!(c.max_gross_exposure, 1.00);
    assert_eq!(c.daily_loss_halt, -0.02);
    assert_eq!(c.max_drawdown, -0.15);
    assert_eq!(c.max_data_age_bars, 2);
    assert_eq!(c.kill_switch_file, "KILL");
}

#[test]
fn rejects_bad_config() {
    assert!(RiskConfig::from_toml("max_strategy_weight = 0.3").is_err());
    let bad = LISTING8.replace("-0.02", "0.02");
    assert!(matches!(RiskConfig::from_toml(&bad), Err(ConfigError::Invalid(_))));
    let extra = format!("{LISTING8}\nleverage = 5\n");
    assert!(RiskConfig::from_toml(&extra).is_err());
}

#[test]
fn severity_order() {
    let c = RiskConfig::from_toml(LISTING8).unwrap();
    let s = |dr, dd, age, kill| State { equity: 1e5, daily_return: dr, drawdown: dd,
                                         data_age_bars: age, kill_file_present: kill };
    assert_eq!(required_action(&c, &s(0.0, 0.0, 0, false)), Action::Trade);
    assert_eq!(required_action(&c, &s(0.0, 0.0, 3, false)), Action::BlockTrading);
    assert_eq!(required_action(&c, &s(-0.03, 0.0, 0, false)), Action::HaltNewOrders);
    assert_eq!(required_action(&c, &s(-0.03, -0.2, 0, false)), Action::Flatten);
    assert_eq!(required_action(&c, &s(-0.03, -0.2, 9, true)), Action::CancelAllStop);
}
