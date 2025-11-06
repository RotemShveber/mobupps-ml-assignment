# Technical Design Document: ML Similarity Service on AWS

## 1. Executive Summary

This document outlines the complete production architecture for deploying the MobUpps ML Similarity Service on AWS. The system handles app similarity searches using embeddings, implements A/B testing for model comparison, and scales from 100 to 1M+ requests per day while maintaining <200ms latency.

## 2. System Architecture Overview

### 2.1 High-Level Architecture

```
[Client Applications]
         ↓
[Route 53 DNS]
         ↓
[CloudFront CDN]
         ↓
[ALB - Application Load Balancer]
         ↓
[ECS Fargate Containers] ← [ECR: Docker Images]
    ↓          ↓
[ElastiCache]  [S3: Embeddings & Models]
         ↓
[CloudWatch Metrics & Logs]
         ↓
[SNS Alerts] → [On-Call Team]
         ↓
[SageMaker] → [Model Retraining Pipeline]
         ↓
[Kinesis Data Streams] → [Data Analytics]
```

### 2.2 Data Flow

1. **Request Ingestion**: Client → CloudFront → ALB → ECS
2. **A/B Testing**: Route to v1 or v2 model container
3. **Similarity Search**: Load embeddings from cache/S3, compute cosine similarity
4. **Response**: Return similar apps + metadata
5. **Metrics**: Log to CloudWatch, stream to Kinesis
6. **Feedback Loop**: Analyze performance → trigger retraining if needed

## 3. AWS Services Selection & Justification

### 3.1 Compute Layer

**Amazon ECS with Fargate**
- **Why**: Serverless container orchestration, no EC2 management
- **Benefits**: Auto-scaling, pay-per-use, seamless deployments
- **Configuration**:
  - vCPU: 2 cores
  - Memory: 4GB
  - Auto-scaling: 2-50 tasks based on CPU/request metrics
- **Alternative considered**: EKS (too complex for initial scale), Lambda (cold starts, 15min timeout)

### 3.2 Load Balancing & CDN

**Application Load Balancer (ALB)**
- **Why**: Layer 7 routing, health checks, SSL termination
- **Benefits**: Path-based routing for A/B testing, WebSocket support
- **Configuration**:
  - Target groups: v1-service, v2-service
  - Health check: /health endpoint every 30s
  - Sticky sessions: Cookie-based for consistent A/B assignment

**CloudFront**
- **Why**: Global edge caching, DDoS protection
- **Benefits**: Reduce latency for static content, API responses
- **Configuration**:
  - Cache: Health checks, metrics endpoints (TTL: 60s)
  - No cache: Similarity queries (dynamic content)

### 3.3 Storage

**Amazon S3**
- **Purpose**: Store embeddings, models, historical data
- **Benefits**: Durability (99.999999999%), versioning, lifecycle policies
- **Structure**:
  ```
  s3://mobupps-ml-prod/
    ├── embeddings/
    │   ├── v1/mock_embeddings_v1.pkl
    │   ├── v2/mock_embeddings_v2.pkl
    │   └── v3/mock_embeddings_v3.pkl (future)
    ├── models/
    │   └── training-artifacts/
    ├── historical-data/
    │   ├── performance/
    │   └── feedback/
    └── configs/
        └── ab-test-config.yaml
  ```

**Amazon ElastiCache (Redis)**
- **Purpose**: Cache embeddings, frequent query results
- **Benefits**: Sub-millisecond latency, 10x faster than S3
- **Configuration**:
  - Node type: cache.r6g.large (13.07 GB memory)
  - Cluster: 3 nodes for HA
  - TTL: 1 hour for embeddings, 5 min for results

### 3.4 Container Registry

**Amazon ECR**
- **Purpose**: Store Docker images
- **Benefits**: Integrated with ECS, vulnerability scanning
- **Lifecycle**: Keep last 10 images, delete old versions

### 3.5 Monitoring & Logging

