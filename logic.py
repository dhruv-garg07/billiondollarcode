"""Lightweight entry point.
Call the runner in scripts/run_strategy.py for a basic run.
"""
if __name__ == "__main__":
    import sys
    from pathlib import Path
    p = Path(__file__).resolve().parents[0]
    sys.path.insert(0, str(p))
    # delegate to runner
    from scripts.run_strategy import main
    main()