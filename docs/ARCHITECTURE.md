# Architecture Documentation

## System Overview

The AWS Distributed Load Testing Platform is built on a serverless-first architecture with on-demand compute resources for cost efficiency and scalability.

## Core Components

### 1. Control Plane

#### Lambda Orchestrator (`test_orchestrator.py`)
- **Purpose**: Central coordination of load tests across regions
- **Triggers**: API invocation via CLI or direct Lambda invoke
- **Responsibilities**:
  - Parse test configuration
  - Calculate regional instance distribution
  - Invoke regional instance managers
  - Coordinate test lifecycle (start, monitor, stop)
  - Enable/disable metrics aggregation

**Key Functions:**
- `start_test()`: Initiates multi-region load test
- `stop_test()`: Gracefully terminates test
- `get_test_status()`: Retrieves current test state

#### Instance Manager (`instance_manager.py`)
- **Purpose**: Manages EC2 instance lifecycle within a region
- **Deployment**: One per region
- **Responsibilities**:
  - Control Auto Scaling Group desired capacity
  - Monitor instance health
  - Tag instances with test metadata
  - Report instance status

**Key Functions:**
- `start_instances()`: Scale up ASG
- `stop_instances()`: Scale down to zero
- `get_status()`: Get current instance count and state

#### Metrics Aggregator (`metrics_aggregator.py`)
- **Purpose**: Collect and aggregate metrics across regions
- **Schedule**: Runs every 5 minutes during active tests
- **Responsibilities**:
  - Query CloudWatch metrics from all regions
  - Aggregate into unified view
  - Publish aggregated metrics
  - Save to S3 for historical analysis

**Key Functions:**
- `collect_regional_metrics()`: Gather from all regions
- `aggregate_metrics()`: Combine into unified dataset
- `publish_aggregated_metrics()`: Send to CloudWatch
- `save_metrics_to_s3()`: Archive results

#### Cost Tracker (`cost_tracker.py`)
- **Purpose**: Monitor and optimize infrastructure costs
- **Schedule**: Runs daily
- **Responsibilities**:
  - Track instance runtime and costs
  - Generate cost reports
  - Provide optimization recommendations
  - Publish cost metrics

### 2. Data Plane

#### Load Generator (`load_generator.py`)
- **Deployment**: Runs on EC2 instances
- **Purpose**: Generate protocol-specific load
- **Lifecycle**:
  1. Launch via Auto Scaling Group
  2. Download configuration from S3
  3. Create protocol clients
  4. Ramp up connections
  5. Generate load
  6. Publish metrics
  7. Terminate after test

**Architecture:**
```
LoadGenerator
├── Configuration Loader
├── Client Factory
│   ├── HTTP Client
│   ├── WebSocket Client
│   ├── TCP Client
│   └── UDP Client
├── Metrics Collector
├── Metrics Publisher
└── Lifecycle Manager
```

#### Protocol Handlers

**HTTP Client (`http_client.py`):**
- Uses `requests` library with session pooling
- Supports GET, POST, PUT, DELETE, custom methods
- Connection reuse for performance
- Request/response tracking

**WebSocket Client (`websocket_client.py`):**
- Persistent bidirectional connections
- Auto-reconnect on failure
- Message tracking with sequence numbers
- Latency measurement

**TCP Client (`tcp_client.py`):**
- Raw socket connections
- Custom payload support
- Packet send/receive tracking
- Connection state management

**UDP Client (`udp_client.py`):**
- Connectionless datagram protocol
- Sequence number tracking for packet loss
- Separate send/receive threads
- Timeout handling

### 3. Storage Layer

#### S3 Buckets

**Configuration Bucket:**
- Purpose: Store test configurations
- Structure:
  ```
  tests/{test_id}/config.json
  scenarios/*.yaml
  active_test_config.yaml
  ```

**Results Bucket:**
- Purpose: Store test results and metrics
- Structure:
  ```
  results/{test_id}/metrics/*.json
  results/{test_id}/final_metrics.json
  cost-reports/{date}/report.json
  cost-reports/latest.json
  ```

