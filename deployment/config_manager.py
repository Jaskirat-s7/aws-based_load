"""
Configuration Manager
Manages test configurations and uploads to S3
"""
import boto3
import yaml
import json
import logging
from pathlib import Path
from typing import Dict

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class ConfigManager:
    """Manages test configurations"""
    
    def __init__(self, stack_name: str = 'loadtest-platform'):
        self.stack_name = stack_name
        self.s3 = boto3.client('s3', region_name='us-east-1')
        account_id = boto3.client('sts').get_caller_identity()['Account']
        self.config_bucket = f'{stack_name}-config-{account_id}'
    
    def upload_config(self, config_file: str, config_name: str = None):
        """Upload a test configuration to S3"""
        config_path = Path(config_file)
        
        if not config_path.exists():
            logger.error(f"Configuration file not found: {config_file}")
            return False
        
        # Read and validate config
        with open(config_path, 'r') as f:
            if config_path.suffix == '.yaml' or config_path.suffix == '.yml':
                config = yaml.safe_load(f)
            else:
                config = json.load(f)
        
        # Upload to S3
        key = config_name or f'scenarios/{config_path.name}'
        
        try:
            self.s3.put_object(
                Bucket=self.config_bucket,
                Key=key,
                Body=json.dumps(config, indent=2),
                ContentType='application/json'
            )
            logger.info(f"✓ Uploaded configuration: {key}")
            return True
        except Exception as e:
            logger.error(f"✗ Failed to upload configuration: {str(e)}")
            return False
    
    def list_configs(self):
        """List all configurations in S3"""
        try:
            response = self.s3.list_objects_v2(
                Bucket=self.config_bucket,
                Prefix='scenarios/'
            )
            
            configs = []
            for obj in response.get('Contents', []):
                configs.append(obj['Key'])
            
            return configs
        except Exception as e:
            logger.error(f"Error listing configurations: {str(e)}")
            return []


def main():
    import argparse
    
    parser = argparse.ArgumentParser(description='Manage test configurations')
    parser.add_argument('action', choices=['upload', 'list'], help='Action to perform')
    parser.add_argument('--file', help='Configuration file to upload')
    parser.add_argument('--name', help='Name for the configuration')
    parser.add_argument('--stack-name', default='loadtest-platform', help='Stack name')
    
    args = parser.parse_args()
    
    manager = ConfigManager(args.stack_name)
    
    if args.action == 'upload':
        if not args.file:
            print("Error: --file is required for upload")
            return
        manager.upload_config(args.file, args.name)
    elif args.action == 'list':
        configs = manager.list_configs()
        print("Available configurations:")
        for config in configs:
            print(f"  - {config}")


if __name__ == '__main__':
    main()
