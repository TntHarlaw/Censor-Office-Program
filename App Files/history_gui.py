import sys

import sqlite3
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, ttk

if getattr(sys, "frozen", False):
	executable_directory = Path(sys.executable).resolve().parent
	PROJECT_ROOT = (
		executable_directory.parent
		if executable_directory.name.casefold() == "app files"
		else executable_directory
	)
else:
	PROJECT_ROOT = Path(__file__).resolve().parent.parent
from history_store import (
	COLLEGE_CATEGORIES,
	GENS_CATEGORIES,
	delete_check,
	get_check,
	list_checks,
)
from citizenship_history import (
	delete_comparison,
	get_comparison,
	list_comparisons,
)
from results_view import ResultsView
from roster_comparison_gui import CitizenshipComparisonView

# This class manages the history window, allowing users to view, delete, and navigate through saved Gens check results. It provides a structured layout for displaying the history of checks, including categories and individual check entries, and handles user interactions such as viewing details or deleting entries.
class HistoryWindow:
	def __init__(self, app, window):
		self.app = app
		self.window = window
		self.database_root = PROJECT_ROOT / "Databases"
		self._show_list()
# This method sets up the main layout of the history window, including the title, size, and footer buttons for navigation. It also ensures that any existing widgets are removed before creating a new layout.
	def _new_layout(self):
		self.window.title("Roblox Group Checker - History")
		self.window.geometry("1050x700")
		self.window.minsize(760, 480)
		for child in self.window.winfo_children():
			child.destroy()
		frame = ttk.Frame(self.window, padding=16)
		frame.pack(fill="both", expand=True)
		content = ttk.Frame(frame)
		content.pack(fill="both", expand=True)
		footer = ttk.Frame(frame)
		footer.pack(fill="x", pady=(8, 0))
		ttk.Button(
			footer, text="Main menu", command=self.app.show_main_menu
		).pack(side="left")
		ttk.Button(footer, text="Exit", command=self.app.exit_all).pack(
			side="right"
		)
		return content
# This method displays the list of saved Gens checks in the history window.
	def _show_list(self):
		try:
			checks = list_checks(self.database_root)
			citizenship_comparisons = list_comparisons(self.database_root)
		except (OSError, sqlite3.Error) as error:
			messagebox.showerror(
				"Could not load history", str(error), parent=self.window
			)
			return

		screen = self._new_layout()
		screen.columnconfigure(0, weight=1)
		screen.rowconfigure(1, weight=1)
		ttk.Label(
			screen,
			text="Saved check history",
			font=("Segoe UI", 18, "bold"),
		).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 12))
# If there are no saved checks, display a message indicating that no checks have been performed yet. Otherwise, create a tree view to display the saved checks, grouped by category and Gens name, with columns for the group link, number of members checked, and the date and time of the check.
		if not checks and not citizenship_comparisons:
			ttk.Label(
				screen,
				text="No saved checks yet. Completed checks will appear here.",
			).grid(row=1, column=0, sticky="nw")
			return

		self.history_tree = ttk.Treeview(
			screen,
			columns=("group_url", "checked", "checked_at"),
			show="tree headings",
			selectmode="browse",
		)
		self.history_tree.heading("#0", text="Checker / Category / Report")
		self.history_tree.heading("group_url", text="Group / Source")
		self.history_tree.heading("checked", text="Checked / Differences")
		self.history_tree.heading("checked_at", text="Date and time")
		self.history_tree.column("#0", width=190, minwidth=140)
		self.history_tree.column("group_url", width=390)
		self.history_tree.column("checked", width=140, anchor="center")
		self.history_tree.column("checked_at", width=180)
		self.history_tree.grid(row=1, column=0, sticky="nsew")
# Add vertical and horizontal scrollbars to the tree view for navigating through the list of saved checks. The scrollbars are linked to the tree view's yview and xview, allowing users to scroll through the entries as needed.
		vertical_scroll = ttk.Scrollbar(
			screen, orient="vertical", command=self.history_tree.yview
		)
		vertical_scroll.grid(row=1, column=1, sticky="ns")
		horizontal_scroll = ttk.Scrollbar(
			screen, orient="horizontal", command=self.history_tree.xview
		)
		horizontal_scroll.grid(row=2, column=0, sticky="ew")
		self.history_tree.configure(
			yscrollcommand=vertical_scroll.set,
			xscrollcommand=horizontal_scroll.set,
		)
		self.history_records = {}
		grouped_checks = {}
		college_checks = {}
		for check in checks:
			if check["checker_type"] == "college":
				category = check["gens_category"]
				category_groups = college_checks.setdefault(category, {})
				college_name = check["gens_name"] or "Unnamed College"
				category_groups.setdefault(college_name, []).append(check)
				continue
			category = check["gens_category"]
			gens_name = check["gens_name"] or "Unnamed Gens"
			category_groups = grouped_checks.setdefault(category, {})
			category_groups.setdefault(gens_name, []).append(check)
