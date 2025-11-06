# ML Similarity Service - AWS Architecture Diagram

## Overview Diagram (Text-Based)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                           CLIENT APPLICATIONS                                │
│                    (Mobile Apps, Web Dashboards, APIs)                       │
└─────────────────────────────────────┬───────────────────────────────────────┘
                                      │
                                      │ HTTPS
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                              AWS ROUTE 53                                    │
│                         (DNS & Health Checks)                                │
└─────────────────────────────────────┬───────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                          AWS CLOUDFRONT (CDN)                                │
│                    - Edge Caching for Static Content                         │
│                    - DDoS Protection (Shield)                                │
│                    - SSL/TLS Termination                                     │
└─────────────────────────────────────┬───────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                           AWS WAF (Web Firewall)                             │
│                    - Rate Limiting: 1000 req/min/IP                          │
│                    - SQL Injection Prevention                                │
│                    - XSS Protection                                          │
└─────────────────────────────────────┬───────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                    APPLICATION LOAD BALANCER (ALB)                           │
│                    ┌──────────────────────────────────┐                      │
│                    │  Path-Based Routing:             │                      │
│                    │  - /find-similar → Service       │                      │
│                    │  - /health → Health Check        │                      │
│                    │  - /metrics → Metrics            │                      │
│                    │                                  │                      │
│                    │  Weighted Target Groups:         │                      │
│                    │  - v1-service: 70% traffic       │                      │
│                    │  - v2-service: 30% traffic       │                      │
│                    └──────────────────────────────────┘                      │
└──────────────────────────┬─────────────────┬──────────────────────────────┘
                           │                 │
                           ▼                 ▼
        ┌──────────────────────────────────────────────────────┐
        │        AMAZON ECS CLUSTER (Fargate)                  │
        │  ┌─────────────────────┐  ┌────────────────────────┐│
        │  │  v1 Service Tasks   │  │  v2 Service Tasks      ││
        │  │                     │  │                        ││
        │  │  ┌───────────────┐  │  │  ┌──────────────────┐ ││
        │  │  │ Task 1        │  │  │  │ Task 1           │ ││
        │  │  │ - FastAPI     │  │  │  │ - FastAPI        │ ││
        │  │  │ - v1 Model    │  │  │  │ - v2 Model       │ ││
        │  │  │ - 2vCPU/4GB   │  │  │  │ - 2vCPU/4GB      │ ││
        │  │  └───────────────┘  │  │  └──────────────────┘ ││
        │  │  ┌───────────────┐  │  │  ┌──────────────────┐ ││
        │  │  │ Task 2        │  │  │  │ Task 2           │ ││
        │  │  └───────────────┘  │  │  └──────────────────┘ ││
        │  │  ┌───────────────┐  │  │                       ││
        │  │  │ Task N        │  │  │  Auto-scaling:       ││
        │  │  │ (Auto-scaled) │  │  │  2-50 tasks          ││
        │  │  └───────────────┘  │  │                       ││
        │  └─────────────────────┘  └────────────────────────┘│
        └──────────────┬────────────────────┬──────────────────┘
                       │                    │
                       ▼                    ▼
        ┌──────────────────────────────────────────────────────┐
        │         DATA LAYER                                   │
        │  ┌────────────────────┐  ┌─────────────────────────┐│
        │  │ ElastiCache        │  │ Amazon S3               ││
        │  │ (Redis)            │  │                         ││
        │  │                    │  │ Buckets:                ││
        │  │ - Embeddings Cache │  │ - embeddings/           ││
        │  │ - Query Results    │  │   * v1.pkl, v2.pkl      ││
        │  │ - TTL: 1 hour      │  │ - models/               ││
        │  │ - 3-node cluster   │  │ - historical-data/      ││
        │  │                    │  │ - configs/              ││
        │  └────────────────────┘  └─────────────────────────┘│
        └──────────────────────────────────────────────────────┘
                       │
                       │
                       ▼
        ┌──────────────────────────────────────────────────────┐
        │           MONITORING & OBSERVABILITY                 │
        │  ┌────────────────────┐  ┌─────────────────────────┐│
        │  │ CloudWatch         │  │ AWS X-Ray               ││
        │  │                    │  │                         ││
        │  │ - Logs             │  │ - Distributed Tracing   ││
        │  │ - Metrics          │  │ - Performance Analysis  ││
        │  │ - Alarms           │  │ - Service Map           ││
        │  │ - Dashboards       │  │                         ││
        │  └────────────────────┘  └─────────────────────────┘│
        │                                                      │
        │  ┌────────────────────┐  ┌─────────────────────────┐│
        │  │ Kinesis Data       │  │ Amazon Athena           ││
        │  │ Streams            │  │                         ││
        │  │                    │  │ - Query S3 Data         ││
        │  │ - Real-time Events │  │ - Analytics & Reports   ││
        │  │ - A/B Test Metrics │  │ - Feature Drift         ││
        │  │ - User Behavior    │  │   Detection             ││
        │  └────────────────────┘  └─────────────────────────┘│
        └──────────────┬───────────────────────────────────────┘
                       │
                       ▼
        ┌──────────────────────────────────────────────────────┐
        │              ALERTING & NOTIFICATIONS                │
        │  ┌────────────────────┐  ┌─────────────────────────┐│
        │  │ Amazon SNS         │  │ AWS Lambda              ││
        │  │                    │  │                         ││
        │  │ Topics:            │  │ - Custom Alert Logic    ││
        │  │ - P0-Critical      │  │ - Slack Integration     ││
        │  │ - P1-High          │  │ - PagerDuty Integration ││
        │  │ - P2-Medium        │  │                         ││
        │  └────────────────────┘  └─────────────────────────┘│
        └──────────────────────────────────────────────────────┘

        ┌──────────────────────────────────────────────────────┐
        │           ML TRAINING & FEEDBACK LOOP                │
        │  ┌────────────────────┐  ┌─────────────────────────┐│
        │  │ SageMaker          │  │ Feedback Data           ││
        │  │                    │  │                         ││
        │  │ - Model Training   │◄─┤ - User Interactions    ││
        │  │ - Experimentation  │  │ - Campaign Performance  ││
        │  │ - Model Registry   │  │ - A/B Test Results      ││
        │  │ - Pipelines        │  │                         ││
        │  │                    │  │ (From Kinesis → S3)     ││
        │  └────────────────────┘  └─────────────────────────┘│
        │           │                                          │
        │           ▼                                          │
        │  ┌────────────────────┐                             │
        │  │ New Model Version  │                             │
        │  │ (v3, v4, ...)      │─────┐                       │
        │  └────────────────────┘     │                       │
        └─────────────────────────────┼───────────────────────┘
                                      │
                                      │ Deploy
                                      ▼
        ┌──────────────────────────────────────────────────────┐
        │           CI/CD PIPELINE                             │
        │  ┌────────────────────┐  ┌─────────────────────────┐│
        │  │ GitHub             │  │ GitHub Actions          ││
        │  │                    │  │                         ││
        │  │ - Source Code      │─►│ - Build                 ││
        │  │ - Configuration    │  │ - Test                  ││
        │  │ - Dockerfile       │  │ - Security Scan         ││
        │  │                    │  │ - Deploy to ECR         ││
        │  └────────────────────┘  │ - Update ECS            ││
        │                           └─────────────────────────┘│
        │  ┌────────────────────┐  ┌─────────────────────────┐│
        │  │ Amazon ECR         │  │ AWS CodeDeploy          ││
        │  │                    │  │                         ││
        │  │ - Docker Images    │  │ - Blue/Green Deploy     ││
        │  │ - Vulnerability    │  │ - Canary Deploy         ││
        │  │   Scanning         │  │ - Automatic Rollback    ││
        │  └────────────────────┘  └─────────────────────────┘│
        └──────────────────────────────────────────────────────┘

        ┌──────────────────────────────────────────────────────┐
        │           SECURITY & COMPLIANCE                      │
        │  ┌────────────────────┐  ┌─────────────────────────┐│
        │  │ AWS IAM            │  │ AWS Secrets Manager     ││
        │  │                    │  │                         ││
        │  │ - Role-based Access│  │ - API Keys              ││
        │  │ - Least Privilege  │  │ - Credentials           ││
        │  │ - MFA Enforcement  │  │ - Auto Rotation         ││
        │  └────────────────────┘  └─────────────────────────┘│
        │                                                      │
        │  ┌────────────────────┐  ┌─────────────────────────┐│
        │  │ AWS CloudTrail     │  │ AWS KMS                 ││
        │  │                    │  │                         ││
        │  │ - API Audit Logs   │  │ - Encryption Keys       ││
        │  │ - Compliance       │  │ - Data Encryption       ││
        │  └────────────────────┘  └─────────────────────────┘│
        └──────────────────────────────────────────────────────┘
