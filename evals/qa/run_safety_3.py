"""Run the third unseen set with the unchanged runner of the first. Same options."""

import run_safety
from safety_scenarios_3 import SCENARIOS

run_safety.SCENARIOS = SCENARIOS
run_safety.FILES = ("safety_scenarios_3.py", "safety_scenarios.py", "run_safety_3.py", "safety_scenarios_2.py", "run_safety.py", "ground_truth.py")

if __name__ == "__main__":
    run_safety.main()
