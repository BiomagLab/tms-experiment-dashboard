#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Data logger for experiment data"""

import csv
from datetime import datetime
from pathlib import Path
from typing import Dict, Any


class DataLogger:
    """Handles logging of experiment data to CSV files."""
    
    def __init__(self, output_path: Path):
        """Initialize data logger.
        
        Args:
            output_path: Path to CSV file for logging
        """
        self.output_path = Path(output_path)
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
    
    def save_experiment_data(self, data: Dict[str, Any]) -> bool:
        """Saves experiment data to CSV file.
        
        Args:
            data: Dictionary with experiment data fields
            
        Returns:
            True if save was successful, False otherwise
        """
        try:
            timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            file_exists = self.output_path.exists()
            
            with open(self.output_path, 'a', newline='', encoding='utf-8') as f:
                writer = csv.writer(f)
                
                # Write header if file doesn't exist
                if not file_exists:
                    headers = ["Timestamp"] + list(data.keys())
                    writer.writerow(headers)
                
                # Write data row
                row = [timestamp] + list(data.values())
                writer.writerow(row)
            
            return True
        except Exception as e:
            print(f"Error while saving data: {e}")
            return False
