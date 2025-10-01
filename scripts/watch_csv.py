import time
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
import subprocess # Use subprocess instead of os.system
from pathlib import Path

# Define relative paths based on this script's location
SCRIPT_DIR = Path(__file__).resolve().parent
RAW_DIR = SCRIPT_DIR / ".." / "data" / "raw"
CLEANED_CSV = SCRIPT_DIR / ".." / "data" / "cleaned" / "incidents_cleaned.csv"

class CSVHandler(FileSystemEventHandler):
    def on_created(self, event):
        if not event.is_directory and Path(event.src_path).suffix.lower() == ".csv":
            input_path = Path(event.src_path)
            print(f"\n--- New CSV detected: {input_path.name} ---")

            # --- 1. Run Validator ---
            print("Starting validation...")
            # We explicitly pass the input path and where the cleaned CSV goes
            validator_cmd = [
                "python",
                str(SCRIPT_DIR / "validator.py"),
                "--input", str(input_path),
                "--cleaned", str(CLEANED_CSV)
                # Note: 'python' here assumes your PATH or venv is set up correctly
            ]
            
            result = subprocess.run(validator_cmd, capture_output=True, text=True, cwd=SCRIPT_DIR)
            
            if result.returncode != 0:
                print(f"ERROR: Validator failed (Exit Code {result.returncode}). Aborting pipeline.")
                print(result.stderr)
                return

            print("Validation successful.")

            # --- 2. Run Converter ---
            print("Starting conversion...")
            converter_cmd = ["python", str(SCRIPT_DIR / "converter.py")]
            
            result = subprocess.run(converter_cmd, capture_output=True, text=True, cwd=SCRIPT_DIR)

            if result.returncode != 0:
                print(f"ERROR: Converter failed (Exit Code {result.returncode}).")
                print(result.stderr)
                return

            print("Conversion pipeline complete.")


if __name__ == "__main__":
    # Ensure the watcher path is absolute and correct
    watch_path = RAW_DIR
    print(f"Watching for new CSVs in {watch_path} ...")
    
    event_handler = CSVHandler()
    observer = Observer()
    observer.schedule(event_handler, str(watch_path), recursive=False)
    observer.start()
    
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
        print("Watcher stopped by user.")
    observer.join()