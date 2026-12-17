#!/bin/bash
# Script to run the UML generation experiment

set -e  # Exit on error

echo "Starting UML generation experiment..."

python -m uml_generator.tools.run_experiments

echo "Experiment completed!"