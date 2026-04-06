# Restoration Subniche Scoring

## Scoring Inputs
- `historical_score`
  Account-specific performance for the subniche.
- `market_trend_score`
  External trend signal for discovery and tie-breaking.
- `freshness_bonus`
  Encourages periodic retesting of neglected lanes.

## Weighting Rule
- Historical account performance is dominant.
- Current implementation weights:
  - `historical_score * 0.7`
  - `market_trend_score * 0.2`
  - `freshness_bonus * 0.1`
- Treat these as tunable constants, not permanent truths.

## State Model
- `active`
  Recently tested and currently healthy.
- `reduced`
  Weaker or stale, but still in rotation.
- `dormant`
  Underperforming for a longer window, but still eligible for resurfacing through freshness.

## Operating Rule
- Do not eliminate a subniche permanently on thin data.
- Prefer weekly and monthly reallocation, not one-post decisions.
- Always keep the parent `restorasi` rollup up to date so shared patterns remain visible.
