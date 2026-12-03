# Maturity Advisor and workflow integration

Verified 25 November 2026.

## Implemented

- Separate **Maturity Advisor** navigation and `/ai/studio/maturity/` page.
- Separate **Workflows** navigation and page; maturity forms were removed from workflows.
- Churchill and Lewis (1983) is the only maturity framework supplied by this advisor. The app's previous numerical gates, financial cutoffs and 0–4 ratings do not assign a stage. Legacy evidence records are preserved but excluded from classification.
- A company-scoped qualitative profile records the relevant company facts. An optional proposed stage is explicitly the owner's hypothesis. This form organises evidence; it is not presented as the authors' questionnaire.
- Changes retain before/after audit records. Company administrators can edit; company boundaries and supporting-source verification are enforced server-side.
- Saved SME business activities are shown without requiring re-entry. Existing permitted financial data remains available to workflow financial tools; it is not converted into stage thresholds.
- Set-up ingests and attaches a short, cited original research summary as a company teaching note. This is not the full publisher article, a model fine-tune or proof that company facts are verified. Lexical retrieval works without an embedding download.
- The advisor can discuss qualitative fit and conflicting facts. No numerical maturity equation is displayed because the chosen framework supplies no numerical stage classifier. No unrelated regression is substituted.

## Research sources

Churchill, N.C. and Lewis, V.L. (1983). *The Five Stages of Small-Business Growth*. Harvard Business Review, 61(3).

- [Publisher record](https://hbr.org/1983/05/the-five-stages-of-small-business-growth)
- [Author-uploaded article](https://www.researchgate.net/publication/228315536_The_Five_Stages_of_Small_Business_Growth)

The publisher confirms the May 1983 publication date. The author-uploaded text was consulted for the stage descriptions, Exhibit 3 and application discussion; its repository metadata date is not used as the publication date. Stage summaries are short paraphrases, not copies of the article. The model is descriptive; suggested fits from the language model remain interpretations.

## How to use it

1. Restart the AI worker after this code update and refresh the web page. Migration `0010_qualitative_maturity_profile` has already been applied locally.
2. Open **Maturity Advisor**. The current company already has **Maturity Advisor**, agent ID 14, with the cited research note attached. Other companies can use **Set up Maturity Advisor**.
3. Fill the qualitative company fields, optionally choose a proposed stage and link a reviewed company procedure, then save. The proposed stage does not automatically become an assessed stage.
4. Select **Ask the maturity advisor**, review the prefilled question and submit it from SME Advisor. The configured AI is asked to compare the facts with the authors' descriptions. Inspect the evidence and model limitations.
5. In **Workflows**, select one to three distinct enabled company agents in order and save. **Use workflow** selects it in SME Advisor; submit the question to execute it through the worker.
6. Review each step in **My Run History**. Steps read their own permitted current data. Earlier responses are draft context, not newly verified evidence. Workflow completion does not certify the quality of every generated sentence.

## Verification

| Check | Result |
|---|---|
| Full AI automated suite | **123 tests passed**, 6.341 seconds excluding database setup |
| Company isolation, profile audit and administrator write access | Passed |
| Foreign/unverified/revoked supporting evidence | Rejected or excluded as appropriate |
| Extreme financial values and legacy scores | Cannot manufacture an automatic maturity stage |
| AI-generated numerical maturity claim | Observed-pattern guard rejects the tested invented score |
| Background two-agent workflow | Passed order, saved-fact context and prior-draft context checks with mocked generation |
| Live workflow, actual local model | **Run 23**, workflow ID **3**, Finance Advisor → Maturity Advisor, completed |
| Live maturity model | `ollama_tinyllama_rag`, 133 output tokens, 11.8 seconds reported model request time |
| Live maturity evidence | Retrieved research-note chunk `C5`; no fallback in this step |
| Authenticated local database/page checks | Maturity/workflow pages and maturity assessment/profile APIs returned 200 |
| JavaScript | Both changed scripts passed `node --check` |
| Migration drift | Checked separately with `makemigrations --check --dry-run` |

Full automated output: `docs/uat/sme-author-maturity-tests.txt`.

The current company's qualitative maturity profile is not filled in. Run 23 therefore produced a general explanation of the framework, not a supported determination of that business's stage. TinyLlama's generated wording remains limited; passing execution tests is not an academic validation or a guarantee against hallucination. The tested wording checks catch specific invented numerical claims, not every possible unsupported statement. These checks used Django requests and local model execution; no browser screenshot or visual end-to-end verification is claimed.
