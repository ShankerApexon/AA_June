import json
import shutil
import sys
from pathlib import Path


def cleanup_completed_workflows(workflows_dir: Path = None, email: str = None):
    if workflows_dir is None:
        workflows_dir = Path("generated_artifacts") / "workflows"
        if not workflows_dir.exists():
            workflows_dir = Path("backend") / "generated_artifacts" / "workflows"
    if not workflows_dir.exists():
        print(f"Workflows directory not found: {workflows_dir}")
        return
    print(f"Scanning workflows directory: {workflows_dir}")
    deleted_count = 0
    deleted_folders = []
    errors = []
    for workflow_folder in workflows_dir.iterdir():
        if not workflow_folder.is_dir():
            continue
        workflow_state_file = workflow_folder / "workflow_state.json"
        if not workflow_state_file.exists():
            continue
        try:
            with open(workflow_state_file, "r", encoding="utf-8") as f:
                state = json.load(f)
            status = state.get("status", "")
            agent5_output = state.get("agents", {}).get("agent5", {}).get("output", {})
            state_email = state.get("email", "")
            if email and state_email != email:
                continue
            if status in ["completed", "agent5_completed"] or agent5_output.get(
                "zip_file"
            ):
                try:
                    shutil.rmtree(workflow_folder)
                    deleted_count += 1
                    deleted_folders.append(str(workflow_folder.name))
                    print(f"  ✓ Deleted: {workflow_folder.name}")
                except Exception as e:
                    error_msg = f"  ✗ Error deleting {workflow_folder.name}: {str(e)}"
                    errors.append(error_msg)
                    print(error_msg)
        except Exception as e:
            error_msg = f"  ✗ Error reading {workflow_folder.name}: {str(e)}"
            errors.append(error_msg)
            print(error_msg)
    print(f"\n{'=' * 60}")
    print("Cleanup completed!")
    print(f"Deleted: {deleted_count} workflow folder(s)")
    if deleted_folders:
        print(f"Deleted folders: {', '.join(deleted_folders[:10])}")
        if len(deleted_folders) > 10:
            print(f"... and {len(deleted_folders) - 10} more")
    if errors:
        print(f"Errors: {len(errors)}")
    print(f"{'=' * 60}")


if __name__ == "__main__":
    email = None
    if len(sys.argv) > 1:
        email = sys.argv[1]
    cleanup_completed_workflows(email=email)