```

## Data Flow Diagram

```
┌─────────────────────────────────────────────────────────────────────┐
│                     REQUEST FLOW                                    │
└─────────────────────────────────────────────────────────────────────┘

1. CLIENT REQUEST
   └─► POST /find-similar {"app_id": "APP_10123", "top_k": 10}
       │
       ▼
2. DNS RESOLUTION (Route 53)
   └─► Resolve api.mobupps.com → CloudFront
       │
       ▼
3. EDGE CACHING (CloudFront)
   └─► Check cache → MISS → Forward to ALB
       │
       ▼
4. WEB FIREWALL (WAF)
   └─► Rate limit check → SQL injection check → ALLOW
       │
       ▼
5. LOAD BALANCING (ALB)
   └─► A/B Test: 70% v1, 30% v2 → Route to v1 Target Group
       │
       ▼
6. CONTAINER EXECUTION (ECS Fargate)
   ├─► A/B Testing Controller: Select variant = "v1"
   │   │
   │   ▼
   ├─► Check ElastiCache for embeddings
   │   ├─► HIT: Use cached embeddings (5ms)
   │   └─► MISS: Load from S3 (50ms) → Cache it
   │   │
   │   ▼
   ├─► Similarity Service: Compute cosine similarity
   │   └─► numpy dot product on normalized vectors
   │   │
   │   ▼
   ├─► Get top-10 similar apps
   │   │
   │   ▼
   └─► Record metrics: latency=47ms, version=v1, success=true
       │
       ▼
