"""
Test Orchestrator Lambda Function
Main controller for distributed load testing across multiple regions
"""
import json
import os
import boto3
from datetime import datetime
from typing import Dict, List, Any
import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Environment variables
CONFIG_BUCKET = os.environ['CONFIG_BUCKET']
RESULTS_BUCKET = os.environ['RESULTS_BUCKET']
LOGS_BUCKET = os.environ['LOGS_BUCKET']
STACK_NAME = os.environ['STACK_NAME']
REGIONS = os.environ['REGIONS'].split(',')

# AWS clients
s3 = boto3.client('s3')
lambda_client = boto3.client('lambda')


def lambda_handler(event, context):
    """
    Main Lambda handler for test orchestration
    
    Event structure:
    {
        "action": "start" | "stop" | "status",
        "test_id": "unique-test-id",
        "config": {
            "scenario": "scenario-name",
            "total_connections": 2000,
            "duration_seconds": 3600,
            "ramp_up_seconds": 300,
            "protocol": "http" | "websocket" | "tcp" | "udp",
            "target_url": "http://target-server.com",
            "region_distribution": {
                "us-east-1": 40,
                "eu-west-1": 35,
                "ap-south-1": 25
            }
        }
    }
    """
    try:
        logger.info(f"Received event: {json.dumps(event)}")
        
        action = event.get('action', 'start')
        test_id = event.get('test_id', generate_test_id())
        
        if action == 'start':
            return start_test(test_id, event.get('config', {}))
        elif action == 'stop':
            return stop_test(test_id)
        elif action == 'status':
            return get_test_status(test_id)
        else:
            return {
                'statusCode': 400,
                'body': json.dumps({'error': f'Unknown action: {action}'})
            }
            
    except Exception as e:
        logger.error(f"Error in orchestrator: {str(e)}", exc_info=True)
        return {
            'statusCode': 500,
            'body': json.dumps({'error': str(e)})
        }


def start_test(test_id: str, config: Dict[str, Any]) -> Dict:
    """Start a new load test across all regions"""
    logger.info(f"Starting test {test_id} with config: {json.dumps(config)}")
    
    # Validate configuration
    if not config:
        raise ValueError("Test configuration is required")
    
    # Set defaults
    total_connections = config.get('total_connections', 1000)
    duration = config.get('duration_seconds', 3600)
    protocol = config.get('protocol', 'http')
    target_url = config.get('target_url')
    region_distribution = config.get('region_distribution', {
        'us-east-1': 40,
        'eu-west-1': 35,
        'ap-south-1': 25
    })
    
    if not target_url:
        raise ValueError("target_url is required in config")
    
    # Calculate instances needed per region
    connections_per_instance = 500  # Configurable
    region_instances = calculate_region_instances(
        total_connections,
        region_distribution,
        connections_per_instance
    )
    
    # Create test configuration object
    test_config = {
        'test_id': test_id,
        'status': 'starting',
        'start_time': datetime.utcnow().isoformat(),
        'config': config,
        'region_instances': region_instances,
        'regions': list(region_distribution.keys())
    }
    
    # Save test configuration to S3
    save_test_config(test_id, test_config)
    
    # Upload active config for EC2 instances
    upload_active_config(test_id, config)
    
    # Start instances in each region
    instance_results = {}
    for region, instance_count in region_instances.items():
        try:
            result = start_instances_in_region(
                region,
                instance_count,
                test_id,
                config
            )
            instance_results[region] = result
            logger.info(f"Started {instance_count} instances in {region}")
        except Exception as e:
            logger.error(f"Failed to start instances in {region}: {str(e)}")
            instance_results[region] = {'error': str(e)}
    
    # Update test config with instance results
    test_config['instance_results'] = instance_results
    test_config['status'] = 'running'
    save_test_config(test_id, test_config)
    
    # Enable metrics aggregation schedule
    enable_metrics_aggregation()
    
    return {
        'statusCode': 200,
        'body': json.dumps({
            'test_id': test_id,
            'status': 'running',
            'regions': region_instances,
            'instance_results': instance_results
        })
    }


def stop_test(test_id: str) -> Dict:
    """Stop an active load test"""
    logger.info(f"Stopping test {test_id}")
    
    # Get test configuration
    test_config = get_test_config(test_id)
    if not test_config:
        return {
            'statusCode': 404,
            'body': json.dumps({'error': f'Test {test_id} not found'})
        }
    
    # Stop instances in all regions
    stop_results = {}
    for region in test_config.get('regions', REGIONS):
        try:
            result = stop_instances_in_region(region, test_id)
            stop_results[region] = result
            logger.info(f"Stopped instances in {region}")
        except Exception as e:
            logger.error(f"Failed to stop instances in {region}: {str(e)}")
            stop_results[region] = {'error': str(e)}
    
    # Update test status
    test_config['status'] = 'stopped'
    test_config['end_time'] = datetime.utcnow().isoformat()
    test_config['stop_results'] = stop_results
    save_test_config(test_id, test_config)
    
    # Trigger final metrics aggregation
    trigger_metrics_aggregation(test_id)
    
    return {
        'statusCode': 200,
        'body': json.dumps({
            'test_id': test_id,
            'status': 'stopped',
            'stop_results': stop_results
        })
    }


