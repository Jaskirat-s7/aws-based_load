# Deployment Guide

## Prerequisites Checklist

- [ ] AWS Account with admin access
- [ ] AWS CLI installed and configured
- [ ] Python 3.8+ installed
- [ ] Git installed
- [ ] IAM user with required permissions
- [ ] At least $10 budget for initial testing

## Step-by-Step Deployment

### Step 1: Clone Repository

```bash
git clone <repository-url>
cd aws_system
```

### Step 2: Setup Python Environment

```bash
# Create virtual environment (recommended)
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

### Step 3: Configure AWS Credentials

```bash
# Configure AWS CLI
aws configure

# Enter:
# AWS Access Key ID: YOUR_ACCESS_KEY
# AWS Secret Access Key: YOUR_SECRET_KEY
# Default region: us-east-1
# Default output format: json

# Verify configuration
aws sts get-caller-identity
```

### Step 4: Setup AWS Environment

```bash
# Run setup script to create S3 buckets and upload scripts
python deployment/setup_aws.py
```

This script will:
- Create required S3 buckets
- Upload load generator scripts
- Validate AWS credentials

### Step 5: Deploy CloudFormation Stacks

```bash
# Deploy to all regions
python deployment/deploy.py --stack-name loadtest-platform --all-regions
```

**What happens:**
1. Creates CloudFormation template bucket
2. Uploads all templates to S3
3. Deploys master stack (IAM, S3, Lambda, Monitoring)
4. Deploys regional stacks (VPC, ASG) in each region
5. Validates deployment

**Expected duration:** 15-20 minutes

### Step 6: Upload Test Configurations

```bash
# Upload a test scenario
python deployment/config_manager.py upload \
    --file configs/test_scenarios/basic_http.yaml \
    --name basic_http
```

### Step 7: Verify Deployment

```bash
# Check CloudFormation stacks
aws cloudformation describe-stacks \
    --stack-name loadtest-platform \
    --query 'Stacks[0].StackStatus'

# Should return: CREATE_COMPLETE or UPDATE_COMPLETE
```

### Step 8: Run Test Test

```bash
# Run a small test to verify everything works
python cli.py run-test \
    --scenario configs/test_scenarios/basic_http.yaml \
    --connections 100 \
    --duration 300
```

## Regional Deployment

### Deploy Single Region

To deploy only specific region:

```bash
python deployment/deploy.py --region us-east-1
```

### Multi-Region Deployment Order

Recommended deployment order:
1. **us-east-1** (primary): Deploy first, contains global resources
2. **eu-west-1**: Deploy second
3. **ap-south-1**: Deploy last

### Region-Specific Considerations

**us-east-1 (N. Virginia):**
- Lowest cost
- Highest quota limits
- Deploy global resources here

**eu-west-1 (Ireland):**
- GDPR compliance option
- Slightly higher costs
- Good European coverage

**ap-south-1 (Mumbai):**
- Asian Pacific coverage
- Moderate costs
- Higher latency to US/EU

## Advanced Deployment Options

### Custom Stack Name

```bash
python deployment/deploy.py \
    --stack-name my-custom-loadtest \
    --all-regions
```

### Custom Configuration

```bash
python deployment/deploy.py \
    --stack-name loadtest-platform \
    --config configs/my_custom_config.yaml \
    --all-regions
```

### Notification Email

Edit `configs/default_config.yaml`:

```yaml
monitoring:
  notification_email: "your-email@example.com"
```

Then deploy:

```bash
python deployment/deploy.py --all-regions
```

## Deployment Validation

### Check Stack Status

```bash
# List all stacks
aws cloudformation list-stacks \
    --stack-status-filter CREATE_COMPLETE UPDATE_COMPLETE

# Get specific stack details
aws cloudformation describe-stacks \
    --stack-name loadtest-platform
```

### Verify Resources

**Lambda Functions:**
```bash
aws lambda list-functions \
    --query 'Functions[?contains(FunctionName, `loadtest-platform`)].FunctionName'
```

**S3 Buckets:**
```bash
aws s3 ls | grep loadtest-platform
```

**Auto Scaling Groups:**
```bash
aws autoscaling describe-auto-scaling-groups \
    --query 'AutoScalingGroups[?contains(AutoScalingGroupName, `loadtest-platform`)].AutoScalingGroupName'
```

### Test Lambda Functions

```bash
# Test orchestrator
aws lambda invoke \
    --function-name loadtest-platform-test-orchestrator \
    --payload '{"action":"status","test_id":"test"}' \
    response.json

cat response.json
```

## Troubleshooting Deployment

### Issue: Stack Creation Failed

**Check Events:**
```bash
aws cloudformation describe-stack-events \
    --stack-name loadtest-platform \
    --max-items 20
