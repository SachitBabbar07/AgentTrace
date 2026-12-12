# Security in AgentTrace

AgentTrace separates browser sessions from write-only ingest credentials. Argon2id hashes passwords. Session and ingest credentials are generated with a cryptographic RNG and persisted as digests. Cookies are `HttpOnly` and `SameSite=Lax`. Enable `AGENTTRACE_SECURE_COOKIES=1` on HTTPS. Browser writes are checked for same-origin authority, and application queries enforce the workspace or project scope server-side.

The hosted deployment closes public registration. One-time owner setup uses the digest of a cryptographically random code with a short expiry. Successful setup consumes the digest in the same transaction that creates a new private workspace. [Owner setup and recovery](docs/OWNER_ACCESS.md)

| Role | Project data | Evaluations and experiments | Workspace access and settings | Ingest keys |
| --- | --- | --- | --- | --- |
| Owner | Read and manage | Run and manage | Manage roles, including administrators | Manage |
| Administrator | Read and manage | Run and manage | Manage developer and viewer access | Manage |
| Developer | Read | Run and manage project artifacts | Read projects | Use separately issued keys |
| Viewer | Read | Read results | Read projects | No management access |

Ingest credentials can be limited to one environment, given an expiry, rotated or revoked. Delivery and trace limits cap oversized inputs and fan-out. Stronger deployment-level traffic controls should sit at the edge of public installations. Default SDK capture omits prompts and responses. Server masking handles common secret fields, token shapes and email addresses. Review application-specific data before opting into capture. Treat trace content, evaluation outputs and risk labels as untrusted data.

Model-backed operations require an administrator-configured project allowlist and consent on the individual request. Use secret storage for provider credentials. Provider URLs are configured by the operator. A public demonstration project has no provider-call or mutation rights.

For a vulnerability report, contact the repository owner privately and include the affected version, circumstances and impact. Share reproduction details only through a private channel. Avoid attaching live keys, session tokens, or customer traces. See [known limitations](docs/KNOWN_LIMITATIONS.md) for controls with restricted scope.
