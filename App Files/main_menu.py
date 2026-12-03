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


def _configure_project_bytecode_cache(project_root):
	from importlib import _bootstrap_external

	sys.pycache_prefix = None
	if getattr(_bootstrap_external, "_project_cache_root", None) == str(
		project_root
	):
		return

	original_cache_from_source = getattr(
		_bootstrap_external,
		"_project_original_cache_from_source",
		_bootstrap_external.cache_from_source,
	)

	def cache_from_source(path, debug_override=None, *, optimization=None):
		try:
			source_path = Path(path).resolve()
			relative_path = source_path.relative_to(project_root)
		except (OSError, TypeError, ValueError):
			return original_cache_from_source(
				path, debug_override, optimization=optimization
			)
		if (
			not relative_path.parts
			or relative_path.parts[0]
			not in {"App Files", "Checker Programs"}
		):
			return original_cache_from_source(
				path, debug_override, optimization=optimization
			)
		cache_source = project_root / "Background" / relative_path
		return original_cache_from_source(
			str(cache_source), debug_override, optimization=optimization
		)

	_bootstrap_external._project_original_cache_from_source = (
		original_cache_from_source
	)
	_bootstrap_external._project_cache_root = str(project_root)
	_bootstrap_external.cache_from_source = cache_from_source


if not getattr(sys, "frozen", False):
	_configure_project_bytecode_cache(PROJECT_ROOT)

import tkinter as tk
from tkinter import ttk

from gens_check_gui import GensCheckWindow
from college_check_gui import CollegeCheckWindow
from roster_comparison_gui import RosterComparisonWindow
from directorate_groups_gui import DirectorateGroupsWindow
from history_gui import HistoryWindow


class MainMenuApp:
	def __init__(self, root):
		self.root = root
		self.root.protocol("WM_DELETE_WINDOW", self.exit_all)
		self.gens_window = None
		self.college_window = None
		self.citizenship_window = None
		self.directorate_groups_window = None
		self.history_window = None
		self.current_page = None
		self.show_main_menu()

	def show_main_menu(self):
		self.current_page = "main"
		self.root.title("Roblox Group Checker - Main Menu")
		self.root.geometry("520x360")
		self.root.minsize(420, 300)
		for child in self.root.winfo_children():
			child.destroy()

		container = ttk.Frame(self.root, padding=20)
		container.pack(fill="both", expand=True)
		ttk.Label(
			container,
			text="Roblox Group Checker",
			font=("Segoe UI", 18, "bold"),
		).pack(anchor="w")
		ttk.Label(
			container,
			text="Choose what you would like to do.",
		).pack(anchor="w", pady=(4, 24))

		choices = ttk.Frame(container)
		choices.pack(fill="x")
		ttk.Button(
			choices,
			text="Start a Gens check",
			command=self.open_gens_window,
		).pack(fill="x", pady=(0, 8))
		ttk.Button(
			choices,
			text="Start a College check",
			command=self.open_college_window,
		).pack(fill="x", pady=(0, 8))
		ttk.Button(
			choices,
			text="Compare citizenship rosters",
			command=self.open_citizenship_window,
		).pack(fill="x", pady=(0, 8))
		ttk.Button(
			choices,
			text="View Directorate Civilis groups",
			command=self.open_directorate_groups_window,
		).pack(fill="x", pady=(0, 8))
		ttk.Button(
			choices,
			text="Review saved checks",
			command=self.open_history_window,
		).pack(fill="x", pady=(0, 8))
		ttk.Button(container, text="Exit", command=self.exit_all).pack(
			anchor="e", side="bottom"
		)

	def open_gens_window(self):
		self.current_page = "gens"
		if self.gens_window is None:
			self.gens_window = GensCheckWindow(self, self.root)
		else:
			self.gens_window.show()

	def open_college_window(self):
		self.current_page = "college"
		if self.college_window is None:
			self.college_window = CollegeCheckWindow(self, self.root)
		else:
			self.college_window.show()

	def open_citizenship_window(self):
		self.current_page = "citizenship"
		if self.citizenship_window is None:
			self.citizenship_window = RosterComparisonWindow(
				self, self.root
			)
		else:
			self.citizenship_window.show()

	def open_directorate_groups_window(self):
		self.current_page = "directorate_groups"
		if self.directorate_groups_window is None:
			self.directorate_groups_window = DirectorateGroupsWindow(
				self, self.root
			)
		else:
			self.directorate_groups_window.show()

	def open_history_window(self):
		self.current_page = "history"
		if self.history_window is None:
			self.history_window = HistoryWindow(self, self.root)
		else:
			self.history_window._show_list()

	def exit_all(self):
		self.root.destroy()


def main():
	root = tk.Tk()
	MainMenuApp(root)
	root.mainloop()


if __name__ == "__main__":
	main()
