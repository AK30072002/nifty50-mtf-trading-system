from __future__ import annotations

from dataclasses import dataclass, field

from ..market.model import Side


@dataclass(slots=True)
class Idea:
    """A trade proposal on the underlying. It still has to pass filters, costs and risk."""

    symbol: str
    side: Side
    strategy: str
    entry: float
    stop: float
    target: float
    created: int
    expires: int
    reasons: tuple[str, ...] = ()
    atr: float = 0.0
    needs_touch: bool = True      # wait for price to come back to the entry line
    paper_only: bool = False
    tags: dict = field(default_factory=dict)

    @property
    def risk(self) -> float:
        return abs(self.entry - self.stop)

    @property
    def reward(self) -> float:
        return abs(self.target - self.entry)

    @property
    def ratio(self) -> float:
        return self.reward / self.risk if self.risk else 0.0
