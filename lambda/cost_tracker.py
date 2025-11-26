"""
Cost Tracker Lambda Function
Track and optimize costs for load testing infrastructure
"""
import json
import os
import boto3
from datetime import datetime, timedelta
from typing import Dict, List, Any
import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Environment variables
RESULTS_BUCKET = os.environ['RESULTS_BUCKET']
STACK_NAME = os.environ['STACK_NAME']
REGIONS = os.environ['REGIONS'].split(',')

# EC2 pricing (approximate, varies by region)
PRICING = {
    't3.small': 0.0208,
    't3.medium': 0.0416,
    't3.large': 0.0832,
    't3.xlarge': 0.1664,
    'c5.large': 0.085,
    'c5.xlarge': 0.170
}


def lambda_handler(event, context):
    """
    Main Lambda handler for cost tracking
    """
    try:
        logger.info("Starting cost tracking analysis")
        
        # Collect cost data
        cost_data = collect_cost_data()
        
        # Calculate estimated costs
        estimated_costs = calculate_estimated_costs(cost_data)
        
        # Generate cost report
        report = generate_cost_report(cost_data, estimated_costs)
        
        # Save report to S3
        save_cost_report(report)
        
        # Publish cost metrics
        publish_cost_metrics(estimated_costs)
        
        return {
            'statusCode': 200,
            'body': json.dumps(report)
        }
        
    except Exception as e:
        logger.error(f"Error in cost tracker: {str(e)}", exc_info=True)
        return {
            'statusCode': 500,
            'body': json.dumps({'error': str(e)})
        }


def collect_cost_data() -> Dict:
    """Collect cost-related data from all regions"""
    cost_data = {
        'timestamp': datetime.utcnow().isoformat(),
        'regions': {}
    }
    
    for region in REGIONS:
        try:
            logger.info(f"Collecting cost data from {region}")
            region_data = collect_region_cost_data(region)
            cost_data['regions'][region] = region_data
        except Exception as e:
            logger.error(f"Error collecting cost data from {region}: {str(e)}")
            cost_data['regions'][region] = {'error': str(e)}
    
    return cost_data


def collect_region_cost_data(region: str) -> Dict:
    """Collect cost data from a specific region"""
    ec2 = boto3.client('ec2', region_name=region)
    autoscaling = boto3.client('autoscaling', region_name=region)
    
    region_data = {
        'instances': [],
        'total_instances': 0,
        'instance_type_counts': {}
    }
    
    try:
        # Get Auto Scaling Group info
        asg_name = f'{STACK_NAME}-load-generator-asg'
        asg_response = autoscaling.describe_auto_scaling_groups(
            AutoScalingGroupNames=[asg_name]
        )
        
        if asg_response['AutoScalingGroups']:
            asg = asg_response['AutoScalingGroups'][0]
            instance_ids = [inst['InstanceId'] for inst in asg['Instances']]
            
            if instance_ids:
                # Get instance details
                ec2_response = ec2.describe_instances(InstanceIds=instance_ids)
                
                for reservation in ec2_response['Reservations']:
                    for instance in reservation['Instances']:
                        instance_type = instance['InstanceType']
                        launch_time = instance['LaunchTime']
                        state = instance['State']['Name']
                        
                        # Calculate runtime
                        if state == 'running':
                            runtime = datetime.now(launch_time.tzinfo) - launch_time
                            runtime_hours = runtime.total_seconds() / 3600
                        else:
                            runtime_hours = 0
                        
                        instance_info = {
                            'instance_id': instance['InstanceId'],
                            'instance_type': instance_type,
                            'state': state,
                            'launch_time': launch_time.isoformat(),
                            'runtime_hours': runtime_hours
                        }
                        
                        region_data['instances'].append(instance_info)
                        region_data['total_instances'] += 1
                        
                        # Count by type
                        region_data['instance_type_counts'][instance_type] = \
                            region_data['instance_type_counts'].get(instance_type, 0) + 1
        
    except Exception as e:
        logger.warning(f"Error getting instance data from {region}: {str(e)}")
    
    return region_data


def calculate_estimated_costs(cost_data: Dict) -> Dict:
    """Calculate estimated costs based on instance usage"""
    estimated_costs = {
        'total_cost': 0.0,
        'cost_by_region': {},
        'cost_by_instance_type': {},
        'hourly_rate': 0.0
    }
    
    for region, data in cost_data['regions'].items():
        if 'error' in data:
            continue
        
        region_cost = 0.0
        
        for instance in data.get('instances', []):
            instance_type = instance['instance_type']
            runtime_hours = instance['runtime_hours']
            
            # Get hourly rate for instance type
            hourly_rate = PRICING.get(instance_type, 0.05)  # Default fallback
            
            # Calculate cost
            instance_cost = runtime_hours * hourly_rate
            region_cost += instance_cost
            
            # Track by instance type
            type_cost = estimated_costs['cost_by_instance_type'].get(instance_type, 0.0)
            estimated_costs['cost_by_instance_type'][instance_type] = type_cost + instance_cost
        
        estimated_costs['cost_by_region'][region] = region_cost
        estimated_costs['total_cost'] += region_cost
    
    # Calculate current hourly rate
    total_instances = sum(
        len(data.get('instances', []))
        for data in cost_data['regions'].values()
        if 'error' not in data
    )
    
    if total_instances > 0:
        # Estimate average instance type (assume t3.medium for simplicity)
        estimated_costs['hourly_rate'] = total_instances * PRICING.get('t3.medium', 0.0416)
    
    return estimated_costs


