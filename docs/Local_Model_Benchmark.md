# Local SME model benchmark - 25 November 2026

TinyLlama is now the default model for new configurations, blank Ollama model choices, the frontend model placeholder and demo setup. Original Company is saved as Ollama / tinyllama:latest. Migration ai.0008 is applied. Explicit saved models for other companies are retained.

All six installed local models were tested sequentially with synthetic evidence. Generation used a 2,048-token context, a 96-token output limit, temperature 0 and two CPU threads. No JSON schema or tool declarations were passed. The second question reused the loaded model. Models were unloaded after testing. First-request timing includes whatever loading Ollama reported; it is not a controlled cold-start benchmark.

| Model | First request | Second request | Observed response |
|---|---:|---:|---|
| tinyllama:latest | 2.579s | 0.609s | Correct Friday answer; wrongly asserted that the company has no VAT registration date instead of saying the date was not provided. |
| nomic-embed-text:latest | 0.625s | — | Two valid vectors; 768 dimensions. |
| functiongemma:latest | 2.015s | 0.688s | Refused the invoice question. Not suitable for this plain-text RAG prompt. |
| tev1:0.8b | 6.813s | 4.406s | No final answer text within the 96-token output budget; capability metadata reports decision. |
| llama3.2:1b | 3.906s | 0.500s | Answered Not provided even for the supported Friday question. |
| ministral-3:3b | 23.391s | 1.203s | Correct Friday answer and correct Not provided response for the unknown date. |

Interpretation: TinyLlama is a reasonable lightweight default for the current application, but its response to missing information was unreliable in this example. Ministral gave the best answers to these two questions, with a considerably slower first request. This two-question check is not a general quality ranking. Nomic is an embedding model and is not compared as a chat model.

Application integration: 93 AI tests passed after the default change. Previous complete TinyLlama application runs took approximately 16–20 seconds; the short prompts above do not represent full application latency. The structured Ministral application path currently permits a larger context and output than this benchmark, so it may be slower or use more RAM.

The small model does not calculate company figures: application code renders those values. Embedding, source-selection and model failures preserve the extractive evidence fallback when enabled. Sentence-transformer model caching remains unverified; the existing Nomic embedding model successfully ran here.

Raw results: `docs/uat/sme-local-model-benchmark.json`. Regression log: `docs/uat/sme-tiny-default-tests.txt`. Reproduce with `python scripts/benchmark_sme_local_models.py` from the project root with PYTHONPATH pointing to the project root.


Follow-up: updated TinyLlama prompts, targeted wording protection, live raw/displayed answers and full timing/token metrics are recorded in docs/TinyLlama_Wording_Retest.md. The advisor now renders a response metrics table.
