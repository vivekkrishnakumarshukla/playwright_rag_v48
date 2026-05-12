# V45 AWS Bedrock Provider Gates

This build extends v44 without replacing the existing OpenAI/Azure provider path.

## Supported provider gates

```env
# Existing default path
LLM_PROVIDER=openai
EMBEDDING_PROVIDER=openai

# Existing Azure path
LLM_PROVIDER=azure_openai
EMBEDDING_PROVIDER=azure_openai

# New AWS Bedrock path
LLM_PROVIDER=bedrock
EMBEDDING_PROVIDER=bedrock_cohere
```

The provider factory now creates a composite provider when chat and embeddings are hosted by different systems.
For example, Claude can handle chat/text-generation while Cohere handles vector embeddings.

## AWS Bedrock Claude + Cohere example

Copy `.env.bedrock.example` to `.env` and fill your local credentials.
Do not commit real keys.

```env
LLM_PROVIDER=bedrock
BEDROCK_REGION=us-east-1
BEDROCK_LLM_MODEL_ID=anthropic.claude-sonnet-4-20250514-v1:0
BEDROCK_ANTHROPIC_VERSION=bedrock-2023-05-31
BEDROCK_MAX_TOKENS=4096
BEDROCK_TOP_P=0.9

EMBEDDING_PROVIDER=bedrock_cohere
BEDROCK_EMBEDDING_MODEL_ID=cohere.embed-multilingual-v3
BEDROCK_COHERE_DOCUMENT_INPUT_TYPE=search_document
BEDROCK_COHERE_QUERY_INPUT_TYPE=search_query
BEDROCK_COHERE_TRUNCATE=END
BEDROCK_COHERE_MAX_CHARS_PER_TEXT=2048
EMBEDDING_INPUT_TOKEN_BUDGET=480

BEDROCK_AWS_ACCESS_KEY_ID=
BEDROCK_AWS_SECRET_ACCESS_KEY=
BEDROCK_AWS_SESSION_TOKEN=
```

You may omit the `BEDROCK_AWS_*` variables if the environment already has a valid boto3 credential chain: AWS environment variables, shared credentials/profile, SSO, or IAM role.

## Important Cohere embedding note

Cohere Embed v3 has a shorter per-text input limit than OpenAI embeddings. For Bedrock Cohere, keep:

```env
EMBEDDING_INPUT_TOKEN_BUDGET=480
BEDROCK_COHERE_MAX_CHARS_PER_TEXT=2048
```

The indexer also truncates individual Bedrock Cohere embedding texts defensively to avoid provider-side validation errors.

## Commands stay unchanged

After setting `.env`, use the same command flow:

```bash
# Delete the old vector index when switching embedding providers/models
rm -rf workspace/index
python -m enterprise_rag_playwright.cli index-framework --framework-dir examples/sample_framework --workspace workspace
python -m enterprise_rag_playwright.cli start-guided-capture --base-url https://www.saucedemo.com --workspace workspace
python -m enterprise_rag_playwright.cli save-captured-locators --workspace workspace
python -m enterprise_rag_playwright.cli generate-tests --framework-dir examples/sample_framework --testcase-file examples/functional_testcases/login_and_new_button.md --workspace workspace --output-dir output/generated
```

For one-by-one generation, keep using `generate-tests`, not `generate-tests-from-catalog`.

## Preserved v44 behavior

The AWS Bedrock provider is an extension only. These features are unchanged:

- clean locator ownership
- spec shape guard
- page contract guard
- page method owner guard
- lossless testcase mapping
- accessibility-first locator strategy
- guided capture and locator catalog
- runtime/self-heal guards
