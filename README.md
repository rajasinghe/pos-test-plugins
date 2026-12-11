# pos-test-plugins

Claude Code plugins for testing POS terminals against a POS test host.

| Plugin | What it does |
|---|---|
| [pos-test-host](plugins/pos-test-host/README.md) | Connects Claude to the test host's MCP endpoint, claims your terminal's IDs, checks your setup, and runs rounds of terminal tests (declines, receive errors, reversals, settlement and more), starting transactions over the payment app's ECR interface |

Add this marketplace once:

```bash
claude plugin marketplace add rajasinghe/pos-test-plugins
```

Then install a plugin, as described in its README:

```bash
claude plugin install pos-test-host@pos-test-plugins
```
