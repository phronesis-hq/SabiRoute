# Credential rotation runbook (2026-12-17)

**Status: awaiting the operator.** Rotation replaces secrets this seat does not
hold and must not hold. This file is the checklist; the operator runs it.

## The 15 providers holding a key in `.env`

| # | Provider | Env var | Rotated on | Verified |
|---:|---|---|---|---|
| 1 | Cerebras | `CEREBRAS_API_KEY` | | |
| 2 | Cloudflare | `CLOUDFLARE_API_KEY` | | |
| 3 | Cohere | `COHERE_API_KEY` | | |
| 4 | DeepInfra | `DEEPINFRA_API_KEY` | | |
| 5 | Google Gemini | `GEMINI_API_KEY` | | |
| 6 | Groq | `GROQ_API_KEY` | | |
| 7 | Hugging Face | `HF_TOKEN` | | |
| 8 | MiniMax | `MINIMAX_API_KEY` | | |
| 9 | Moonshot (Kimi) | `MOONSHOT_API_KEY` | | |
| 10 | NVIDIA NIM | `NVIDIA_NIM_API_KEY` | | |
| 11 | OpenAI | `OPENAI_API_KEY` | | |
| 12 | OpenRouter | `OPENROUTER_API_KEY` | | |
| 13 | Pollinations | `POLLINATION_API_KEY` | | |
| 14 | Qoder | `QODER_API_KEY` | | |
| 15 | Together | `TOGETHERAI_API_KEY` | | |

## Procedure, per provider

1. Issue a new key at the provider console, scoped to the same permissions as
   the current one.
2. Put the new value in `.env` (or the secret store that supplies the
   deployment).
3. Restart the deployment so the new value is read:
   `docker compose up -d --force-recreate sabiroute-gateway sabiroute-api`
4. Confirm with one request that the alias still answers.
5. **Only after step 4 passes**, revoke the old key at the provider console.
6. Record the date in the table above. The registry entry's `verified_at` is
   the field that carries it.

## Order

Rotate one provider at a time. A batch rotation that breaks an alias leaves no
way to tell which key caused it.

## What the seat can do for you

After you rotate a provider, say which one and the seat will run one
authenticated request against that alias and report whether it still answers —
so step 4 is evidence, not a guess.

## What is not covered

- The provider accounts themselves (billing, org membership, 2FA).
- The host operating system.
- `LITELLM_MASTER_KEY`, `LITELLM_SALT_KEY`, `SABIROUTE_ADMIN_KEY` and the
  Postgres/Redis passwords are deployment secrets, not provider credentials.
  They rotate by the same procedure but are not in the table above.
