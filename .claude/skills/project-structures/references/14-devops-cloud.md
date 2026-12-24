# 14 — DevOps & Cloud

---

## 1. Infrastructure as Code (Terraform / OpenTofu)
```
infra/
├── modules/                     # reusable, versioned building blocks
│   ├── network/  (main.tf variables.tf outputs.tf versions.tf README.md)
│   ├── postgres/
│   ├── k8s-cluster/
│   └── app-service/
├── envs/ (or live/)
│   ├── dev/
│   │   ├── main.tf              # composes modules for this env
│   │   ├── backend.tf           # remote state (S3+DynamoDB lock / GCS / Terraform Cloud)
│   │   └── terraform.tfvars
│   ├── staging/
│   └── prod/
├── policies/                    # OPA/Conftest, Checkov custom rules
└── .github/workflows/           # plan on PR (comment), apply on merge with approval
```
Terragrunt or Terraform stacks reduce duplication across envs; Pulumi/CDK keep the same shape in a general-purpose language.

## 2. GitOps / Kubernetes config repo
```
k8s-config/
├── apps/
│   └── billing-api/
│       ├── base/                # Deployment, Service, HPA, PDB, NetworkPolicy, ServiceAccount (kustomization.yaml)
│       └── overlays/{dev,staging,prod}/   # replicas, resources, image tag, env config
├── platform/                    # cluster add-ons: ingress, cert-manager, external-secrets, monitoring, policy engine
├── clusters/
│   ├── prod-eu/                 # Argo CD ApplicationSets / Flux Kustomizations pointing at apps + platform
│   └── staging-eu/
└── charts/                      # in-house Helm charts (if using Helm instead of Kustomize)
```
**Rules:** app code repos build and push images; CI opens a PR to bump the tag here; Argo CD/Flux reconciles. Secrets via External Secrets/Sealed Secrets/SOPS — never plain in Git.

## 3. Platform engineering (internal developer platform)
```
platform/
├── templates/                   # golden-path service templates (Backstage scaffolder / cookiecutter)
├── ci-templates/                # reusable workflows (GitHub reusable workflows, GitLab includes)
├── catalog/                     # Backstage catalog-info.yaml for every service
├── policies/                    # Kyverno/OPA admission policies
├── observability/               # dashboards-as-code (Grafana), alert rules, SLO definitions
└── docs/                        # paved-road docs
```

## 4. Ansible (configuration management for VMs)
```
ansible/
├── inventories/{prod,staging}/hosts.yml + group_vars/ + host_vars/
├── roles/{common,nginx,postgres,app}/{tasks,handlers,templates,defaults,vars,meta}/
├── playbooks/site.yml  deploy.yml
├── collections/requirements.yml
└── ansible.cfg
```

## 5. Single app repo deploy folder (small teams on Render/Fly/VMs)
```
deploy/
├── Dockerfile  compose.prod.yaml
├── render.yaml / fly.toml       # platform blueprint
├── nginx/site.conf
├── systemd/app.service
└── scripts/{deploy.sh,rollback.sh,backup.sh}
```

## 6. Observability-as-code
```
observability/
├── dashboards/                  # Grafana JSON / Jsonnet / Terraform
├── alerts/                      # Prometheus rules, routed by severity
├── slos/                        # OpenSLO / Sloth definitions
└── otel-collector/config.yaml
```

**Production must-haves:** remote locked state, separate accounts/projects per environment, PR plans with review, drift detection, policy checks, OIDC from CI (no static keys), tagged resources, budgets and cost alerts, DR runbooks tested.
