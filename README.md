# Ski and avalanche advisor

Ask in plain English whether it's safe to ski off-piste at Les Deux Alpes, and which slopes are riskiest. The answer is based on Météo-France's daily avalanche bulletin (BRA) for the Oisans massif, with citations and dates. See the [design doc](docs/design_doc.md) for the full plan.

> **This is a learning project, not a safety service. Read the official Météo-France bulletin and get local advice before going off-piste.**

**Status:** step 2 of 10, the page. You can ask a question on the web page, but answers are still a fixed placeholder: the app isn't yet connected to the bulletin, so it never shows a danger rating.

**Live:** https://ca-ski-advisor.ambitiousground-a6aa417e.swedencentral.azurecontainerapps.io opens the question page (API docs at [`/docs`](https://ca-ski-advisor.ambitiousground-a6aa417e.swedencentral.azurecontainerapps.io/docs))

## Run locally

Needs [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run fastapi dev src/ski_avalanche_warning_app/main.py
```

Then open http://localhost:8000/ and ask a question, or call the API directly:

```sh
curl -X POST localhost:8000/ask \
  -H 'Content-Type: application/json' \
  -d '{"question": "Is it safe to ski off-piste tomorrow?"}'
```

Interactive API docs are at http://localhost:8000/docs.

To see how the danger badge looks at each level (1–5) before real bulletins exist, run `uv run python scripts/preview_page.py` and open the files it prints.

Run the tests with:

```sh
uv run pytest
```

Build and run the container with:

```sh
docker build -t ski-api .
docker run --rm -p 8000:8000 ski-api
```

## Bulletin data

The app reads Météo-France's avalanche bulletin (BRA) for the Oisans massif, which includes Les Deux Alpes. `src/ski_avalanche_warning_app/bulletin.py` turns the bulletin's XML into checked Python data, and refuses anything it doesn't recognise rather than guessing.

**Test bulletins.** The tests use 20 real bulletins in `tests/fixtures/bulletins/`. They need neither the network nor an API key. To download more from the archive, which is about a day behind:

```sh
uv run python scripts/download_bulletins.py 2026-12-16
```

**The live bulletin** needs a free Météo-France API key:

1. On [portail-api.meteofrance.fr](https://portail-api.meteofrance.fr), subscribe to the **DonneesPubliquesBRA** API.
2. Generate an API key valid for 31536000 seconds (one year).
3. Run `cp .env.example .env`, then paste the key after `METEOFRANCE_API_KEY=` in `.env`.
4. Run `uv run python scripts/fetch_live.py`. It prints one line describing the bulletin in force.

The key lives only in `.env`, which git and Docker both ignore. Never commit or share it. It expires after a year, so generate a new one then.

## How it's deployed

Every push to `main` runs [`.github/workflows/deploy.yml`](.github/workflows/deploy.yml):

1. Run the tests.
2. Build the Docker image.
3. Push it to Azure Container Registry, tagged with the commit SHA.
4. Update the Azure Container App to that image.
5. Smoke-test the public URL.

Pull requests only run the tests. GitHub logs in to Azure with OIDC (a federated credential on a managed identity), so no Azure passwords or keys are stored in GitHub.

All Azure resources live in resource group `rg-ski-advisor` in Sweden Central:

| Resource | Name | Purpose |
| --- | --- | --- |
| Container Registry (Standard) | `skiadvisor<suffix>` | Stores the Docker images |
| Log Analytics workspace | `log-ski-advisor` | App logs |
| Container Apps environment | `cae-ski-advisor` | Where the app runs |
| Container App | `ca-ski-advisor` | The API, public HTTPS, scales to zero when idle |
| Managed identity | `id-ski-advisor-github` | What GitHub Actions logs in as |

### One-time Azure setup

1. Install the Azure CLI and log in. You need Owner on the subscription, which a personal subscription gives you.
   ```sh
   brew install azure-cli
   az login
   ```
2. Start Docker Desktop, which builds the first image. Then create the resources. The script asks for confirmation first, and takes about 10 minutes.
   ```sh
   bash infra/setup.sh
   ```
   It is safe to rerun, because it skips anything that already exists.
3. **Budget alert.** In the Azure portal, go to Cost Management → Budgets → Add. Set the scope to `rg-ski-advisor`, the amount to £20 monthly, and email alerts at 80% and 100% of actual cost.
4. **GitHub variables.** Add the six values the script prints in the repo under Settings → Secrets and variables → Actions → **Variables**:
   - `AZURE_CLIENT_ID`
   - `AZURE_TENANT_ID`
   - `AZURE_SUBSCRIPTION_ID`
   - `RESOURCE_GROUP`
   - `ACR_NAME`
   - `CONTAINER_APP`

   The script also prints ready-made `gh variable set` commands.
5. Push to `main`. The workflow deploys the app.

### Costs

- **Container Registry.** This uses the Standard tier because a new [Azure free account](https://azure.microsoft.com/en-gb/pricing/purchase-options/azure-account) includes one free Standard registry for 12 months. Basic isn't covered. After the 12 months, Standard is billed at several times the Basic price (about £4 a month), so **before your free year ends**, downgrade it:
  ```sh
  az acr update --name <registry name> --sku Basic
  ```
  Or tear everything down (below).
- **Container App.** It scales to zero when idle, so it stays within the Container Apps monthly free grant at demo traffic.
- **Safety net.** The £20 budget alert above emails you if anything costs more than expected.

### Teardown

To delete everything and stop all charges:

```sh
az group delete --name rg-ski-advisor
```

## Data and licence

Avalanche bulletins come from [Météo-France](https://meteofrance.com/) via [data.gouv.fr](https://www.data.gouv.fr/en/datasets/bulletin-destimation-du-risque-davalanche), reused under the [Licence Ouverte 2.0](https://www.etalab.gouv.fr/licence-ouverte-open-licence/).
