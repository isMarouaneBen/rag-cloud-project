# Azure deployment review — 1 December 2026

**Deployment update, 1 December 2026.** The public HTTPS demo now serves the authenticated frontend and backend. A fresh Chromium session followed the public HTTP redirect, opened the login form, signed in as IT, and displayed citation `PUB-003` for the office-hours question. Anonymous queries returned 401. Refreshing restored the login form. The IT demo password was rotated. Nginx now reaches the API over the private Docker network. The old backend was stopped and Azure denies inbound port 8000. Certbot renewal is enabled. Subsequent cleanup removed the failed Container App and stopped legacy VM container. The API now publishes [Swagger UI](https://eki-backend-demo-amine.denmarkeast.cloudapp.azure.com/docs) *(note, 5 December 2026: this was a temporary setting; production hides `/docs` and `/openapi.json` unless `EKI_API_DOCS=true` (ADR-005 §5, README), and `40-deploy-backend.yml` does not set it, so the next playbook deployment turns Swagger off)*. The [current architecture graphs](azure-architecture.html) reflect the post-cleanup inventory of 18 resources. [Public demo](https://eki-backend-demo-amine.denmarkeast.cloudapp.azure.com/).

## Initial inspection before repair

**The RAG application works on the demo VM, but the public demo is not ready.** An authenticated question about office hours returned a cited answer from the VM’s private backend. The public website loaded, but its proxy routed queries to a different backend. The separate Azure Container App also failed to start.

The review covered the enabled **Azure for Students** subscription and the project resource group `rg-eki`. Azure listed 19 top-level resources. The shared services are in Germany West Central, and the running demo VM and its network are in Denmark East. The checks used the live Azure APIs, public HTTP endpoints, and the running containers on the VM. Terraform and Ansible supplied the expected configuration for comparison.

## What a demo user can reach

| Entry point | Observed result | Impact |
|---|---|---|
| Public VM website | Nginx served the HTML and JavaScript with HTTP 200. The deployed bundle referenced `/api/query` and contained no `/auth/login` route string. A connection to port 443 failed. | The frontend loads over HTTP. The documented signed-in demo is unavailable at this address. |
| Public API through nginx | `GET /health` returned 200 with `{"status":"ok"}`. `POST /auth/login` returned 405. An anonymous `POST /api/query` returned 500. | The health check passes even while the user workflow fails. |
| Backend on public VM port 8000 | Its OpenAPI document listed only `/health` and `/api/query`. Login returned 404. The query test returned 500. Recent container logs included `ClientAuthenticationError`. | The live nginx configuration forwards `/api/` and `/health` here and has no login proxy rule. |
| Authenticated backend on VM loopback port 8001 | Health returned index `v20261130-143949`. An anonymous query returned 401. The IT demo account signed in successfully. A question about weekday office hours returned 200 in 1.6 seconds, with one citation to the expected document `PUB-003`. | Login, retrieval, and answer generation worked together on this instance. The public proxy does not route to it. |
| Azure Storage static website | The HTTPS site served its HTML and JavaScript with 200. Its bundle referenced login and query routes. On the website origin, `/health` returned 404 and `POST /auth/login` returned 405. | The site serves frontend files. Its own origin cannot complete the signed-in workflow. |

## Azure services

| Service | Live evidence |
|---|---|
| Resource group | `rg-eki` reported `Succeeded`. A subscription-wide lookup for the project tag returned only this group. |
| Virtual machine and disk | `amine-lab-vm`, size `Standard_B1s`, was running with its managed OS disk attached. Docker showed three running containers named `eki-frontend-proxy`, `eki-backend`, and `eki-backend-auth`. The filesystem holding Docker had 24 GB free. |
| Virtual networks, subnets, security groups, NICs, and public IPs | Both regions’ network resources were provisioned. The Denmark East public IP and NIC serve the demo VM, with the network security group attached to the NIC. The Germany West Central public IP is associated with `rg-eki-nic`, and the security group is attached to subnet `srv`. That NIC has no VM attached. Azure recorded a regional capacity rejection for the `Standard_D2s_v3` size declared in Terraform. |
| Container Apps environment | `cae-eki` reported `Succeeded`, with a Consumption workload profile and Log Analytics configured. |
| Container App | `eki-backend--latest` failed provisioning and had zero replicas. Azure reported no ready revision and external ingress was disabled. The revision error and the 30 November activity log recorded build exit code 125 during image preparation. Azure rejected a layer with media type `application/vnd.docker.image.rootfs.diff.tar.gzip`. |
| Container Registry | `acreki6ro1zt` reported `Succeeded` on the Basic tier with the admin account disabled. The registry contained `eki-backend:20261130-1942`, the image tag referenced by the failed Container App. |
| Azure OpenAI | `aoai-eki-6ro1zt` and both Global Standard deployments reported `Succeeded`. With the operator’s Entra identity, `chat` (`gpt-4.1-mini`, version `2025-04-14`) answered a short prompt. `embeddings` (`text-embedding-3-small`, version `1`) returned one 1,536-dimensional vector. Key authentication was disabled. |
| Blob Storage | `steki6ro1zt` reported available, with Standard LRS, minimum TLS 1.2, Blob versioning, and seven-day soft delete for blobs and containers. The private `corpus` container held 35 nonempty blobs across IT (12), public (11), and RH (12). The private `index` container held seven nonempty files for `v20261130-143949`, including the manifest and a FAISS index and JSONL metadata file for each scope. The running authenticated backend reported this same version and 98 chunks across public (28), IT (34), and RH (36). The separate `$web` container held three frontend files. |
| Key Vault | `kv-eki-6ro1zt` reported `Succeeded` with Azure RBAC enabled. Its secret metadata listing returned zero current secrets. |
| Managed identities and roles | `id-eki-api` was attached to the VM and the Container App. Its resource-scoped roles allow registry pulls, Blob reads, OpenAI calls, and Key Vault secret reads. `id-eki-ingest` had Blob Data Contributor and OpenAI User. The operator’s three expected assignments were also present. |
| Monitoring | `log-eki` reported `Succeeded`, with 30-day retention and a 1 GB daily ingestion cap. The diagnostic settings for OpenAI, ACR, Key Vault, and Blob Storage all pointed to this workspace. A query over the preceding 24 hours found Azure metrics, diagnostic records, registry login and repository events, and Blob logs. |
| Cost Management | `budget-eki` was configured for **USD 100 monthly** on `rg-eki`. All five actual-spend alerts were enabled at 25%, 50%, 75%, 90%, and 100%, each with one email recipient. Azure reported **USD 1.17** in current spend at the time of the check. Alert delivery was not exercised. |

## Deployment differences and repair priorities

1. **Restore the public demo path.** Publish the frontend that supports login, configure nginx to send `/auth/`, `/api/`, and `/health` to the verified authenticated backend over a reachable private connection, and enable HTTPS on the public entry point. Verify through the public hostname that an anonymous query returns 401 and a signed-in query returns a citation.
2. **Decide whether Container Apps is a deployment target.** Terraform disables the optional app by default, but Azure contains a failed instance and the local Terraform state has no Container App entry. If this path is needed, investigate image packaging using the recorded layer error, then verify that a new revision becomes ready and serves the intended traffic.
3. **Reconcile the VM inventory before the next Terraform apply.** The repository declares a dedicated `rg-eki-vm` in Germany West Central. Its network resources exist, while the active demo uses `amine-lab-vm` in Denmark East. The local Terraform state includes the German network resources and has no VM entry for either host.

The review exercised one IT demo login and one public-document query. It did not rebuild the index, exercise every role, or perform a full retrieval-quality evaluation. No Azure configuration or deployed workloads were changed.
