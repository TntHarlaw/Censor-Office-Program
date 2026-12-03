import importlib
import sys
from pathlib import Path

if getattr(sys, "frozen", False):
	executable_directory = Path(sys.executable).resolve().parent
	PROJECT_ROOT = (
		executable_directory.parent
		if executable_directory.name.casefold() == "app files"
		else executable_directory
	)
else:
	PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "Checker Programs"))

Colleges_Checker = importlib.import_module("Colleges")
from gens_check_gui import GroupCheckWindow


class CollegeCheckWindow(GroupCheckWindow):
	def __init__(self, app, window):
		super().__init__(
			app,
			window,
			"college",
			Colleges_Checker.check_college_group,
			Colleges_Checker.parse_college_group_id,
		)
