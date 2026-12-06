"""Sealed evaluator for Gödel Trader.

Runs as a separate process from the agent and holds every label the agent is
scored on (MGSM answers, future stock returns).  The agent only ever sees a
submit-and-score interface over HTTP (see ``server.py``).
"""
