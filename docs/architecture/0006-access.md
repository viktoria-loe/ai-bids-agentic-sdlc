# 0006. Sign in with Entra ID and Foundry project roles; no API keys

Status: accepted, 2026-12-04

## Context

Two people use version one, the team lead and the builder, on their own machines, against one Foundry project in the company's Azure tenant ([brief](../plans/0001-product-brief.md)). The repository is public, so a key that lands in it is exposed. The brief says the product never stores or logs credentials or API keys.

## Decision

- Each person signs in with their own Entra ID account. Locally that is `az login`.
- Code gets credentials only through `DefaultAzureCredential` from `azure-identity`, passed to the Foundry and evaluation clients.
- No API keys, connection strings with keys, or key-based credentials (`AzureKeyCredential`) in code, configuration or environment files.
- Configuration holds only names and addresses: the Foundry project endpoint (`BIDS_FOUNDRY_ENDPOINT`) and the model deployment (`BIDS_MODEL_DEPLOYMENT`).
- The builder and the team lead each hold the Azure AI User role on the Foundry project, the least that runs models and logs evaluations. Owner roles are not used day to day.
- If evaluation uploads need a further role, such as one on the project's storage, #44 finds it and adds it to this record.
- CI holds no Azure identity and never signs in to Azure (record 0004).
- The Find a Tender API needs no key and no sign-in.

## Options considered

- **API keys from the Foundry portal in a `.env` file:** quick, but a key is easy to commit or paste, works for anyone who holds it, and cannot be traced to a person.
- **A service principal with a secret:** fits unattended runs, which version one does not have; it adds a secret to manage.
- **Managed identity:** needs a hosted service (record 0001).

## Consequences

- Easier: access is granted and removed in one place, the Foundry project's roles, and every call is traced to a person.
- Harder: each new person needs a role assignment from whoever runs the subscription before anything real works.
- Revisit when anything runs unattended, which would use a managed identity.

## How it is checked

- No `AzureKeyCredential` or key-based client: ruff's banned-api rule (TID251), configured in `pyproject.toml` and run by the `test` job (#27, #28).
- No keys in commits: GitHub secret scanning with push protection, on for this repository.
- `DefaultAzureCredential` in the real clients: #30's criteria, and review.
- Roles on the Foundry project: review, by whoever grants them.
