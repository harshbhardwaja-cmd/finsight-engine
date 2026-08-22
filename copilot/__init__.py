"""
AI Copilot: Question -> Question Understanding -> Python Engine -> Relevant
Metrics -> LLM -> Explanation.

Hard rule: the LLM never computes a number. It receives numbers the engine/
package already computed and is only allowed to explain, compare, and
contextualize them in prose. `pipeline.py` enforces this by construction —
the prompt sent to the model contains only pre-computed JSON plus the user's
question, and the system prompt explicitly forbids the model from inventing
figures not present in that JSON.
"""
