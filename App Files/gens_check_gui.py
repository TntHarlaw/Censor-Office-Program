import sys
sys.dont_write_bytecode = True

import importlib
import json
import queue
import sqlite3
import threading
import tkinter as tk
from datetime import datetime, timezone
from pathlib import Path
from tkinter import messagebox, ttk
from urllib.error import HTTPError, URLError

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

from history_store import GENS_CATEGORIES, save_check
from results_view import ResultsView

Gens_Checker = importlib.import_module("Gens")
check_group = Gens_Checker.check_group
parse_group_id = Gens_Checker.parse_group_id

# This file contains the GUI for the Gens check feature of the Roblox Group Checker application. It allows users to input a Gens name and a Roblox group ID or URL, run the check, and view the results in a structured format. The results are displayed in a tree view, showing the checked group roles, usernames, and reference group roles. The GUI also handles progress updates and error messages during the checking process.
class GensCheckWindow:
	def __init__(self, app, window):
		self.app = app
		self.window = window
		self.events = queue.Queue()
		self.database_root = PROJECT_ROOT / "Databases"
		self.current_check = None
		self.progress = None
		self.check_in_progress = False
		self.latest_progress = 0
		self.pending_result = None
		self.pending_error = None
		self._show_form()
		self.window.after(100, self._process_events)
# This class manages the Gens check window, handling user input, running the check in a separate thread, and updating the GUI with progress and results. It also manages the state of the application, including whether a check is in progress and any pending results or errors that need to be displayed when the window is shown.
	def show(self):
		if self.pending_result is not None:
			result, check_info, save_error = self.pending_result
			self.pending_result = None
			self._show_results(result, check_info)
			if save_error:
				messagebox.showerror(
					"History could not be saved",
					save_error,
					parent=self.window,
				)
		elif self.check_in_progress:
			self._show_form(restore_check=True)
		elif self.pending_error:
			error = self.pending_error
			self.pending_error = None
			self._show_form(restore_check=True, error=error)
		else:
			self._show_form()
# This class manages the Gens check window, handling user input, running the check in a separate thread, and updating the GUI with progress and results. It also manages the state of the application, including whether a check is in progress and any pending results or errors that need to be displayed when the window is shown.
	def _new_layout(self):
		self.window.title("Roblox Group Checker - Gens Check")
		self.window.geometry("1050x700")
		self.window.minsize(760, 480)
		if self.progress is not None and self.progress.winfo_exists():
			self.progress.stop()
		for child in self.window.winfo_children():
			child.destroy()
		self.progress = None
		frame = ttk.Frame(self.window, padding=16)
		frame.pack(fill="both", expand=True)
		content = ttk.Frame(frame)
		content.pack(fill="both", expand=True)
		footer = ttk.Frame(frame)
		footer.pack(fill="x", pady=(8, 0))
		self.main_menu_button = ttk.Button(
			footer, text="Main menu", command=self.app.show_main_menu
		)
		self.main_menu_button.pack(side="left")
		ttk.Button(footer, text="Exit", command=self.app.exit_all).pack(
			side="right"
		)
		return content
