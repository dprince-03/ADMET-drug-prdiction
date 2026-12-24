# 08 — Cloud & DevOps Design Rules

## 1. Well-Architected pillars (AWS; Azure/GCP frameworks are equivalent)
1. **Operational excellence** — infrastructure as code, small frequent changes, runbooks, learn from incidents.
2. **Security** — identity foundation, least privilege, traceability, encryption, automate security checks.
3. **Reliability** — recover automatically, test recovery, scale horizontally, stop guessing capacity.
4. **Performance efficiency** — right resource types, serverless/managed where it fits, measure and experiment.
5. **Cost optimisation** — pay for what you use, measure efficiency, tag everything, remove waste.
6. **Sustainability** — maximise utilisation, managed services, efficient regions and hardware.

## 2. Twelve-Factor (still the baseline for cloud apps)
One codebase per app · explicit dependencies · config in the environment · backing services as attached resources · strict build/release/run separation · stateless processes · port binding · scale via processes · fast startup and graceful shutdown · dev/prod parity · logs as event streams · admin tasks as one-off processes.

## 3. Environments & accounts
- Separate **dev / staging / production** — ideally separate cloud accounts/projects, never shared credentials.
- Production changes only through CI/CD; humans get read access plus break-glass procedures.
- Preview environments per PR, with synthetic or masked data only.

## 4. Infrastructure as Code
- Everything in code: Terraform/OpenTofu, Pulumi, CDK, or provider blueprints (e.g., Render `render.yaml`).
- Remote, encrypted, locked state; plans reviewed in PRs; drift detection.
- Modules for repeated patterns; pin provider and module versions.
- Policy as code (OPA/Conftest, Checkov) in the pipeline.

## 5. CI/CD
- Trunk-based development, short-lived branches, required reviews and checks.
- Pipeline: lint → test → security scans (SAST, SCA, secrets, IaC) → build image once → scan image → deploy to staging → smoke tests → approval → production → post-deploy verification.
- **Build once, promote the same artefact**; tag images by commit SHA; sign artefacts and generate SBOMs.
- Progressive delivery: rolling/blue-green/canary; feature flags decouple deploy from release.
- Automatic rollback on failed health checks; database migrations backward-compatible so rollback is safe.
- OIDC from CI to cloud (no long-lived keys); SHA-pinned actions; least-privilege tokens.

## 6. GitOps (for Kubernetes or declarative platforms)
- Git is the source of truth; an agent (Argo CD/Flux) reconciles the cluster; manual changes are reverted.
- Separate app repos from environment/config repos; promotions are PRs.

## 7. Containers & Kubernetes
- Small, non-root, pinned images; one process per container; health probes; resource requests/limits.
- Don't adopt Kubernetes for a small team without a reason — managed containers (Render, Cloud Run, ECS Fargate, App Runner, Fly) cover most needs.
- If on Kubernetes: managed control plane, namespaces per team/env, network policies default-deny, Pod Security "restricted", autoscaling (HPA/KEDA), GitOps.

## 8. Networking & edge
- Private subnets for data stores; public entry only through load balancer/CDN/WAF.
- TLS everywhere, automated certificates; HSTS; DNS and registrar accounts locked with MFA.
- CDN in front of static and cacheable content — and choose regions close to users (for West African users, European or South African regions usually beat US regions; check provider latency).

## 9. Reliability engineering (SRE)
- SLIs and SLOs per critical journey; error budgets govern release pace.
- On-call with clear escalation; alerts are actionable, symptom-based, and routed.
- Blameless postmortems with tracked action items; game days and DR tests.
- **DORA metrics** to track delivery performance: deployment frequency, lead time for changes, change failure rate, failed-deployment recovery time (plus rework rate in newer DORA reports).

## 10. Disaster recovery strategies (cheapest → fastest)
Backup & restore (hours) → pilot light (tens of minutes) → warm standby (minutes) → multi-site active/active (near zero). Pick per system from its RPO/RTO and budget; test it.

## 11. Observability
- OpenTelemetry for traces/metrics/logs; structured JSON logs; correlation IDs end to end.
- Dashboards: golden signals (latency, traffic, errors, saturation) + business KPIs.
- Error tracking (Sentry etc.) with release tagging; uptime/synthetic checks from users' regions.

## 12. Cost (FinOps)
- Tag every resource (owner, env, project); budgets and anomaly alerts.
- Right-size, autoscale, schedule non-prod shutdowns, use savings plans/committed use for steady load, spot/preemptible for tolerant batch work.
- Watch hidden costs: egress, NAT gateways, idle load balancers, log ingestion, over-provisioned databases.

## 13. Security (summary)
Identity first (SSO + MFA, roles not users), least privilege, secrets manager, encryption, audit logs (CloudTrail etc.), guardrails (SCPs/org policies), continuous posture scanning. Full checklist: Security Audit set file 05.

## Sources
AWS Well-Architected Framework; 12factor.net; Google SRE books; *Accelerate* and DORA State of DevOps reports; CNCF/Kubernetes docs; FinOps Foundation framework.
