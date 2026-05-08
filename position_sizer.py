import config


def calculate_position_size(
    equity: float,
    confidence: float,
    win_rate: float,
    avg_win: float,
    avg_loss: float,
) -> float:
    """
    Always deploy near-maximum capital.
    Scale between 70% and 100% of MAX_POSITION_PCT based on confidence.
    """
    # Scale: 0.08 confidence → 70% of max, 0.25+ → 100% of max
    scale = min((confidence - 0.08) / 0.17 + 0.70, 1.0)
    fraction = config.MAX_POSITION_PCT * scale

    notional = equity * fraction
    notional = max(config.MIN_POSITION_USD, notional)
    return round(notional, 2)
