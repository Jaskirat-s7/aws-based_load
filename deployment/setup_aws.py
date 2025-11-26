"""
AWS Setup Script
Validates AWS environment and uploads initial artifacts
"""
import boto3
import sys
import logging
from pathlib import Path

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def validate_aws_credentials():
    """Validate AWS credentials are configured"""
    try:
        sts = boto3.client('sts')
        identity = sts.get_caller_identity()
        logger.info(f"✓ AWS credentials valid - Account: {identity['Account']}")
        return True
    except Exception as e:
        logger.error(f"✗ AWS credentials not configured: {str(e)}")
        return False


def create_s3_buckets(stack_name: str):
    """Create required S3 buckets"""
    s3 = boto3.client('s3', region_name='us-east-1')
    account_id = boto3.client('sts').get_caller_identity()['Account']
    
    buckets = [
        f'{stack_name}-config-{account_id}',
        f'{stack_name}-results-{account_id}',
        f'{stack_name}-logs-{account_id}',
        f'{stack_name}-lambda-deploy-{account_id}',
        f'{stack_name}-scripts-{account_id}'
    ]
    
    for bucket in buckets:
        try:
            s3.head_bucket(Bucket=bucket)
            logger.info(f"✓ Bucket exists: {bucket}")
        except:
            logger.info(f"→ Creating bucket: {bucket}")
            s3.create_bucket(Bucket=bucket)
            logger.info(f"✓ Created: {bucket}")


def upload_load_generator_scripts(stack_name: str):
    """Upload load generator scripts to S3"""
    s3 = boto3.client('s3', region_name='us-east-1')
    account_id = boto3.client('sts').get_caller_identity()['Account']
    bucket = f'{stack_name}-scripts-{account_id}'
    
    logger.info("→ Uploading load generator scripts...")
    
    scripts_dir = Path(__file__).parent.parent / 'load_generators'
    
    for file in scripts_dir.rglob('*'):
        if file.is_file() and not file.name.endswith('.pyc'):
            key = f'load_generators/{file.relative_to(scripts_dir)}'
            s3.upload_file(str(file), bucket, key)
            logger.info(f"  ✓ Uploaded: {key}")
    
    logger.info("✓ Load generator scripts uploaded")


def main():
    stack_name = 'loadtest-platform'
    
    logger.info("AWS Environment Setup")
    logger.info("=" * 60)
    
    if not validate_aws_credentials():
        sys.exit(1)
    
    create_s3_buckets(stack_name)
    upload_load_generator_scripts(stack_name)
    
    logger.info("=" * 60)
    logger.info("✓ AWS setup complete!")


if __name__ == '__main__':
    main()
