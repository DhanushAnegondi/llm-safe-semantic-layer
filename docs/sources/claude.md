# Source card: Claude structured output (Messages API, Python SDK)

Official docs: https://platform.claude.com/docs/en/ (pages fetched as Markdown via the `.md` suffix). Fetched 2026-12-12.
Doc version: pages carry no version number; structured outputs page front matter says `status: stable`. Model table is the live "Models overview" of the same date.
Format per claim: claim / url / quote (verbatim, under 40 words). CL-n ids are for the M0.3 design to cite.

## A. Models

CL-1. Current model ids: `claude-sonnet-5-5` ($2 in / $10 out per MTok) and `claude-haiku-5-5` (from $0.10 / $0.50 per MTok, 1M context, 128K output). Haiku is documented for exactly this job class.
url: https://platform.claude.com/docs/en/models/overview ; https://platform.claude.com/docs/en/models/haiku-5-5/overview
quote: "Claude Haiku 5.5 is built for high-volume, latency-sensitive work such as classification, routing, extraction, and subagent tasks."
note: Haiku price is "From $0.10"; the "from" is the up-to-100K-token tier (higher beyond). Our catalog prompt is far below 100K tokens. The 100K threshold itself is from the claude-api skill, not read on the page: unverified here.

CL-2. Recommendation for the spec selector (our inference, not a doc statement): start with `claude-haiku-5-5`, escalate to `claude-sonnet-5-5` only if the golden eval shows spec-selection errors. Accuracy difference between them for enum selection is not documented: unverified; decide from `evals/`.

CL-3. Sampling and thinking: on Haiku 5.5 omit `temperature`, `top_p`, `top_k`; adaptive thinking is on by default and its depth is steered with `output_config.effort` (default `medium`). On Sonnet 5.5 setting `temperature`/`top_p`/`top_k` returns a 400. So determinism cannot come from temperature 0; it must come from the schema plus the verifier.
url: https://platform.claude.com/docs/en/models/haiku-5-5/overview ; https://platform.claude.com/docs/en/models/sonnet-5-5/overview
quote: "Omit `temperature`, `top_p`, and `top_k`." (Haiku); "Setting `temperature`, `top_p`, or `top_k` returns a 400 error." (Sonnet)
note: the lowest-cost setting (`effort: "low"`, and whether `thinking` can be disabled on Haiku 5.5) was not confirmed on a Claude docs page in this run: unverified; a spec selector can leave `thinking` unset and set `output_config.effort` low.

## B. Structured output API (Python)

CL-4. Parameter: the JSON schema goes in `output_config.format` with `type: "json_schema"`. The old `output_format` parameter is deprecated.
url: https://platform.claude.com/docs/en/build-with-claude/structured-outputs#how-it-works
quote: "The request carries the schema in `output_config.format` with `type: \"json_schema\"`. SDK helpers set this for you."

CL-5. Raw-schema call in Python (no helper), result read from the first text block and parsed with `json.loads`:
`client.messages.create(model=..., max_tokens=..., messages=[...], output_config={"format": {"type": "json_schema", "schema": {...}}})`.
url: https://platform.claude.com/docs/en/build-with-claude/structured-outputs#using-a-raw-json-schema
quote: "text = next(block.text for block in response.content if block.type == \"text\")" (code in the Python tab)

CL-6. Helper: `client.messages.parse(..., output_format=<PydanticModel>)` returns `response.parsed_output`; the SDK transforms the schema, sends it as `output_config.format` and validates. A raw dict passed as `output_format=` raises `TypeError` in Python SDK 1.0 and later; use `output_config` for dicts.
url: https://platform.claude.com/docs/en/build-with-claude/structured-outputs#migrating-from-the-beta
quote: "a schema dictionary passed as `output_format={...}` raises a `TypeError`. Use `output_config` instead."

CL-7. Schema features that matter: `enum` and `const` (strings, numbers, booleans, nulls), `required`, `additionalProperties` (must be `false` for objects), nested objects and arrays, `$ref`/`$defs`, `anyOf`; arrays `minItems` only 0 or 1. Not supported: recursive schemas, `oneOf`, `not`, numeric constraints (`minimum`, `maximum`), string constraints (`minLength`...), `maxItems`, external `$ref`. Unsupported features give a 400. `pattern` regexes are supported in simple form.
url: https://platform.claude.com/docs/en/build-with-claude/structured-outputs#json-schema-limitations
quote: "`required` and `additionalProperties` (must be set to `false` for objects)"; "If you use an unsupported feature, you'll receive a 400 error with details."

CL-8. Enum casing is not guaranteed: the returned string may differ from an enum value only by capitalization. Documented mitigation: compare case-insensitively and avoid enum values differing only in case. Our metric/dimension names should be lowercase snake_case so this cannot matter, and the verifier must still check every returned name against the certified set (exact match after normalizing).
url: https://platform.claude.com/docs/en/build-with-claude/structured-outputs#invalid-outputs
quote: "Structured outputs don't guarantee the capitalization of string `enum` and `const` values"

