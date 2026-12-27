# Architecture

```mermaid
flowchart LR
  E[Evaluator or customer] --> S[FastAPI server.py]
  D[Desk] --> S
  S --> P[Rule parser app.py]
  S --> DB[(SQLite)]
  S --> C[tms.py] --> T[Dellivery TMS]
```

## Data model
Chat (keyed by random id): log [(sender, text)], lang, pending (awaiting yes), done, result, human.
Result: action, plus day_offset and slot, or line1, landmark and pincode.

## Trade-offs
- Rules instead of an LLM: predictable and no customer data leaves the app, but weak on unfamiliar wording.
- Confirm before recording: one extra message, fewer wrong changes.
- One global lock: simple and no double writes on one instance, but slow under load.
- SQLite: chats are lost if the host has a temporary disk.

## Next
Real messaging channel, live sandbox verification, database that survives redeploys.