**CloudWatch**
- **Logs**: Application logs, access logs, error logs
- **Metrics**: Custom metrics for A/B testing, latency, error rate
- **Alarms**:
  - Latency > 200ms (p95)
  - Error rate > 5%
  - Success rate < 95%
  - Unhealthy target count > 0

**AWS X-Ray**
- **Purpose**: Distributed tracing, performance analysis
- **Benefits**: Identify bottlenecks, trace requests across services

**Amazon SNS**
- **Purpose**: Alert notifications
- **Targets**: Email, Slack, PagerDuty

### 3.6 Data Analytics

**Amazon Kinesis Data Streams**
- **Purpose**: Real-time event streaming
- **Use cases**:
  - A/B test metrics
  - User behavior analytics
  - Model performance monitoring
- **Consumers**: Lambda, Kinesis Analytics, S3 (for archival)

**Amazon Athena**
- **Purpose**: Query historical data in S3
- **Use cases**:
  - Analyze campaign performance
  - Generate reports
  - Feature drift detection

### 3.7 Machine Learning

**Amazon SageMaker**
- **Purpose**: Model retraining, experimentation
- **Components**:
  - Training: Retrain embeddings on new data
  - Processing: Feature engineering
  - Model Registry: Version control for models
  - Pipelines: Automated retraining workflows

### 3.8 Security & Access Control

**AWS IAM**
- **Roles**: ECS task role, Lambda execution role
- **Policies**: Least privilege access
- **Service accounts**: Separate for prod/staging

**AWS Secrets Manager**
- **Purpose**: Store API keys, database credentials
- **Rotation**: Automatic secret rotation every 90 days

**AWS WAF**
- **Purpose**: Web application firewall
- **Rules**: Rate limiting, SQL injection protection, XSS prevention

**AWS Shield Standard**
- **Purpose**: DDoS protection (included free)

## 4. A/B Testing Strategy

### 4.1 Traffic Routing Mechanisms

**Method 1: ALB Weighted Target Groups (Recommended)**
- Configure ALB to route 70% to v1, 30% to v2
- Easy to adjust weights via AWS Console/CLI
- No code changes required
- Native AWS feature

**Method 2: Application-Level Routing**
- Implemented in code (as in current solution)
- More flexible (user-based sticky sessions)
- Allows custom logic
- Better for gradual rollouts

**Hybrid Approach** (Production):
- Use ALB for traffic split
- Application handles sticky sessions via user_id
- Best of both worlds

### 4.2 Experiment Configuration

**Configuration stored in**:
- Primary: Application config (src/config/config.yaml)
- Backup: S3 (centralized for multiple instances)
- Feature flags: AWS AppConfig for dynamic updates

**Example Configuration**:
```yaml
experiments:
  - name: "v1_vs_v2_embedding_model"
    variants:
      v1:
        weight: 0.7
        enabled: true
      v2:
        weight: 0.3
        enabled: true
    sticky_sessions: true
    min_sample_size: 10000
    decision_metric: "latency"
```

### 4.3 Metrics Collection

**Key Metrics**:
- **Primary**: Latency (p50, p95, p99)
- **Secondary**: Success rate, error rate
- **Business**: User satisfaction, downstream conversions

**Storage**:
- CloudWatch Metrics (short-term, real-time)
- Kinesis → S3 (long-term, analytics)
- Athena queries for winner analysis

### 4.4 Winner Selection Logic

**Statistical Significance**:
- Minimum sample size: 10,000 requests per variant
- Confidence level: 95%
- Use two-sample t-test for latency comparison
- Use chi-squared test for success rate

**Decision Criteria**:
```python
def select_winner(v1_metrics, v2_metrics):
    # Latency improvement threshold: 10%
    latency_improvement = (v1.p95 - v2.p95) / v1.p95

    # Success rate difference threshold: 2%
    success_rate_diff = abs(v1.success_rate - v2.success_rate)

    if latency_improvement > 0.10 and success_rate_diff < 0.02:
        return "v2"  # Significant improvement
    elif latency_improvement < -0.05:
        return "v1"  # v2 is worse
    else:
        return "inconclusive"  # Continue testing
```

