from signals import Signal


class EnsembleCombiner:
    CONFIDENCE_THRESHOLD = 0.12  # Filter noise below this before MIN_ENTRY_CONFIDENCE gate

    def get_signal(
        self,
        trend_sig: Signal,
        mr_sig: Signal,
        funding_sig: Signal,
        adx_value: float,
    ) -> tuple[str, float]:
        """
        Returns (direction, confidence):
          direction: "long", "short", or "flat"
          confidence: 0.0 to 1.0
        """
        # Regime detection — trending regime now kicks in at ADX>20 (was >25)
        # so trend signal dominates sooner and MR can't cancel it out
        if adx_value > 20:
            weights = {"trend": 0.65, "mr": 0.10, "funding": 0.25}
        elif adx_value < 12:
            weights = {"trend": 0.15, "mr": 0.60, "funding": 0.25}
        else:
            weights = {"trend": 0.50, "mr": 0.25, "funding": 0.25}

        score = (
            weights["trend"] * trend_sig.score
            + weights["mr"] * mr_sig.score
            + weights["funding"] * funding_sig.score
        )

        confidence = abs(score)

        if confidence < self.CONFIDENCE_THRESHOLD:
            return "flat", 0.0

        direction = "long" if score > 0 else "short"
        return direction, min(confidence, 1.0)
