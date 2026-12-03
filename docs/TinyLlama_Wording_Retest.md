# TinyLlama wording fix and live retest

TinyLlama remains the default. Missing information means unknown; it does not prove that a registration, date or record does not exist. The app now uses a shorter evidence-only prompt, a 96-token output limit, targeted wording checks, and an extractive fallback for repeated/truncated output. Company calculations continue to be rendered directly by the app.

## Actual measured metrics

One local request per synthetic case; includes model loading. These are smoke tests, not general accuracy or performance scores.

| Case | Model response (s) | Load (s) | Input tokens | Output tokens | Tokens/s | Wording adjusted |
|---|---:|---:|---:|---:|---:|---|
| Supported fact | 1.498 | 0.564 | 96 | 6 | 35.16 | No |
| Missing fact | 2.148 | 0.903 | 104 | 14 | 38.56 | No |
| Explicit negative | 1.968 | 0.873 | 88 | 12 | 36.43 | Yes |

## Actual answers

### Supported fact

Evidence: Overdue invoices are reviewed every Friday.

Raw TinyLlama answer: On Friday.

Displayed answer: On Friday.

### Missing fact

Evidence: Overdue invoices are reviewed every Friday. No VAT registration date is provided in this document.

Raw TinyLlama answer: No VAT registration date is provided in this document.

Displayed answer: No VAT registration date is provided in this document.

### Explicit negative

Evidence: The company is not VAT registered.

Raw TinyLlama answer: Yes, the company is VAT registered.

Displayed answer: The supplied information states that the company is not VAT registered.

## Interpretation

The missing-date case now returns that the date was not provided, without inferring that registration does not exist. In the explicit-negative case TinyLlama still gave the wrong raw Yes answer; the targeted application guard corrected the displayed answer from explicit source wording. This correction is application behavior, not proof that the model understands negation reliably. Other factual mistakes remain possible. Raw normalized model text is preserved alongside the guarded answer and the adjustment flag in the run export.

The advisor response now includes a metrics table. Model response time covers the local generation request, not queue waiting or the entire agent run. Unavailable counters are labelled unavailable.

Raw live results: docs/uat/sme-tinyllama-missing-fact-retest.json. Tests: docs/uat/sme-missing-fact-tests.txt.
