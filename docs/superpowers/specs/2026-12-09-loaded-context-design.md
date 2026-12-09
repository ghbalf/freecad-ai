# Warn about the server's loaded context (#158, part 1) — short design

**Intent.** The #158 warning compares the system prompt + tool schemas with
the profile's "Compact above" setting. Local servers often run a model with
a much smaller context than that (echristley's case: Ollama loaded
`qwen3:8b` with 1024 tokens while prompt + tools need ~16,600). Local
servers report the context they actually loaded; use it to say so.

**Goals.** Name the loaded context in a once-per-chat note when it is smaller
than prompt + tools, or smaller than "Compact above". Ollama, llama.cpp,
LM Studio and vLLM. Informational only.

**Non-goals.** Changing compaction (part 2 of #158, waits for a report).
Presets for LM Studio / llama.cpp / vLLM (separate issue). Probing cloud
providers.

**Anti-goals.** An extra request to any cloud provider (cloud presets are
never asked; a Custom profile pointed at a cloud gateway costs at most three
GETs once per FreeCAD session — review fix, see below). Using a model's
*maximum* context (`n_ctx_train`, `max_context_length`, `/api/show`) as if it
were the loaded one. Loading a model just to ask.

**Approaches.** (a) Ollama only via `/api/ps` — first proposal; most local
users of the other servers get nothing. (b) Per-server presets that know
their endpoint — needs presets first. (c) **Chosen** (user, 2026-12-09):
probe the known endpoints for the `ollama` and `custom` providers and take
the first answer that has a loaded context.

**Verified responses (2026-12-09, on a local test host):**

| Server | Request | Loaded context field |
|---|---|---|
| Ollama 0.40.13 | `GET {root}/api/ps` | `models[].context_length` (only loaded models) |
| llama.cpp b13119 | `GET {base}/models` | `data[].meta.n_ctx` (one model; id = file path) |
| LM Studio llmster 0.1.5 | `GET {root}/api/v0/models` | `data[].loaded_context_length` when `state == "loaded"` |
| vLLM | `GET {base}/models` | `data[].max_model_len` — **not yet verified** |

`{base}` = the configured base URL (…/v1); `{root}` = it without a trailing
`/v1`. LM Studio answers `/api/ps` with HTTP 200 and an error JSON: parse
the body, never trust the status.

**Design.**
- `LLMClient.loaded_context() -> int | None` — only for providers `ollama`
  (tries `/api/ps` only) and `custom` (tries `{base}/models`,
  `/api/v0/models`, `/api/ps` in that order). GET with a 3 s timeout, the
  profile's API key as bearer if set, no retries; any failure → next source.
  Model match: exact id/name; an Ollama name without a tag matches
  `:latest`; `/v1/models` with exactly one entry that reports a context is
  used whatever its id (llama.cpp serves one model and names it by path).
  A found value is cached on the client; `None` is not (the model may load
  later).
- `context_budget.loaded_context_warning(system_prompt, tools, window,
  loaded) -> str | None` — warns if `loaded < prompt + tools` (requests get
  cut) or `loaded < window` (the chat can overflow before compaction); the
  text names the loaded size and how to raise it on each server.
- `_check_context` runs it next to the existing check with key
  `{model}/loaded/{n}/{case}`; the dock's once-per-chat rule applies unchanged.

**Left to the builder.** Exact wording (plus German), the test layout.
**Cost if wrong.** A misread field gives a wrong number in a note; nothing
is blocked or changed.

**Review fixes (2026-12-09).** (1) Sources that answer with an HTTP error or
the wrong shape (e.g. a `/v1/models` list where no entry reports a context)
go into a per-session set and are not asked again; an unreachable server
ends the round without being remembered. (2) Only a positive int counts as
a context size, and the whole loaded-context check in `_check_context` is
wrapped so it can never end a turn. (3) The note key includes which of the
two warnings applies, so the milder one can't hide the stronger one.
Deferred: llama.cpp `-np N` without unified KV (per-request context is
n_ctx/N), redirects carrying the bearer key (pre-existing in `_http_post`),
`cmd:` keys resolved once more per probe.
