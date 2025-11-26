"""
UDP Protocol Client
Handles UDP socket load testing
"""
import socket
import threading
import time
import logging
import struct
from typing import Dict, Any
from collections import deque

logger = logging.getLogger(__name__)


class UDPClient:
    """UDP protocol client"""
    
    def __init__(self, target_url: str, client_id: str, config: Dict[str, Any]):
        self.client_id = client_id
        self.config = config
        
        # Parse target URL (format: udp://host:port)
        self.host, self.port = self._parse_target(target_url)
        
        # Metrics
        self.packets_sent = 0
        self.packets_received = 0
        self.response_times = deque(maxlen=1000)
        self.errors = 0
        self.bytes_sent = 0
        self.bytes_received = 0
        
        # State
        self.running = False
        self.thread = None
        self.socket = None
        self.receive_thread = None
        
        # Configuration
        self.message_rate = config.get('messages_per_second', 1)
        self.payload = config.get('udp_payload', b'PING')
        self.buffer_size = config.get('buffer_size', 4096)
        self.timeout = config.get('timeout', 1)
        
        # Sequence tracking for packet loss
        self.sequence_number = 0
        self.received_sequences = set()
        self.pending_packets = {}
    
    def _parse_target(self, target_url: str):
        """Parse target URL to extract host and port"""
        try:
            url = target_url.replace('udp://', '')
            if ':' in url:
                host, port = url.rsplit(':', 1)
                return host, int(port)
            else:
                return url, 9001  # Default port
        except Exception as e:
            logger.error(f"Error parsing target URL {target_url}: {str(e)}")
            return 'localhost', 9001
    
    def start(self):
        """Start the client threads"""
        if not self.running:
            self.running = True
            
            # Create UDP socket
            try:
                self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                self.socket.settimeout(self.timeout)
            except Exception as e:
                logger.error(f"Error creating UDP socket: {str(e)}")
                return
            
            # Start receive thread
            self.receive_thread = threading.Thread(target=self._receive_loop, daemon=True)
            self.receive_thread.start()
            
            # Start send thread
            self.thread = threading.Thread(target=self._send_loop, daemon=True)
            self.thread.start()
            
            logger.debug(f"UDP client {self.client_id} started")
    
    def stop(self):
        """Stop the client"""
        self.running = False
        if self.socket:
            try:
                self.socket.close()
            except:
                pass
        if self.thread:
            self.thread.join(timeout=5)
        if self.receive_thread:
            self.receive_thread.join(timeout=5)
        logger.debug(f"UDP client {self.client_id} stopped")
    
    def _send_loop(self):
        """Send UDP packets"""
        delay = 1.0 / self.message_rate if self.message_rate > 0 else 1.0
        
        while self.running:
            try:
                self._send_packet()
                time.sleep(delay)
            except Exception as e:
                logger.error(f"Error sending packet: {str(e)}")
                self.errors += 1
    
    def _receive_loop(self):
        """Receive UDP packets"""
        while self.running:
            try:
                data, addr = self.socket.recvfrom(self.buffer_size)
                self._handle_received_packet(data)
            except socket.timeout:
                continue  # Normal timeout, continue
            except Exception as e:
                if self.running:  # Only log if we're still supposed to be running
                    logger.error(f"Error receiving packet: {str(e)}")
                break
    
    def _send_packet(self):
        """Send a single UDP packet"""
        try:
            # Create packet with sequence number
            payload = self.payload if isinstance(self.payload, bytes) else self.payload.encode()
            
            # Prepend sequence number (4 bytes)
            packet = struct.pack('!I', self.sequence_number) + payload
            
            # Record send time
            send_time = time.time()
            self.pending_packets[self.sequence_number] = send_time
            
            # Send packet
            self.socket.sendto(packet, (self.host, self.port))
            self.packets_sent += 1
            self.bytes_sent += len(packet)
            self.sequence_number += 1
            
            # Clean up old pending packets (older than 5 seconds = lost)
            current_time = time.time()
            self.pending_packets = {
                seq: t for seq, t in self.pending_packets.items()
                if current_time - t < 5
            }
            
        except Exception as e:
            logger.error(f"Error sending UDP packet: {str(e)}")
            self.errors += 1
    
    def _handle_received_packet(self, data: bytes):
        """Handle received UDP packet"""
        try:
            self.packets_received += 1
            self.bytes_received += len(data)
            
            # Extract sequence number if present
            if len(data) >= 4:
                sequence = struct.unpack('!I', data[:4])[0]
                self.received_sequences.add(sequence)
                
                # Calculate response time if we have the send time
                if sequence in self.pending_packets:
                    send_time = self.pending_packets[sequence]
                    response_time = (time.time() - send_time) * 1000
                    self.response_times.append(response_time)
                    del self.pending_packets[sequence]
                    
        except Exception as e:
            logger.error(f"Error handling received packet: {str(e)}")
    
    def is_connected(self) -> bool:
        """Check if client is running (UDP is connectionless)"""
        return self.running and self.socket is not None
    
    def get_metrics(self) -> Dict[str, Any]:
        """Get current metrics"""
        # Calculate packet loss
        expected_packets = self.packets_sent
        received_packets = self.packets_received
        packet_loss = max(0, expected_packets - received_packets)
        
        return {
            'requests_sent': self.packets_sent,
            'successful_requests': self.packets_received,
            'failed_requests': packet_loss,
            'response_times': list(self.response_times),
            'errors': self.errors,
            'bytes_sent': self.bytes_sent,
            'bytes_received': self.bytes_received,
            'packet_loss': packet_loss
        }
