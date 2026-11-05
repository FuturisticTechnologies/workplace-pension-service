# 15 - Runtime Configuration

PayrollFuturistic uses a TOML file as the operator-facing configuration
surface. The application also accepts environment variables, which take
precedence over TOML values and are the preferred way to inject secrets from a
vault, CI/CD secret store or container secret.

## Configuration files

- `backend/config/settings.docker.toml` contains safe local Docker defaults.
- `backend/config/settings.toml.example` is the general staging template.
- `backend/config/settings.production.toml.example` is the production starter
  template.
- Copy a template to an ignored `.toml` file and set `APP_CONFIG_FILE` to its
  path. Do not commit the copied file.

For Docker Compose, the default is `/app/config/settings.docker.toml`. Set
`APP_CONFIG_FILE` in the root `.env` to use a different file. For native backend
execution, use a path relative to the `backend` directory, for example:

```dotenv
APP_CONFIG_FILE=config/settings.toml
```

## Precedence and secrets

The precedence order is:

1. Explicit process environment variables.
2. Values from the local `.env` file.
3. Values from the TOML configuration file.
4. Safe application defaults.

Secret fields support `env:NAME` and `file:/path/to/secret` references. The
application resolves these references only when it needs the value. Use secret
references for `APP_SECRET_KEY`, `LOCAL_ADMIN_PASSWORD`, HMRC credentials,
RTI/auth encryption keys, OIDC client secrets and pension-provider credentials.

## HMRC

The `[hmrc]` section controls sandbox/live endpoints, OAuth credentials and the
live-submission guard. Live transmission remains disabled until
`live_submissions_enabled = true`, production credentials are present, URLs are
non-test endpoints, and HMRC UAT evidence has been approved.

## Pension providers

The `[pension.providers.<code>]` tables define the provider catalog, sandbox
availability, base URL, timeout and secret reference. Current provider codes
are `dry_run`, `nest` and `peoples_pension`. A disabled provider cannot be used
to create a new scheme, and live provider submissions remain blocked by the
adapter safety boundary until provider contracts and UAT are approved.

Tenant schemes and member references remain persisted in PostgreSQL so that
they are tenant-scoped and auditable. The TOML catalog supplies the deployment-
level provider defaults and validation rules.

## OIDC identity providers

The `[oidc]` section controls the global OIDC switch, issuer allowlist, redirect
URI and MFA enforcement. Optional `[[oidc.providers]]` entries are synchronized
to the configured tenant at application startup. Each entry supports issuer,
client ID, discovery endpoints, secret reference, auto-provisioning and
privileged-action requirements.

The synchronization is intentionally configuration-driven: changes to a
provider entry are applied on the next controlled restart and recorded provider
records remain tenant-scoped in PostgreSQL. Validate redirect URI, issuer,
audience, JWKS and IdP sandbox behavior before enabling a provider.

## Deployment procedure

1. Copy `settings.production.toml.example` to an ignored production TOML file.
2. Set `APP_CONFIG_FILE` in the deployment environment.
3. Inject referenced secrets through the approved vault/KMS or container secret
   files.
4. Run `alembic upgrade head` and the PostgreSQL verification gate.
5. Review the effective environment, provider UAT evidence and rollback plan
   before enabling HMRC live submissions or OIDC auto-provisioning.

Never place production credentials in `.env.example`, tracked TOML files,
Dockerfiles, frontend source, or the database configuration catalog.
