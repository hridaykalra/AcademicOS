"""Deterministic spaced recall based on the student's own evidence."""

from dataclasses import dataclass
from datetime import date, timedelta


INTERVALS = (1, 3, 7, 14, 30)
POLICY = 1


@dataclass(frozen=True)
class Decision:
    stage: int
    due: date
    reason: str


def step(prior, day, recall=None, confidence=None, difficulty=None,
         covered=False, request=False):
    if request:
        return Decision(prior.stage if prior else 0, day, "Requested review")
    if recall is None:
        return (Decision(0, day + timedelta(days=1), "First coverage")
                if covered and prior is None else prior)
    incoming = prior.stage if prior else -1
    stage = 0 if recall == "again" else max(0, min(4, incoming + {
        "hard": -1, "good": 1, "easy": 2,
    }[recall]))
    reason = f"Latest recall: {recall.title()}"
    if confidence == "low" or difficulty == 3:
        stage = min(stage, 1)
        reason += " · shorter interval for confidence or difficulty"
    return Decision(stage, day + timedelta(days=INTERVALS[stage]), reason)


def attention(evidence):
    evidence = list(evidence)[:3]
    reasons = []
    hard = sum(recall in ("again", "hard") for recall, _, _ in evidence)
    difficult = sum(difficulty == 3 for _, _, difficulty in evidence)
    if hard >= 2:
        reasons.append(f"{hard} of the last {len(evidence)} rated sessions reported hard recall")
    if difficult >= 2:
        reasons.append(f"{difficult} of the last {len(evidence)} rated sessions reported high difficulty")
    if evidence and evidence[0][1] == "low":
        reasons.append("Latest confidence was low")
    return reasons
