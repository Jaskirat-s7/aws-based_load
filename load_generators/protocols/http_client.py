"""
HTTP/HTTPS Protocol Client
Handles HTTP and HTTPS load testing
"""
import requests
import threading
import time
import logging
from typing import Dict, Any, List
from collections import deque

logger = logging.getLogger(__name__)


class HTTPClient:
    """HTTP/HTTPS protocol client"""
    
    def __init__(self, target_url: str, client_id: str, config: Dict[str, Any]):
        self.target_url = target_url
        self.client_id = client_id
        self.config = config
        
        # Metrics
        self.requests_sent = 0
        self.successful_requests = 0
        self.failed_requests = 0
        self.response_times = deque(maxlen=1000)  # Keep last 1000 response times
        self.errors = 0
        self.bytes_sent = 0
        self.bytes_received = 0
        
        # State
        self.running = False
        self.thread = None
        self.session = requests.Session()
        
        # Configuration
        self.method = config.get('http_method', 'GET').upper()
        self.headers = config.get('headers', {})
        self.data = config.get('data')
        self.timeout = config.get('timeout', 30)
        self.requests_per_second = config.get('requests_per_second', 1)
        
        # Keep-alive for connection reuse
        self.session.headers.update(self.headers)
    
    def start(self):
        """Start the client thread"""
        if not self.running:
            self.running = True
            self.thread = threading.Thread(target=self._run_loop, daemon=True)
            self.thread.start()
            logger.debug(f"HTTP client {self.client_id} started")
    
    def stop(self):
        """Stop the client"""
        self.running = False
        if self.thread:
            self.thread.join(timeout=5)
        self.session.close()
        logger.debug(f"HTTP client {self.client_id} stopped")
    
    def _run_loop(self):
        """Main client loop"""
        delay = 1.0 / self.requests_per_second if self.requests_per_second > 0 else 1.0
        
        while self.running:
            try:
                self._send_request()
                time.sleep(delay)
            except Exception as e:
                logger.error(f"Error in client {self.client_id}: {str(e)}")
                self.errors += 1
                time.sleep(1)  # Back off on error
    
    def _send_request(self):
        """Send a single HTTP request"""
        start_time = time.time()
        
        try:
            # Send request
            if self.method == 'GET':
                response = self.session.get(
                    self.target_url,
                    timeout=self.timeout
                )
            elif self.method == 'POST':
                response = self.session.post(
                    self.target_url,
                    data=self.data,
                    timeout=self.timeout
                )
            elif self.method == 'PUT':
                response = self.session.put(
                    self.target_url,
                    data=self.data,
                    timeout=self.timeout
                )
            else:
                response = self.session.request(
                    self.method,
                    self.target_url,
                    data=self.data,
                    timeout=self.timeout
                )
            
            # Calculate response time
            response_time = (time.time() - start_time) * 1000  # Convert to ms
            self.response_times.append(response_time)
            
            # Update metrics
            self.requests_sent += 1
            
            if response.status_code < 400:
                self.successful_requests += 1
            else:
                self.failed_requests += 1
            
            # Track bytes
            if self.data:
                self.bytes_sent += len(str(self.data).encode())
            self.bytes_received += len(response.content)
            
        except requests.exceptions.Timeout:
            self.failed_requests += 1
            self.requests_sent += 1
            logger.warning(f"Request timeout for client {self.client_id}")
        except requests.exceptions.RequestException as e:
            self.failed_requests += 1
            self.requests_sent += 1
            self.errors += 1
            logger.error(f"Request error for client {self.client_id}: {str(e)}")
    
    def is_connected(self) -> bool:
        """Check if client is connected (for HTTP, always true if running)"""
        return self.running
    
    def get_metrics(self) -> Dict[str, Any]:
        """Get current metrics"""
        return {
            'requests_sent': self.requests_sent,
            'successful_requests': self.successful_requests,
            'failed_requests': self.failed_requests,
            'response_times': list(self.response_times),
            'errors': self.errors,
            'bytes_sent': self.bytes_sent,
            'bytes_received': self.bytes_received,
            'packet_loss': 0  # Not applicable for HTTP
        }
