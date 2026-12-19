# Quickstart: Verify Local Document Diagnostics

Use only synthetic policy and claim data. Diagnostic records can contain the complete document, names and financial data; do not enable this for real customer data without appropriate controls. Never paste secrets into test documents.

1. Install the project and run the service as described in `README.md`, with `CLAIM_DEBUG_DOCUMENTS` unset. Submit a synthetic policy and claim; confirm operational output contains no document diagnostic events or synthetic document text.
2. Restart the service with `CLAIM_DEBUG_DOCUMENTS=true`. Submit a synthetic policy and claim. Inspect service standard error for structured `document_submitted`, `extraction_proposed`, `extraction_returned` and `document_stored` records. Match them by document ID and compare the proposed sectioned extraction with the saved values.
3. Call the validation endpoint for the pair. Confirm `validation_started`, `policy_clauses`, `clauses_selected`, `reasoner_input`, `judge_returned` and `validation_returned` records appear for the claim ID.
4. Run the synthetic tests that script a rejected-then-retried model response: `.venv/bin/python -m pytest tests/unit/test_document_debug_reasoner.py tests/integration/test_document_debug.py -q`. Confirm the attempt number and proposed values are represented in diagnostics.
5. Restart with `CLAIM_DEBUG_DOCUMENTS=false` or unset and submit a different synthetic document. Confirm detailed diagnostic records no longer appear.
6. Run `.venv/bin/ruff format --check src tests ui`, `.venv/bin/ruff check src tests ui`, `.venv/bin/mypy`, and `.venv/bin/python -m pytest`.

Logging does not correct a failed extraction and does not remove sensitive output already written to terminal history or log files.