**Logs Bucket:**
- Purpose: Store application logs
- Structure:
  ```
  logs/{region}/{instance_id}/{timestamp}.log
  ```

**Lambda Deployment Bucket:**
- Purpose: Store Lambda function packages
- Structure:
  ```
  lambda/test_orchestrator.zip  
  lambda/instance_manager.zip
  lambda/metrics_aggregator.zip
  lambda/cost_tracker.zip
  ```

**Scripts Bucket:**
- Purpose: Store load generator scripts for EC2
- Structure:
  ```
  load_generators/load_generator.py
  load_generators/protocols/*.py
  load_generators/metrics_publisher.py
  load_generators/requirements.txt
  ```

### 4. Monitoring & Observability

#### CloudWatch Metrics

**Custom Namespace:** `LoadTesting`

**Metrics Published:**
- `ActiveConnections`: Current active connections (per region)
- `RequestsPerSecond`: Request rate (per region)
- `ResponseTime`: Response latency with percentiles
- `ErrorRate`: Percentage of failed requests
- `PacketLoss`: Percentage of lost packets
- `Throughput`: Data throughput in MB/s
- `ConnectionRate`: Percentage of successful connections

**Aggregated Namespace:** `LoadTesting/Aggregated`
- `TotalConnections`: Sum across all regions
- `TotalRequestsPerSecond`: Aggregate RPS
- `AverageResponseTime`: Weighted average
- `MaxResponseTime`: Maximum across regions
- `TotalThroughput`: Aggregate throughput

#### CloudWatch Alarms

Automatically created alarms:
1. **High Error Rate**: Triggers when error rate > 5%
2. **High Response Time**: Triggers when p95 > 2000ms
3. **High Packet Loss**: Triggers when packet loss > 1%
4. **Low Connections**: Triggers when connections drop unexpectedly

All alarms publish to SNS topic for email/SMS notifications.

### 5. Networking Architecture

#### Per-Region VPC Setup

Each region has:
- **VPC**: /16 CIDR block
- **Public Subnets**: 2 subnets in different AZs
- **Internet Gateway**: For outbound traffic
- **Route Tables**: Routes to IGW
- **Security Groups**:
  - Load generator SG: Allows outbound to internet
  - SSH SG: Optional for debugging

#### Network Flow

```
Load Generator Instance
    └─> VPC Subnet
        └─> Internet Gateway
            └─> Target Server
            
Load Generator Instance
    └─> VPC Endpoint (S3)
        └─> S3 Buckets (no internet)
        
Load Generator Instance
    └─> VPC Endpoint (CloudWatch)
        └─> CloudWatch (no internet)
```

**Cost Optimization:** VPC endpoints reduce data transfer costs.

## Data Flow

### Test Start Flow

```mermaid
sequenceDiagram
    participant CLI
    participant Orchestrator
    participant S3
    participant InstanceMgr
    participant ASG
    participant EC2

    CLI->>S3: Upload test config
    CLI->>Orchestrator: Invoke (start test)
    Orchestrator->>S3: Save test metadata
    Orchestrator->>InstanceMgr: Start instances (us-east-1)
    Orchestrator->>InstanceMgr: Start instances (eu-west-1)
    Orchestrator->>InstanceMgr: Start instances (ap-south-1)
    InstanceMgr->>ASG: Set desired capacity
    ASG->>EC2: Launch instances
    EC2->>S3: Download config & scripts
    EC2->>EC2: Start load generation
    EC2->>CloudWatch: Publish metrics
```

### Metrics Flow

```mermaid
sequenceDiagram
    participant EC2
    participant CW
    participant Aggregator
    participant S3

    loop Every 10 seconds
        EC2->>CW: Publish regional metrics
    end

    loop Every 5 minutes
        Aggregator->>CW: Query metrics (all regions)
        Aggregator->>Aggregator: Aggregate
        Aggregator->>CW: Publish aggregated metrics
        Aggregator->>S3: Save metrics snapshot
    end
```

## Scaling Architecture

### Horizontal Scaling

- **Per-Region**: 0-20 instances (configurable)
- **Connection Distribution**: ~500 connections per t3.medium instance
- **Total Capacity**: 60 instances × 500 = 30,000 connections