def get_test_status(test_id: str) -> Dict:
    """Get status of a load test"""
    logger.info(f"Getting status for test {test_id}")
    
    test_config = get_test_config(test_id)
    if not test_config:
        return {
            'statusCode': 404,
            'body': json.dumps({'error': f'Test {test_id} not found'})
        }
    
    # Get current instance counts from each region
    instance_status = {}
    for region in test_config.get('regions', REGIONS):
        try:
            status = get_region_instance_status(region, test_id)
            instance_status[region] = status
        except Exception as e:
            logger.error(f"Failed to get status from {region}: {str(e)}")
            instance_status[region] = {'error': str(e)}
    
    return {
        'statusCode': 200,
        'body': json.dumps({
            'test_id': test_id,
            'status': test_config.get('status'),
            'start_time': test_config.get('start_time'),
            'end_time': test_config.get('end_time'),
            'instance_status': instance_status,
            'config': test_config.get('config')
        })
    }


def calculate_region_instances(
    total_connections: int,
    region_distribution: Dict[str, int],
    connections_per_instance: int
) -> Dict[str, int]:
    """Calculate number of instances needed per region"""
    region_instances = {}
    
    for region, percentage in region_distribution.items():
        connections = int(total_connections * percentage / 100)
        instances = max(1, (connections + connections_per_instance - 1) // connections_per_instance)
        region_instances[region] = instances
    
    return region_instances


def start_instances_in_region(
    region: str,
    instance_count: int,
    test_id: str,
    config: Dict[str, Any]
) -> Dict:
    """Start load generator instances in a specific region"""
    # Invoke instance manager Lambda for this region
    lambda_region = boto3.client('lambda', region_name=region)
    
    payload = {
        'action': 'start',
        'region': region,
        'instance_count': instance_count,
        'test_id': test_id,
        'config': config
    }
    
    response = lambda_region.invoke(
        FunctionName=f'{STACK_NAME}-instance-manager',
        InvocationType='RequestResponse',
        Payload=json.dumps(payload)
    )
    
    result = json.loads(response['Payload'].read())
    return result


def stop_instances_in_region(region: str, test_id: str) -> Dict:
    """Stop load generator instances in a specific region"""
    lambda_region = boto3.client('lambda', region_name=region)
    
    payload = {
        'action': 'stop',
        'region': region,
        'test_id': test_id
    }
    
    response = lambda_region.invoke(
        FunctionName=f'{STACK_NAME}-instance-manager',
        InvocationType='RequestResponse',
        Payload=json.dumps(payload)
    )
    
    result = json.loads(response['Payload'].read())
    return result


def get_region_instance_status(region: str, test_id: str) -> Dict:
    """Get instance status from a specific region"""
    lambda_region = boto3.client('lambda', region_name=region)
    
    payload = {
        'action': 'status',
        'region': region,
        'test_id': test_id
    }
    
    response = lambda_region.invoke(
        FunctionName=f'{STACK_NAME}-instance-manager',
        InvocationType='RequestResponse',
        Payload=json.dumps(payload)
    )
    
    result = json.loads(response['Payload'].read())
    return result


def save_test_config(test_id: str, config: Dict):
    """Save test configuration to S3"""
    key = f'tests/{test_id}/config.json'
    s3.put_object(
        Bucket=CONFIG_BUCKET,
        Key=key,
        Body=json.dumps(config, indent=2),
        ContentType='application/json'
    )


def get_test_config(test_id: str) -> Dict:
    """Get test configuration from S3"""
    try:
        key = f'tests/{test_id}/config.json'
        response = s3.get_object(Bucket=CONFIG_BUCKET, Key=key)
        return json.loads(response['Body'].read())
    except s3.exceptions.NoSuchKey:
        return None


def upload_active_config(test_id: str, config: Dict):
    """Upload active test config for EC2 instances to read"""
    s3.put_object(
        Bucket=CONFIG_BUCKET,
        Key='active_test_config.yaml',
        Body=json.dumps(config, indent=2),
        ContentType='application/json'
    )


def enable_metrics_aggregation():
    """Enable CloudWatch event rule for metrics aggregation"""
    events = boto3.client('events')
    try:
        events.enable_rule(Name=f'{STACK_NAME}-metrics-schedule')
        logger.info("Enabled metrics aggregation schedule")
    except Exception as e:
        logger.warning(f"Could not enable metrics schedule: {str(e)}")


def trigger_metrics_aggregation(test_id: str):
    """Manually trigger metrics aggregation"""
    try:
        lambda_client.invoke(
            FunctionName=f'{STACK_NAME}-metrics-aggregator',
            InvocationType='Event',
            Payload=json.dumps({'test_id': test_id, 'final': True})
        )
        logger.info(f"Triggered final metrics aggregation for test {test_id}")
    except Exception as e:
        logger.warning(f"Could not trigger metrics aggregation: {str(e)}")


def generate_test_id() -> str:
    """Generate a unique test ID"""
    timestamp = datetime.utcnow().strftime('%Y%m%d-%H%M%S')
    return f'test-{timestamp}'
