# 00 — Common Security Baseline

Controls that apply to **every** application: backend, frontend, mobile, or fullstack. Complete this file first.

---

## 1. Threat Modeling

- [ ] `[HIGH]` A threat model exists for the system and is updated on major architecture changes
- [ ] `[HIGH]` Data flow diagrams (DFDs) show trust boundaries, data stores, external entities
- [ ] `[MEDIUM]` Threats categorized using **STRIDE** (Spoofing, Tampering, Repudiation, Information disclosure, Denial of service, Elevation of privilege)
- [ ] `[MEDIUM]` High-risk systems analyzed with **PASTA** or attack trees
- [ ] `[MEDIUM]` Threats mapped to **MITRE ATT&CK** techniques where useful
- [ ] `[MEDIUM]` Each identified threat has a mitigation, owner, and status

**How to verify:** Review the threat model doc; confirm it matches current architecture; pick 3 threats and trace them to implemented controls.

**Tools:** OWASP Threat Dragon, Microsoft Threat Modeling Tool, IriusRisk, draw.io

---

## 2. Secure SDLC

- [ ] `[HIGH]` Security requirements defined at design stage (mapped to **OWASP ASVS** level 1/2/3)
- [ ] `[HIGH]` Mandatory peer code review with a security checklist
- [ ] `[HIGH]` SAST, SCA, and secret scanning run on every pull request
- [ ] `[MEDIUM]` Security champions assigned per team
- [ ] `[MEDIUM]` Maturity assessed with **OWASP SAMM** or **BSIMM**
- [ ] `[MEDIUM]` Practices aligned with **NIST SSDF (SP 800-218)**
- [ ] `[LOW]` Developers follow **OWASP Proactive Controls** and **Cheat Sheet Series**

**ASVS 5.0 levels** (ASVS 5.0.0 released May 2025; requirements were renumbered from 4.0.3, so old IDs like V2.1.1 no longer match):
| Level | Use for |
|-------|---------|
| L1 | Baseline for every app. In 5.0, L1 is smaller and easier to reach; black-box testing alone is explicitly *not* enough to verify it |
| L2 | Apps handling sensitive data (most business apps, all multi-tenant SaaS) — the realistic target |
| L3 | Critical apps: finance, health, high-value transactions (now ~90 extra controls, incl. a post-quantum migration plan) |

- [ ] `[MEDIUM]` ASVS mapping updated from 4.0.3 IDs to 5.0 IDs (use the official 4.0.3→5.0 mapping file)
- [ ] `[MEDIUM]` AI features verified against **OWASP AISVS** / LLM & Agentic Top 10 (ASVS 5.0 intentionally has no AI controls) — see file 11

---

## 3. OWASP Top 10:2025 Coverage (current edition, released Nov 2025)

- [ ] `[CRITICAL]` **A01 Broken Access Control** — now also includes **SSRF** (no longer its own category)
- [ ] `[CRITICAL]` **A02 Security Misconfiguration** — moved up from #5
- [ ] `[CRITICAL]` **A03 Software Supply Chain Failures** — *new*; replaces "Vulnerable and Outdated Components" and covers dependencies, build systems, CI/CD and distribution
- [ ] `[CRITICAL]` **A04 Cryptographic Failures**
- [ ] `[CRITICAL]` **A05 Injection** (SQL, NoSQL, OS command, LDAP, XSS)
- [ ] `[HIGH]` **A06 Insecure Design**
- [ ] `[HIGH]` **A07 Authentication Failures** (renamed)
- [ ] `[HIGH]` **A08 Software or Data Integrity Failures**
- [ ] `[HIGH]` **A09 Security Logging & Alerting Failures** — renamed: logs without alerts don't count
- [ ] `[HIGH]` **A10 Mishandling of Exceptional Conditions** — *new*: improper error handling, logic errors, **failing open**

Other OWASP lists to cover where relevant: API Security Top 10 (2023, still current), Mobile Top 10 (2024), Top 10 for LLM Applications (2025), Top 10 for Agentic Applications (2026), Top 10 CI/CD Security Risks.

---

## 4. Data Classification & Inventory

- [ ] `[HIGH]` All data types inventoried (what, where stored, who accesses, retention)
- [ ] `[HIGH]` Data classified: **Public / Internal / Confidential / Restricted**
- [ ] `[HIGH]` PII, financial, health, and credentials flagged as Restricted
- [ ] `[MEDIUM]` Data flow mapping covers third parties and cross-border transfers
- [ ] `[MEDIUM]` Data minimization: only collect what is needed

---

## 5. Secrets Management

- [ ] `[CRITICAL]` No secrets in source code, Git history, Docker images, or mobile bundles
- [ ] `[CRITICAL]` Secrets stored in a vault (AWS Secrets Manager, HashiCorp Vault, Doppler, SSM Parameter Store)
- [ ] `[HIGH]` Secrets rotated on schedule and immediately after staff exit or leak
- [ ] `[HIGH]` Different secrets per environment (dev/staging/prod)
- [ ] `[HIGH]` Pre-commit secret scanning enabled
- [ ] `[MEDIUM]` Git history scanned and leaked secrets revoked (not just deleted)

