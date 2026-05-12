# v40 Embedding-safe indexing fix

## Issue fixed

`index-framework` could fail with an OpenAI/Azure embedding error similar to:

```text
BadRequestError: Invalid 'input[30]': maximum input length is 8192 tokens
```

This happened when one framework chunk was still too large for the embedding model. Common causes:

- a minified/generated JavaScript or JSON file with one extremely long line
- `MAX_CHUNK_TOKENS` set larger than the embedding model limit
- generated reports or lock files accidentally included in the framework index
- token estimation differences between local chunking and the embedding provider

## What changed

1. `index-framework` now runs a final `ensure_embedding_safe_chunks()` guard before calling the embedding API.
2. The chunker can split a single oversized line, not only oversized groups of lines.
3. The OpenAI provider now retries oversized embedding batches item-by-item and truncates only as a last defensive fallback.
4. The scanner skips dependency/build/test artifacts such as `node_modules`, `playwright-report`, `test-results`, `coverage`, and lock files.
5. The vector store now validates that the saved chunk count and embedding count always match.

## Command

Use the same command:

```bash
python -m enterprise_rag_playwright.cli index-framework --framework-dir examples/sample_framework --workspace workspace
```

If you previously created a broken local index, delete it first:

```bash
rm -rf workspace/index
# Windows PowerShell:
# Remove-Item -Recurse -Force workspace\index
```

Then rerun `index-framework`.

## Optional tuning

Default:

```env
EMBEDDING_INPUT_TOKEN_BUDGET=7600
```

Keep this below the provider's per-input embedding limit. If your Azure deployment is stricter, use a lower value such as `6000`.
