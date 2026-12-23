"""Evidence principles the advisor is allowed to lean on.

Each card carries a real citation, an honest status, and the exact role it
plays in the engine. The advisor may not cite a principle the engine did not
use, and may not use a principle that is not on this list.
"""

PRINCIPLES = [
    {
        "id": "PR-VC-01",
        "name": "Volatility clusters",
        "claim": "High (low) volatility today predicts high (low) volatility over the "
                 "next days-to-weeks far better than chance.",
        "sources": ["Engle, R. (1982). 'Autoregressive Conditional Heteroscedasticity "
                    "with Estimates of the Variance of United Kingdom Inflation.' "
                    "Econometrica 50(1), 987-1007."],
        "applies": "Range sizing at every horizon (the 80%/95% bands, not the direction).",
        "role_in_engine": "Empirical forward-return percentiles replace constant "
                          "textbook vol; recent vol regime scales the bands.",
        "status": "One of the most replicated results in financial econometrics.",
    },
    {
        "id": "PR-MOM-01",
        "name": "Intermediate momentum (3-12 month)",
        "claim": "Stocks that outperformed over the past 3-12 months tend to "
                 "outperform over the next 3-12 months, in index-level time series.",
        "sources": [
            "Jegadeesh, N. & Titman, S. (1993). 'Returns to Buying Winners and "
            "Selling Losers.' Journal of Finance 48(1), 65-91.",
            "Moskowitz, T., Ooi, Y.H. & Pedersen, L.H. (2012). 'Time Series "
            "Momentum.' Journal of Financial Economics 104(1), 22-44.",
        ],
        "applies": "1 month and 1 year horizons.",
        "role_in_engine": "Tilts the central estimate and P(up) only when the "
                          "trend regime (50/200-day) agrees with measured momentum.",
        "status": "Replicated across markets and eras; degrades sharply in high-vol "
                  "regime shifts, which is why the regime gate exists.",
    },
    {
        "id": "PR-MR-01",
        "name": "Short-horizon reversal (days)",
        "claim": "Very short-horizon moves in large liquid names partially reverse; "
                 "the effect is small and decays within days.",
        "sources": ["Jegadeesh, N. (1990). 'Evidence of Behavior of Stock Prices on "
                    "Short Horizons.' Journal of Finance 45(1), 161-179."],
        "applies": "24h and 2-day horizons.",
        "role_in_engine": "Tiny, capped tilt only; direction confidence stays 'low' "
                          "because single-day direction is close to a coin flip.",
        "status": "Real but weak at the scale a retail horizon cares about.",
    },
    {
        "id": "PR-DR-01",
        "name": "Long-horizon drift with wide uncertainty",
        "claim": "Equities drift positive over years, but 1-year forward dispersion "
                 "dwarfs the drift: the band matters, the point estimate does not.",
        "sources": ["Observational: full-history forward-return distributions computed "
                    "per ticker by this engine (see advisory_bundle.json)."],
        "applies": "1 year horizon.",
        "role_in_engine": "Caps directional confidence at 'low' and reports the "
                          "empirical distribution rather than a forecast.",
        "status": "Undisputed about drift; the honest part is the width of the band.",
    },
]