# Optional AI explanations and privacy

**Off by default.** Statistics, plots, reports and the deterministic interpretations never need AI.

## How it works
1. Settings → choose a provider (OpenAI, Anthropic Claude, Google Gemini), type a current model name from the provider's documentation
   (names change; the field is editable), and either enter a session key or use an administrator key from `.streamlit/secrets.toml` / environment.
2. Tick consent. On a results page open **Optional AI explanation**, choose a prompt (editable; restore default), and preview exactly what will be sent.
3. Only *facts* are sent: numbered, verified values from the result object (e.g. `[F12] models.M4.fixed.Self_Efficacy_cwc.b = 3.0579`) plus the
   model description. **No raw data rows are sent.**
4. The reply is checked: every number must match a verified value at the precision written (or as a percentage); anything else is flagged in red.
   You edit the text before keeping it; kept text is labelled *AI-assisted* in every export and can be removed.

## Guardrail (fixed, not editable)
"You are a statistical explanation assistant. Interpret only the verified results supplied as FACTS. Do not fabricate numbers, references, tests,
model output or causal claims. Cite the fact IDs … distinguish statistical from practical significance; disclose warnings and limitations …
You may propose a next analysis but must not claim to have run it."

## Prompt library (editable per session)
Student explanation · Research write-up · ICC and variance · Cross-level moderation · CFA and reliability · Multilevel SEM ·
Diagnostics and limitations · Can I compare these models?

## Keys and privacy
* Session keys live only in the browser session's memory; they are masked, never logged, never exported, and forgotten when the session ends.
* Administrator keys: environment variables or Streamlit secrets on the server; never committed (`.gitignore`).
* Provider retention and training policies depend on the provider and your account; this application cannot verify them. For confidential
  research data, keep AI off and run the studio locally.
* Uploaded data are held in the session's memory; R jobs use a private temporary folder that is deleted when the job ends.
