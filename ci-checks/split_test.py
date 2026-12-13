"""Writes one test file for each function of a .mlr test.

The parts of the test are separated by blank lines. The first part has the RUN line, and each
other part is the comment, the CHECK lines and the function of one case.
"""
import pathlib
import re
import sys

test, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
header, *cases = test.read_text().split("\n\n")
out.mkdir(exist_ok=True)
for case in cases:
    name = re.search(r"^func\.func @(\w+)", case, re.MULTILINE).group(1)
    (out / f"{name}.mlr").write_text(header + "\n\n" + case.rstrip("\n") + "\n")
    print("wrote", out / f"{name}.mlr")
