"""
Metrics Aggregator Lambda Function
Collects and aggregates metrics from all regions
"""
import json
import os
import boto3
from datetime import datetime, timedelta
from typing import Dict, List, Any
import logging
from collections import defaultdict

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Environment variables
RESULTS_BUCKET = os.environ['RESULTS_BUCKET']
STACK_NAME = os.environ['STACK_NAME']
REGIONS = os.environ['REGIONS'].split(',')


def lambda_handler(event, context):
    """
    Main Lambda handler for metrics aggregation
    Runs periodically to collect and aggregate metrics
    """
    try:
        logger.info(f"Starting metrics aggregation")
        
        test_id = event.get('test_id')
        is_final = event.get('final', False)
        
        # Collect metrics from all regions
        regional_metrics = collect_regional_metrics()
        
        # Aggregate metrics
        aggregated_metrics = aggregate_metrics(regional_metrics)
        
        # Publish aggregated metrics
        publish_aggregated_metrics(aggregated_metrics)
        
        # Save metrics to S3
        if test_id:
            save_metrics_to_s3(test_id, aggregated_metrics, is_final)
        
        return {
            'statusCode': 200,
            'body': json.dumps({
                'metrics_collected': len(regional_metrics),
                'aggregated_metrics': aggregated_metrics
            })
        }
        
    except Exception as e:
        logger.error(f"Error in metrics aggregator: {str(e)}", exc_info=True)
        return {
            'statusCode': 500,
            'body': json.dumps({'error': str(e)})
        }


def collect_regional_metrics() -> Dict[str, Dict]:
    """Collect metrics from all regions"""
    regional_metrics = {}
    
    for region in REGIONS:
        try:
            logger.info(f"Collecting metrics from {region}")
            metrics = collect_metrics_from_region(region)
            regional_metrics[region] = metrics
        except Exception as e:
            logger.error(f"Error collecting metrics from {region}: {str(e)}")
            regional_metrics[region] = {'error': str(e)}
    
    return regional_metrics


def collect_metrics_from_region(region: str) -> Dict:
    """Collect metrics from a specific region"""
    cloudwatch = boto3.client('cloudwatch', region_name=region)
    
    end_time = datetime.utcnow()
    start_time = end_time - timedelta(minutes=5)
    
    metrics_to_collect = [
        'ActiveConnections',
        'ResponseTime',
        'RequestsPerSecond',
        'ErrorRate',
        'PacketLoss',
        'Throughput'
    ]
    
    collected_metrics = {}
    
    for metric_name in metrics_to_collect:
        try:
            response = cloudwatch.get_metric_statistics(
                Namespace='LoadTesting',
                MetricName=metric_name,
                StartTime=start_time,
                EndTime=end_time,
                Period=300,  # 5 minutes
                Statistics=['Average', 'Sum', 'Maximum', 'Minimum'],
                Unit='None'
            )
            
            if response['Datapoints']:
                # Get the most recent datapoint
                datapoints = sorted(response['Datapoints'], key=lambda x: x['Timestamp'])
                latest = datapoints[-1]
                
                collected_metrics[metric_name] = {
                    'average': latest.get('Average', 0),
                    'sum': latest.get('Sum', 0),
                    'maximum': latest.get('Maximum', 0),
                    'minimum': latest.get('Minimum', 0),
                    'timestamp': latest['Timestamp'].isoformat()
                }
            else:
                collected_metrics[metric_name] = {
                    'average': 0,
                    'sum': 0,
                    'maximum': 0,
                    'minimum': 0
                }
                
        except Exception as e:
            logger.warning(f"Error collecting {metric_name} from {region}: {str(e)}")
            collected_metrics[metric_name] = {'error': str(e)}
    
    return collected_metrics


