# statskit demo backlog (import into AIDO as Markdown)

## Summary statistics
Add a function `summary(values)` to `statskit/core.py` that returns a dict with the keys
`count`, `min`, `max`, `mean` and `median` for a non-empty list of numbers, reusing the
existing `mean` and `median` helpers. Add unittest tests in `tests/test_core.py`.
Acceptance: `summary([4, 1, 3, 2])` returns `{"count": 4, "min": 1, "max": 4, "mean": 2.5, "median": 2.5}`; the median of a list with an even number of elements is the average of the two middle values; an empty list raises ValueError; `python -m unittest discover -v` passes.
Priority: 1

## Variance and standard deviation
Add `variance(values, sample=False)` and `stdev(values, sample=False)` to `statskit/core.py`
(population by default, sample variance with n-1 when `sample=True`) and include `variance`
and `stdev` (population) in the dict returned by `summary`. Add unittest tests.
Acceptance: `variance([2, 4, 4, 4, 5, 5, 7, 9])` is 4.0 and `stdev` of it is 2.0; sample variance of `[1, 2, 3, 4]` is 1.6666666666666667 within 1e-9; sample mode with fewer than two values raises ValueError; `summary` contains the new keys; all tests pass.
Depends: T1
Priority: 2

## Command-line interface
Add `statskit/__main__.py` so that `python -m statskit 1 2 3 4` prints the summary as one line
of JSON with sorted keys, and exits with status 2 and a short message on stderr when no numbers
or a non-numeric argument is given. Add unittest tests that call the module's `main(argv)`
function directly (no subprocess).
Acceptance: `main(["1", "2", "3", "4"])` prints valid JSON with sorted keys containing all summary keys including variance and stdev; invalid input returns 2 without a traceback; all tests pass.
Depends: T2
Priority: 3
