"""
TCP Protocol Client
Handles TCP socket load testing
"""
import socket
import threading
import time
import logging
from typing import Dict, Any
from collections import deque

logger = logging.getLogger(__name__)


class TCPClient:
    """TCP protocol client"""
    
    def __init__(self, target_url: str, client_id: str, config: Dict[str, Any]):
        self.client_id = client_id
        self.config = config
        
        # Parse target URL (format: tcp://host:port)
        self.host, self.port = self._parse_target(target_url)
        
        # Metrics
        self.packets_sent = 0
        self.packets_received = 0
        self.failed_packets = 0
        self.response_times = deque(maxlen=1000)
        self.errors = 0
        self.bytes_sent = 0
        self.bytes_received = 0
        
        # State
        self.running = False
        self.connected = False
        self.thread = None
        self.socket = None
        
        # Configuration
        self.message_rate = config.get('messages_per_second', 1)
        self.payload = config.get('tcp_payload', b'PING\n')
        self.buffer_size = config.get('buffer_size', 4096)
        self.timeout = config.get('timeout', 5)
    
    def _parse_target(self, target_url: str):
        """Parse target URL to extract host and port"""
        try:
            # Remove protocol prefix
            url = target_url.replace('tcp://', '')
            
            # Split host and port
            if ':' in url:
                host, port = url.rsplit(':', 1)
                return host, int(port)
            else:
                return url, 9000  # Default port
        except Exception as e:
            logger.error(f"Error parsing target URL {target_url}: {str(e)}")
            return 'localhost', 9000
    
    def start(self):
        """Start the client thread"""
        if not self.running:
            self.running = True
            self.thread = threading.Thread(target=self._run_loop, daemon=True)
            self.thread.start()
            logger.debug(f"TCP client {self.client_id} started")
    
    def stop(self):
        """Stop the client"""
        self.running = False
        self.connected = False
        if self.socket:
            try:
                self.socket.close()
            except:
                pass
        if self.thread:
            self.thread.join(timeout=5)
        logger.debug(f"TCP client {self.client_id} stopped")
    
    def _run_loop(self):
        """Main client loop"""
        while self.running:
            try:
                self._connect()
                if self.connected:
                    self._communication_loop()
            except Exception as e:
                logger.error(f"Error in TCP client {self.client_id}: {str(e)}")
                self.errors += 1
                self.connected = False
            
            if self.running:
                time.sleep(5)  # Wait before reconnecting
    
    def _connect(self):
        """Connect to TCP server"""
        try:
            logger.debug(f"Client {self.client_id} connecting to {self.host}:{self.port}")
            
            self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.socket.settimeout(self.timeout)
            self.socket.connect((self.host, self.port))
            
            self.connected = True
            logger.debug(f"Client {self.client_id} connected")
            
        except Exception as e:
            logger.error(f"TCP connection error for client {self.client_id}: {str(e)}")
            self.errors += 1
            self.connected = False
    
    def _communication_loop(self):
        """Send messages while connected"""
        delay = 1.0 / self.message_rate if self.message_rate > 0 else 1.0
        
        while self.running and self.connected:
            try:
                self._send_receive()
                time.sleep(delay)
            except Exception as e:
                logger.error(f"Error in communication: {str(e)}")
                self.errors += 1
                self.connected = False
                break
    
    def _send_receive(self):
        """Send TCP packet and receive response"""
        if not self.connected or not self.socket:
            return
        
        try:
            start_time = time.time()
            
            # Send data
            payload = self.payload if isinstance(self.payload, bytes) else self.payload.encode()
            self.socket.sendall(payload)
            self.packets_sent += 1
            self.bytes_sent += len(payload)
            
            # Receive response
            try:
                response = self.socket.recv(self.buffer_size)
                if response:
                    self.packets_received += 1
                    self.bytes_received += len(response)
                    
                    # Calculate response time
                    response_time = (time.time() - start_time) * 1000
                    self.response_times.append(response_time)
                else:
                    # Connection closed
                    self.connected = False
                    
            except socket.timeout:
                self.failed_packets += 1
                
        except Exception as e:
            logger.error(f"Error sending/receiving: {str(e)}")
            self.failed_packets += 1
            self.connected = False
    
    def is_connected(self) -> bool:
        """Check if client is connected"""
        return self.connected
    
    def get_metrics(self) -> Dict[str, Any]:
        """Get current metrics"""
        packet_loss = self.packets_sent - self.packets_received
        
        return {
            'requests_sent': self.packets_sent,
            'successful_requests': self.packets_received,
            'failed_requests': self.failed_packets,
            'response_times': list(self.response_times),
            'errors': self.errors,
            'bytes_sent': self.bytes_sent,
            'bytes_received': self.bytes_received,
            'packet_loss': packet_loss
        }
