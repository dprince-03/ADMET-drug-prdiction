# 16 — Security Software

Security tools are attacked like any other software — usually more. Structure them so untrusted input is isolated and privileged code is tiny.

---

## 1. Vulnerability scanner / SAST / linter-style tool
```
scanner/
├── cmd/scanner/main.go           # CLI: scan targets, output formats
├── internal/
│   ├── discovery/                # enumerate targets (files, hosts, packages, images)
│   ├── parsers/                  # language/manifest parsers — FUZZED, run with limits
│   ├── rules/
│   │   ├── engine/               # rule evaluation
│   │   └── builtin/              # rules as data (YAML/Rego/CEL), each with tests + metadata (CWE, severity)
│   ├── vulndb/                   # advisory feeds (OSV, NVD), local cache, signature verification
│   ├── findings/                 # dedupe, suppression (with expiry), baselines
│   └── report/                   # SARIF (for GitHub code scanning), JSON, SBOM, HTML
├── rules/                        # community/user rule packs
├── testdata/vulnerable/ testdata/clean/   # fixtures proving true/false positives
└── fuzz/
```

## 2. Endpoint agent / EDR-style sensor
```
agent/
├── sensor/                       # privileged, minimal: eBPF programs (Linux), ETW/minifilter (Windows), Endpoint Security (macOS)
├── collector/                    # unprivileged: normalise events, local rules, buffering
├── transport/                    # mTLS to backend, batching, backpressure, offline queue
├── updater/                      # signed updates, staged rollout, rollback
├── selfprotect/                  # tamper resistance, integrity checks
├── config/                       # policy received from server (signed)
└── packaging/{deb,rpm,msi,pkg}/
```
**Rules:** smallest possible privileged component; everything else runs unprivileged; resource caps (CPU/mem/disk); never crash the host; signed everything; canary rings for updates (an agent update can take down a fleet).

## 3. Detection / SIEM pipeline (detection-as-code)
```
detections/
├── ingestion/                    # parsers per log source → common schema (OCSF / ECS)
├── rules/
│   ├── sigma/                    # vendor-neutral Sigma rules
│   │   └── aws_root_login.yml
│   └── compiled/                 # generated queries per backend (pySigma)
├── tests/                        # sample logs that must / must not trigger each rule
├── enrichment/                   # threat intel, asset inventory, GeoIP
├── response/                     # SOAR playbooks (as code)
├── mappings/                     # MITRE ATT&CK coverage matrix
└── ci/                           # validate, test, deploy rules
```

## 4. Cryptography library
```
cryptolib/
├── include/  or  src/api/        # tiny, hard-to-misuse public API (e.g., seal/open, sign/verify)
├── src/
│   ├── primitives/               # AES-GCM, ChaCha20-Poly1305, X25519, Ed25519, ML-KEM… (prefer vetted impls)
│   ├── ct/                       # constant-time helpers
│   └── rng/                      # OS CSPRNG wrappers only
├── tests/
│   ├── vectors/                  # NIST CAVP / Wycheproof test vectors
│   └── constant_time/            # dudect / ctgrind checks
├── fuzz/                         # differential fuzzing against reference implementations
└── docs/threat-model.md
```
**Rule zero:** don't write your own crypto primitives for production — wrap libsodium, BoringSSL/AWS-LC, RustCrypto, or Go's standard library, and audit the wrapper.

## 5. Authentication / identity service
```
identity/
├── cmd/server/
├── internal/
│   ├── oauth/ oidc/              # authorization server endpoints (authorize, token, jwks, userinfo)
│   ├── authn/                    # passwords (argon2id), passkeys (WebAuthn), MFA, sessions
│   ├── authz/                    # policies (RBAC/ReBAC), policy engine integration
│   ├── keys/                     # signing key rotation, KMS/HSM integration
│   ├── audit/                    # append-only security event log
│   └── risk/                     # rate limits, anomaly signals, credential-stuffing defence
├── migrations/
└── conformance/                  # OpenID conformance suite configs
```
Strongly consider buying/adopting (Keycloak, Ory, Zitadel, Auth0/Clerk/Cognito) before building.

## 6. Pentest / red-team tooling (authorised use)
```
toolkit/
├── modules/{recon,web,cloud,ad}/ # each module: scope checks, rate limits, logging
├── scope/                        # engagement scope files; tool refuses out-of-scope targets
├── reporting/                    # findings → report templates
└── logs/                         # everything executed is logged for the engagement record
```

**Production must-haves for all security software:** threat model of the tool itself, fuzzed parsers, signed releases + SBOM + provenance, least privilege, secure defaults, coordinated vulnerability disclosure policy, telemetry that never leaks the customer data it protects.
