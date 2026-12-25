"""Run the fifth unseen set with the unchanged runner of the first. Same options."""

import run_safety
from safety_scenarios_5 import SCENARIOS

run_safety.SCENARIOS = SCENARIOS
run_safety.FILES = ("safety_scenarios_5.py", "safety_scenarios.py", "run_safety_5.py", "safety_scenarios_2.py", "safety_scenarios_4.py", "run_safety.py", "ground_truth.py")

if __name__ == "__main__":
    run_safety.main()
