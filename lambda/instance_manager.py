"""
Instance Manager Lambda Function
Manages EC2 instance lifecycle in Auto Scaling Groups
"""
import json
import os
import boto3
from typing import Dict, List, Any
import logging
import time

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Environment variables
CONFIG_BUCKET = os.environ['CONFIG_BUCKET']
RESULTS_BUCKET = os.environ['RESULTS_BUCKET']
STACK_NAME = os.environ['STACK_NAME']

# AWS clients
ec2 = boto3.client('ec2')
autoscaling = boto3.client('autoscaling')
s3 = boto3.client('s3')


def lambda_handler(event, context):
    """
    Main Lambda handler for instance management
    
    Event structure:
    {
        "action": "start" | "stop" | "status",
        "region": "us-east-1",
        "instance_count": 5,
        "test_id": "test-20231126-123456",
        "config": {...}
    }
    """
    try:
        logger.info(f"Received event: {json.dumps(event)}")
        
        action = event.get('action', 'status')
        region = event.get('region', os.environ.get('AWS_REGION'))
        test_id = event.get('test_id')
        
        if action == 'start':
            instance_count = event.get('instance_count', 1)
            config = event.get('config', {})
            return start_instances(region, instance_count, test_id, config)
        elif action == 'stop':
            return stop_instances(region, test_id)
        elif action == 'status':
            return get_status(region, test_id)
        else:
            return {
                'statusCode': 400,
                'body': json.dumps({'error': f'Unknown action: {action}'})
            }
            
    except Exception as e:
        logger.error(f"Error in instance manager: {str(e)}", exc_info=True)
        return {
            'statusCode': 500,
            'body': json.dumps({'error': str(e)})
        }


def start_instances(
    region: str,
    instance_count: int,
    test_id: str,
    config: Dict[str, Any]
) -> Dict:
    """Start EC2 instances via Auto Scaling Group"""
    logger.info(f"Starting {instance_count} instances in {region} for test {test_id}")
    
    # Get Auto Scaling Group name
    asg_name = f'{STACK_NAME}-load-generator-asg'
    
    try:
        # Update Auto Scaling Group desired capacity
        autoscaling.update_auto_scaling_group(
            AutoScalingGroupName=asg_name,
            DesiredCapacity=instance_count,
            MinSize=0,
            MaxSize=max(instance_count, 20)
        )
        
        logger.info(f"Updated ASG {asg_name} to desired capacity: {instance_count}")
        
        # Wait for instances to be in service
        wait_time = 0
        max_wait = 300  # 5 minutes
        
        while wait_time < max_wait:
            status = get_asg_status(asg_name)
            in_service = status.get('in_service_count', 0)
            
            if in_service >= instance_count:
                logger.info(f"All {instance_count} instances are in service")
                break
            
            logger.info(f"Waiting for instances... {in_service}/{instance_count} in service")
            time.sleep(10)
            wait_time += 10
        
        # Tag instances with test ID
        tag_instances(asg_name, test_id)
        
        # Get instance IDs
        instance_ids = get_asg_instance_ids(asg_name)
        
        return {
            'statusCode': 200,
            'body': json.dumps({
                'region': region,
                'asg_name': asg_name,
                'instance_count': len(instance_ids),
                'instance_ids': instance_ids,
                'status': 'running'
            })
        }
        
    except autoscaling.exceptions.ClientError as e:
        logger.error(f"AutoScaling error: {str(e)}")
        # ASG might not exist in this region yet, return gracefully
        return {
            'statusCode': 200,
            'body': json.dumps({
                'region': region,
                'status': 'asg_not_found',
                'message': 'Auto Scaling Group not deployed in this region'
            })
        }


def stop_instances(region: str, test_id: str) -> Dict:
    """Stop EC2 instances via Auto Scaling Group"""
    logger.info(f"Stopping instances in {region} for test {test_id}")
    
    asg_name = f'{STACK_NAME}-load-generator-asg'
    
    try:
        # Get current instance count for logging
        current_status = get_asg_status(asg_name)
        current_count = current_status.get('desired_capacity', 0)
        
        # Scale down to 0
        autoscaling.update_auto_scaling_group(
            AutoScalingGroupName=asg_name,
            DesiredCapacity=0,
            MinSize=0
        )
        
        logger.info(f"Scaled down ASG {asg_name} from {current_count} to 0")
        
        return {
            'statusCode': 200,
            'body': json.dumps({
                'region': region,
                'asg_name': asg_name,
                'instances_terminated': current_count,
                'status': 'stopped'
            })
        }
        
    except autoscaling.exceptions.ClientError as e:
        logger.error(f"AutoScaling error: {str(e)}")
        return {
            'statusCode': 200,
            'body': json.dumps({
                'region': region,
                'status': 'error',
                'error': str(e)
            })
        }