# Populate the tree view with the saved checks, organized by category and Gens name. Each check entry includes the group link, number of members checked, and the date and time of the check. The entries are sorted by the date and time of the check in descending order, so the most recent checks appear first.
		check_index = 0
		if grouped_checks:
			gens_item = self.history_tree.insert(
				"",
				"end",
				iid="gens-root",
				text="Gens",
				open=True,
			)
			category_order = [
				*GENS_CATEGORIES,
				*sorted(set(grouped_checks) - set(GENS_CATEGORIES)),
			]
			for category_index, category in enumerate(category_order):
				category_id = f"category-{category_index}"
				category_item = self.history_tree.insert(
					gens_item,
					"end",
					iid=category_id,
					text=category,
					open=False,
				)
				gens_groups = grouped_checks.get(category, {})
				for gens_index, (gens_name, group_checks) in enumerate(
					gens_groups.items()
				):
					gens_id = f"gens-{category_index}-{gens_index}"
					self.history_tree.insert(
						category_item,
						"end",
						iid=gens_id,
						text=gens_name,
						open=False,
					)
					group_checks.sort(
						key=lambda check: datetime.fromisoformat(
							check["checked_at"]
						).timestamp(),
						reverse=True,
					)
					for index_in_group, check in enumerate(
						group_checks, start=1
					):
						item_id = f"check-{check_index}"
						check_index += 1
						self.history_records[item_id] = check
						self.history_tree.insert(
							gens_id,
							"end",
							iid=item_id,
							text=f"Check {index_in_group}",
							values=(
								check["group_url"] or str(check["group_id"]),
								check["checked_count"],
								self._format_timestamp(check["checked_at"]),
							),
						)
		if college_checks:
			colleges_item = self.history_tree.insert(
				"",
				"end",
				iid="colleges-root",
				text="Colleges",
				open=True,
			)
			college_category_order = [
				*COLLEGE_CATEGORIES,
				*sorted(set(college_checks) - set(COLLEGE_CATEGORIES)),
			]
			for category_index, category in enumerate(college_category_order):
				category_id = f"college-category-{category_index}"
				category_item = self.history_tree.insert(
					colleges_item,
					"end",
					iid=category_id,
					text=category,
					open=False,
				)
				college_groups = college_checks.get(category, {})
				for college_index, (
					college_name, college_history
				) in enumerate(college_groups.items()):
					college_id = f"college-{category_index}-{college_index}"
					self.history_tree.insert(
						category_item,
						"end",
						iid=college_id,
						text=college_name,
						open=False,
					)
					college_history.sort(
						key=lambda check: datetime.fromisoformat(
							check["checked_at"]
						).timestamp(),
						reverse=True,
					)
					for index_in_group, check in enumerate(
						college_history, start=1
					):
						item_id = f"check-{check_index}"
						check_index += 1
						self.history_records[item_id] = check
						self.history_tree.insert(
							college_id,
							"end",
							iid=item_id,
							text=f"Check {index_in_group}",
							values=(
								check["group_url"] or str(check["group_id"]),
								check["checked_count"],
								self._format_timestamp(check["checked_at"]),
							),
						)
		if citizenship_comparisons:
			citizenship_item = self.history_tree.insert(
				"",
				"end",
				iid="citizenship-root",
				text="Citizenship",
				open=True,
			)
			for report_number, report in enumerate(
				citizenship_comparisons, start=1
			):
				is_duplicates_only = (
					report.get("comparison_type") == "duplicates_only"
				)
				item_id = f"citizenship-report-{report_number}"
				self.history_records[item_id] = {
					"history_type": "citizenship",
					**report,
				}
				self.history_tree.insert(
					citizenship_item,
					"end",
					iid=item_id,
					text=(
						f"Duplicate check {report_number}"
						if is_duplicates_only
						else f"Comparison {report_number}"
					),
					values=(
						report["board_url"],
						(
							f"{report['duplicate_count']} duplicates"
							if is_duplicates_only
							else report["missing_from_roblox_count"]
							+ report["missing_from_trello_count"]
						),
						self._format_timestamp(report["checked_at"]),
					),
				)