def generate_cost_report(cost_data: Dict, estimated_costs: Dict) -> Dict:
    """Generate comprehensive cost report"""
    report = {
        'timestamp': datetime.utcnow().isoformat(),
        'summary': {
            'total_estimated_cost': round(estimated_costs['total_cost'], 4),
            'current_hourly_rate': round(estimated_costs['hourly_rate'], 4),
            'total_instances': sum(
                data.get('total_instances', 0)
                for data in cost_data['regions'].values()
                if 'error' not in data
            )
        },
        'by_region': {},
        'by_instance_type': estimated_costs['cost_by_instance_type'],
        'optimization_recommendations': []
    }
    
    # Regional breakdown
    for region, cost in estimated_costs['cost_by_region'].items():
        instances = cost_data['regions'][region].get('total_instances', 0)
        report['by_region'][region] = {
            'cost': round(cost, 4),
            'instances': instances,
            'instance_types': cost_data['regions'][region].get('instance_type_counts', {})
        }
    
    # Generate optimization recommendations
    recommendations = []
    
    # Check for idle instances
    for region, data in cost_data['regions'].items():
        if 'error' in data:
            continue
        
        for instance in data.get('instances', []):
            if instance['runtime_hours'] > 2:  # Running for more than 2 hours
                recommendations.append({
                    'type': 'long_running_instance',
                    'region': region,
                    'instance_id': instance['instance_id'],
                    'runtime_hours': round(instance['runtime_hours'], 2),
                    'message': f"Instance running for {instance['runtime_hours']:.1f} hours. Consider terminating if test is complete."
                })
    
    # Check for expensive instance types
    for instance_type, cost in estimated_costs['cost_by_instance_type'].items():
        if instance_type in ['c5.xlarge', 'c5.2xlarge', 't3.xlarge'] and cost > 1.0:
            recommendations.append({
                'type': 'expensive_instance_type',
                'instance_type': instance_type,
                'cost': round(cost, 4),
                'message': f"High cost for {instance_type}. Consider using smaller instances if not needed."
            })
    
    report['optimization_recommendations'] = recommendations
    
    # Cost projection
    if estimated_costs['hourly_rate'] > 0:
        report['projections'] = {
            'next_hour': round(estimated_costs['hourly_rate'], 4),
            'next_day': round(estimated_costs['hourly_rate'] * 24, 4),
            'next_week': round(estimated_costs['hourly_rate'] * 24 * 7, 4),
            'next_month': round(estimated_costs['hourly_rate'] * 24 * 30, 4)
        }
    
    return report


def save_cost_report(report: Dict):
    """Save cost report to S3"""
    s3 = boto3.client('s3')
    
    timestamp = datetime.utcnow().strftime('%Y%m%d')
    key = f'cost-reports/{timestamp}/report.json'
    
    try:
        s3.put_object(
            Bucket=RESULTS_BUCKET,
            Key=key,
            Body=json.dumps(report, indent=2),
            ContentType='application/json'
        )
        logger.info(f"Saved cost report to s3://{RESULTS_BUCKET}/{key}")
        
        # Also save as latest
        s3.put_object(
            Bucket=RESULTS_BUCKET,
            Key='cost-reports/latest.json',
            Body=json.dumps(report, indent=2),
            ContentType='application/json'
        )
        
    except Exception as e:
        logger.error(f"Error saving cost report to S3: {str(e)}")


def publish_cost_metrics(estimated_costs: Dict):
    """Publish cost metrics to CloudWatch"""
    cloudwatch = boto3.client('cloudwatch')
    
    metric_data = [
        {
            'MetricName': 'EstimatedTotalCost',
            'Value': estimated_costs['total_cost'],
            'Unit': 'None',  # USD
            'Timestamp': datetime.utcnow()
        },
        {
            'MetricName': 'HourlyRate',
            'Value': estimated_costs['hourly_rate'],
            'Unit': 'None',  # USD per hour
            'Timestamp': datetime.utcnow()
        }
    ]
    
    # Add regional costs
    for region, cost in estimated_costs['cost_by_region'].items():
        metric_data.append({
            'MetricName': 'RegionalCost',
            'Value': cost,
            'Unit': 'None',
            'Timestamp': datetime.utcnow(),
            'Dimensions': [
                {
                    'Name': 'Region',
                    'Value': region
                }
            ]
        })
    
    try:
        cloudwatch.put_metric_data(
            Namespace='LoadTesting/Cost',
            MetricData=metric_data
        )
        logger.info(f"Published {len(metric_data)} cost metrics")
    except Exception as e:
        logger.error(f"Error publishing cost metrics: {str(e)}")
