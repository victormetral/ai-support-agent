**English** · [Français](0003-keyword-retrieval-first.fr.md)

# ADR 0003: Keyword retrieval before vectors

- **Status:** Accepted
- **Date:** 2026-12-03

## Context

The knowledge base is small: 5 Markdown files, 29 sections. It holds policies with exact numbers (delays, prices). Each answer must cite the section it comes from, and the search must run offline with no extra service.

## Options considered

1. **A vector database with embeddings.** Handles paraphrases, but adds a service, an embedding model and costs.
2. **Embeddings kept in memory.** No extra service, but still needs an embedding model and API calls.
3. **Keyword search (BM25) in plain Python,** with the files split by headings.
4. **Send the whole knowledge base to the model every time.** Simple for 29 sections, but it costs tokens on every message and gives no clear "not covered" signal.

## Decision

Option 3. Vectors come later, only if the live evaluation shows that retrieval is the main source of errors.

- Files are split at each `##` heading. A source reference looks like `returns.md#refund-window`.
- BM25 scoring (k1 = 1.5, b = 0.75); the heading counts twice.
- A small synonym map turns French words and a few English variants into the knowledge-base terms.
- **Covered** means: best score of at least 3.0, or the best section matches at least 90% of the question's weight. Both thresholds were calibrated on the evaluation set.
- Not covered: the brain escalates with an honest "I don't know yet" reply.

## Consequences

- Good: no extra service, deterministic, fast, exact citations.
- Cost: paraphrases and synonyms outside the map are missed. The simulated run shows one false positive (gift cards matched the payment-security section) and one false negative ("deliver to Switzerland").
- Cost: thresholds calibrated on 60 cases can overfit them. They must be checked again whenever the knowledge base changes.
