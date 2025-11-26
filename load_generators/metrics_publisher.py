"""
Metrics Publisher
Publishes load testing metrics to CloudWatch
"""
import boto3
import logging
from datetime import datetime
from typing import Dict, Any, List

logger = logging.getLogger(__name__)


class MetricsPublisher:
    """Publishes metrics to AWS CloudWatch"""
    
    def __init__(self, region: str, stack_name: str):
        self.region = region
        self.stack_name = stack_name
        self.cloudwatch = boto3.client('cloudwatch', region_name=region)
        self.namespace = 'LoadTesting'
    
    def publish_metrics(self, metrics: Dict[str, Any]):
        """Publish collected metrics to CloudWatch"""
        try:
            metric_data = self._prepare_metric_data(metrics)
            
            if not metric_data:
                logger.warning("No metrics to publish")
                return
            
            # CloudWatch accepts maximum 20 metrics per request
            # Split into batches if needed
            batch_size = 20
            for i in range(0, len(metric_data), batch_size):
                batch = metric_data[i:i + batch_size]
                
                self.cloudwatch.put_metric_data(
                    Namespace=self.namespace,
                    MetricData=batch
                )
            
            logger.debug(f"Published {len(metric_data)} metrics to CloudWatch")
            
        except Exception as e:
            logger.error(f"Error publishing metrics: {str(e)}")
    
    def _prepare_metric_data(self, metrics: Dict[str, Any]) -> List[Dict]:
        """Prepare metrics data for CloudWatch"""
        timestamp = datetime.utcnow()
        metric_data = []
        
        # Dimensions for all metrics
        dimensions = [
            {'Name': 'Region', 'Value': self.region},
            {'Name': 'StackName', 'Value': self.stack_name}
        ]
        
        # Active Connections
        if 'active_connections' in metrics:
            metric_data.append({
                'MetricName': 'ActiveConnections',
                'Value': metrics['active_connections'],
                'Unit': 'Count',
                'Timestamp': timestamp,
                'Dimensions': dimensions
            })
        
        # Requests Per Second (calculate from total requests)
        if 'total_requests' in metrics:
            metric_data.append({
                'MetricName': 'RequestsPerSecond',
                'Value': metrics['total_requests'] / 10,  # Metrics collected every 10 seconds
                'Unit': 'Count/Second',
                'Timestamp': timestamp,
                'Dimensions': dimensions
            })
        
        # Response Time Metrics
        if 'avg_response_time' in metrics:
            metric_data.append({
                'MetricName': 'ResponseTime',
                'Value': metrics['avg_response_time'],
                'Unit': 'Milliseconds',
                'Timestamp': timestamp,
                'Dimensions': dimensions,
                'StatisticValues': {
                    'SampleCount': len(metrics.get('response_times', [1])),
                    'Sum': metrics['avg_response_time'] * len(metrics.get('response_times', [1])),
                    'Minimum': metrics.get('min_response_time', metrics['avg_response_time']),
                    'Maximum': metrics.get('max_response_time', metrics['avg_response_time'])
                }
            })
        
        # Error Rate
        if 'error_rate' in metrics:
            metric_data.append({
                'MetricName': 'ErrorRate',
                'Value': metrics['error_rate'],
                'Unit': 'Percent',
                'Timestamp': timestamp,
                'Dimensions': dimensions
            })
        
        # Success Rate
        if 'success_rate' in metrics:
            metric_data.append({
                'MetricName': 'SuccessRate',
                'Value': metrics['success_rate'],
                'Unit': 'Percent',
                'Timestamp': timestamp,
                'Dimensions': dimensions
            })
        
        # Packet Loss
        if 'packet_loss_pct' in metrics:
            metric_data.append({
                'MetricName': 'PacketLoss',
                'Value': metrics['packet_loss_pct'],
                'Unit': 'Percent',
                'Timestamp': timestamp,
                'Dimensions': dimensions
            })
        
        # Throughput
        if 'throughput_mbps' in metrics:
            metric_data.append({
                'MetricName': 'Throughput',
                'Value': metrics['throughput_mbps'],
                'Unit': 'Megabytes/Second',
                'Timestamp': timestamp,
                'Dimensions': dimensions
            })
        
        # Connection Rate
        if 'connection_rate' in metrics:
            metric_data.append({
                'MetricName': 'ConnectionRate',
                'Value': metrics['connection_rate'],
                'Unit': 'Percent',
                'Timestamp': timestamp,
                'Dimensions': dimensions
            })
        
        # Percentile metrics
        for percentile in ['p50', 'p95', 'p99']:
            key = f'{percentile}_response_time'
            if key in metrics:
                metric_data.append({
                    'MetricName': f'ResponseTime_{percentile.upper()}',
                    'Value': metrics[key],
                    'Unit': 'Milliseconds',
                    'Timestamp': timestamp,
                    'Dimensions': dimensions
                })
        
        return metric_data
