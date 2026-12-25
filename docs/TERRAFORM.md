# Terraform Documentation

**Status: CONFIGURED BUT NOT VERIFIED** — CI runs `terraform fmt -check` +
`init -backend=false` + `validate` for every environment and module (so the
code is syntactically sound), but no `plan`/`apply` has ever run: the dev
sandbox holds no cloud credentials and inventing resources is prohibited.

Authoritative source: [`deploy/terraform/README.md`](../deploy/terraform/README.md) —
module map (redis-upstash, vercel-project), dev/staging/production roots,
remote-state rules, credential handling, provisioning & teardown procedures.

Quick reference:

```bash
cd deploy/terraform/environments/production
export VERCEL_API_TOKEN=… UPSTASH_CLOUD_API_KEY=…      # from a secret store
terraform init          # configure a remote backend block first
terraform plan          # read it
terraform apply         # provision
terraform destroy       # documented teardown
```

Rules enforced by `.gitignore` + CI: state files and secret tfvars are never
committed; sensitive outputs stay sensitive; `terraform validate` must pass on
every PR before any apply is even possible.
