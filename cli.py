#!/usr/bin/env python3
"""
CLI Tool for AWS Distributed Load Testing Platform
Main command-line interface for managing load tests
"""
import argparse
import boto3
import yaml
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, Any

# Color codes for terminal output
class Colors:
    HEADER = '\033[95m'
    OKBLUE = '\033[94m'
    OKCYAN = '\033[96m'
    OKGREEN = '\033[92m'
    WARNING = '\033[93m'
    FAIL = '\033[91m'
    ENDC = '\033[0m'
    BOLD = '\033[1m'


class LoadTestCLI:
    """Command-line interface for load testing platform"""
    
    def __init__(self, stack_name: str = 'loadtest-platform'):
        self.stack_name = stack_name
        self.lambda_client = boto3.client('lambda', region_name='us-east-1')
        self.s3 = boto3.client('s3', region_name='us-east-1')
        account_id = boto3.client('sts').get_caller_identity()['Account']
        self.config_bucket = f'{stack_name}-config-{account_id}'
        self.results_bucket = f'{stack_name}-results-{account_id}'
    
    def run_test(self, scenario_file: str, **kwargs):
        """Start a load test"""
        print(f"{Colors.HEADER}Starting Load Test{Colors.ENDC}")
        print("=" * 60)
        
        # Load scenario configuration
        with open(scenario_file, 'r') as f:
            config = yaml.safe_load(f)
        
        # Override with CLI parameters
        if kwargs.get('connections'):
            config['total_connections'] = kwargs['connections']
        if kwargs.get('duration'):
            config['duration_seconds'] = kwargs['duration']
        if kwargs.get('target_url'):
            config['target_url'] = kwargs['target_url']
        
        # Generate test ID
        test_id = f"test-{datetime.utcnow().strftime('%Y%m%d-%H%M%S')}"
        
        print(f"Test ID: {Colors.OKBLUE}{test_id}{Colors.ENDC}")
        print(f"Scenario: {config.get('name', 'Unknown')}")
        print(f"Protocol: {config.get('protocol', 'http')}")
        print(f"Target: {config.get('target_url', 'N/A')}")
        print(f"Connections: {config.get('total_connections', 0)}")
        print(f"Duration: {config.get('duration_seconds', 0)}s")
        print("=" * 60)
        
        # Upload configuration to S3
        self.s3.put_object(
            Bucket=self.config_bucket,
            Key='active_test_config.yaml',
            Body=json.dumps(config, indent=2)
        )
        
        # Invoke orchestrator Lambda
        payload = {
            'action': 'start',
            'test_id': test_id,
            'config': config
        }
        
        try:
            response = self.lambda_client.invoke(
                FunctionName=f'{self.stack_name}-test-orchestrator',
                InvocationType='RequestResponse',
                Payload=json.dumps(payload)
            )
            
            result = json.loads(response['Payload'].read())
            
            if response['StatusCode'] == 200:
                print(f"\n{Colors.OKGREEN}✓ Test started successfully!{Colors.ENDC}")
                print(f"\nTest ID: {test_id}")
                print(f"Monitor at: https://console.aws.amazon.com/cloudwatch/")
                
                if kwargs.get('wait'):
                    self.monitor_test(test_id, config.get('duration_seconds', 3600))
            else:
                print(f"\n{Colors.FAIL}✗ Failed to start test{Colors.ENDC}")
                print(result)
        
        except Exception as e:
            print(f"\n{Colors.FAIL}✗ Error: {str(e)}{Colors.ENDC}")
            sys.exit(1)
    
    def stop_test(self, test_id: str):
        """Stop a running test"""
        print(f"{Colors.WARNING}Stopping Test: {test_id}{Colors.ENDC}")
        
        payload = {
            'action': 'stop',
            'test_id': test_id
        }
        
        try:
            response = self.lambda_client.invoke(
                FunctionName=f'{self.stack_name}-test-orchestrator',
                InvocationType='RequestResponse',
                Payload=json.dumps(payload)
            )
            
            print(f"{Colors.OKGREEN}✓ Test stopped{Colors.ENDC}")
        
        except Exception as e:
            print(f"{Colors.FAIL}✗ Error: {str(e)}{Colors.ENDC}")
    
    def get_status(self, test_id: str):
        """Get test status"""
        payload = {
            'action': 'status',
            'test_id': test_id
        }
        
        try:
            response = self.lambda_client.invoke(
                FunctionName=f'{self.stack_name}-test-orchestrator',
                InvocationType='RequestResponse',
                Payload=json.dumps(payload)
            )
            
            result = json.loads(response['Payload'].read())
            body = json.loads(result.get('body', '{}'))
            
            print(f"\n{Colors.HEADER}Test Status: {test_id}{Colors.ENDC}")
            print("=" * 60)
            print(f"Status: {body.get('status', 'unknown')}")
            print(f"Start Time: {body.get('start_time', 'N/A')}")
            print(f"End Time: {body.get('end_time', 'N/A')}")
            
            instance_status = body.get('instance_status', {})
            print(f"\nRegional Instances:")
            for region, status in instance_status.items():
                print(f"  {region}: {status.get('in_service_count', 0)} instances")
            print("=" * 60)
        
        except Exception as e:
            print(f"{Colors.FAIL}✗ Error: {str(e)}{Colors.ENDC}")
    
    def monitor_test(self, test_id: str, duration: int):
        """Monitor test progress"""
        print(f"\n{Colors.OKCYAN}Monitoring test (Ctrl+C to exit)...{Colors.ENDC}\n")
        
        start_time = time.time()
        
        try:
            while time.time() - start_time < duration:
                self.get_status(test_id)
                time.sleep(30)  # Update every 30 seconds
        except KeyboardInterrupt:
            print(f"\n{Colors.WARNING}Monitoring stopped{Colors.ENDC}")
    
    def list_results(self):
        """List test results"""
        try:
            response = self.s3.list_objects_v2(
                Bucket=self.results_bucket,
                Delimiter='/'
            )
            
            print(f"\n{Colors.HEADER}Test Results{Colors.ENDC}")
            print("=" * 60)
            
            for prefix in response.get('CommonPrefixes', []):
                test_folder = prefix['Prefix'].rstrip('/')
                print(f"  {test_folder}")
            
            print("=" * 60)
        
        except Exception as e:
            print(f"{Colors.FAIL}✗ Error: {str(e)}{Colors.ENDC}")
    
    def get_cost_report(self):
        """Get latest cost report"""
        try:
            response = self.s3.get_object(
                Bucket=self.results_bucket,
                Key='cost-reports/latest.json'
            )
            
            report = json.loads(response['Body'].read())
            
            print(f"\n{Colors.HEADER}Cost Report{Colors.ENDC}")
            print("=" * 60)
            
            summary = report.get('summary', {})
            print(f"Total Cost: ${summary.get('total_estimated_cost', 0):.4f}")
            print(f"Hourly Rate: ${summary.get('current_hourly_rate', 0):.4f}/hr")
            print(f"Total Instances: {summary.get('total_instances', 0)}")
            
            print(f"\nBy Region:")
            for region, data in report.get('by_region', {}).items():
                print(f"  {region}: ${data.get('cost', 0):.4f} ({data.get('instances', 0)} instances)")
            
            recommendations = report.get('optimization_recommendations', [])
            if recommendations:
                print(f"\n{Colors.WARNING}Optimization Recommendations:{Colors.ENDC}")
                for rec in recommendations[:5]:  # Show top 5
                    print(f"  • {rec.get('message', 'N/A')}")
            
            print("=" * 60)
        
        except Exception as e:
            print(f"{Colors.FAIL}✗ Error: {str(e)}{Colors.ENDC}")


