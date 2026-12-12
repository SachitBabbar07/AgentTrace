# Owner access

Public registration can remain closed while an operator provisions an owner for a fresh private workspace. The owner chooses their own email and password on the trusted AgentTrace host. The application creates a personal workspace and starter project, then opens the private workspace in the browser. Ownership applies to that workspace.

## Activate an invitation

Open the secure setup page supplied by the operator. Enter your display name, email and a unique password of at least 12 characters. Keep the password in your password manager. Setup consumes the invitation. Sign in with the same email and password afterward, and use **Profile** to change your password.

In your project, open **API keys** to issue a scoped SDK key. **Documentation** links to the SDK and OpenTelemetry setup. **Playground** and **Evaluations** work with the local baselines. Provider-backed inference requires server-side model configuration and request consent. [SDK guide](SDK.md) · [Provider guide](PROVIDERS.md)

## Operator provisioning and recovery

Run `python -m agenttrace_api.manage issue-owner-invite` from the authorized deployment environment after migrations. It accepts a uniformly generated, 32-byte URL-safe code from a hidden prompt and enrolls its SHA-256 digest for 60 minutes. The PostgreSQL database owner can enroll a precomputed digest on managed hosting using a scoped `INSERT` grant. The enrollment grant applies only to invitations. Deliver the code through a secure channel separately from the public URL. The setup endpoint accepts the code in the HTTPS request body and consumes it in the same transaction that creates the account and workspace. Never include it in a URL or a public message.

The hosted deployment keeps ordinary registration closed. Passwords use Argon2, hosted session cookies are `Secure` and `HttpOnly`, and the password-change flow invalidates prior sessions. The self-hosted operator reset command also revokes sessions. Expired invites are removed by the retention job where enabled, or the next CLI issuance. [Security model](../SECURITY.md)
