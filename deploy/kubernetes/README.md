# Kubernetes deployment (self-hosting option)

**Status: IMPLEMENTED BUT NOT DEPLOYED.** AegisReview AI's production runs on
Vercel + Supabase (see `docs/system-design/DEPLOYMENT_ARCHITECTURE.md`). These
manifests are the maintained path for self-hosting the same application —
they are validated in CI (`kubeconform -strict`) but no cluster runs them,
and no claim of production readiness is made beyond that.

## What is deployed

| Manifest | Contents |
|---|---|
| `00-namespace.yaml` | `aegis` namespace (separation from other workloads) |
| `01-configmap.yaml` | non-secret configuration (log format, job tuning, limits) |
| `02-secret.example.yaml` | **template** — create the real Secret out-of-band (`kubectl create secret generic aegis-secrets …`) with DATABASE_URL / SECRET_KEY / SUPER_ADMIN_*. Never commit real values. |
| `10-api-deployment.yaml` | API Deployment (2 replicas) + ClusterIP Service; readiness/liveness probes on `/api/health`; rolling update (maxUnavailable 0, maxSurge 1); requests/limits; runAsNonRoot |
| `20-worker-deployment.yaml` | background scan worker Deployment (2 replicas, the same image, `python -m aegis.worker`); jobs artifact PVC |
| `30-ingress.yaml` | Ingress (nginx) → API Service, TLS via cluster issuer |
| `40-hpa.yaml` | HorizontalPodAutoscaler for the API (3–10 pods on CPU 70%) |
| `50-networkpolicy.yaml` | default-deny ingress; allow ingress→api, api→redis/db, worker→redis/db |

## Apply

```bash
kubectl create namespace aegis
kubectl -n aegis create secret generic aegis-secrets \
  --from-literal=DATABASE_URL='postgresql://…' \
  --from-literal=SECRET_KEY='…' \
  --from-literal=SUPER_ADMIN_EMAIL='owner@example.com' \
  --from-literal=SUPER_ADMIN_PASSWORD='…'
kubectl apply -f deploy/kubernetes/
kubectl -n aegis rollout status deploy/aegis-api
```

## Verification (what CI checks, and what you should check after apply)

* CI: every manifest passes `kubeconform -strict` (schema validity).
* After apply: `kubectl -n aegis get pods` (Ready 2/2), probe the API
  `/api/health` through the Ingress, upload a ZIP and watch the worker process
  it (`kubectl -n aegis logs deploy/aegis-worker -f`).

## Layout notes

* Redis is expected as an in-cluster Service (`aegis-redis:6379`) or a managed
  endpoint set in the ConfigMap (`REDIS_URL`). The in-memory/in-process
  fallback keeps the API booting even if Redis is briefly unavailable.
* The API is stateless; only job artifacts use persistent storage (PVC on the
  worker). Findings, users and jobs live in the database — never on disk.
