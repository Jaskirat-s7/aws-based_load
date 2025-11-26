"""
WebSocket Protocol Client
Handles WebSocket load testing
"""
import websocket
import threading
import time
import logging
import json
from typing import Dict, Any, List
from collections import deque

logger = logging.getLogger(__name__)


class WebSocketClient:
    """WebSocket protocol client"""
    
    def __init__(self, target_url: str, client_id: str, config: Dict[str, Any]):
        self.target_url = target_url
        self.client_id = client_id
        self.config = config
        
        # Metrics
        self.messages_sent = 0
        self.messages_received = 0
        self.failed_messages = 0
        self.response_times = deque(maxlen=1000)
        self.errors = 0
        self.bytes_sent = 0
        self.bytes_received = 0
        self.connection_attempts = 0
        self.successful_connections = 0
        
        # State
        self.running = False
        self.connected = False
        self.thread = None
        self.ws = None
        
        # Configuration
        self.message_rate = config.get('messages_per_second', 1)
        self.message_payload = config.get('message_payload', {'type': 'ping', 'data': 'test'})
        self.auto_reconnect = config.get('auto_reconnect', True)
        
        # Pending messages for response time calculation
        self.pending_messages = {}
    
    def start(self):
        """Start the client thread"""
        if not self.running:
            self.running = True
            self.thread = threading.Thread(target=self._run_loop, daemon=True)
            self.thread.start()
            logger.debug(f"WebSocket client {self.client_id} started")
    
    def stop(self):
        """Stop the client"""
        self.running = False
        self.connected = False
        if self.ws:
            try:
                self.ws.close()
            except:
                pass
        if self.thread:
            self.thread.join(timeout=5)
        logger.debug(f"WebSocket client {self.client_id} stopped")
    
    def _run_loop(self):
        """Main client loop"""
        while self.running:
            try:
                self._connect()
                if self.connected:
                    self._communication_loop()
            except Exception as e:
                logger.error(f"Error in WebSocket client {self.client_id}: {str(e)}")
                self.errors += 1
                self.connected = False
            
            if self.running and self.auto_reconnect:
                time.sleep(5)  # Wait before reconnecting
    
    def _connect(self):
        """Connect to WebSocket server"""
        try:
            self.connection_attempts += 1
            logger.debug(f"Client {self.client_id} connecting to {self.target_url}")
            
            self.ws = websocket.WebSocketApp(
                self.target_url,
                on_message=self._on_message,
                on_error=self._on_error,
                on_close=self._on_close,
                on_open=self._on_open
            )
            
            # Run WebSocket in a separate thread
            ws_thread = threading.Thread(
                target=self.ws.run_forever,
                daemon=True
            )
            ws_thread.start()
            
            # Wait for connection
            timeout = 10
            waited = 0
            while not self.connected and waited < timeout and self.running:
                time.sleep(0.1)
                waited += 0.1
            
            if self.connected:
                self.successful_connections += 1
                logger.debug(f"Client {self.client_id} connected")
            else:
                logger.warning(f"Client {self.client_id} connection timeout")
                
        except Exception as e:
            logger.error(f"Connection error for client {self.client_id}: {str(e)}")
            self.errors += 1
            self.connected = False
    
    def _communication_loop(self):
        """Send messages while connected"""
        delay = 1.0 / self.message_rate if self.message_rate > 0 else 1.0
        
        while self.running and self.connected:
            try:
                self._send_message()
                time.sleep(delay)
            except Exception as e:
                logger.error(f"Error sending message: {str(e)}")
                self.errors += 1
                break
    
    def _send_message(self):
        """Send a WebSocket message"""
        if not self.connected or not self.ws:
            return
        
        try:
            # Prepare message
            message = json.dumps(self.message_payload)
            message_id = f"{self.client_id}-{self.messages_sent}"
            
            # Record send time
            send_time = time.time()
            self.pending_messages[message_id] = send_time
            
            # Send message
            self.ws.send(message)
            self.messages_sent += 1
            self.bytes_sent += len(message.encode())
            
        except Exception as e:
            logger.error(f"Error sending message: {str(e)}")
            self.failed_messages += 1
            self.connected = False
    
    def _on_message(self, ws, message):
        """Handle received message"""
        try:
            self.messages_received += 1
            self.bytes_received += len(message.encode())
            
            # Calculate response time if we can match it to a sent message
            if self.pending_messages:
                # For simplicity, match to oldest pending message
                message_id, send_time = next(iter(self.pending_messages.items()))
                response_time = (time.time() - send_time) * 1000
                self.response_times.append(response_time)
                del self.pending_messages[message_id]
                
        except Exception as e:
            logger.error(f"Error handling message: {str(e)}")
    
    def _on_error(self, ws, error):
        """Handle WebSocket error"""
        logger.error(f"WebSocket error for client {self.client_id}: {error}")
        self.errors += 1
    
    def _on_close(self, ws, close_status_code, close_msg):
        """Handle WebSocket close"""
        logger.debug(f"WebSocket closed for client {self.client_id}: {close_status_code} {close_msg}")
        self.connected = False
    
    def _on_open(self, ws):
        """Handle WebSocket open"""
        logger.debug(f"WebSocket opened for client {self.client_id}")
        self.connected = True
    
    def is_connected(self) -> bool:
        """Check if client is connected"""
        return self.connected
    
    def get_metrics(self) -> Dict[str, Any]:
        """Get current metrics"""
        # Clean up old pending messages (timeout after 30 seconds)
        current_time = time.time()
        timeout_threshold = 30
        self.pending_messages = {
            k: v for k, v in self.pending_messages.items()
            if current_time - v < timeout_threshold
        }
        
        return {
            'requests_sent': self.messages_sent,
            'successful_requests': self.messages_received,  # Approximate
            'failed_requests': self.failed_messages,
            'response_times': list(self.response_times),
            'errors': self.errors,
            'bytes_sent': self.bytes_sent,
            'bytes_received': self.bytes_received,
            'packet_loss': len(self.pending_messages),  # Messages not responded to
            'connection_attempts': self.connection_attempts,
            'successful_connections': self.successful_connections
        }
