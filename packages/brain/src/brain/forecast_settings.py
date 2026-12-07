"""``brain forecast``'s settings: the method's constants, the error, ``settings()`` (what the digest and the JSON
name). Every step of the forecast reads them here (brain.forecast_inputs, brain.forecast_sim, brain.forecast_summary,
brain.forecast_text); brain.forecast keeps every name (wi-brain-engine-debt, batch 8).
"""

from __future__ import annotations

from . import ranking

FORMAT = 1            # the JSON's layout
MODEL_V = 3           # the method's version: a snapshot says which one made it (2: declared gates; 3: the starts,
#                       the criticality index and the chains, the past; additive keys, FORMAT 1 kept)
RUNS = 1000
STATUS_RUNS = 300     # brain status' futures
SEED = 1              # the default seed: the same inputs give the same numbers
CAPACITY_DAYS = 28    # the past days the capacity is drawn from
BLOCK_DAYS = 7        # by blocks of up to a week (spec 4.1)
FLOW_DAYS = 28        # the days the inflow and the outflow are measured over
HORIZON_DAYS = 42     # beyond six weeks, no date (PSY-2)
CALIBRATED_MIN = 5    # reached milestones judged before the label says calibrated
COVERAGE, COVERAGE_TOL = 0.80, 0.15
CLASS_MIN = 5         # backtests a class needs for an error factor of its own
REMAIN_MIN = 0.2      # an item in progress has at least this share of its draw left
SIGMA_MIN = 0.15      # the narrowest lognormal of an item
MAX_DAYS = 3650       # a future not done in ten years stops there
INVALID_SCOPE = 0.20  # a saved forecast is invalidated once the open items moved by more (PSY-2, point 6)
QUANTILES = (("p10", 0.1), ("p50", 0.5), ("p80", 0.8), ("p90", 0.9))
# The default score (COST-5) that orders the items the owner's priority and order leave tied: value / effort, value
# = base + the value of the features the item delivers + the milestone it moves + the open items it unblocks, effort
# = its estimated active hours here (brain next's rank, brain.ranking, which owns SCORE, takes it from the size). A
# written setting, not a hidden constant (spec 4.3).
SCORE = ranking.SCORE
PRIORITY_RANK = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
DEFERRED = "deferred"
CLOSED = ("done", "dropped")
NOT_MODELLED = ("risks (wi-brain-risk-register)", "the owner's declared absences and weekly decision budget "
                "(wi-brain-capacity-model)", "the quota as a cap on capacity", "other projects' dates "
                "(wi-brain-scope-rollups)", "the inflow")


class ForecastError(RuntimeError):
    pass


def settings() -> dict:
    return {"model": MODEL_V, "capacity_days": CAPACITY_DAYS, "block_days": BLOCK_DAYS, "flow_days": FLOW_DAYS,
            "horizon_days": HORIZON_DAYS, "class_min": CLASS_MIN, "remain_min": REMAIN_MIN, "sigma_min": SIGMA_MIN,
            "calibrated_min": CALIBRATED_MIN, "coverage": COVERAGE, "coverage_tol": COVERAGE_TOL, "score": SCORE}