```

**Common Causes:**
- IAM permissions insufficient
- Resource quotas exceeded
- Template URL not accessible
- Bucket name conflicts

**Solution:**
```bash
# Delete failed stack
aws cloudformation delete-stack --stack-name loadtest-platform

# Wait for deletion
aws cloudformation wait stack-delete-complete \
    --stack-name loadtest-platform

# Retry deployment
python deployment/deploy.py --all-regions
```

### Issue: Lambda Upload Failed

**Cause:** Lambda deployment bucket not created

**Solution:**
```bash
# Run setup script again
python deployment/setup_aws.py

# Redeploy
python deployment/deploy.py --all-regions
```

### Issue: Timeout During Deployment

**Cause:** Large template or slow network

**Solution:**
- Wait for current operation to complete (can take up to 30 minutes)
- Don't cancel mid-deployment
- Check CloudFormation console for progress

### Issue: Region Not Available

**Cause:** AWS service not available in region

**Solution:**
```bash
# Check service availability
aws ec2 describe-regions --all-regions

# Deploy to available regions only
python deployment/deploy.py --region us-east-1
python deployment/deploy.py --region eu-west-1
```

## Updating Existing Deployment

### Update Stack

```bash
# Update with new configuration
python deployment/deploy.py \
    --stack-name loadtest-platform \
    --all-regions
```

CloudFormation will create a change set and apply updates.

### Update Lambda Functions

1. Modify Lambda function code
2. Package function:
   ```bash
   cd lambda
   zip -r test_orchestrator.zip test_orchestrator.py
   ```
3. Upload to S3:
   ```bash
   aws s3 cp test_orchestrator.zip \
       s3://loadtest-platform-lambda-deploy-{account}/lambda/
   ```
4. Update Lambda:
   ```bash
   aws lambda update-function-code \
       --function-name loadtest-platform-test-orchestrator \
       --s3-bucket loadtest-platform-lambda-deploy-{account} \
       --s3-key lambda/test_orchestrator.zip
   ```

### Update Load Generator Scripts

```bash
# Re-run setup script
python deployment/setup_aws.py
```

This uploads latest load generator scripts to S3.

## Rollback Procedures

### Rollback CloudFormation Stack

```bash
# Rollback to previous version
aws cloudformation rollback-stack \
    --stack-name loadtest-platform
```

### Complete Teardown

```bash
# Delete all stacks
aws cloudformation delete-stack --stack-name loadtest-platform
aws cloudformation delete-stack --stack-name loadtest-platform-us-east-1-asg
aws cloudformation delete-stack --stack-name loadtest-platform-us-east-1-network
# Repeat for each region

# Delete S3 buckets (WARNING: Data loss)
aws s3 rb s3://loadtest-platform-config-{account} --force
aws s3 rb s3://loadtest-platform-results-{account} --force
aws s3 rb s3://loadtest-platform-logs-{account} --force
```

## Post-Deployment Steps

### 1. Configure CloudWatch Dashboard

Access dashboard at:
```
https://console.aws.amazon.com/cloudwatch/home?region=us-east-1#dashboards:name=loadtest-platform-dashboard
```

### 2. Subscribe to Alerts

```bash
# Get SNS topic ARN
aws cloudformation describe-stacks \
    --stack-name loadtest-platform \
    --query 'Stacks[0].Outputs[?OutputKey==`AlertTopicArn`].OutputValue' \
    --output text

# Subscribe email
aws sns subscribe \
    --topic-arn <TOPIC_ARN> \
    --protocol email \
    --notification-endpoint your-email@example.com

# Confirm subscription via email
```

### 3. Install CLI Tool

```bash
# Install as command-line tool
pip install -e .

# Now you can use:
loadtest run-test --scenario configs/test_scenarios/basic_http.yaml
```

### 4. Create First Test

Follow the usage guide in README.md

## Best Practices

1. **Deploy during off-hours**: Reduce impact if issues occur
2. **Test in stages**: Deploy one region first, validate, then others
3. **Keep credentials secure**: Use IAM roles, not hardcoded keys
4. **Monitor costs**: Set up billing alerts
5. **Version control**: Commit configuration changes to Git
6. **Document customizations**: Keep notes on any changes made
7. **Regular updates**: Keep CloudFormation templates updated

## Next Steps

After successful deployment:

1. Review [Architecture Documentation](ARCHITECTURE.md)
2. Read [Configuration Guide](CONFIGURATION.md)
3. Check [Operations Guide](OPERATIONS.md)
4. Run sample tests from README.md

## Support

If you encounter issues:

1. Check CloudFormation events in AWS Console
2. Review CloudWatch logs
3. Consult troubleshooting section above
4. Open GitHub issue with deployment logs