**Automated Rollout**:
1. Start: 70/30 split
2. After 24h + 10K samples: Evaluate metrics
3. If winner clear: Gradually shift to 50/50 → 30/70 → 10/90
4. After 7 days: Full rollout or rollback

### 4.5 Guardrails

**Safety Mechanisms**:
- Automatic rollback if error rate > 10%
- Circuit breaker if latency > 500ms
- Manual override capability
- Canary deployments (1% → 10% → 50% → 100%)

## 5. CI/CD Pipeline

### 5.1 Pipeline Overview

```
[Developer] → [GitHub] → [GitHub Actions] → [Build & Test]
                              ↓
                         [Docker Build]
                              ↓
                      [Push to ECR]
                              ↓
                     [Deploy to Staging]
                              ↓
                    [Integration Tests]
                              ↓
                   [Manual Approval]
                              ↓
                 [Deploy to Production]
                              ↓
                  [Health Check & Smoke Tests]
                              ↓
            [Gradual Rollout via A/B Testing]
```

### 5.2 GitHub Actions Workflow

**Stages**:
1. **Lint & Format**: black, flake8, mypy
2. **Unit Tests**: pytest with coverage >90%
3. **Build Docker Image**: Multi-stage build
4. **Security Scan**: Trivy for vulnerabilities
5. **Push to ECR**: Tag with git SHA and version
6. **Deploy to Staging**: Update ECS task definition
7. **Integration Tests**: Run against staging
8. **Deploy to Prod**: Blue/green deployment
9. **Smoke Tests**: Verify production health

**Example workflow** (`.github/workflows/deploy.yml`):
```yaml
name: CI/CD Pipeline

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      - name: Set up Python
        uses: actions/setup-python@v4
        with:
          python-version: '3.10'
      - name: Install dependencies
        run: pip install -r requirements.txt
      - name: Run tests
        run: pytest tests/ --cov=src --cov-report=xml
      - name: Upload coverage
        uses: codecov/codecov-action@v3

  build:
    needs: test
    runs-on: ubuntu-latest
    steps:
      - name: Build Docker image
        run: docker build -f docker/Dockerfile -t mobupps-ml:${{ github.sha }} .
      - name: Scan for vulnerabilities
        uses: aquasecurity/trivy-action@master
      - name: Push to ECR
        uses: aws-actions/amazon-ecr-login@v1

  deploy-staging:
    needs: build
    runs-on: ubuntu-latest
    steps:
      - name: Deploy to ECS Staging
        run: |
          aws ecs update-service \
            --cluster mobupps-ml-staging \
            --service similarity-service \
            --force-new-deployment

  deploy-prod:
    needs: deploy-staging
    if: github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    environment: production
    steps:
      - name: Deploy to ECS Production
        run: |
          aws ecs update-service \
            --cluster mobupps-ml-prod \
            --service similarity-service \
            --force-new-deployment
```

### 5.3 Deployment Strategies

**Blue/Green Deployment**:
- Create new task definition with updated image
- Deploy to "green" environment
- Run smoke tests
- Switch ALB target group to green
- Keep blue for 1 hour (quick rollback)

**Canary Deployment**:
- Deploy to 1% of traffic
- Monitor for 15 minutes
- If healthy: 10% → 50% → 100%
- If issues: Automatic rollback

## 6. Monitoring & Alerting

### 6.1 Key Performance Indicators (KPIs)

**System Metrics**:
- Request latency (p50, p95, p99)
- Throughput (requests/second)
- Error rate (4xx, 5xx)
- Success rate
- CPU/memory utilization

**Business Metrics**:
- A/B test conversion rates
- Model accuracy (via feedback loop)
- User satisfaction scores

**Cost Metrics**:
- Cost per 1000 requests
- Monthly spend by service

