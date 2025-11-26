"""
Main Load Generator
Multi-protocol load testing client that runs on EC2 instances
"""
import json
import os
import sys
import time
import logging
import signal
import threading
from typing import Dict, Any
import boto3
from datetime import datetime

# Import protocol handlers
from protocols.http_client import HTTPClient
from protocols.websocket_client import WebSocketClient
from protocols.tcp_client import TCPClient
from protocols.udp_client import UDPClient
from metrics_publisher import MetricsPublisher

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Environment variables
CONFIG_BUCKET = os.environ.get('CONFIG_BUCKET')
RESULTS_BUCKET = os.environ.get('RESULTS_BUCKET')
AWS_REGION = os.environ.get('AWS_REGION', 'us-east-1')
STACK_NAME = os.environ.get('STACK_NAME')
INSTANCE_ID = os.environ.get('INSTANCE_ID', 'local')

# Global shutdown flag
shutdown_event = threading.Event()


class LoadGenerator:
    """Main load generator orchestrator"""
    
    def __init__(self):
        self.config = None
        self.clients = []
        self.metrics_publisher = MetricsPublisher(AWS_REGION, STACK_NAME)
        self.s3 = boto3.client('s3', region_name=AWS_REGION)
        self.running = False
        
    def load_config(self) -> Dict[str, Any]:
        """Load test configuration from S3"""
        try:
            logger.info(f"Loading configuration from s3://{CONFIG_BUCKET}/active_test_config.yaml")
            response = self.s3.get_object(
                Bucket=CONFIG_BUCKET,
                Key='active_test_config.yaml'
            )
            config = json.loads(response['Body'].read())
            logger.info(f"Configuration loaded: {json.dumps(config, indent=2)}")
            return config
        except Exception as e:
            logger.error(f"Error loading configuration: {str(e)}")
            # Return default configuration
            return self.get_default_config()
    
    def get_default_config(self) -> Dict[str, Any]:
        """Get default configuration if S3 config is not available"""
        return {
            'protocol': 'http',
            'target_url': 'http://httpbin.org/get',
            'connections_per_instance': 100,
            'requests_per_second': 10,
            'duration_seconds': 3600,
            'ramp_up_seconds': 60
        }
    
    def create_clients(self):
        """Create protocol-specific client instances"""
        protocol = self.config.get('protocol', 'http').lower()
        target_url = self.config.get('target_url')
        connections = self.config.get('connections_per_instance', 100)
        
        logger.info(f"Creating {connections} {protocol} clients for {target_url}")
        
        # Select appropriate client class
        if protocol == 'http' or protocol == 'https':
            ClientClass = HTTPClient
        elif protocol == 'websocket' or protocol == 'ws' or protocol == 'wss':
            ClientClass = WebSocketClient
        elif protocol == 'tcp':
            ClientClass = TCPClient
        elif protocol == 'udp':
            ClientClass = UDPClient
        else:
            logger.error(f"Unsupported protocol: {protocol}")
            ClientClass = HTTPClient  # Fallback to HTTP
        
        # Create client instances
        for i in range(connections):
            try:
                client = ClientClass(
                    target_url=target_url,
                    client_id=f"{INSTANCE_ID}-{i}",
                    config=self.config
                )
                self.clients.append(client)
            except Exception as e:
                logger.error(f"Error creating client {i}: {str(e)}")
        
        logger.info(f"Created {len(self.clients)} clients")
    
    def ramp_up(self):
        """Gradually start clients (ramp-up phase)"""
        ramp_up_seconds = self.config.get('ramp_up_seconds', 60)
        total_clients = len(self.clients)
        
        if total_clients == 0:
            logger.warning("No clients to start")
            return
        
        if ramp_up_seconds == 0:
            # Start all clients immediately
            logger.info("Starting all clients immediately")
            for client in self.clients:
                client.start()
            return
        
        # Calculate delay between client starts
        delay = ramp_up_seconds / total_clients
        
        logger.info(f"Ramping up {total_clients} clients over {ramp_up_seconds} seconds")
        
        for i, client in enumerate(self.clients):
            if shutdown_event.is_set():
                logger.info("Shutdown requested during ramp-up")
                break
            
            client.start()
            
            if i < total_clients - 1:  # Don't sleep after last client
                time.sleep(delay)
            
            # Log progress every 10%
            if (i + 1) % max(1, total_clients // 10) == 0:
                progress = ((i + 1) / total_clients) * 100
                logger.info(f"Ramp-up progress: {progress:.1f}% ({i + 1}/{total_clients} clients)")
        
        logger.info("Ramp-up complete")
        self.running = True
    
    def collect_metrics(self) -> Dict[str, Any]:
        """Collect metrics from all clients"""
        metrics = {
            'active_connections': 0,
            'total_requests': 0,
            'successful_requests': 0,
            'failed_requests': 0,
            'total_response_time': 0,
            'response_times': [],
            'error_count': 0,
            'packet_loss_count': 0,
            'total_bytes_sent': 0,
            'total_bytes_received': 0
        }
        
        for client in self.clients:
            client_metrics = client.get_metrics()
            
            if client.is_connected():
                metrics['active_connections'] += 1
            
            metrics['total_requests'] += client_metrics.get('requests_sent', 0)
            metrics['successful_requests'] += client_metrics.get('successful_requests', 0)
            metrics['failed_requests'] += client_metrics.get('failed_requests', 0)
            
            response_times = client_metrics.get('response_times', [])
            metrics['response_times'].extend(response_times)
            
            metrics['error_count'] += client_metrics.get('errors', 0)
            metrics['packet_loss_count'] += client_metrics.get('packet_loss', 0)
            metrics['total_bytes_sent'] += client_metrics.get('bytes_sent', 0)
            metrics['total_bytes_received'] += client_metrics.get('bytes_received', 0)
        
        # Calculate derived metrics
        total_clients = len(self.clients)
        if total_clients > 0:
            metrics['connection_rate'] = (metrics['active_connections'] / total_clients) * 100
        
        if metrics['total_requests'] > 0:
            metrics['success_rate'] = (metrics['successful_requests'] / metrics['total_requests']) * 100
            metrics['error_rate'] = (metrics['failed_requests'] / metrics['total_requests']) * 100
        
        if metrics['response_times']:
            metrics['avg_response_time'] = sum(metrics['response_times']) / len(metrics['response_times'])
            metrics['min_response_time'] = min(metrics['response_times'])
            metrics['max_response_time'] = max(metrics['response_times'])
            
            # Calculate percentiles
            sorted_times = sorted(metrics['response_times'])
            metrics['p50_response_time'] = sorted_times[len(sorted_times) // 2]
            metrics['p95_response_time'] = sorted_times[int(len(sorted_times) * 0.95)]
            metrics['p99_response_time'] = sorted_times[int(len(sorted_times) * 0.99)]
        
        # Calculate throughput in MB/s
        metrics['throughput_mbps'] = (metrics['total_bytes_received'] / (1024 * 1024))
        
        # Packet loss percentage
        if metrics['total_requests'] > 0:
            metrics['packet_loss_pct'] = (metrics['packet_loss_count'] / metrics['total_requests']) * 100
        
        return metrics
    
    def publish_metrics(self):
        """Publish metrics to CloudWatch"""
        try:
            metrics = self.collect_metrics()
            
            # Publish to CloudWatch
            self.metrics_publisher.publish_metrics(metrics)
            
            # Log metrics
            logger.info(f"Metrics: Connections={metrics.get('active_connections', 0)}, "
                       f"RPS={metrics.get('total_requests', 0)}, "
                       f"AvgRT={metrics.get('avg_response_time', 0):.2f}ms, "
                       f"ErrorRate={metrics.get('error_rate', 0):.2f}%")
            
        except Exception as e:
            logger.error(f"Error publishing metrics: {str(e)}")
    
    def monitoring_loop(self):
        """Background thread for metrics collection and publishing"""
        logger.info("Starting monitoring loop")
        
        while not shutdown_event.is_set() and self.running:
            self.publish_metrics()
            time.sleep(10)  # Publish every 10 seconds
        
        logger.info("Monitoring loop stopped")
    
    def run(self):
        """Main run loop"""
        logger.info("Starting load generator")
        
        # Load configuration
        self.config = self.load_config()
        
        # Create clients
        self.create_clients()
        
        # Start monitoring thread
        monitor_thread = threading.Thread(target=self.monitoring_loop, daemon=True)
        monitor_thread.start()
        
        # Ramp up clients
        self.ramp_up()
        
        # Run for configured duration
        duration = self.config.get('duration_seconds', 3600)
        logger.info(f"Running test for {duration} seconds")
        
        # Wait for duration or shutdown signal
        shutdown_event.wait(timeout=duration)
        
        # Cleanup
        self.shutdown()
    
    def shutdown(self):
        """Graceful shutdown"""
        logger.info("Shutting down load generator")
        self.running = False
        
        # Publish final metrics
        self.publish_metrics()
        
        # Stop all clients
        logger.info("Stopping all clients")
        for client in self.clients:
            try:
                client.stop()
            except Exception as e:
                logger.error(f"Error stopping client: {str(e)}")
        
        logger.info("Load generator shutdown complete")


def signal_handler(signum, frame):
    """Handle shutdown signals"""
    logger.info(f"Received signal {signum}, initiating shutdown")
    shutdown_event.set()


def main():
    """Main entry point"""
    # Register signal handlers
    signal.signal(signal.SIGTERM, signal_handler)
    signal.signal(signal.SIGINT, signal_handler)
    
    # Create and run load generator
    generator = LoadGenerator()
    
    try:
        generator.run()
    except Exception as e:
        logger.error(f"Fatal error: {str(e)}", exc_info=True)
        sys.exit(1)
    
    logger.info("Load generator finished")
    sys.exit(0)


if __name__ == '__main__':
    main()
