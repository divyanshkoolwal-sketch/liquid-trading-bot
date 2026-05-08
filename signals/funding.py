from signals import Signal
import config


class FundingSignal:
    def calculate(self, funding_rate: float | None) -> Signal:
        if funding_rate is None:
            return Signal(score=0.0, direction="flat", strength=0.0)

        threshold = config.FUNDING_THRESHOLD

        if abs(funding_rate) < threshold:
            return Signal(score=0.0, direction="flat", strength=0.0)

        # Longs paying high funding → go short (collect funding)
        # Shorts paying high funding (negative rate) → go long
        strength = min(abs(funding_rate) / (threshold * 10), 1.0)

        if funding_rate > 0:
            # Positive funding: longs pay shorts → be short
            return Signal(score=-strength, direction="short", strength=strength)
        else:
            # Negative funding: shorts pay longs → be long
            return Signal(score=strength, direction="long", strength=strength)
