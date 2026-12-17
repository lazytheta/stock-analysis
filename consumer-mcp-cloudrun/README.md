# Moatpicker MCP — Cloud Run

Consumer variant of the LazyTheta MCP: same OAuth bridge to Supabase Auth and
same route table (`/health`, `/.well-known/*`, `/oauth/*`, `/mcp`), but `/mcp`
serves the slim consumer tool set from `consumer_handler.py`
(`consumer_mcp_endpoint`). It reuses LazyTheta's `mcp_handler.py` as dispatcher.

## Environment variables

| Variable | Purpose |
|---|---|
| `JWT_SIGNING_KEY` | Signs OAuth tokens (secret) |
| `SUPABASE_URL` | Supabase project URL (secret) |
| `SUPABASE_ANON_KEY` | Supabase anon/publishable key (secret) |
| `SUPABASE_SERVICE_KEY` | Supabase service key (secret) |
| `PORT` | Listen port (Cloud Run sets it; default 8080) |
| `MCP_BRAND_NAME` | Login-page brand: `Moatpicker` |
| `MCP_ACCOUNT_HINT` | Login-page hint: `Log in met je Moatpicker-account.` |
| `MCP_SIGNUP_HTML` | Raw HTML signup line; `""` for none (unset = LazyTheta default) |
| `MCP_ALLOW_SIGNUP` | `false` = magic-link request sends `create_user: false` (owner-only; unset = LazyTheta behaviour) |

The `MCP_*` variables are read at render/request time; unset gives the LazyTheta behaviour.
`main.py` refuses to start when `SUPABASE_URL` contains the LazyTheta project ref.

## Local development

Run from the **repo root**. `main.py` imports repo-root modules plus
LazyTheta's `mcp_handler.py` (the Dockerfile copies all of them into `/app`),
so locally both the root and `lazytheta-mcp-cloudrun/` must be on `PYTHONPATH`.

```bash
pip install -r consumer-mcp-cloudrun/requirements.txt
export JWT_SIGNING_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')"
export SUPABASE_URL="https://...supabase.co"
export SUPABASE_ANON_KEY="..."
export SUPABASE_SERVICE_KEY="..."
export MCP_BRAND_NAME="Moatpicker"
export MCP_ACCOUNT_HINT="Log in met je Moatpicker-account."
export MCP_SIGNUP_HTML=""
export MCP_ALLOW_SIGNUP=false

PYTHONPATH=.:lazytheta-mcp-cloudrun python3 consumer-mcp-cloudrun/main.py
curl http://localhost:8080/health
# {"status":"ok","service":"moatpicker-mcp"}
```

## Tests

```bash
python3 -m pytest consumer-mcp-cloudrun/ -q
```

Offline (mocks only). `conftest.py` loads `mcp_handler`, `consumer_handler`
and `main` by file path so notes/lazytheta/consumer tests can run in one session.

## Deploy

Image: `Dockerfile.consumer-mcp` (repo root). Run from the repo root.
`--source` only picks up a file named `Dockerfile`, so build the image with
Cloud Build first, then deploy it.

```bash
PROJECT=stock-analysis-489016
IMAGE=europe-west4-docker.pkg.dev/$PROJECT/cloud-run-source-deploy/moatpicker-mcp

# One-time: dedicated Moatpicker secrets (Supabase project pkikwcafzbyonuugtbvj).
# **Never reuse the LazyTheta secret names (JWT_SIGNING_KEY, SUPABASE_URL,
# SUPABASE_SERVICE_KEY, SUPABASE_ANON_KEY): they point at the LIVE LazyTheta
# database and token-signing key in this same GCP project.**
python3 -c 'import secrets; print(secrets.token_urlsafe(48))' | \
    gcloud secrets create MOATPICKER_JWT_SIGNING_KEY --project $PROJECT --data-file=-
printf '%s' 'https://pkikwcafzbyonuugtbvj.supabase.co' | \
    gcloud secrets create MOATPICKER_SUPABASE_URL --project $PROJECT --data-file=-
printf '%s' '<moatpicker-service-key>' | \
    gcloud secrets create MOATPICKER_SUPABASE_SERVICE_KEY --project $PROJECT --data-file=-
printf '%s' '<moatpicker-anon-key>' | \
    gcloud secrets create MOATPICKER_SUPABASE_ANON_KEY --project $PROJECT --data-file=-

# Build with Dockerfile.consumer-mcp
cat > /tmp/cloudbuild-consumer.yaml <<YAML
steps:
- name: gcr.io/cloud-builders/docker
  args: [build, -f, Dockerfile.consumer-mcp, -t, $IMAGE, .]
images: [$IMAGE]
YAML
gcloud builds submit --project $PROJECT --config /tmp/cloudbuild-consumer.yaml .

gcloud run deploy moatpicker-mcp \
    --project $PROJECT \
    --image $IMAGE \
    --region europe-west4 \
    --platform managed \
    --allow-unauthenticated \
    --memory 1Gi \
    --cpu 1 \
    --timeout 600 \
    --min-instances 0 \
    --max-instances 5 \
    --set-env-vars 'MCP_BRAND_NAME=Moatpicker,MCP_ACCOUNT_HINT=Log in met je Moatpicker-account.,MCP_SIGNUP_HTML=,MCP_ALLOW_SIGNUP=false' \
    --set-secrets="JWT_SIGNING_KEY=MOATPICKER_JWT_SIGNING_KEY:latest,SUPABASE_URL=MOATPICKER_SUPABASE_URL:latest,SUPABASE_SERVICE_KEY=MOATPICKER_SUPABASE_SERVICE_KEY:latest,SUPABASE_ANON_KEY=MOATPICKER_SUPABASE_ANON_KEY:latest"
```

Logs: `gcloud run services logs tail moatpicker-mcp --region europe-west4`.