- [ ] `[HIGH]` Secrets never pasted into AI assistants, issue trackers, or chat; AI coding agents run with scoped, non-production credentials

**Tools:** gitleaks, TruffleHog, GitHub Secret Scanning (with push protection), detect-secrets

---

## 6. Dependency & Supply Chain Security

- [ ] `[CRITICAL]` No dependencies with known critical CVEs (check **CISA KEV** list first)
- [ ] `[HIGH]` Lockfiles committed (`package-lock.json`, `go.sum`, `pom.xml` pinned)
- [ ] `[HIGH]` Automated dependency updates (Dependabot / Renovate)
- [ ] `[HIGH]` **SBOM** generated per release (**SPDX** or **CycloneDX** format)
- [ ] `[MEDIUM]` Open-source licences reviewed (GPL/AGPL obligations understood)
- [ ] `[MEDIUM]` Typosquatting and abandoned-package checks
- [ ] `[MEDIUM]` Vulnerabilities prioritized using **CVSS v4.0** (NVD and most vendors now publish v4.0 scores; keep v3.1 where that's all you have) + **EPSS v4** + **CISA KEV**, not CVSS alone
- [ ] `[HIGH]` Install-time scripts restricted (`npm ci --ignore-scripts` in CI where possible, or an allow-list via `@lavamoat/allow-scripts` / pnpm `onlyBuiltDependencies`) — the 2025 **Shai-Hulud** npm worm spread through post-install scripts
- [ ] `[MEDIUM]` New package versions held for a cooling-off period before adoption (e.g. pnpm `minimumReleaseAge`, Renovate `minimumReleaseAge`) so freshly hijacked releases get caught by the community first
- [ ] `[MEDIUM]` Packages you publish use **npm trusted publishing** (OIDC from CI, no long-lived tokens) and FIDO/WebAuthn 2FA
- [ ] `[LOW]` **OpenSSF Scorecard** reviewed for critical dependencies

**Tools:** `npm audit`, `govulncheck`, OWASP Dependency-Check, Snyk, Trivy, Grype, Syft, Socket.dev

---

## 7. Logging, Monitoring & Alerting

- [ ] `[HIGH]` Security events logged: logins (success/fail), privilege changes, access denials, admin actions, data exports
- [ ] `[HIGH]` Logs never contain passwords, tokens, full card numbers, or unmasked PII
- [ ] `[HIGH]` Centralized log aggregation with access control
- [ ] `[HIGH]` Alerts on anomalies (brute force, spikes in 4xx/5xx, privilege escalation)
- [ ] `[MEDIUM]` Log retention defined (commonly 90 days hot, 1 year archive; check regulations)
- [ ] `[MEDIUM]` Logs are tamper-evident (write-once storage or hashing)
- [ ] `[MEDIUM]` Time synchronized (NTP) across all systems

**Tools:** ELK/OpenSearch, Grafana Loki, Datadog, CloudWatch, Sentry, Wazuh

---

## 8. Incident Response


- [ ] `[HIGH]` Written incident response plan (roles, severity levels, escalation, contacts)
- [ ] `[HIGH]` Breach notification timelines documented (e.g., GDPR 72 hours; NDPA 72 hours to NDPC; EU **CRA**: 24h early warning / 72h notification for actively exploited vulnerabilities in products sold in the EU, since 11 Sep 2026)
- [ ] `[MEDIUM]` Runbooks for common incidents (credential leak, DDoS, ransomware, data exposure)
- [ ] `[MEDIUM]` Tabletop exercise at least annually
- [ ] `[MEDIUM]` Post-incident reviews (blameless) with tracked action items

**Framework:** NIST SP 800-61 (Incident Handling Guide)

---

## 9. Backup, DR & Business Continuity

- [ ] `[CRITICAL]` Automated backups of all production data
- [ ] `[HIGH]` Backups encrypted and stored in a separate account/region
- [ ] `[HIGH]` Restore tested at least quarterly
- [ ] `[HIGH]` **RPO** and **RTO** defined per system (see file 08)
- [ ] `[MEDIUM]` Immutable/air-gapped backup copy for ransomware resilience
- [ ] `[MEDIUM]` Business continuity plan aligned with **ISO 22301** if required

---

## 10. Access Control Principles

- [ ] `[CRITICAL]` Least privilege for users, services, and admins
- [ ] `[HIGH]` Separation of duties (dev cannot deploy to prod alone; approver ≠ requester)
- [ ] `[HIGH]` MFA required for all admin, cloud console, Git, and CI/CD access
- [ ] `[HIGH]` Default deny on all access decisions
- [ ] `[MEDIUM]` Zero-trust approach: verify every request, don't trust network location

---

## 11. Security Documentation

- [ ] `[MEDIUM]` Architecture diagram (current)
- [ ] `[MEDIUM]` Security policy and secure coding standard
- [ ] `[MEDIUM]` Code review checklist
- [ ] `[MEDIUM]` Data retention and deletion policy
- [ ] `[LOW]` Security decisions recorded in ADRs (Architecture Decision Records)

---

## References

- OWASP ASVS 5.0, OWASP Top 10:2025, OWASP SAMM, OWASP Cheat Sheet Series
- NIST SSDF (SP 800-218), NIST SP 800-61
- CISA Known Exploited Vulnerabilities Catalog
