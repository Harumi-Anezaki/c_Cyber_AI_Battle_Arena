"""防衛側のルール案の検査。

見るのは、形式・大きさ・件数だけ。良いルールかどうかは採点で決まるので、広すぎるルールもここでは止めない。
"""

from dataclasses import dataclass, field

from pydantic import TypeAdapter, ValidationError

from arena.shared.limits import MAX_CHANGES_PER_ROUND, MAX_RULES
from arena.shared.rules import Proposal, Rule, RuleSet, RuleSpec

_SPEC = TypeAdapter(RuleSpec)


@dataclass
class Review:
    ruleset: RuleSet
    added: list[Rule] = field(default_factory=list)
    removed: list[Rule] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)  # {"draft": 元の案, "why": 理由}

    @property
    def changed(self) -> bool:
        return bool(self.added or self.removed)


def _why(exc: ValidationError) -> str:
    first = exc.errors()[0]
    where = ".".join(str(p) for p in first["loc"])
    return f"{where}: {first['msg']}"[:200] if where else str(first["msg"])[:200]


def _same(a: RuleSpec, b: RuleSpec) -> bool:
    return a.model_dump(exclude={"reason"}) == b.model_dump(exclude={"reason"})


class Reviewer:
    """番号は使い回さない。ログの「R3 が遮断」が、いつも同じルールを指すようにするため。"""

    def __init__(self) -> None:
        self._next = 1

    def apply(self, current: RuleSet, proposal: Proposal, round_no: int, version: int) -> Review:
        removing = set(proposal.remove)
        kept = [r for r in current.rules if r.id not in removing]
        review = Review(ruleset=current, removed=[r for r in current.rules if r.id in removing])
        for draft in proposal.add[:MAX_CHANGES_PER_ROUND]:
            try:
                spec = _SPEC.validate_python(draft)
            except ValidationError as exc:
                review.rejected.append({"draft": draft, "why": _why(exc)})
                continue
            if any(_same(spec, r.spec) for r in kept):
                review.rejected.append({"draft": draft, "why": "同じルールがすでにあります"})
            elif len(kept) >= MAX_RULES:
                review.rejected.append({"draft": draft, "why": f"ルールは {MAX_RULES} 件までです"})
            else:
                rule = Rule(id=f"R{self._next}", source=proposal.source, added_round=round_no, spec=spec)
                self._next += 1
                kept.append(rule)
                review.added.append(rule)
        if review.changed:
            review.ruleset = RuleSet(version=version, rules=kept)
        return review
