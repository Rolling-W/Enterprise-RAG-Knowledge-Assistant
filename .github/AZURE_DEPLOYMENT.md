# Azure Container Apps deployment

The `CI` workflow runs the frontend and backend checks for pull requests and pushes. After a push to `main` passes both jobs, its deploy job builds immutable images tagged with the commit SHA, pushes them to Azure Container Registry (ACR), and updates the `backend` and `frontend` containers in the existing `erag-demo` Container App.

## GitHub environment variables

Create a GitHub environment named `production` and add these variables to it:

| Variable | Value |
| --- | --- |
| `AZURE_CLIENT_ID` | Application (client) ID for the Azure workload identity |
| `AZURE_TENANT_ID` | Microsoft Entra tenant ID |
| `AZURE_SUBSCRIPTION_ID` | Subscription containing `erag-demo` |
| `AZURE_RESOURCE_GROUP` | `rg-erag-demo` |
| `AZURE_CONTAINER_APP` | `erag-demo` |
| `AZURE_ACR_NAME` | ACR resource name, without `.azurecr.io` |
| `FRONTEND_CONTAINER_NAME` | `frontend` |
| `BACKEND_CONTAINER_NAME` | `backend` |

No Azure client secret or model API key is stored in GitHub. Keep application credentials in Container Apps secrets and reference them from the app's environment variables.

## Azure identity and permissions

Configure a Microsoft Entra application or user-assigned identity with a federated credential whose issuer is `https://token.actions.githubusercontent.com`, subject is `repo:Rolling-W/Enterprise-RAG-Knowledge-Assistant:environment:production`, and audience is `api://AzureADTokenExchange`.

Grant that identity:

- `AcrPush` on the ACR resource.
- `Container Apps Contributor` on `rg-erag-demo` (or a narrower scope that includes the app).

The Container App's own registry identity also needs `AcrPull` on ACR. Configure that once in the app's registry settings. The app must contain containers named `backend` and `frontend`; the frontend uses `http://localhost:8000` to reach the backend sidecar.

## Deployment behavior

- Pull requests run CI only; they cannot deploy.
- A push to `main` deploys only after both existing test jobs pass.
- Each image is pinned to the commit SHA, so a published deployment can be identified and rolled back to a prior image tag.
- The deploy job updates backend and then frontend, creating new Container Apps revisions. The app must be configured to serve the latest revision.
- Database, Qdrant, and model credentials remain app runtime configuration and are not copied from GitHub Actions.

The current Container Apps region is Sweden Central. Moving regions requires creating a new Container Apps environment and app, then migrating any dependent data and configuration separately.

