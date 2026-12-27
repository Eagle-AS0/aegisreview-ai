# Storage Architecture — AegisReview AI

**Status:** audited + provisioned (2026-12-25). Four private buckets exist
with owner-scoped policies; the application today intentionally persists **no
blobs at all** — see §1 for why that is correct, and §4 for the adoption path
when a feature needs at-rest files.

---

## 1. Current state: no blobs, by design (the audit conclusion)

| Data kind | Where it lives today | Why |
|---|---|---|
| Uploaded project ZIPs / repo archives | **Nowhere at rest.** Analysed in a transient directory, discarded when the scan completes (`JOBS_DATA_DIR` holds them only while a job is pending) | Privacy by design: users' source code should not sit in a database or a bucket after the analysis they asked for is done. Recorded on the `ProjectFile` model: *"The uploaded payload itself is analysed in a temp directory and discarded (privacy + disk safety); only metadata is retained."* |
| Findings evidence / code snippets | `findings.code` / `evidence_json` columns (small, bounded excerpts required by the review workflow) | Inherent to the product: the review conversation quotes the code. Size is bounded by engine excerpting. |
| Generated reports (HTML/MD/JSON/SARIF/PDF) | Rendered on the fly from `scans`/`findings`; `reports` stores the generation **history**, not the artifact | Re-rendering is deterministic and cheaper than storing duplicates; no retention liability. |
| Profile avatars (§17) | `users.avatar` — inline data-URL, validated and size-capped in the API layer | Works on both SQLite and PostgreSQL with zero external dependencies; a bucket would be the next step if avatars grow (see §4.1). |
| Chat attachments | **Not supported yet** — `project_messages`/`ticket_messages`/`review_messages` are text-only | No feature ships fake attachment buttons; the bucket is ready for when it does (§4.3). |

**Conclusion of the inspection the brief asked for:** nothing is stored
*incorrectly* — the design avoids blobs entirely, which is why no bucket
*needed* to exist. The four buckets below were still provisioned (config-only,
private-by-default) so that adoption is a code change, not an infrastructure
change, and so no one is ever tempted to store a blob in a table.

## 2. Provisioned buckets (migration `aegis_storage`)

| Bucket | Visibility | Size limit | Allowed MIME types | Intended use |
|---|---|---|---|---|
| `project-uploads` | private | 25 MB (matches `MAX_REPO_MB`) | zip, x-zip-compressed, x-tar, gzip, octet-stream | project/repo archives if re-scan retention is ever wanted |
| `security-reports` | private | 10 MB | pdf, html, json, plain, csv, xml | exported report artifacts if persistent reports ship |
| `chat-attachments` | private | 10 MB | png, jpeg, webp, gif, pdf, plain | chat attachments on the three typed threads |
| `profile-avatars` | private | 2 MB | png, jpeg, webp, gif | avatars if they move out of data-URLs |

All four are `public = false`: every read is either owner-policy-scoped or a
short-lived signed URL minted server-side. There are **no public buckets** and
there is no path that could publicly expose source-code projects.

## 3. Policies (verified present, 4 × `FOR ALL TO authenticated`)

> **Correction (2026-12-27):** the original `aegis_storage` migration built
> these policies with `format(... '%1$s' ..., 'aegis_<bucket>_owner')`, so
> the live predicate was `bucket_id = '<policy name>'` and never matched a
> real bucket (fail-closed; 0 objects existed, service-role bypass
> unaffected). The earlier “verified present” probe checked the
> `storage.foldername` clause but not the `bucket_id` value, which is how
> it slipped through. Fixed by migration `20261227080227`
> (`aegis_storage_policy_fix`, applied to production and re-verified in
> `pg_policies`: `bucket_id = '<bucket>'` ×4, still zero `anon` policies).

```sql
USING    (bucket_id = '<bucket>' AND (storage.foldername(name))[1] = auth.uid()::text)
WITH CHECK (bucket_id = '<bucket>' AND (storage.foldername(name))[1] = auth.uid()::text)
```

- **Ownership check**: a user can only read/write objects whose path starts
  with their own id (`{user_id}/{object}`) — enforced by the policy, not by
  convention.
- **`anon` has no policy anywhere** → anonymous access is denied on every
  bucket (verified: storage.objects is RLS-enabled by Supabase, and zero anon
  policies exist).
- **Staff / backend access** uses the server-side service key, which never
  leaves the backend and never reaches the browser (audit F8).
- **No cross-user access**: no policy grants anything beyond the owner's own
  folder; developers/reviewers who legitimately need to see an artifact
  receive a server-minted signed URL only after the same server-side
  authorization checks that guard the corresponding API route.

**File type & size validation** is configured at the bucket level
(`allowed_mime_types`, `file_size_limit`) *and* must be repeated in the
application layer on upload (defense in depth — same pattern as §17's
avatar validation).

## 4. Adoption runbook (when a feature needs at-rest files)

1. **Upload (server-side only):** the backend receives the file (size/type
   validated), uploads to `<bucket>/<user_id>/<uuid>-<safe-name>` with the
   service key, stores only the object **path + metadata** in a table column
   (never the bytes), and returns metadata to the client.
2. **Read:** client requests the resource through `/api/*`; after the normal
   authorization checks the backend either streams the object or mints a
   short-TTL signed URL (≤ 5 minutes).
3. **Delete:** on deletion of the owning row (scan/message/ticket), the
   backend deletes the objects under the owner prefix — mirroring the same
   cascade semantics the DB enforces for rows.
4. **Retention:** policy per bucket kind —
   - `project-uploads`: retain only while the owning job/scan is
     queued/pending; delete on completion (mirrors today's transient rule);
   - `security-reports`: delete after 30 days or on project deletion;
   - `chat-attachments`: delete with the owning message/thread;
   - `profile-avatars`: delete/replace on avatar update, delete on account
     deletion.
5. **Verify** with the storage-policy probes in `DATABASE_TEST_REPORT.md`
   (anonymous denial + owner-prefix scoping) after any policy change.

## 5. Anti-goals (hard rules)

- Never store project ZIP contents in PostgreSQL (brief rule — and today
  nothing does; the parity-checked schema has no bytea/blob column).
- Never make a bucket public; never serve source code from a public URL.
- Never put the service key in the frontend, in a signed URL query param, or
  in any API response.
- Never disable a storage policy to make a feature work — add the
  narrow policy the feature actually needs.