### 6.2 CloudWatch Dashboards

**Real-time Dashboard**:
- Request count (last 5 minutes)
- Latency trends
- Error rate spikes
- Active containers
- A/B test traffic split

**Weekly Dashboard**:
- Week-over-week performance
- Cost trends
- Model performance comparison
- Capacity planning metrics

### 6.3 Alerting Strategy

**Alert Levels**:

**P0 (Critical - Page immediately)**:
- Service down (health check failing)
- Error rate > 20%
- Latency p95 > 1000ms

**P1 (High - Alert within 15min)**:
- Error rate > 10%
- Latency p95 > 500ms
- Success rate < 90%

**P2 (Medium - Alert within 1hr)**:
- Error rate > 5%
- Latency p95 > 300ms
- A/B test showing degradation

**P3 (Low - Daily digest)**:
- Cost increase > 20%
- Capacity approaching limits

**Alert Channels**:
- P0: PagerDuty → On-call engineer
- P1: Slack #ml-alerts + Email
- P2: Slack #ml-alerts
- P3: Email digest

### 6.4 Logging Strategy

**Log Levels**:
- ERROR: All failures, exceptions
- WARN: Retries, degraded performance
- INFO: Request/response, A/B test routing
- DEBUG: Detailed execution (staging only)

**Log Aggregation**:
- CloudWatch Logs for storage
- CloudWatch Insights for querying
- Export to S3 for long-term retention (90 days)

**Example Structured Log**:
```json
{
  "timestamp": "2025-11-06T12:00:00Z",
  "level": "INFO",
  "request_id": "req-123abc",
  "endpoint": "/find-similar",
  "method": "POST",
  "app_id": "APP_10123",
  "model_version": "v2",
  "latency_ms": 47.3,
  "status": 200,
  "user_id": "user-xyz",
  "ab_experiment": "v1_vs_v2_embedding"
}
```

## 7. Scaling Considerations

### 7.1 Current State (100 requests/day)

**Configuration**:
- ECS Tasks: 2 (for HA)
- ElastiCache: Single node
- ALB: Single AZ
- Cost: ~$150/month

### 7.2 Medium Scale (10,000 requests/day)

**Configuration**:
- ECS Tasks: 5-10 (auto-scaling)
- ElastiCache: 2-node cluster
- ALB: Multi-AZ
- Cost: ~$500/month

**Changes Needed**:
- Enable auto-scaling based on CPU > 70%
- Add CloudFront for caching
- Implement request batching

### 7.3 High Scale (1M requests/day)

**Configuration**:
- ECS Tasks: 50-100 (auto-scaling)
- ElastiCache: 3-node cluster with replicas
- Vector Database: Pinecone/Milvus for fast similarity search
- Multi-region: Deploy to 2+ regions
- Cost: ~$5,000/month

**Optimizations Required**:
1. **Vector Database**: Replace in-memory numpy with Pinecone
   - Index 10M+ vectors
   - <10ms query latency
   - Automatic scaling

2. **Batch Processing**:
   - Kinesis for async processing
   - Lambda for bulk queries

3. **Caching Strategy**:
   - Cache hot apps (80/20 rule)
   - Cache popular queries
   - TTL: 5 minutes

4. **Model Optimization**:
   - Quantize embeddings (float32 → int8)
   - Reduce dimensionality (128 → 64)
   - Use approximate nearest neighbors (ANN)

### 7.4 Auto-Scaling Policies

**Target Tracking**:
```yaml
# CPU-based scaling
- TargetValue: 70%
  MetricName: CPUUtilization
  ScaleUpCooldown: 60s
  ScaleDownCooldown: 300s

# Request count scaling
- TargetValue: 1000 requests/minute/task
  MetricName: RequestCountPerTarget
  ScaleUpCooldown: 30s
  ScaleDownCooldown: 180s
```

