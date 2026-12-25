# Kubernetes Deployment Guide

**Status: IMPLEMENTED BUT NOT DEPLOYED** — manifests are schema-validated in
CI (`kubeconform -strict`); no cluster runs them today, and no production
claim is made. The maintained deployment remains Vercel + Supabase; these
manifests are the self-hosting path when a cluster is actually chosen.

Authoritative source: [`deploy/kubernetes/README.md`](../deploy/kubernetes/README.md)
(manifest map, apply commands, post-apply verification). Highlights:

* Namespace `aegis`; ConfigMap for non-secret config; Secret created
  out-of-band (`kubectl create secret generic aegis-secrets …`).
* API Deployment: 2 replicas, zero-downtime rolling updates
  (`maxUnavailable: 0`), readiness **and** liveness probes on `/api/health`,
  resource requests/limits, `runAsNonRoot: 10001`, ClusterIP Service.
* Worker Deployment: same image, `python -m aegis.worker`, heavier resources,
  PVC for job artifacts (the only persistent storage — all product state is
  in PostgreSQL).
* Ingress (nginx) with TLS (cert-manager annotation) and 60m body size for
  ZIP uploads; HPA 3–10 API pods on CPU 70%; default-deny NetworkPolicy with
  explicit allows.

## Verify after apply (do not skip)

```bash
kubectl -n aegis get pods                      # Ready 2/2 on both deployments
curl https://YOUR-DOMAIN/api/health            # status ok, redis ok
# queue a scan and watch the worker process it:
kubectl -n aegis logs -f deploy/aegis-worker
```

Only after those checks pass may this environment be called working — the
CI gate proves schema validity, not a running cluster.