def aggregate_metrics(regional_metrics: Dict[str, Dict]) -> Dict:
    """Aggregate metrics across all regions"""
    aggregated = {
        'total_connections': 0,
        'total_requests_per_second': 0,
        'avg_response_time': 0,
        'max_response_time': 0,
        'avg_error_rate': 0,
        'avg_packet_loss': 0,
        'total_throughput': 0,
        'regions': {},
        'timestamp': datetime.utcnow().isoformat()
    }
    
    valid_regions = 0
    response_times = []
    error_rates = []
    packet_losses = []
    
    for region, metrics in regional_metrics.items():
        if 'error' in metrics:
            continue
        
        valid_regions += 1
        
        # Active connections
        if 'ActiveConnections' in metrics:
            conn = metrics['ActiveConnections'].get('sum', 0)
            aggregated['total_connections'] += conn
        
        # Requests per second
        if 'RequestsPerSecond' in metrics:
            rps = metrics['RequestsPerSecond'].get('sum', 0)
            aggregated['total_requests_per_second'] += rps
        
        # Response time
        if 'ResponseTime' in metrics:
            rt = metrics['ResponseTime'].get('average', 0)
            max_rt = metrics['ResponseTime'].get('maximum', 0)
            if rt > 0:
                response_times.append(rt)
            if max_rt > aggregated['max_response_time']:
                aggregated['max_response_time'] = max_rt
        
        # Error rate
        if 'ErrorRate' in metrics:
            er = metrics['ErrorRate'].get('average', 0)
            if er > 0:
                error_rates.append(er)
        
        # Packet loss
        if 'PacketLoss' in metrics:
            pl = metrics['PacketLoss'].get('average', 0)
            if pl > 0:
                packet_losses.append(pl)
        
        # Throughput
        if 'Throughput' in metrics:
            tp = metrics['Throughput'].get('sum', 0)
            aggregated['total_throughput'] += tp
        
        # Store regional breakdown
        aggregated['regions'][region] = {
            'connections': metrics.get('ActiveConnections', {}).get('sum', 0),
            'rps': metrics.get('RequestsPerSecond', {}).get('sum', 0),
            'response_time': metrics.get('ResponseTime', {}).get('average', 0),
            'error_rate': metrics.get('ErrorRate', {}).get('average', 0),
            'throughput': metrics.get('Throughput', {}).get('sum', 0)
        }
    
    # Calculate averages
    if response_times:
        aggregated['avg_response_time'] = sum(response_times) / len(response_times)
    
    if error_rates:
        aggregated['avg_error_rate'] = sum(error_rates) / len(error_rates)
    
    if packet_losses:
        aggregated['avg_packet_loss'] = sum(packet_losses) / len(packet_losses)
    
    aggregated['active_regions'] = valid_regions
    
    return aggregated


def publish_aggregated_metrics(metrics: Dict):
    """Publish aggregated metrics to CloudWatch"""
    cloudwatch = boto3.client('cloudwatch')
    
    metric_data = [
        {
            'MetricName': 'TotalConnections',
            'Value': metrics['total_connections'],
            'Unit': 'Count',
            'Timestamp': datetime.utcnow()
        },
        {
            'MetricName': 'TotalRequestsPerSecond',
            'Value': metrics['total_requests_per_second'],
            'Unit': 'Count/Second',
            'Timestamp': datetime.utcnow()
        },
        {
            'MetricName': 'AverageResponseTime',
            'Value': metrics['avg_response_time'],
            'Unit': 'Milliseconds',
            'Timestamp': datetime.utcnow()
        },
        {
            'MetricName': 'MaxResponseTime',
            'Value': metrics['max_response_time'],
            'Unit': 'Milliseconds',
            'Timestamp': datetime.utcnow()
        },
        {
            'MetricName': 'AverageErrorRate',
            'Value': metrics['avg_error_rate'],
            'Unit': 'Percent',
            'Timestamp': datetime.utcnow()
        },
        {
            'MetricName': 'TotalThroughput',
            'Value': metrics['total_throughput'],
            'Unit': 'Megabytes/Second',
            'Timestamp': datetime.utcnow()
        }
    ]
    
    try:
        cloudwatch.put_metric_data(
            Namespace='LoadTesting/Aggregated',
            MetricData=metric_data
        )
        logger.info(f"Published {len(metric_data)} aggregated metrics")
    except Exception as e:
        logger.error(f"Error publishing aggregated metrics: {str(e)}")


def save_metrics_to_s3(test_id: str, metrics: Dict, is_final: bool = False):
    """Save metrics to S3 for historical analysis"""
    s3 = boto3.client('s3')
    
    timestamp = datetime.utcnow().strftime('%Y%m%d-%H%M%S')
    
    if is_final:
        key = f'results/{test_id}/final_metrics.json'
    else:
        key = f'results/{test_id}/metrics/{timestamp}.json'
    
    try:
        s3.put_object(
            Bucket=RESULTS_BUCKET,
            Key=key,
            Body=json.dumps(metrics, indent=2),
            ContentType='application/json'
        )
        logger.info(f"Saved metrics to s3://{RESULTS_BUCKET}/{key}")
    except Exception as e:
        logger.error(f"Error saving metrics to S3: {str(e)}")
