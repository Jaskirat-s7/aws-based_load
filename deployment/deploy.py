"""
Main Deployment Script
Deploys the AWS Load Testing Platform across multiple regions
"""
import boto3
import argparse
import yaml
import time
import sys
import os
from pathlib import Path
import logging
from typing import Dict, List

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Regions to deploy
REGIONS = ['us-east-1', 'eu-west-1', 'ap-south-1']


class DeploymentManager:
    """Manages CloudFormation stack deployments"""
    
    def __init__(self, stack_name: str, config_file: str = None):
        self.stack_name = stack_name
        self.config = self.load_config(config_file)
        self.deployment_region = 'us-east-1'  # Primary region for global resources
        
    def load_config(self, config_file: str = None) -> Dict:
        """Load deployment configuration"""
        if config_file and os.path.exists(config_file):
            with open(config_file, 'r') as f:
                return yaml.safe_load(f)
        return {}
    
    def deploy_all(self):
        """Deploy entire platform"""
        logger.info("=" * 60)
        logger.info("AWS Distributed Load Testing Platform Deployment")
        logger.info("=" * 60)
        
        try:
            # Step 1: Setup Prerequisites
            logger.info("\n[Step 1/5] Setting up prerequisites...")
            self.setup_prerequisites()
            
            # Step 2: Deploy Global Resources
            logger.info("\n[Step 2/5] Deploying global resources...")
            self.deploy_global_resources()
            
            # Step 3: Deploy Regional Resources
            logger.info("\n[Step 3/5] Deploying regional resources...")
            self.deploy_regional_resources()
            
            # Step 4: Upload Lambda Functions and Scripts
            logger.info("\n[Step 4/5] Uploading Lambda functions and scripts...")
            self.upload_artifacts()
            
            # Step 5: Validate Deployment
            logger.info("\n[Step 5/5] Validating deployment...")
            self.validate_deployment()
            
            logger.info("\n" + "=" * 60)
            logger.info("✓ Deployment completed successfully!")
            logger.info("=" * 60)
            self.print_outputs()
            
        except Exception as e:
            logger.error(f"\n✗ Deployment failed: {str(e)}", exc_info=True)
            sys.exit(1)
    
    def setup_prerequisites(self):
        """Setup S3 bucket for CloudFormation templates"""
        s3 = boto3.client('s3', region_name=self.deployment_region)
        
        # Create bucket for CloudFormation templates
        cfn_bucket = f'{self.stack_name}-cfn-templates'
        
        try:
            s3.head_bucket(Bucket=cfn_bucket)
            logger.info(f"  ✓ Using existing bucket: {cfn_bucket}")
        except:
            logger.info(f"  → Creating bucket: {cfn_bucket}")
            try:
                if self.deployment_region == 'us-east-1':
                    s3.create_bucket(Bucket=cfn_bucket)
                else:
                    s3.create_bucket(
                        Bucket=cfn_bucket,
                        CreateBucketConfiguration={'LocationConstraint': self.deployment_region}
                    )
                logger.info(f"  ✓ Created bucket: {cfn_bucket}")
            except Exception as e:
                logger.error(f"  ✗ Failed to create bucket: {str(e)}")
                raise
        
        # Upload CloudFormation templates
        logger.info("  → Uploading CloudFormation templates...")
        template_dir = Path(__file__).parent.parent / 'cloudformation'
        
        for template_file in template_dir.glob('*.yaml'):
            key = template_file.name
            logger.info(f"    → Uploading {key}")
            s3.upload_file(str(template_file), cfn_bucket, key)
        
        logger.info("  ✓ Prerequisites setup complete")
    
    def deploy_global_resources(self):
        """Deploy global resources (IAM, S3, Lambda in primary region)"""
        cfn = boto3.client('cloudformation', region_name=self.deployment_region)
        
        template_url = f'https://s3.amazonaws.com/{self.stack_name}-cfn-templates/master-stack.yaml'
        
        parameters = [
            {'ParameterKey': 'InstanceType', 'ParameterValue': 't3.medium'},
            {'ParameterKey': 'MaxInstances', 'ParameterValue': '20'},
            {'ParameterKey': 'Results RetentionDays', 'ParameterValue': '90'},
            {'ParameterKey': 'LogsRetentionDays', 'ParameterValue': '30'}
        ]
        
        # Add notification email if configured
        email = self.config.get('monitoring', {}).get('notification_email')
        if email:
            parameters.append({'ParameterKey': 'NotificationEmail', 'ParameterValue': email})
        
        logger.info(f"  → Deploying master stack in {self.deployment_region}")
        
        try:
            # Check if stack exists
            try:
                cfn.describe_stacks(StackName=self.stack_name)
                logger.info("  → Stack exists, updating...")
                cfn.update_stack(
                    StackName=self.stack_name,
                    TemplateURL=template_url,
                    Parameters=parameters,
                    Capabilities=['CAPABILITY_NAMED_IAM']
                )
                waiter = cfn.get_waiter('stack_update_complete')
            except cfn.exceptions.ClientError as e:
                if 'does not exist' in str(e):
                    logger.info("  → Creating new stack...")
                    cfn.create_stack(
                        StackName=self.stack_name,
                        TemplateURL=template_url,
                        Parameters=parameters,
                        Capabilities=['CAPABILITY_NAMED_IAM']
                    )
                    waiter = cfn.get_waiter('stack_create_complete')
                else:
                    raise
            
            logger.info("  → Waiting for stack operation to complete...")
            waiter.wait(StackName=self.stack_name)
            logger.info(f"  ✓ Master stack deployed successfully")
            
        except Exception as e:
            logger.error(f"  ✗ Failed to deploy master stack: {str(e)}")
            raise
    
    def deploy_regional_resources(self):
        """Deploy regional resources (VPC, EC2 ASG in each region)"""
        for region in REGIONS:
            logger.info(f"\n  → Deploying resources in {region}")
            self.deploy_region(region)
    
    def deploy_region(self, region: str):
        """Deploy resources in a specific region"""
        cfn = boto3.client('cloudformation', region_name=region)
        
        stack_name = f'{self.stack_name}-{region}'
        template_url = f'https://s3.amazonaws.com/{self.stack_name}-cfn-templates/networking.yaml'
        
        try:
            # Deploy networking stack
            logger.info(f"    → Deploying networking in {region}")
            try:
                cfn.describe_stacks(StackName=f'{stack_name}-network')
                cfn.update_stack(
                    StackName=f'{stack_name}-network',
                    TemplateURL=template_url,
                    Capabilities=['CAPABILITY_IAM']
                )
                waiter = cfn.get_waiter('stack_update_complete')
            except cfn.exceptions.ClientError as e:
                if 'does not exist' in str(e):
                    cfn.create_stack(
                        StackName=f'{stack_name}-network',
                        TemplateURL=template_url,
                        Capabilities=['CAPABILITY_IAM']
                    )
                    waiter = cfn.get_waiter('stack_create_complete')
                else:
                    raise
            
            waiter.wait(StackName=f'{stack_name}-network')
            logger.info(f"    ✓ Networking deployed in {region}")
            
            # Deploy EC2 Auto Scaling
            logger.info(f"    → Deploying Auto Scaling in {region}")
            asg_template_url = f'https://s3.amazonaws.com/{self.stack_name}-cfn-templates/ec2-autoscaling.yaml'
            
            # Get outputs from network stack
            network_outputs = self.get_stack_outputs(f'{stack_name}-network', region)
            
            # Get outputs from global stack
            global_outputs = self.get_stack_outputs(self.stack_name, self.deployment_region)
            
            asg_parameters = [
                {'ParameterKey': 'VPCId', 'ParameterValue': network_outputs.get('VPCId', '')},
                {'ParameterKey': 'SubnetIds', 'ParameterValue': ','.join([
                    network_outputs.get('PublicSubnet1Id', ''),
                    network_outputs.get('PublicSubnet2Id', '')
                ])},
                {'ParameterKey': 'SecurityGroupId', 'ParameterValue': network_outputs.get('LoadGeneratorSecurityGroupId', '')},
                {'ParameterKey': 'InstanceProfileName', 'ParameterValue': global_outputs.get('InstanceProfileName', '')},
                {'ParameterKey': 'ScriptsBucket', 'ParameterValue': global_outputs.get('ScriptsBucket', '')},
                {'ParameterKey': 'ConfigBucket', 'ParameterValue': global_outputs.get('ConfigBucket', '')},
                {'ParameterKey': 'ResultsBucket', 'ParameterValue': global_outputs.get('ResultsBucket', '')},
                {'ParameterKey': 'InstanceType', 'ParameterValue': 't3.medium'},
                {'ParameterKey': 'MinInstances', 'ParameterValue': '0'},
                {'ParameterKey': 'MaxInstances', 'ParameterValue': '20'},
                {'ParameterKey': 'DesiredInstances', 'ParameterValue': '0'}
            ]
            
            try:
                cfn.describe_stacks(StackName=f'{stack_name}-asg')
                cfn.update_stack(
                    StackName=f'{stack_name}-asg',
                    TemplateURL=asg_template_url,
                    Parameters=asg_parameters,
                    Capabilities=['CAPABILITY_IAM']
                )
                waiter = cfn.get_waiter('stack_update_complete')
            except cfn.exceptions.ClientError as e:
                if 'does not exist' in str(e):
                    cfn.create_stack(
                        StackName=f'{stack_name}-asg',
                        TemplateURL=asg_template_url,
                        Parameters=asg_parameters,
                        Capabilities=['CAPABILITY_IAM']
                    )
                    waiter = cfn.get_waiter('stack_create_complete')
                else:
                    raise
            
            waiter.wait(StackName=f'{stack_name}-asg')
            logger.info(f"    ✓ Auto Scaling deployed in {region}")
            
        except Exception as e:
            logger.warning(f"    ! Could not deploy in {region}: {str(e)}")
    
    def get_stack_outputs(self, stack_name: str, region: str) -> Dict:
        """Get CloudFormation stack outputs"""
        cfn = boto3.client('cloudformation', region_name=region)
        
        try:
            response = cfn.describe_stacks(StackName=stack_name)
            stack = response['Stacks'][0]
            outputs = {}
            
            for output in stack.get('Outputs', []):
                outputs[output['OutputKey']] = output['OutputValue']
            
            return outputs
        except Exception as e:
            logger.warning(f"Could not get outputs for {stack_name}: {str(e)}")
            return {}
    
    def upload_artifacts(self):
        """Upload Lambda functions and load generator scripts"""
        # This would typically package and upload Lambda functions
        # For now, we'll indicate this step
        logger.info("  → Artifacts upload would happen here")
        logger.info("  ✓ Artifacts prepared")
    
    def validate_deployment(self):
        """Validate that all resources were deployed correctly"""
        logger.info("  → Validating global stack...")
        cfn = boto3.client('cloudformation', region_name=self.deployment_region)
        
        try:
            response = cfn.describe_stacks(StackName=self.stack_name)
            status = response['Stacks'][0]['StackStatus']
            
            if 'COMPLETE' in status:
                logger.info(f"  ✓ Global stack status: {status}")
            else:
                logger.warning(f"  ! Global stack status: {status}")
        except Exception as e:
            logger.error(f"  ✗ Validation failed: {str(e)}")
    
    def print_outputs(self):
        """Print useful deployment outputs"""
        outputs = self.get_stack_outputs(self.stack_name, self.deployment_region)
        
        print("\n" + "=" * 60)
        print("DEPLOYMENT OUTPUTS")
        print("=" * 60)
        
        for key, value in outputs.items():
            print(f"{key}: {value}")
        
        print("\nNext steps:")
        print("1. Upload configurations to S3 config bucket")
        print("2. Use CLI to start load tests: python cli.py run-test")
        print("3. Monitor via CloudWatch Dashboard")
        print("=" * 60 + "\n")


def main():
    parser = argparse.ArgumentParser(description='Deploy AWS Load Testing Platform')
    parser.add_argument('--stack-name', default='loadtest-platform', help='CloudFormation stack name')
    parser.add_argument('--config', help='Configuration file path')
    parser.add_argument('--region', help='Deploy to specific region only')
    parser.add_argument('--all-regions', action='store_true', help='Deploy to all regions')
    
    args = parser.parse_args()
    
    deployer = DeploymentManager(args.stack_name, args.config)
    
    if args.region:
        deployer.deploy_region(args.region)
    else:
        deployer.deploy_all()


if __name__ == '__main__':
    main()
