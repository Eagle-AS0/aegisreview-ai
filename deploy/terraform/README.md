# Terraform — Infrastructure as Code

**Status: CONFIGURED BUT NOT VERIFIED (no cloud credentials in the dev sandbox).**
The configurations are syntactically validated in CI (`terraform init -backend=false && terraform validate`) and formatted (`terraform fmt -check`). No `plan`/`apply` has ever run against a real cloud account — do not assume these resources exist.

## What Terraform manages (and what it deliberately does not)

| Resource | Provider | Module | Why |
|---|---|---|---|
| Redis (job queue + rate limits) | `upstash/upstash` | `modules/redis-upstash` | Managed Redis reachable from Vercel; TLS; eviction disabled so queue entries can't be evicted |
| Vercel project + env vars | `vercel/vercel` | `modules/vercel-project` | The web app + serverless API; deployments come from the GitHub integration, Terraform owns configuration |
| Postgres (Supabase) | — | — | Managed by Supabase's own platform (project dashboard + connection pooling); duplicating it in Terraform would fight the platform. Documented in DEPLOYMENT_ARCHITECTURE.md |
| Kubernetes cluster | — | — | PLANNED — see docs/KUBERNETES.md; only when a cluster decision is made |

## Environments

```
deploy/terraform/
├── modules/
│   ├── redis-upstash/        # reusable module (name/region/eviction → redis_url)
│   └── vercel-project/       # reusable module (project + env var map)
└── environments/
    ├── dev/                  # tfvars: small Redis, preview project
    ├── staging/              # mirror of production sizing
    └── production/           # the real one
```

Each environment is an independent root module with its own remote state.

## Workflow

```bash
cd deploy/terraform/environments/production
export VERCEL_API_TOKEN=… UPSTASH_CLOUD_API_KEY=…     # from your secret store
terraform init          # configure a remote backend block BEFORE this
terraform plan          # review — never apply without reading the plan
terraform apply
terraform destroy       # teardown (documented; destructive)
```

## Safety rules (enforced by .gitignore + CI)

1. **State is remote, never local, never committed** — `*.tfstate*` is gitignored and CI fails on any committed state file.
2. **Credentials never appear in tfvars** — tokens arrive via environment variables (CI secrets / Terraform Cloud variable sets); `*.auto.tfvars` with secrets is gitignored.
3. `terraform fmt -check` and `terraform validate` run in CI for every environment.
4. `sensitive` outputs (e.g. `redis_url`) are marked sensitive; consume them via `terraform output -raw` into the platform's secret store, not into files.
