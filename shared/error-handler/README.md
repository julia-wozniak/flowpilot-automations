# FlowPilot – Error Handler

A shared n8n error workflow. Every FlowPilot workflow names it in Settings → Error workflow, so a failure anywhere ends up in one place.

```
Error Trigger → Shape Error Record → ┬→ Append to "Error Log" sheet
                                     ├→ Email alert to admin
                                     └→ Slack alert (FlowPilot Bot)
```

- **Shape Error Record** keeps the fields a person needs to act: time (Europe/Warsaw), workflow name, failed node, error message (cut to 500 characters), execution ID and a link to the execution.
- The Slack alert names the workflow and the failed node, quotes the error and links to the execution.
- All three outputs use "continue on error": if one of them is unavailable, the other two still run.
- n8n fires error workflows only for production executions (published workflows), not for manual test runs.

Tested on 2026-12-22 with a pinned, simulated error: a row in Error Log, the email and the Slack message from FlowPilot Bot were all created.