**Step Scaling** (for rapid spikes):
```yaml
# Scale up aggressively
- MetricInterval: [70, 80] → +2 tasks
- MetricInterval: [80, 90] → +5 tasks
- MetricInterval: [90, inf] → +10 tasks

# Scale down conservatively
- MetricInterval: [0, 30] → -1 task
- MetricInterval: [30, 50] → -0 tasks
```

## 8. Cost Optimization Strategies

### 8.1 Compute Costs

**Savings Plans**:
- ECS Fargate Compute Savings Plan: 20-50% discount
- Commit to $X/hour for 1-3 years

**Right-Sizing**:
- Monitor actual CPU/memory usage
- Reduce from 2vCPU/4GB to 1vCPU/2GB if underutilized
- Savings: 50% compute cost

**Spot Instances** (for batch processing):
- Use Fargate Spot for non-critical workloads
- 70% discount compared to on-demand

### 8.2 Storage Costs

**S3 Lifecycle Policies**:
- Transition to S3 IA after 30 days
- Transition to Glacier after 90 days
- Delete logs after 1 year

**ElastiCache Optimization**:
- Use reserved nodes (30-50% savings)
- Right-size based on cache hit rate

### 8.3 Data Transfer Costs

**CloudFront**:
- Cache static content at edge
- Reduce data transfer from origin
- Savings: $0.085/GB vs $0.09/GB

**VPC Endpoints**:
- Use for S3/ECR access (no data transfer charges)
- Savings: $0.01/GB

### 8.4 Monitoring Costs

**CloudWatch Optimization**:
- Use metric filters to reduce log ingestion
- Aggregate logs before sending
- Use CloudWatch Logs Insights efficiently

**Estimated Monthly Costs**:
```
ECS Fargate (10 tasks, 24/7):         $600
ElastiCache (cache.r6g.large):        $250
ALB:                                   $25
S3 (100GB embeddings):                 $3
CloudWatch Logs (10GB/day):            $15
Kinesis (1 shard):                     $15
Total:                                 $908/month

With optimizations:
- Fargate Savings Plan (30%):         -$180
- Reserved ElastiCache (40%):         -$100
- S3 Lifecycle:                        -$1
Optimized Total:                       $627/month
```

## 9. Security Best Practices

### 9.1 Network Security

- **VPC**: Isolate services in private subnets
- **Security Groups**: Least privilege (only allow necessary ports)
- **NACLs**: Network-level firewall
- **WAF**: Protect against OWASP Top 10

### 9.2 Data Security

- **Encryption at rest**: S3 (KMS), EBS volumes
- **Encryption in transit**: TLS 1.3 for all communication
- **Secrets**: AWS Secrets Manager with rotation

### 9.3 Access Control

- **IAM Roles**: Task-specific roles (no access keys)
- **MFA**: Required for production access
- **Audit Logging**: CloudTrail for all API calls

## 10. Disaster Recovery

### 10.1 Backup Strategy

- **S3**: Cross-region replication for embeddings
- **ElastiCache**: Daily snapshots
- **ECR**: Immutable image tags

### 10.2 Recovery Objectives

- **RTO (Recovery Time Objective)**: 15 minutes
- **RPO (Recovery Point Objective)**: 1 hour

### 10.3 Failover Process

1. Detect failure (CloudWatch alarm)
2. Switch ALB to backup region
3. Restore service from latest snapshot
4. Verify health checks
5. Resume traffic

## 11. Conclusion

This architecture provides a production-ready, scalable, and cost-effective solution for the MobUpps ML Similarity Service. It leverages AWS best practices, implements robust A/B testing, and scales seamlessly from 100 to 1M+ requests per day while maintaining <200ms latency.

Key strengths:
- Serverless and fully managed services (minimal ops)
- Built-in HA and disaster recovery
- Comprehensive monitoring and alerting
- Cost-optimized with scaling strategies
- Secure by design with defense in depth

---

**Document Version**: 1.0
**Last Updated**: 2025-11-06
**Author**: ML Engineering Team
