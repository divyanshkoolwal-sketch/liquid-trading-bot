from dataclasses import dataclass


@dataclass
class Signal:
    score: float       # -1.0 (strong short) to +1.0 (strong long), 0.0 = neutral
    direction: str     # "long", "short", or "flat"
    strength: float    # 0.0 to 1.0 absolute confidence
