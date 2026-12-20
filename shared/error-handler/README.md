# FlowPilot – Error Handler

A shared n8n error workflow. Every FlowPilot workflow names it in Settings → Error workflow, so a failure anywhere ends up in one place.

```
Error Trigger → Shape Error Record → ┬→ Append to "Error Log" sheet
                                     └→ Email alert to admin
```

- **Shape Error Record** keeps the fields a person needs to act: time (Europe/Warsaw), workflow name, failed node, error message (cut to 500 characters), execution ID and a link to the execution.
- Both outputs use "continue on error": if the sheet is unavailable, the email still goes out, and the other way round.
- n8n fires error workflows only for production executions (published workflows), not for manual test runs.

Planned: a Slack alert as a third output once the demo workspace has a FlowPilot channel.
