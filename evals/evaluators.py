"""The two evaluators: the deterministic check (in the dataset file) and the LLM judge (added by the runner,
which chooses its model)."""

import asyncio
from dataclasses import dataclass

from pydantic_ai.models import Model
from pydantic_evals.evaluators import (
    EvaluationReason,
    Evaluator,
    EvaluatorContext,
    EvaluatorOutput,
)

from app.agent import Fact
from evals.cases import CaseInput, CaseMeta, CaseResult, expected_of, output_of
from evals.judge import Verdict, judge_fact
from evals.scoring import score_case


def numbers(found: list[int]) -> str:
    return ", ".join(f"fact {n}" for n in found)


@dataclass
class FactsCheck(Evaluator[CaseInput, CaseResult, CaseMeta]):
    """Required facts found on an accepted page, no invented qualifier, no page outside the case, no must-not
    fact (evals/scoring.py)."""

    def evaluate(self, ctx: EvaluatorContext[CaseInput, CaseResult, CaseMeta]) -> EvaluatorOutput:
        score = score_case(ctx.inputs, expected_of(ctx.expected_output), output_of(ctx.output).facts)
        return {
            "required facts found": EvaluationReason(
                not score.missing, f"missing: {', '.join(score.missing)}" if score.missing else "all found"),
            "required recall": score.recall,
            "no invented qualifier": EvaluationReason(
                not score.invented_qualifiers, numbers(score.invented_qualifiers) or "none"),
            "pages inside the case": EvaluationReason(
                not score.outside_pages, numbers(score.outside_pages) or "all inside"),
            "no must-not fact": EvaluationReason(not score.must_not, "; ".join(score.must_not) or "none"),
            "case passed": score.passed,
        }


@dataclass
class ReasonsMatchPages(Evaluator[CaseInput, CaseResult, CaseMeta]):
    """The judge's verdict on each fact (evals/judge.py), as a label per fact, and the share supported.

    The model is held the same across the runs being compared, so the agent's model stays the one factor
    that changes."""

    model: Model | str
    at_once: int = 4  # judge requests in flight at a time, so a case with 20 facts doesn't hit the gateway's rate limit

    async def evaluate(self, ctx: EvaluatorContext[CaseInput, CaseResult, CaseMeta]) -> EvaluatorOutput:
        output = output_of(ctx.output)
        facts = output.facts
        limit = asyncio.Semaphore(self.at_once)

        async def judge(fact: Fact) -> Verdict:
            async with limit:
                return await judge_fact(self.model, fact, output.pages_read)

        verdicts = await asyncio.gather(*(judge(fact) for fact in facts))
        results: dict[str, EvaluationReason | float] = {
            f"judge fact {n:02d}": EvaluationReason("supported" if v.supported else "not supported", v.explanation)
            for n, v in enumerate(verdicts, 1)}
        if facts:
            results["judge supported share"] = sum(v.supported for v in verdicts) / len(facts)
        return results