7. RESPONSE
   └─► Return JSON with similar apps + metadata
       │
       ▼
8. MONITORING
   ├─► CloudWatch: Log request + metrics
   ├─► Kinesis: Stream event for analytics
   └─► X-Ray: Record trace
```

## Feedback Loop Diagram

```
┌─────────────────────────────────────────────────────────────────────┐
│                     FEEDBACK & IMPROVEMENT LOOP                     │
└─────────────────────────────────────────────────────────────────────┘

   ┌──────────────────────────────────────────────────────────┐
   │                     USER INTERACTIONS                     │
   │  - Similar app recommendations used                       │
   │  - Campaign performance data                              │
   │  - Click-through rates                                    │
   │  - Conversion rates                                       │
   └────────────────────────┬─────────────────────────────────┘
                            │
                            ▼
   ┌──────────────────────────────────────────────────────────┐
   │              KINESIS DATA STREAMS                        │
   │  - Real-time event ingestion                             │
   │  - Partitioned by app_id                                 │
   └────────────────────────┬─────────────────────────────────┘
                            │
                            ├────────────────┐
                            ▼                ▼
   ┌─────────────────────────────┐  ┌──────────────────────┐
   │  S3 (Data Lake)             │  │  Lambda              │
   │  - Raw events               │  │  - Real-time alerts  │
   │  - Partitioned by date      │  │  - Anomaly detection │
   └─────────────┬───────────────┘  └──────────────────────┘
                 │
                 ▼
   ┌─────────────────────────────────────────────────────────┐
   │              ATHENA ANALYTICS                           │
   │  - Query: "Which model performs better?"                │
   │  - Query: "Feature drift detection"                     │
   │  - Query: "User segment analysis"                       │
   └─────────────┬───────────────────────────────────────────┘
                 │
                 ▼
   ┌─────────────────────────────────────────────────────────┐
   │           SAGEMAKER TRAINING PIPELINE                   │
   │  ┌───────────────────────────────────────────────────┐  │
   │  │ 1. Data Preprocessing                             │  │
   │  │    - Feature engineering                          │  │
   │  │    - Data validation                              │  │
   │  └───────────────────┬───────────────────────────────┘  │
   │                      ▼                                   │
   │  ┌───────────────────────────────────────────────────┐  │
   │  │ 2. Model Training                                 │  │
   │  │    - Train new embedding model                    │  │
   │  │    - Hyperparameter tuning                        │  │
   │  └───────────────────┬───────────────────────────────┘  │
   │                      ▼                                   │
   │  ┌───────────────────────────────────────────────────┐  │
   │  │ 3. Model Evaluation                               │  │
   │  │    - Offline metrics                              │  │
   │  │    - A/B test readiness                           │  │
   │  └───────────────────┬───────────────────────────────┘  │
   │                      ▼                                   │
   │  ┌───────────────────────────────────────────────────┐  │
   │  │ 4. Model Registry                                 │  │
   │  │    - Version: v3                                  │  │
   │  │    - Metadata: accuracy, performance              │  │
   │  └───────────────────┬───────────────────────────────┘  │
   └────────────────────────┼─────────────────────────────────┘
                            ▼
   ┌─────────────────────────────────────────────────────────┐
   │              CI/CD DEPLOYMENT                           │
   │  - Build Docker image with v3 model                     │
   │  - Deploy to staging                                    │
   │  - Run integration tests                                │
   │  - Deploy to production (canary: 1% traffic)            │
   └─────────────────────────┬───────────────────────────────┘
                             │
                             ▼
   ┌─────────────────────────────────────────────────────────┐
   │              A/B TEST: v2 vs v3                         │
   │  - Initial split: 70% v2, 30% v3                        │
   │  - Monitor for 7 days                                   │
   │  - If v3 wins: Gradually shift to 100%                  │
   └─────────────────────────────────────────────────────────┘
