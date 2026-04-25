from abc import ABC, abstractmethod
from dataclasses import dataclass

@dataclass
class StrategyResult:
    strategy_name: str
    valid: bool
    score: float
    direction: str
    entry: float | None
    stop: float | None
    target_1: float | None
    target_2: float | None
    rr: float | None
    reasons: list[str]
    invalidation: list[str]

class BaseStrategy(ABC):
    name: str

    @abstractmethod
    def evaluate(self, context: dict) -> StrategyResult:
        raise NotImplementedError
