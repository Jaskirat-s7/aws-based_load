"""
Metrics Formatting Utilities
Format metrics data for display and reporting
"""
from typing import Dict, Any
from datetime import datetime


def format_bytes(bytes_value: int) -> str:
    """Format bytes to human-readable string"""
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if bytes_value < 1024.0:
            return f"{bytes_value:.2f} {unit}"
        bytes_value /= 1024.0
    return f"{bytes_value:.2f} PB"


def format_duration(seconds: int) -> str:
    """Format duration in seconds to human-readable string"""
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    
    parts = []
    if hours > 0:
        parts.append(f"{hours}h")
    if minutes > 0:
        parts.append(f"{minutes}m")
    if secs > 0 or not parts:
        parts.append(f"{secs}s")
    
    return " ".join(parts)


def format_metrics_summary(metrics: Dict[str, Any]) -> str:
    """Format metrics dictionary to readable summary"""
    lines = []
    lines.append("=" * 60)
    lines.append("METRICS SUMMARY")
    lines.append("=" * 60)
    
    if 'active_connections' in metrics:
        lines.append(f"Active Connections: {metrics['active_connections']}")
    
    if 'total_requests' in metrics:
        lines.append(f"Total Requests: {metrics['total_requests']}")
    
    if 'success_rate' in metrics:
        lines.append(f"Success Rate: {metrics['success_rate']:.2f}%")
    
    if 'error_rate' in metrics:
        lines.append(f"Error Rate: {metrics['error_rate']:.2f}%")
    
    if 'avg_response_time' in metrics:
        lines.append(f"Avg Response Time: {metrics['avg_response_time']:.2f} ms")
    
    if 'p95_response_time' in metrics:
        lines.append(f"P95 Response Time: {metrics['p95_response_time']:.2f} ms")
    
    if 'p99_response_time' in metrics:
        lines.append(f"P99 Response Time: {metrics['p99_response_time']:.2f} ms")
    
    if 'throughput_mbps' in metrics:
        lines.append(f"Throughput: {metrics['throughput_mbps']:.2f} MB/s")
    
    if 'packet_loss_pct' in metrics:
        lines.append(f"Packet Loss: {metrics['packet_loss_pct']:.2f}%")
    
    lines.append("=" * 60)
    
    return "\n".join(lines)


def metrics_to_csv_row(metrics: Dict[str, Any]) -> str:
    """Convert metrics to CSV row"""
    timestamp = metrics.get('timestamp', datetime.utcnow().isoformat())
    
    fields = [
        timestamp,
        str(metrics.get('active_connections', 0)),
        str(metrics.get('total_requests', 0)),
        str(metrics.get('success_rate', 0)),
        str(metrics.get('error_rate', 0)),
        str(metrics.get('avg_response_time', 0)),
        str(metrics.get('throughput_mbps', 0)),
        str(metrics.get('packet_loss_pct', 0))
    ]
    
    return ",".join(fields)


def get_csv_header() -> str:
    """Get CSV header for metrics"""
    return "timestamp,active_connections,total_requests,success_rate,error_rate,avg_response_time,throughput_mbps,packet_loss_pct"
