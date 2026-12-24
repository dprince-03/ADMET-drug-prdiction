# Diagram Templates

## C4 Context (Mermaid)
```mermaid
flowchart LR
  user([Member]):::person -->|uses, HTTPS| sys[TRP Platform]
  admin([Org admin]):::person -->|manages| sys
  sys -->|sends email| mail[(Email provider)]:::ext
  sys -->|charges cards| pay[Paystack]:::ext
  classDef person fill:#eef,stroke:#88a;
  classDef ext fill:#f5f5f5,stroke:#aaa,stroke-dasharray:4 3;
```

## C4 Container
```mermaid
flowchart LR
  subgraph Clients
    web[Web app<br/>Next.js]
    app[Mobile app<br/>Expo]
  end
  subgraph Platform["Our cloud (VPC)"]
    api[API<br/>Go / Gin]
    worker[Worker<br/>Node.js]
    db[(PostgreSQL)]
    cache[(Redis)]
  end
  web -->|HTTPS/JSON| api
  app -->|HTTPS/JSON| api
  api -->|SQL| db
  api -->|cache, enqueue| cache
  cache -->|jobs| worker
  worker -->|SQL| db
```

## Sequence
```mermaid
sequenceDiagram
  autonumber
  actor U as User
  participant W as Web
  participant A as API
  participant P as Paystack
  U->>W: Click "Pay"
  W->>A: POST /payments (Idempotency-Key)
  A->>P: Initialize transaction
  P-->>A: authorization_url
  A-->>W: 201 {url}
  P->>A: webhook charge.success (signed)
  A->>P: GET /transaction/verify
  A-->>A: mark invoice paid (once)
```

## Data flow with trust boundaries
```mermaid
flowchart LR
  subgraph Internet["Untrusted"]
    b[Browser]
  end
  subgraph Edge["Edge / WAF"]
    cdn[CDN]
  end
  subgraph Private["Private network"]
    api[API]
    db[(PII store)]
  end
  b -->|TLS| cdn -->|TLS| api -->|TLS, least-priv user| db
```

## ER
```mermaid
erDiagram
  TENANT ||--o{ USER : has
  TENANT ||--o{ INVOICE : owns
  USER ||--o{ INVOICE : creates
  INVOICE ||--|{ INVOICE_ITEM : contains
  INVOICE { uuid id PK
            uuid tenant_id FK
            bigint amount_minor
            char currency
            text status }
```

## State machine
```mermaid
stateDiagram-v2
  [*] --> draft
  draft --> sent: send
  sent --> paid: payment verified
  sent --> void: cancel
  paid --> refunded: refund
  paid --> [*]
```

## Deployment (D2)
```d2
direction: right
cloud: AWS eu-west-1 {
  vpc: VPC {
    alb: ALB
    ecs: ECS Fargate {api; worker}
    rds: RDS PostgreSQL {shape: cylinder}
  }
}
users -> cloud.vpc.alb: HTTPS
cloud.vpc.alb -> cloud.vpc.ecs.api
cloud.vpc.ecs.api -> cloud.vpc.rds
```
