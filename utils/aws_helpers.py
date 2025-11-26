"""
AWS Helper Functions
Common AWS SDK operations and utilities
"""
import boto3
from typing import Dict, List, Optional
from botocore.exceptions import ClientError


def get_aws_account_id() -> str:
    """Get current AWS account ID"""
    sts = boto3.client('sts')
    return sts.get_caller_identity()['Account']


def get_stack_outputs(stack_name: str, region: str = 'us-east-1') -> Dict[str, str]:
    """
    Get CloudFormation stack outputs
    
    Args:
        stack_name: Name of the CloudFormation stack
        region: AWS region
    
    Returns:
        Dictionary of output keys and values
    """
    cfn = boto3.client('cloudformation', region_name=region)
    
    try:
        response = cfn.describe_stacks(StackName=stack_name)
        stack = response['Stacks'][0]
        
        outputs = {}
        for output in stack.get('Outputs', []):
            outputs[output['OutputKey']] = output['OutputValue']
        
        return outputs
    except ClientError as e:
        print(f"Error getting stack outputs: {str(e)}")
        return {}


def get_ec2_instances_by_tag(tag_key: str, tag_value: str, region: str = 'us-east-1') -> List[Dict]:
    """
    Get EC2 instances by tag
    
    Args:
        tag_key: Tag key to filter by
        tag_value: Tag value to filter by
        region: AWS region
    
    Returns:
        List of instance dictionaries
    """
    ec2 = boto3.client('ec2', region_name=region)
    
    response = ec2.describe_instances(
        Filters=[
            {'Name': f'tag:{tag_key}', 'Values': [tag_value]},
            {'Name': 'instance-state-name', 'Values': ['running', 'pending']}
        ]
    )
    
    instances = []
    for reservation in response['Reservations']:
        for instance in reservation['Instances']:
            instances.append({
                'instance_id': instance['InstanceId'],
                'instance_type': instance['InstanceType'],
                'state': instance['State']['Name'],
                'private_ip': instance.get('PrivateIpAddress'),
                'public_ip': instance.get('PublicIpAddress'),
                'launch_time': instance['LaunchTime'].isoformat()
            })
    
    return instances


def upload_to_s3(bucket: str, key: str, content: str, content_type: str = 'text/plain') -> bool:
    """
    Upload content to S3
    
    Args:
        bucket: S3 bucket name
        key: S3 object key
        content: Content to upload
        content_type: Content type
    
    Returns:
        True if successful, False otherwise
    """
    s3 = boto3.client('s3')
    
    try:
        s3.put_object(
            Bucket=bucket,
            Key=key,
            Body=content,
            ContentType=content_type
        )
        return True
    except ClientError as e:
        print(f"Error uploading to S3: {str(e)}")
        return False


def download_from_s3(bucket: str, key: str) -> Optional[str]:
    """
    Download content from S3
    
    Args:
        bucket: S3 bucket name
        key: S3 object key
    
    Returns:
        Content as string, or None if error
    """
    s3 = boto3.client('s3')
    
    try:
        response = s3.get_object(Bucket=bucket, Key=key)
        return response['Body'].read().decode('utf-8')
    except ClientError as e:
        print(f"Error downloading from S3: {str(e)}")
        return None


def invoke_lambda(function_name: str, payload: Dict, region: str = 'us-east-1') -> Optional[Dict]:
    """
    Invoke Lambda function
    
    Args:
        function_name: Lambda function name
        payload: Payload to send
        region: AWS region
    
    Returns:
        Response payload, or None if error
    """
    import json
    
    lambda_client = boto3.client('lambda', region_name=region)
    
    try:
        response = lambda_client.invoke(
            FunctionName=function_name,
            InvocationType='RequestResponse',
            Payload=json.dumps(payload)
        )
        
        return json.loads(response['Payload'].read())
    except ClientError as e:
        print(f"Error invoking Lambda: {str(e)}")
        return None