def main():
    parser = argparse.ArgumentParser(
        description='AWS Distributed Load Testing Platform CLI',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Run a load test
  %(prog)s run-test --scenario configs/test_scenarios/basic_http.yaml
  
  # Run with custom parameters
  %(prog)s run-test --scenario configs/test_scenarios/basic_http.yaml --connections 1000 --duration 3600
  
  # Stop a running test
  %(prog)s stop-test --test-id test-20231126-120000
  
  # Get test status
  %(prog)s status --test-id test-20231126-120000
  
  # View cost report
  %(prog)s cost-report
        """
    )
    
    parser.add_argument('--stack-name', default='loadtest-platform', help='Stack name')
    
    subparsers = parser.add_subparsers(dest='command', help='Command to execute')
    
    # Run test command
    run_parser = subparsers.add_parser('run-test', help='Start a load test')
    run_parser.add_argument('--scenario', required=True, help='Test scenario file')
    run_parser.add_argument('--connections', type=int, help='Override total connections')
    run_parser.add_argument('--duration', type=int, help='Override duration (seconds)')
    run_parser.add_argument('--target-url', help='Override target URL')
    run_parser.add_argument('--wait', action='store_true', help='Wait and monitor test')
    
    # Stop test command
    stop_parser = subparsers.add_parser('stop-test', help='Stop a running test')
    stop_parser.add_argument('--test-id', required=True, help='Test ID to stop')
    
    # Status command
    status_parser = subparsers.add_parser('status', help='Get test status')
    status_parser.add_argument('--test-id', required=True, help='Test ID')
    
    # List results command
    subparsers.add_parser('list-results', help='List test results')
    
    # Cost report command
    subparsers.add_parser('cost-report', help='View cost report')
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        sys.exit(1)
    
    cli = LoadTestCLI(args.stack_name)
    
    if args.command == 'run-test':
        cli.run_test(
            args.scenario,
            connections=args.connections,
            duration=args.duration,
            target_url=args.target_url,
            wait=args.wait
        )
    elif args.command == 'stop-test':
        cli.stop_test(args.test_id)
    elif args.command == 'status':
        cli.get_status(args.test_id)
    elif args.command == 'list-results':
        cli.list_results()
    elif args.command == 'cost-report':
        cli.get_cost_report()


if __name__ == '__main__':
    main()
