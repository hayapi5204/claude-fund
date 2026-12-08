//! Pre-trade risk check (Listing 9) and the limits loader (Listing 8).
//! This crate decides nothing about what to trade and talks to no broker.

use serde::Deserialize;
use std::path::Path;

pub struct Order { pub qty: f64, pub price: f64 }
pub struct Book  { pub gross: f64, pub equity: f64 }
pub struct Limits { pub max_order: f64,
                    pub max_gross: f64,
                    pub halted: bool }

#[derive(Debug, PartialEq, Eq)]
pub enum Reject { Halted, OrderTooLarge, GrossLimit }

#[inline]
pub fn pre_trade(o: &Order, b: &Book, l: &Limits)
    -> Result<(), Reject> {
    if l.halted { return Err(Reject::Halted); }
    let notional = o.qty.abs() * o.price;
    if notional > l.max_order {
        return Err(Reject::OrderTooLarge);
    }
    if b.gross + notional > l.max_gross * b.equity {
        return Err(Reject::GrossLimit);
    }
    Ok(())
}

/// risk/limits.toml, exactly the keys of Listing 8.
#[derive(Debug, Clone, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct RiskConfig {
    pub max_strategy_weight: f64,
    pub max_gross_exposure: f64,
    pub daily_loss_halt: f64,
    pub max_drawdown: f64,
    pub max_data_age_bars: u32,
    pub kill_switch_file: String,
}

#[derive(Debug, PartialEq)]
pub enum ConfigError { Io(String), Parse(String), Invalid(&'static str) }

impl RiskConfig {
    pub fn from_toml(s: &str) -> Result<Self, ConfigError> {
        let c: RiskConfig = toml::from_str(s).map_err(|e| ConfigError::Parse(e.to_string()))?;
        c.validate()?;
        Ok(c)
    }
    pub fn load(path: &Path) -> Result<Self, ConfigError> {
        let s = std::fs::read_to_string(path).map_err(|e| ConfigError::Io(e.to_string()))?;
        Self::from_toml(&s)
    }
    fn validate(&self) -> Result<(), ConfigError> {
        if !(self.max_strategy_weight > 0.0 && self.max_strategy_weight <= 1.0) {
            return Err(ConfigError::Invalid("max_strategy_weight must be in (0, 1]"));
        }
        if !(self.max_gross_exposure > 0.0 && self.max_gross_exposure.is_finite()) {
            return Err(ConfigError::Invalid("max_gross_exposure must be > 0"));
        }
        if !(self.daily_loss_halt < 0.0) { return Err(ConfigError::Invalid("daily_loss_halt must be < 0")); }
        if !(self.max_drawdown < 0.0) { return Err(ConfigError::Invalid("max_drawdown must be < 0")); }
        if self.kill_switch_file.is_empty() { return Err(ConfigError::Invalid("kill_switch_file is empty")); }
        Ok(())
    }
}

/// What the engine must do, decided by the limits, never by a person or a model.
#[derive(Debug, PartialEq, Eq, Clone, Copy, PartialOrd, Ord)]
pub enum Action { Trade, BlockTrading, HaltNewOrders, Flatten, CancelAllStop }

/// State the engine observes each bar.
pub struct State {
    pub equity: f64,
    pub daily_return: f64,   // e.g. -0.01 = -1% today
    pub drawdown: f64,       // e.g. -0.05 = 5% below peak
    pub data_age_bars: u32,
    pub kill_file_present: bool,
}

/// The single most severe action required by the limits.
pub fn required_action(c: &RiskConfig, s: &State) -> Action {
    if s.kill_file_present { return Action::CancelAllStop; }
    if s.drawdown <= c.max_drawdown { return Action::Flatten; }
    if s.daily_return <= c.daily_loss_halt { return Action::HaltNewOrders; }
    if s.data_age_bars > c.max_data_age_bars { return Action::BlockTrading; }
    Action::Trade
}

/// Limits for one strategy's orders: a single order may not exceed the
/// strategy's weight cap; anything but Trade halts new orders.
pub fn limits_for(c: &RiskConfig, s: &State) -> Limits {
    Limits {
        max_order: c.max_strategy_weight * s.equity,
        max_gross: c.max_gross_exposure,
        halted: required_action(c, s) != Action::Trade,
    }
}