# This method sets up the main layout of the Gens check window, including the title, size, and footer buttons for navigation. It also ensures that any existing progress indicators are stopped and removed before creating a new layout. The content area is where the form or results will be displayed based on the current state of the application.
	def _show_form(self, restore_check=False, error=None):
		screen = self._new_layout()
		screen.columnconfigure(1, weight=1)
		ttk.Label(
			screen,
			text="New Gens check",
			font=("Segoe UI", 18, "bold"),
		).grid(row=0, column=0, columnspan=2, sticky="w")
		ttk.Label(
			screen,
			text=(
				"Enter the Gens name and group link, then choose its "
				"history subfolder."
			),
		).grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 20))

		gens_name = ""
		group_url = ""
		gens_category = ""
		if restore_check and self.current_check is not None:
			gens_name = self.current_check["gens_name"]
			group_url = self.current_check["group_url"]
			gens_category = self.current_check["gens_category"]
		self.gens_name_input = tk.StringVar(value=gens_name)
		self.group_input = tk.StringVar(value=group_url)
		self.gens_category_input = tk.StringVar(value=gens_category)
		ttk.Label(screen, text="Gens name:").grid(
			row=2, column=0, sticky="w", padx=(0, 8), pady=4
		)
		self.gens_name_entry = ttk.Entry(
			screen, textvariable=self.gens_name_input
		)
		self.gens_name_entry.grid(row=2, column=1, sticky="ew", pady=4)
		ttk.Label(screen, text="Group ID or URL:").grid(
			row=3, column=0, sticky="w", padx=(0, 8), pady=4
		)
		self.group_entry = ttk.Entry(screen, textvariable=self.group_input)
		self.group_entry.grid(row=3, column=1, sticky="ew", pady=4)
		self.group_entry.bind("<Return>", lambda _event: self.start_check())
		ttk.Label(screen, text="Gens subfolder:").grid(
			row=4, column=0, sticky="w", padx=(0, 8), pady=4
		)
		self.gens_category_entry = ttk.Combobox(
			screen,
			textvariable=self.gens_category_input,
			values=GENS_CATEGORIES,
			state="readonly",
		)
		self.gens_category_entry.grid(row=4, column=1, sticky="ew", pady=4)

		status_text = "Enter both fields to begin."
		if error:
			status_text = error
		elif self.check_in_progress:
			status_text = (
				f"Checking {self.latest_progress} members..."
				if self.latest_progress
				else "Loading group members..."
			)
		self.status = tk.StringVar(value=status_text)
		self.status_label = ttk.Label(screen, textvariable=self.status)
		self.status_label.grid(
			row=5, column=0, columnspan=2, sticky="w", pady=(16, 8)
		)
		self.progress = ttk.Progressbar(
			screen, mode="indeterminate", length=240
		)
		self.progress.grid(row=6, column=0, columnspan=2, sticky="w")
		if error:
			self.status_label.configure(foreground="#b00020")

		actions = ttk.Frame(screen)
		actions.grid(row=7, column=0, columnspan=2, sticky="e", pady=(24, 0))
		ttk.Button(
			actions,
			text="Review history",
			command=self.app.open_history_window,
		).pack(side="left", padx=(0, 8))
		self.check_button = ttk.Button(
			actions, text="Run check", command=self.start_check
		)
		self.check_button.pack(side="left")
		if self.check_in_progress:
			self.check_button.configure(state="disabled")
			self.gens_name_entry.configure(state="disabled")
			self.group_entry.configure(state="disabled")
			self.gens_category_entry.configure(state="disabled")
			self.progress.start(12)
		elif not error:
			self.gens_name_entry.focus_set()

	def start_check(self):
		gens_name = self.gens_name_input.get().strip()
		if not gens_name:
			messagebox.showerror(
				"Missing Gens name",
				"Enter a name for this Gens before starting the check.",
				parent=self.window,
			)
			return

		group_url = self.group_input.get().strip()
		group_id = parse_group_id(group_url)
		if group_id is None:
			messagebox.showerror(
				"Invalid group",
				"Please enter a valid Roblox group ID or group URL.",
				parent=self.window,
			)
			return

		gens_category = self.gens_category_input.get()
		if gens_category not in GENS_CATEGORIES:
			messagebox.showerror(
				"Missing Gens subfolder",
				"Choose a Gens subfolder before starting the check.",
				parent=self.window,
			)
			return

		self.current_check = {
			"gens_name": gens_name,
			"group_url": group_url,
			"group_id": group_id,
			"gens_category": gens_category,
		}
		self.check_in_progress = True
		self.latest_progress = 0
		self.check_button.configure(state="disabled")
		self.gens_name_entry.configure(state="disabled")
		self.group_entry.configure(state="disabled")
		self.gens_category_entry.configure(state="disabled")
		self.status_label.configure(foreground="")
		self.status.set("Loading group members...")
		self.progress.start(12)
		threading.Thread(
			target=self._run_check,
			args=(group_id,),
			daemon=True,
		).start()

	def _run_check(self, group_id):
		try:
			result = check_group(
				group_id,
				lambda checked, _skipped: self.events.put(("progress", checked)),
			)
		except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as error:
			self.events.put(("error", f"Roblox API request failed: {error}"))
			return
		self.events.put(("result", (group_id, result)))

	def _process_events(self):
		while True:
			try:
				event, data = self.events.get_nowait()
			except queue.Empty:
				break

			if event == "progress":
				self.latest_progress = data
				if self.app.current_page == "gens":
					self.status.set(f"Checking {data} members...")
			elif event == "error":
				self.check_in_progress = False
				if self.app.current_page == "gens":
					self._show_form(restore_check=True, error=data)
					messagebox.showerror(
						"Check failed", data, parent=self.window
					)
				else:
					self.pending_error = data
			else:
				group_id, result = data
				check_info = dict(self.current_check)
				save_error = None
				try:
					saved = save_check(
						self.database_root,
						group_id,
						check_info["gens_name"],
						check_info["group_url"],
						result,
						check_info["gens_category"],
					)
				except (OSError, sqlite3.Error) as error:
					check_info["checked_at"] = datetime.now(
						timezone.utc
					).isoformat(timespec="seconds")
					save_error = (
						"The check completed, but its results could not be "
						f"saved:\n{error}"
					)
				else:
					check_info.update(saved)
				self.check_in_progress = False
				if self.app.current_page == "gens":
					self._show_results(result, check_info)
					if save_error:
						messagebox.showerror(
							"History could not be saved",
							save_error,
							parent=self.window,
						)
				else:
					self.pending_result = (result, check_info, save_error)

		self.window.after(100, self._process_events)

	def _show_results(self, result, check_info):
		screen = self._new_layout()
		screen.columnconfigure(0, weight=1)
		screen.rowconfigure(3, weight=1)

		ttk.Label(
			screen,
			text=f"Gens check: {check_info['gens_name'] or 'Unnamed Gens'}",
			font=("Segoe UI", 18, "bold"),
		).grid(row=0, column=0, sticky="w")
		group_text = check_info["group_url"] or str(check_info["group_id"])
		ttk.Label(screen, text=f"Group: {group_text}").grid(
			row=1, column=0, sticky="w", pady=(4, 0)
		)
		ttk.Label(
			screen,
			text=f"Checked: {self._format_timestamp(check_info['checked_at'])}",
		).grid(row=2, column=0, sticky="w", pady=(4, 12))

		results = ResultsView(screen)
		results.grid(row=3, column=0, sticky="nsew")
		results.show_result(result)
		status_text = result["message"] or (
			f"Checked {result['checked_count']} members."
		)
		ttk.Label(screen, text=status_text).grid(
			row=4, column=0, sticky="w", pady=(12, 0)
		)

		actions = ttk.Frame(screen)
		actions.grid(row=5, column=0, sticky="e", pady=(12, 0))
		ttk.Button(
			actions, text="New Gens check", command=self._show_form
		).pack(side="left", padx=(0, 8))
		ttk.Button(
			actions,
			text="Review history",
			command=self.app.open_history_window,
		).pack(side="left")

	def _format_timestamp(self, timestamp):
		return datetime.fromisoformat(timestamp).astimezone().strftime(
			"%Y-%m-%d %H:%M:%S"
		)
