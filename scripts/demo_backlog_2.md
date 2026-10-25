# statskit demo backlog, part 2 (follow-up run on the integrated state of part 1)

## Locale-aware number parsing
Add `statskit/parsing.py` with `parse_number(text) -> float` and use it in the command-line
interface instead of `float()`. Rules (all must hold):
- Surrounding whitespace is ignored. An optional single leading `+` or `-` is allowed.
- A single decimal separator may be `.` or `,` ("1.5" and "1,5" are both 1.5; "1,234" is 1.234).
- Thousands grouping is allowed only together with the other separator as decimal separator,
  only in groups of exactly three digits after the first group of one to three digits:
  "1,234.5" and "1.234,5" are 1234.5; "12,345,678.9" is 12345678.9.
- An exponent (`e`/`E`, optional sign, digits) is allowed only for numbers without grouping and
  with `.` or no decimal separator: "1e3" is 1000.0, "2.5E-1" is 0.25.
- Everything else raises `ValueError`: "", "   ", "abc", "nan", "inf", "1.2.3", "1,2,3",
  "1,23.4", "--1", "+-1", "1e", "1,5e3", "0x10", "1 234", "1_000".
Add unittest tests for every example above.
Acceptance: every example listed in the rules behaves exactly as stated; the CLI accepts "1,5" and rejects "nan" with exit status 2; all tests pass.
Depends: T3
Priority: 1

## Output precision option
Extend the command-line interface with an optional first argument `--precision N` (integer
0..10) that rounds every float value in the printed JSON to N decimal places; integers such as
`count`, `min` and `max` of integer input stay integers. Invalid or missing N, or N outside 0..10,
exits with status 2 and a short message on stderr. Add unittest tests calling `main(argv)`.
Acceptance: `main(["--precision", "2", "1", "2", "2"])` prints JSON whose mean is 1.67; `--precision 11`, `--precision x` and a trailing `--precision` without value return 2; output without the option is unchanged; all tests pass.
Depends: T4
Priority: 2