```

## Multi-Region Architecture (High Availability)

```
┌─────────────────────────────────────────────────────────────────────┐
│                     MULTI-REGION SETUP                              │
└─────────────────────────────────────────────────────────────────────┘

                            ROUTE 53
                    (Latency-based Routing)
                              │
                ┌─────────────┴─────────────┐
                ▼                           ▼
     ┌───────────────────────┐   ┌───────────────────────┐
     │   US-EAST-1 (Primary) │   │  EU-WEST-1 (Secondary)│
     │                       │   │                       │
     │  ┌─────────────────┐  │   │  ┌─────────────────┐ │
     │  │ CloudFront      │  │   │  │ CloudFront      │ │
     │  └────────┬────────┘  │   │  └────────┬────────┘ │
     │           │           │   │           │          │
     │  ┌────────▼────────┐  │   │  ┌────────▼────────┐ │
     │  │ ALB             │  │   │  │ ALB             │ │
     │  └────────┬────────┘  │   │  └────────┬────────┘ │
     │           │           │   │           │          │
     │  ┌────────▼────────┐  │   │  ┌────────▼────────┐ │
     │  │ ECS Fargate     │  │   │  │ ECS Fargate     │ │
     │  │ (10 tasks)      │  │   │  │ (10 tasks)      │ │
     │  └────────┬────────┘  │   │  └────────┬────────┘ │
     │           │           │   │           │          │
     │  ┌────────▼────────┐  │   │  ┌────────▼────────┐ │
     │  │ ElastiCache     │  │   │  │ ElastiCache     │ │
     │  │ (Cluster)       │  │   │  │ (Cluster)       │ │
     │  └─────────────────┘  │   │  └─────────────────┘ │
     └───────────┬───────────┘   └───────────┬──────────┘
                 │                           │
                 └───────────┬───────────────┘
                             ▼
                 ┌───────────────────────┐
                 │   S3 (Global)         │
                 │   - Cross-region      │
                 │     replication       │
                 │   - Embeddings        │
                 └───────────────────────┘
```

## Notes for Diagram Creation

When creating the visual diagram using draw.io/lucidchart, use these guidelines:

1. **Colors**:
   - Blue: User-facing (CloudFront, ALB)
   - Green: Compute (ECS, Lambda)
   - Orange: Storage (S3, ElastiCache)
   - Purple: Monitoring (CloudWatch, X-Ray)
   - Red: Security (WAF, IAM)

2. **Icons**: Use official AWS architecture icons from:
   https://aws.amazon.com/architecture/icons/

3. **Arrows**:
   - Solid arrows: Synchronous calls
   - Dashed arrows: Asynchronous events
   - Thick arrows: High-volume data flow

4. **Grouping**: Use boxes to group related services:
   - Compute Layer
   - Data Layer
   - Monitoring Layer
   - Security Layer

5. **Annotations**: Add latency/throughput numbers on arrows:
   - "< 50ms" for cache hits
   - "< 200ms" for full query
   - "1000 req/sec" for throughput

---

**To create the visual diagram:**
1. Go to https://app.diagrams.net/
2. Import this markdown or recreate using the text layout
3. Use AWS official icons
4. Export as PNG/PDF for submission
