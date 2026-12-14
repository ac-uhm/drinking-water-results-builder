"""Evaluations of the agent's reading of report prose (docs/EVALUATIONS.md).

The cases are a versioned Pydantic Evals dataset (`datasets/zone_i1_prose_v1.yaml`). Each case gives the app's
agent one public document and the pages listed in the case, and compares the facts it returns with the expected
facts. `python -m evals.run` runs them; nothing here is imported by the app.
"""
