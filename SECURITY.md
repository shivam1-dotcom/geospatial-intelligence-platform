# Deployment boundaries and reporting

GeoMind is configured for local historical analysis. A default local session can perform operator actions. Keep it bound to loopback. The tests here cover application behaviour and recovery. No external security audit has been conducted.

## Handling a sensitive finding

Use a private security advisory on the repository if enabled, or a private channel agreed with its maintainer. Share the affected revision, the component, expected and observed behaviour and a minimal sanitized example. Do not include active tokens, environment files, private database dumps, private addresses or individual rider records in issue trackers, logs or screenshots.

## Checks before sharing a deployment

- Configure distinct viewer and operator credentials. Use the [Compose role overlay and access checks](infra/containers/README.md#testing-two-api-roles). Keep database, queue, storage, tracking and metrics ports private. Put shared endpoints behind an authenticated TLS gateway and apply your organization’s access policy.
- Inspect each operation’s `x-minimum-role` and test allowed and denied calls. Read [HTTP and WebSocket access](docs/API.md). A dashboard access key can persist in the current tab’s session storage. Sign out on shared devices. The API explorer keeps its key in page memory.
- Limit analytical reads to the [reader role and approved views](database/README.md). The [Copilot](docs/COPILOT.md) validates operations and bound values. Leave external inference disabled unless the endpoint, permitted prompts and retention have been reviewed.
- Use a trusted checkout, locked dependencies and read-only model/data mounts. Archive checksums identify content changes relative to a trusted catalog. Protect the catalog independently. Never load unknown model files into a privileged service.
- Review report exports for small groups, user-entered geography and request identifiers. Limit log and trace access. Establish data retention and deletion rules appropriate to your deployment.
- Rehearse [backup and restore](infra/containers/README.md#back-up-and-rehearse-recovery) on a scratch database and [model rollback](docs/OPERATIONS.md) before a rollout. Monitor queue health and calibration by zone.

## Release status

[Verification](.github/workflows/verify.yml) runs with read-only repository permissions. The separate [release workflow](.github/workflows/release.yml) requires manual dispatch. Package publication is off by default. Review [deployment scope](docs/DELIVERY.md), cloud permissions, costs and credentials before provisioning infrastructure.
