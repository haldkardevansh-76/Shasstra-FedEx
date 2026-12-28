# Usage Declaration — Shasstra FedEx (Level 2)

Team SONIC: Devansh Haldkar, Aditya Gupta

- **Default engine:** deterministic, evidence-based Python pipeline. No model
  is called, so model version / seed / prompt are not applicable to the
  submitted demo path. Same input → same diagnosis every run.
- **Token usage:** 0 tokens per investigation in the default path.
- **Tool calls:** at most the 8 allow-listed read-only tools per incident
  (`read_alerts`, `read_logs`, `read_metrics`, `read_pipeline_runs`,
  `read_changes`, `read_past_incidents`, `correlate_events`,
  `get_bundle_summary`); every call is recorded in the proof chain.
- **Optional LLM refinement:** code supports Gemini / Claude / OpenAI via an
  environment API key (`--llm` flag, stdlib `urllib`, no SDK). It is off by
  default, was not used for the demo/benchmark numbers, and has not been
  live-tested with a real key. It cannot add evidence; any failure falls back
  to the deterministic result.
- **External services:** none for investigation (fully offline). The public
  demo is hosted on Render's free tier; hosting plays no part in diagnosis.
- **Libraries:** Python 3.12 standard library + PyYAML (playbook parsing).
  Open-source under MIT (see LICENSE).
- **Data:** sample and Chaos Mode incidents are synthetic bundles written for
  this hackathon; no real customer/platform data is included.