CL-9. Size limits (explicit): 20 strict tools per request; 24 optional parameters total across all strict tool and JSON output schemas; 16 parameters with union types (`anyOf`/type arrays). Internal grammar-size limit gives 400 "Schema is too complex for compilation"; compilation timeout 180 s. Tip: make fields `required` (each optional property roughly doubles part of the grammar). No maximum enum-size or maximum schema-bytes figure is published on this page: unverified. Design consequence: our spec schema should have all properties `required`, use `anyOf`/nullable sparingly, and the metric/dimension name lists should be tested at real catalog size (smoke test that a request with the full enums returns 200).
url: https://platform.claude.com/docs/en/build-with-claude/structured-outputs#schema-complexity-limits
quote: "Optional parameters | 24 | Total optional parameters across all strict tool schemas and JSON output schemas."

CL-10. Latency and caching of the grammar: first use of a schema compiles a grammar (extra latency), cached 24 h from last use; changing schema structure invalidates it, changing only `name`/`description` does not. The format is injected as extra system prompt text (slightly more input tokens), and changing `output_config.format` invalidates the prompt cache of the conversation.
url: https://platform.claude.com/docs/en/build-with-claude/structured-outputs#grammar-compilation-and-caching
quote: "Changing the `output_config.format` parameter invalidates any prompt cache for that conversation thread."

CL-11. Failure modes to handle: `stop_reason: "refusal"` (HTTP 200, output may not match the schema) and `stop_reason: "max_tokens"` (output truncated). Check `stop_reason` before parsing. Asking for a "reasoning" property can trigger a `reasoning_extraction` refusal; ask for a short explanation instead.
url: https://platform.claude.com/docs/en/build-with-claude/structured-outputs#invalid-outputs
quote: "The output might not match your schema because the refusal message takes precedence over schema constraints."

CL-12. Incompatible with citations and with assistant-message prefill. Works with streaming, batch and token counting. Available on every model including Haiku 5.5 and Sonnet 5.5.
url: https://platform.claude.com/docs/en/build-with-claude/structured-outputs#feature-compatibility
quote: "Structured outputs are available on every model and eligible for HIPAA readiness."

CL-13. Alternative: strict tool use (`strict: true` on a tool definition) uses the same grammar and the same schema limits; JSON outputs control what Claude says, strict tools validate how it calls functions, and both can be combined. For a single "pick a spec" call, `output_config.format` is the direct route and needs no tool loop. Caveat from the claude-api skill (not read on a docs page this run: unverified): forced `tool_choice` `any`/`tool` returns a 400 on Sonnet 5.5, so a strict-tool design could not force the call.
url: https://platform.claude.com/docs/en/build-with-claude/structured-outputs#strict-tool-use
quote: "JSON outputs control Claude's response format (what Claude says)."

## C. Prompt caching for a static catalog prompt

CL-14. Caching is opt-in with `cache_control` (`{"type": "ephemeral"}`) at the top level of the request (automatic) or on individual content blocks (explicit breakpoints); default TTL 5 minutes, 1-hour TTL available at extra cost (writes cost 1.25x base input for 5 min, 2x for 1 h). Prefix match: put the static catalog first, the per-question text last.
url: https://platform.claude.com/docs/en/build-with-claude/prompt-caching
quote: "Cache write tokens with a 5-minute TTL are 1.25 times the base input tokens price."
quote2: "Messages API: Opt in with `cache_control`, at the top level or on blocks."

CL-15. Minimum cacheable prefix is 512 tokens for Claude Haiku 5.5 and Sonnet 5.5; shorter prompts silently are not cached. Cache reads cost 10% of base input in general (5% on Sonnet 5.5; Haiku 5.5 row not stated: unverified). Verify with `usage.cache_read_input_tokens`.
url: https://platform.claude.com/docs/en/build-with-claude/prompt-caching#cache-limitations ; https://platform.claude.com/docs/en/models/overview
quote: "Shorter prompts cannot be cached, even if marked with `cache_control`."
quote2: "`cache_read_input_tokens`: Number of tokens retrieved from the cache for this request"

CL-16. Interaction: because `output_config.format` changes invalidate the prompt cache, keep the schema byte-identical across requests (build it once from the certified catalog and reuse it); a catalog change is the intended invalidation event. Whether the injected format prompt sits before or after the cached system block is not documented: unverified; measure `cache_read_input_tokens` on the second call.

## D. SDK pin

CL-17. Python package `anthropic`; latest on PyPI at fetch time: 2.20.0 (requires Python >= 3.10), uploaded 2026-12-10. pypi.org is registry metadata, not a docs domain, so this is a version fact only; the pin and its changelog are to be confirmed at https://github.com/anthropics/anthropic-sdk-python (unverified there). Note the docs mention SDK "v1.0 and later" semantics for `output_format` (CL-6) and the claude-api skill lists a 0.x to 1.x upgrade guide; a 2.x major was not checked for breaking changes against our usage: unverified. Recommended pin for the design: `anthropic>=2.20,<3`, then run the schema call as a smoke test.
url: https://pypi.org/project/anthropic/ (JSON API `https://pypi.org/pypi/anthropic/json`)
quote: none (machine-readable metadata: "version": "2.20.0", "requires_python": ">=3.10")

## Unverified summary
Max enum size and schema bytes; Haiku 5.5 cache-read price; whether `thinking` may be disabled on Haiku 5.5; forced tool_choice behaviour on Sonnet 5.5 (skill only); anthropic 2.x changelog; position of the injected format prompt relative to the cache breakpoint.
