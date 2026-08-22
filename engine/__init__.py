"""
Finsight Engine — core calculation package.

Design principle: THE ENGINE CALCULATES, THE LLM NARRATES.
Every number produced by this codebase is deterministic Python arithmetic.
Nothing in here ever calls an LLM. The copilot/ package is the only place
that talks to a model, and it only narrates numbers this package already
computed — it never computes them itself.
"""
