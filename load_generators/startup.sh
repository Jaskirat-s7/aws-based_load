#!/bin/bash
# EC2 Instance Startup Script for Load Generator
# This script is executed via UserData when EC2 instances launch

set -e

echo "=== Load Generator Startup Script ==="
echo "Starting at: $(date)"

# Note: The actual startup logic is embedded in the CloudFormation template
# This file is here for reference and can be customized for specific needs

# The main startup steps (from CloudFormation UserData):
# 1. Update system packages
# 2. Install Python 3.11 and dependencies
# 3. Install AWS CLI v2
# 4. Create application directory /opt/load-generator
# 5. Download load generator scripts from S3
# 6. Download configuration
# 7. Install Python dependencies
# 8. Create systemd service
# 9. Start the load generator service

echo "Startup script placeholder - actual logic is in CloudFormation UserData"
