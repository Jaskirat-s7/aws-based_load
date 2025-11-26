"""
Configuration Validator
Validates test configuration files
"""
import yaml
import json
from typing import Dict, List
from pathlib import Path


class ConfigValidator:
    """Validates test configuration files"""
    
    REQUIRED_FIELDS = [
        'protocol',
        'target_url',
        'total_connections',
        'duration_seconds'
    ]
    
    VALID_PROTOCOLS = ['http', 'https', 'websocket', 'ws', 'wss', 'tcp', 'udp']
    
    def validate_file(self, config_file: str) -> tuple[bool, List[str]]:
        """
        Validate a configuration file
        
        Args:
            config_file: Path to configuration file
        
        Returns:
            Tuple of (is_valid, list_of_errors)
        """
        errors = []
        
        # Check file exists
        if not Path(config_file).exists():
            return False, [f"File not found: {config_file}"]
        
        # Load configuration
        try:
            with open(config_file, 'r') as f:
                if config_file.endswith('.yaml') or config_file.endswith('.yml'):
                    config = yaml.safe_load(f)
                else:
                    config = json.load(f)
        except Exception as e:
            return False, [f"Failed to parse file: {str(e)}"]
        
        # Validate required fields
        for field in self.REQUIRED_FIELDS:
            if field not in config:
                errors.append(f"Missing required field: {field}")
        
        # Validate protocol
        if 'protocol' in config:
            if config['protocol'].lower() not in self.VALID_PROTOCOLS:
                errors.append(f"Invalid protocol: {config['protocol']}. Must be one of {self.VALID_PROTOCOLS}")
        
        # Validate connections
        if 'total_connections' in config:
            if not isinstance(config['total_connections'], int) or config['total_connections'] <= 0:
                errors.append("total_connections must be a positive integer")
        
        # Validate duration
        if 'duration_seconds' in config:
            if not isinstance(config['duration_seconds'], int) or config['duration_seconds'] <= 0:
                errors.append("duration_seconds must be a positive integer")
        
        # Validate region distribution if present
        if 'region_distribution' in config:
            total_pct = sum(config['region_distribution'].values())
            if abs(total_pct - 100) > 0.1:  # Allow small floating point errors
                errors.append(f"region_distribution percentages must sum to 100 (got {total_pct})")
        
        return len(errors) == 0, errors


def main():
    """Command-line validator"""
    import sys
    import argparse
    
    parser = argparse.ArgumentParser(description='Validate configuration files')
    parser.add_argument('files', nargs='+', help='Configuration files to validate')
    
    args = parser.parse_args()
    
    validator = ConfigValidator()
    all_valid = True
    
    for config_file in args.files:
        print(f"\nValidating: {config_file}")
        is_valid, errors = validator.validate_file(config_file)
        
        if is_valid:
            print("  ✓ Valid")
        else:
            print("  ✗ Invalid")
            for error in errors:
                print(f"    - {error}")
            all_valid = False
    
    sys.exit(0 if all_valid else 1)


if __name__ == '__main__':
    main()