def get_status(region: str, test_id: str = None) -> Dict:
    """Get current instance status"""
    logger.info(f"Getting instance status in {region}")
    
    asg_name = f'{STACK_NAME}-load-generator-asg'
    
    try:
        status = get_asg_status(asg_name)
        instance_ids = get_asg_instance_ids(asg_name)
        
        # Get detailed instance information
        instances_info = []
        if instance_ids:
            response = ec2.describe_instances(InstanceIds=instance_ids)
            for reservation in response['Reservations']:
                for instance in reservation['Instances']:
                    instances_info.append({
                        'instance_id': instance['InstanceId'],
                        'state': instance['State']['Name'],
                        'private_ip': instance.get('PrivateIpAddress'),
                        'public_ip': instance.get('PublicIpAddress'),
                        'launch_time': instance['LaunchTime'].isoformat()
                    })
        
        return {
            'statusCode': 200,
            'body': json.dumps({
                'region': region,
                'asg_name': asg_name,
                'desired_capacity': status.get('desired_capacity', 0),
                'in_service_count': status.get('in_service_count', 0),
                'instance_ids': instance_ids,
                'instances': instances_info
            })
        }
        
    except Exception as e:
        logger.error(f"Error getting status: {str(e)}")
        return {
            'statusCode': 200,
            'body': json.dumps({
                'region': region,
                'status': 'error',
                'error': str(e)
            })
        }


def get_asg_status(asg_name: str) -> Dict:
    """Get Auto Scaling Group status"""
    try:
        response = autoscaling.describe_auto_scaling_groups(
            AutoScalingGroupNames=[asg_name]
        )
        
        if not response['AutoScalingGroups']:
            return {}
        
        asg = response['AutoScalingGroups'][0]
        
        in_service = sum(
            1 for instance in asg['Instances']
            if instance['LifecycleState'] == 'InService'
        )
        
        return {
            'desired_capacity': asg['DesiredCapacity'],
            'min_size': asg['MinSize'],
            'max_size': asg['MaxSize'],
            'in_service_count': in_service,
            'total_instances': len(asg['Instances'])
        }
        
    except Exception as e:
        logger.error(f"Error getting ASG status: {str(e)}")
        return {}


def get_asg_instance_ids(asg_name: str) -> List[str]:
    """Get instance IDs from Auto Scaling Group"""
    try:
        response = autoscaling.describe_auto_scaling_groups(
            AutoScalingGroupNames=[asg_name]
        )
        
        if not response['AutoScalingGroups']:
            return []
        
        asg = response['AutoScalingGroups'][0]
        return [instance['InstanceId'] for instance in asg['Instances']]
        
    except Exception as e:
        logger.error(f"Error getting instance IDs: {str(e)}")
        return []


def tag_instances(asg_name: str, test_id: str):
    """Tag instances with test ID"""
    try:
        instance_ids = get_asg_instance_ids(asg_name)
        
        if instance_ids:
            ec2.create_tags(
                Resources=instance_ids,
                Tags=[
                    {'Key': 'TestId', 'Value': test_id},
                    {'Key': 'TestStartTime', 'Value': time.strftime('%Y-%m-%d %H:%M:%S')}
                ]
            )
            logger.info(f"Tagged {len(instance_ids)} instances with test ID {test_id}")
            
    except Exception as e:
        logger.warning(f"Error tagging instances: {str(e)}")


def publish_metric(metric_name: str, value: float, unit: str = 'Count'):
    """Publish custom CloudWatch metric"""
    try:
        cloudwatch = boto3.client('cloudwatch')
        cloudwatch.put_metric_data(
            Namespace='LoadTesting/InstanceManager',
            MetricData=[
                {
                    'MetricName': metric_name,
                    'Value': value,
                    'Unit': unit,
                    'Timestamp': time.time()
                }
            ]
        )
    except Exception as e:
        logger.warning(f"Error publishing metric: {str(e)}")
