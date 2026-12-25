"""The repository's own tools: the lint ratchet, the CI guard, the contract and image checks,
the tier manifest, the throwaway stack and the redocking launcher.

A regular package, so a test imports a tool as ``tools.<name>`` rather than loading it from its
path: a module loaded by path has no place in ``sys.modules`` that mutmut's trampoline can match,
which left every mutant of a tool reported as "no tests". Each module also still runs as a
script (``python3 tools/ratchet.py count``).
"""
