"""The task under evaluation: the app's agent (app/agent.py) reading one case's document.

The agent is the app's own: the same instructions, output model, tools, hooks and fact checks (D-094). Two things
differ, and only because a case is one document rather than a whole batch:
- it lists only the case's document, and its read_page also refuses pages outside the case, with a message
  that names the pages it may read, before handing the call to the app's read_page;
- it runs inside a transaction that is always rolled back, so the run, its steps and its draft rows are never
  kept. What the run did is returned instead, and its trace is in Logfire.
"""

import hashlib
from dataclasses import dataclass
from typing import Literal

import psycopg
from pydantic_ai import Agent, RunContext, UsageLimits
from pydantic_ai.exceptions import AgentRunError
from pydantic_ai.models import Model
from pydantic_ai.models.openai import OpenAIChatModelSettings
from pydantic_ai.settings import ModelSettings

from app import agent as app_agent
from app.agent import (
    INSTRUCTIONS,
    AllowedDocument,
    BatchFacts,
    Fact,
    RunDeps,
    check_facts,
    hooks,
    list_batch_documents,
)
from app.gateway import model_settings
from app.prepare import (
    BATCH_MESSAGE,
    REQUEST_LIMIT,
    TIMEOUT_SECONDS,
    create_run,
    current_trace_id,
)
from app.run_usage import totals
from evals.cases import CaseInput, CaseOutput


@dataclass
class CaseDeps(RunDeps):
    case_pages: tuple[int, ...] = ()


def case_model_settings(model_name: str) -> ModelSettings:
    """The app's settings for the model. GPT-6 models take tools over Chat Completions only with reasoning off
    (OpenAI's GPT-6 guide; Pydantic AI refuses the request otherwise), so they run with reasoning effort none,
    like Claude Haiku 5.5, which the app runs without extended thinking."""
    if model_name.startswith("gpt-6"):
        return OpenAIChatModelSettings(openai_reasoning_effort="none")
    return model_settings(model_name)


def page_list(pages: tuple[int, ...]) -> str:
    return ", ".join(f"p. {page}" for page in pages)


def read_page(ctx: RunContext[RunDeps], doc_id: str, page: int) -> str:
    """Read the text of one page of one of this batch's documents. Pages are numbered from 1."""
    # A page outside the case is answered with the pages the model may read, as an ordinary reply, not a retry: the
    # app has no such limit, so refusing it must not use up the tool's one retry and end the run (dataset v3; in v2
    # it stopped 16 of Claude Haiku 5.5's 54 case runs, and 2 more ran out of requests).
    case_pages = ctx.deps.case_pages if isinstance(ctx.deps, CaseDeps) else ()
    if doc_id in ctx.deps.documents and page not in case_pages:
        return f"This case gives you {doc_id} {page_list(case_pages)} only. Read one of those pages."
    return app_agent.read_page(ctx, doc_id, page)


def build_case_agent() -> Agent[RunDeps, BatchFacts]:
    """app.agent.build_agent with the case's read_page. tests/test_evals_task.py checks that the model sees the
    same instructions and tool definitions as the app's agent."""
    agent: Agent[RunDeps, BatchFacts] = Agent(
        deps_type=RunDeps, output_type=BatchFacts, instructions=INSTRUCTIONS,
        tools=[list_batch_documents, read_page], capabilities=[hooks])
    agent.output_validator(check_facts)
    return agent


def case_document(conn: psycopg.Connection, inputs: CaseInput) -> AllowedDocument:
    """The case's document as the agent lists it. Every case page must be stored with text."""
    row = conn.execute(
        "SELECT d.title, bd.role, coalesce(d.page_count, 0) FROM documents d "
        "JOIN batch_documents bd ON bd.document_id = d.id JOIN batches b ON b.id = bd.batch_id "
        "WHERE d.doc_code = %s AND b.batch_code = %s", (inputs.doc_code, inputs.batch_code)).fetchone()
    if row is None:
        raise LookupError(f"{inputs.doc_code} is not a document of batch {inputs.batch_code} in this database.")
    stored = {int(page) for (page,) in conn.execute(
        "SELECT p.page_number FROM pages p JOIN documents d ON d.id = p.document_id "
        "WHERE d.doc_code = %s AND p.has_text AND length(p.text) > 0", (inputs.doc_code,))}
    if missing := sorted(set(inputs.pages) - stored):
        raise LookupError(f"{inputs.doc_code} has no stored text for pages {missing}.")
    return AllowedDocument(inputs.doc_code, str(row[0]), str(row[1]), int(row[2]))


async def run_case(conn: psycopg.Connection, inputs: CaseInput, model_name: str, model: Model) -> CaseOutput:
    """One run of the agent on one case. conn must be a local database: everything is rolled back."""
    with conn.transaction(force_rollback=True):
        document = case_document(conn, inputs)
        run_id = create_run(conn, inputs.batch_code, model_name, current_trace_id())
        deps = CaseDeps(conn, run_id, inputs.batch_code, model_name, {document.doc_code: document},
                        case_pages=tuple(inputs.pages))
        status: Literal["finished", "stopped"] = "finished"
        facts: list[Fact] = []
        message = ""
        try:
            result = await build_case_agent().run(
                BATCH_MESSAGE.format(batch_code=inputs.batch_code), model=model, deps=deps,
                model_settings=case_model_settings(model_name), usage_limits=UsageLimits(request_limit=REQUEST_LIMIT),
                timeout=TIMEOUT_SECONDS)
            facts = result.output.facts
        except AgentRunError:  # a timeout, the request limit or a gateway error; the run_error hook wrote why
            status = "stopped"
        steps = [str(summary) for (summary,) in conn.execute(
            "SELECT summary FROM run_steps WHERE run_id = %s ORDER BY step_number", (run_id,))]
        if status == "stopped":
            message = steps[-1] if steps else "The run stopped."
    used = totals(model_name, list(deps.responses))
    pages = {key: text for key, (_, text) in deps.pages_read.items()}
    return CaseOutput(
        status=status, message=message, facts=facts, check_notes=deps.check_notes, pages_read=pages,
        page_sha256={key: hashlib.sha256(text.encode()).hexdigest() for key, text in pages.items()},
        steps=steps, requests=used.requests, input_tokens=used.input_tokens, output_tokens=used.output_tokens,
        cache_read_tokens=used.cache_read_tokens, cache_write_tokens=used.cache_write_tokens,
        cost_usd=None if used.cost_usd is None else str(used.cost_usd))
