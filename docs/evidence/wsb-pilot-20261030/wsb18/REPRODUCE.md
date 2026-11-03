# Reproduce (reviewer)

```bash
git clone provenance/branch.bundle r && cd r
git rev-parse HEAD                 # must equal MANIFEST.json reviewed_sha
git diff --stat 49d399f HEAD -- src tests benchmarks
git ls-tree -r HEAD -- src benchmarks/ollama pyproject.toml | diff - ../provenance/ls-tree.txt
python3.13 -m venv .v && .v/bin/pip install pytest   # (Windows: .v\Scripts\pip)
export PYTHONPATH=src:benchmarks/ollama              # (Windows: set PYTHONPATH=src;benchmarks/ollama)
python -m pytest -q -p no:cacheprovider --basetemp=/tmp/pt \
  tests/test_wsb18.py tests/test_wsb_answer_driver.py tests/test_wsb_sandbox.py \
  tests/test_wsb_config.py tests/test_wsb_nofollow.py tests/test_wsb13.py \
  tests/test_ollama_benchmark.py tests/test_ollama_evaluation.py \
  tests/test_ollama_worker_v2_campaign.py tests/test_ollama_campaign.py
# Suite A as run by the author (Windows):
python -m pytest -q -p no:cacheprovider --basetemp=<outside tree> -m "not loopback and not git_transport"
# Release identity the driver requires (clean checkout, bytecode outside the tree):
python -X pycache_prefix=/tmp/pyc -m aidobench answers release --root <pilot root>   # (from benchmarks/ollama)
```

Most sandbox tests are Windows-only (skipped elsewhere). The author's Windows results are in
`evidence/raw/suiteA/` (unedited `pytest -q` output) and the records.
