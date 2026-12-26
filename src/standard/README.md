# Model development document standard

Use [the 47 headings](sections.txt) in order, in English. A paper covers one model and, when pricing is product-specific, one product and model combination. The 30-page ceiling includes the opening page, references and appendices. Use native LaTeX mathematics, a numbered outline, clickable source references and legible tables. Section 9 may have model-specific subsections.

| Part | Sections | Validation question |
|---|---|---|
| I | 1–5 | What decision is the model suitable for, and why was it selected? |
| II | 6–12 | Which assumptions, equations, prices and risk measures follow from the specification? |
| III | 13–17 | Which observations and conventions identify the parameters? |
| IV | 18–21 | What does this revision actually compute, and how can it fail? |
| V | 22–35 | Which risks were tested, how, against what, and with what result? |
| VI | 36–41 | What limits, monitoring and independent decisions are still required? |
| VII | 42–47 | What sources, derivations, evidence and instructions allow reproduction? |

Keep every heading. Mark an inapplicable item **NA** and give the reason. Mark an applicable missing test **NOT EXECUTED**. Record missing approvals as pending. Do not equate any test result with model approval.

Each test needs an ID, objective, financial rationale, model risk, reference, input conventions, procedure, expected result, limit and justification, observation, absolute and relative errors where defined, status, interpretation, implementation, run and remediation history. Shared inputs and criteria may be defined once and linked by ID. Include failed cases. Use a separate machine-readable file for full precision.

Distinguish local development results, official execution logs for an identified revision and independent validation. Attribute each result to one source. Preserve upstream test names, dates, source revisions, links and any skipped cases. Identify the jurisdiction and applicability of guidance before treating it as binding.
