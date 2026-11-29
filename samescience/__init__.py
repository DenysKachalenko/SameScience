"""SameScience: know whether a dependency or toolchain update changed your results (prototype).

Re-runs maintainer-declared outputs in a base and a head environment, classifies each
difference, and checks that declarations, references and tolerances do not change without a
recorded decision ("bless").
"""

__version__ = "0.0.1"