### Vertical Scaling

Instance type options:
- **t3.small**: ~250 connections
- **t3.medium**: ~500 connections (default)
- **t3.large**: ~1,000 connections
- **c5.large**: ~1,500 connections (CPU-optimized)

### Auto Scaling Policies

1. **Manual Scaling**: Controlled by test orchestrator
2. **Emergency CPU Scaling**: If CPU > 80%, scale up
3. **Cooldown Periods**: Prevent thrashing

## Security Architecture

### IAM Roles

**Lambda Orchestrator Role:**
- EC2: describe, run, terminate instances
- AutoScaling: describe, update ASG
- S3: read/write to all buckets
- CloudWatch: put metrics, get statistics
- SNS: publish to alert topics
- Lambda: invoke other functions

**EC2 Load Generator Role:**
- S3: read config bucket, write results/logs buckets
- CloudWatch: put metrics, put log events
- EC2: describe tags (self-discovery)

**Least Privilege**: Each role has minimum required permissions.

### Network Security

- **No Inbound Rules**: Load generators don't accept connections
- **Outbound Only**: Can initiate connections to test targets
- **VPC Endpoints**: Private S3/CloudWatch access
- **Optional SSH**: Separate security group, restrictable by IP

### Data Security

- **Encryption at Rest**: S3 server-side encryption (AES-256)
- **Encryption in Transit**: HTTPS for AWS API calls
- **IAM Instance Profiles**: No hardcoded credentials
- **Secret Management**: Use AWS Secrets Manager for sensitive configs

## Failure Handling

### Instance Failures

- **Health Checks**: EC2 and ELB health checks
- **Auto Replacement**: ASG replaces unhealthy instances
- **Graceful Degradation**: Test continues with remaining instances

### Lambda Failures

- **Automatic Retries**: Lambda retries failed invocations
- **Dead Letter Queues**: Can be configured for persistent failures
- **Timeouts**: Conservative timeouts to prevent hanging

### Region Failures

- **Independent Regions**: Failure in one doesn't affect others
- **Partial Results**: Can analyze data from healthy regions
- **Manual Intervention**: CLI allows stopping individual regions

## Performance Optimization

### Load Generator Optimizations

1. **Connection Pooling**: HTTP sessions reuse connections
2. **Async I/O**: WebSocket/TCP/UDP use non-blocking I/O
3. **Batched Metrics**: CloudWatch metrics sent in batches
4. **Efficient Threading**: Minimized thread overhead

### AWS Service Optimizations

1. **VPC Endpoints**: Reduce NAT Gateway costs
2. **CloudWatch Batching**: 20 metrics per API call
3. **S3 Multipart**: Large files uploaded in parts
4. **Lambda Reserved Concurrency**: Prevent throttling

## Disaster Recovery

### Backup Strategy

- **S3 Versioning**: Enabled on all buckets
- **Cross-Region Replication**: Optional for critical data
- **CloudFormation Templates**: Infrastructure as Code
- **Git Repository**: Source code versioned

### Recovery Procedures

1. **Configuration Loss**: Restore from S3 versions
2. **Stack Deletion**: Redeploy from CloudFormation
3. **Data Loss**: S3 lifecycle policies move to Glacier
4. **Region Outage**: Deploy to alternate regions

## Monitoring & Alerting

### Key Performance Indicators

1. **Test Success Rate**: % of tests completing successfully
2. **Average Response Time**: Across all load tests
3. **Error Budget**: Acceptable error rate threshold
4. **Cost per Test**: Tracking cost efficiency

### Alert Escalation

1. **Level 1**: CloudWatch Alarm → SNS → Email
2. **Level 2**: High error rates → PagerDuty (if configured)
3. **Level 3**: Cost overruns → Budget alerts

## Future Architecture Enhancements

1. **Spot Instances**: Further cost reduction
2. **Fargate**: Serverless containers for generators
3. **Global Accelerator**: Optimized network paths
4. **DynamoDB**: Real-time result streaming
5. **API Gateway**: REST API for platform control
