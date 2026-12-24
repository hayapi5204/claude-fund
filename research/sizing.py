"""Position sizing of Section V-A, equations (8)-(12).

w_t = min( sigma* / sigma_hat_t,  f* / 4,  0.29 )
  sigma*      target volatility, 12% a year                       (8)
  sigma_hat_t EWMA volatility, RiskMetrics lambda = 0.94          (9)
  f*          Kelly fraction mu / sigma^2                         (10)
  f*/4        quarter Kelly                                       (11)
  0.29        max_strategy_weight (0.30, risk/limits.toml) less   (12)
              a 0.01 buffer, so price drift does not breach it
"""
import numpy as np
import pandas as pd

TARGET_VOL = 0.12
LAMBDA = 0.94
CAP = 0.29  # sizing target; the hard limit stays 0.30 in risk/limits.toml


def ewma_vol(daily_returns, lam=LAMBDA):
    """Annualized EWMA volatility, known at each close (uses returns up to t-1)."""
    r2 = daily_returns.pow(2).shift(1)
    var = r2.ewm(alpha=1 - lam, adjust=False).mean()
    return np.sqrt(252 * var)


def weight(sigma_hat, mu, sigma=None, target=TARGET_VOL, cap=CAP):
    """Final weight of eq. (12). sigma_hat: current vol estimate (annual);
    mu: expected annual excess return; sigma: vol used for Kelly
    (defaults to sigma_hat)."""
    sigma = sigma_hat if sigma is None else sigma
    if not (sigma_hat > 0 and sigma > 0):
        return 0.0
    kelly = mu / sigma**2
    return float(max(0.0, min(target / sigma_hat, kelly / 4, cap)))


def weights(daily_returns, mu, cap=CAP):
    """Weight series for a strategy's daily returns and an expected annual return."""
    vol = ewma_vol(daily_returns)
    return vol.apply(lambda s: weight(s, mu, cap=cap) if s == s else 0.0)