# Add action buttons below the tree view for viewing selected checks, deleting selected checks, and starting a new Gens check. The buttons are aligned to the right and provide users with options to manage their saved checks directly from the history window.
		actions = ttk.Frame(screen)
		actions.grid(row=3, column=0, columnspan=2, sticky="e", pady=(12, 0))
		ttk.Button(
			actions, text="View selected", command=self._view_selected
		).pack(side="left", padx=(0, 8))
		ttk.Button(
			actions, text="Delete selected", command=self._delete_selected
		).pack(side="left", padx=(0, 8))
		ttk.Button(
			actions,
			text="New Gens check",
			command=self.app.open_gens_window,
		).pack(side="left")
		ttk.Button(
			actions,
			text="New College check",
			command=self.app.open_college_window,
		).pack(side="left", padx=(8, 0))
		ttk.Button(
			actions,
			text="New Citizenship comparison",
			command=self.app.open_citizenship_window,
		).pack(side="left", padx=(8, 0))
		self.history_tree.bind("<Double-1>", self._on_double_click)
# Handle double-click events on the history tree view to display details of the selected check.
	def _on_double_click(self, event):
		item_id = self.history_tree.identify_row(event.y)
		if item_id in self.history_records:
			self.history_tree.selection_set(item_id)
			self._view_selected()
# View the details of the selected check, including the results and any relevant information. If no check is selected, display an informational message to the user.
	def _view_selected(self):
		selected = self.history_tree.selection()
		entry = self.history_records.get(selected[0]) if selected else None
		if entry is None:
			messagebox.showinfo(
				"Saved check history",
				"Select a saved check or citizenship report.",
				parent=self.window,
			)
			return

		if entry.get("history_type") == "citizenship":
			try:
				comparison = get_comparison(
					entry["database_path"], entry["id"]
				)
			except (LookupError, OSError, sqlite3.Error) as error:
				messagebox.showerror(
					"Could not load comparison",
					str(error),
					parent=self.window,
				)
				return
			self._show_citizenship_results(comparison)
			return

		try:
			check = get_check(entry["database_path"], entry["id"])
		except (LookupError, OSError, sqlite3.Error) as error:
			messagebox.showerror(
				"Could not load check", str(error), parent=self.window
			)
			return
		self._show_results(check)

	def _delete_selected(self):
		selected = self.history_tree.selection()
		check = self.history_records.get(selected[0]) if selected else None
		if check is None:
			messagebox.showinfo(
				"Saved check history",
				"Select a saved check or citizenship report.",
				parent=self.window,
			)
			return
# Confirm deletion of the selected check, and if confirmed, attempt to delete it from the database. If the deletion is successful, refresh the history list; if there are any errors during deletion, display an error message to the user.
		if check.get("history_type") == "citizenship":
			confirmed = messagebox.askyesno(
				"Delete citizenship comparison",
				"Delete this saved citizenship comparison?",
				parent=self.window,
			)
			if not confirmed:
				return
			try:
				delete_comparison(check["database_path"], check["id"])
			except (LookupError, OSError, sqlite3.Error) as error:
				messagebox.showerror(
					"Could not delete comparison",
					str(error),
					parent=self.window,
				)
				return
			self._show_list()
			return

		checker_label = (
			"College" if check["checker_type"] == "college" else "Gens"
		)
		gens_name = check["gens_name"] or f"Unnamed {checker_label}"
		confirmed = messagebox.askyesno(
			"Delete saved check",
			f"Delete the {checker_label.lower()} check for {gens_name} from "
			f"{self._format_timestamp(check['checked_at'])}?\n\n"
			f"If it is the last check for this {checker_label}, its database "
			"file and empty folder will also be deleted.",
			parent=self.window,
		)
		if not confirmed:
			return
# Attempt to delete the selected check from the database and handle any errors that may occur during the deletion process. If the deletion is successful, refresh the history list to reflect the changes.
		try:
			deletion = delete_check(check["database_path"], check["id"])
		except (LookupError, OSError, sqlite3.Error) as error:
			messagebox.showerror(
				"Could not delete check", str(error), parent=self.window
			)
			return
# If the check was deleted but the Gens folder still contains other files, display a warning message to inform the user that the folder was not removed. Finally, refresh the history list to reflect the deletion.
		if deletion["database_removed"] and not deletion["folder_removed"]:
			messagebox.showwarning(
				"Folder not removed",
				"The check was deleted, but its folder still contains "
				"other files.",
				parent=self.window,
			)
		self._show_list()

	def _show_results(self, check):
		screen = self._new_layout()
		screen.columnconfigure(0, weight=1)
		screen.rowconfigure(3, weight=1)
		ttk.Label(
			screen,
			text=(
				f"{'College' if check['checker_type'] == 'college' else 'Gens'} "
				f"check: {check['gens_name'] or 'Unnamed check'}"
			),
			font=("Segoe UI", 18, "bold"),
		).grid(row=0, column=0, sticky="w")
		group_text = check["group_url"] or str(check["group_id"])
		ttk.Label(screen, text=f"Group: {group_text}").grid(
			row=1, column=0, sticky="w", pady=(4, 0)
		)
		ttk.Label(
			screen,
			text=f"Checked: {self._format_timestamp(check['checked_at'])}",
		).grid(row=2, column=0, sticky="w", pady=(4, 12))

		results = ResultsView(screen)
		results.grid(row=3, column=0, sticky="nsew")
		results.show_result(check["result"])
		status = check["result"]["message"] or (
			f"Checked {check['result']['checked_count']} members."
		)
		ttk.Label(screen, text=status).grid(
			row=4, column=0, sticky="w", pady=(12, 0)
		)

		actions = ttk.Frame(screen)
		actions.grid(row=5, column=0, sticky="e", pady=(12, 0))
		ttk.Button(
			actions, text="Back to history", command=self._show_list
		).pack(side="left", padx=(0, 8))
		ttk.Button(
			actions,
			text="New Gens check",
			command=self.app.open_gens_window,
		).pack(side="left")
		ttk.Button(
			actions,
			text="New College check",
			command=self.app.open_college_window,
		).pack(side="left", padx=(8, 0))

	def _show_citizenship_results(self, comparison):
		screen = self._new_layout()
		screen.columnconfigure(0, weight=1)
		screen.rowconfigure(3, weight=1)
		ttk.Label(
			screen,
			text=(
				"Citizenship duplicate check"
				if comparison.get("comparison_type") == "duplicates_only"
				else "Citizenship roster comparison"
			),
			font=("Segoe UI", 18, "bold"),
		).grid(row=0, column=0, sticky="w")
		ttk.Label(screen, text=f"Source: {comparison['board_url']}").grid(
			row=1, column=0, sticky="w", pady=(4, 0)
		)
		ttk.Label(
			screen,
			text=f"Checked: {self._format_timestamp(comparison['checked_at'])}",
		).grid(row=2, column=0, sticky="w", pady=(4, 12))

		results = CitizenshipComparisonView(screen)
		results.grid(row=3, column=0, sticky="nsew")
		results.show_result(comparison)
		if comparison.get("comparison_type") == "duplicates_only":
			summary = (
				f"{len(comparison.get('trello_duplicates', []))} duplicate "
				"Trello entries found. Duplicates are grouped under the "
				"highest rank."
			)
		else:
			summary = (
				f"Trello-only: {comparison['missing_from_roblox_count']}; "
				f"Roblox-only: {comparison['missing_from_trello_count']}; "
				f"duplicate Trello entries: "
				f"{len(comparison.get('trello_duplicates', []))} "
				"(kept at highest rank)."
			)
		ttk.Label(screen, text=summary).grid(
			row=4, column=0, sticky="w", pady=(8, 0)
		)
		actions = ttk.Frame(screen)
		actions.grid(row=5, column=0, sticky="e", pady=(12, 0))
		ttk.Button(
			actions, text="Back to history", command=self._show_list
		).pack(side="left", padx=(0, 8))
		ttk.Button(
			actions,
			text="New Citizenship comparison",
			command=self.app.open_citizenship_window,
		).pack(side="left")

	def _format_timestamp(self, timestamp):
		return datetime.fromisoformat(timestamp).astimezone().strftime(
			"%Y-%m-%d %H:%M:%S"
		)
