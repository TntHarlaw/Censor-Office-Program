import json
import math
import queue
import re
import sqlite3
import sys
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from urllib.error import HTTPError, URLError
import webbrowser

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

from Roster_Comparison import (
	APPROVED_RANKS,
	build_duplicate_action_plan,
	check_citizenship_duplicates,
	compare_citizenship_rosters,
	get_trello_authorization_url,
	is_trello_configured,
	process_duplicate_cards,
)
from citizenship_history import save_comparison


class CitizenshipComparisonView(ttk.Frame):
	def __init__(self, parent):
		super().__init__(parent)
		self.rowconfigure(2, weight=1)
		self.columnconfigure(0, weight=1)
		self.entry_metadata = {}
		actions = ttk.Frame(self)
		actions.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 4))
		ttk.Label(
			actions,
			text="Select a section, subsection, or entries:",
		).pack(side="left")
		ttk.Button(
			actions,
			text="Copy selected",
			command=self._copy_selected,
		).pack(side="right")
		ttk.Button(
			actions,
			text="Export selected to TXT",
			command=self._export_selected,
		).pack(side="right", padx=(0, 8))
		self.tree = ttk.Treeview(
			self,
			columns=("username", "location", "trello_username"),
			show="tree headings",
			selectmode="extended",
		)
		self.tree.heading("#0", text="Rank / difference")
		self.tree.heading("username", text="Roblox username")
		self.tree.heading("location", text="Other rank / duplicate status")
		self.tree.heading(
			"trello_username", text="Trello card name (if changed)"
		)
		self.tree.column("#0", width=390, minwidth=210)
		self.tree.column("username", width=230, minwidth=140)
		self.tree.column("location", width=230, minwidth=150)
		self.tree.column("trello_username", width=230, minwidth=150)
		self.tree.tag_configure(
			"rank_header", font=("Segoe UI", 9, "bold")
		)
		self.tree.tag_configure(
			"side_header", font=("Segoe UI", 9, "bold")
		)
		self.tree.grid(row=2, column=0, sticky="nsew")
		vertical_scroll = ttk.Scrollbar(
			self, orient="vertical", command=self.tree.yview
		)
		vertical_scroll.grid(row=2, column=1, sticky="ns")
		horizontal_scroll = ttk.Scrollbar(
			self, orient="horizontal", command=self.tree.xview
		)
		horizontal_scroll.grid(row=3, column=0, sticky="ew")
		self.tree.configure(
			yscrollcommand=vertical_scroll.set,
			xscrollcommand=horizontal_scroll.set,
		)

	def show_result(self, result):
		self.tree.delete(*self.tree.get_children())
		self.entry_metadata.clear()
		duplicates = result.get("trello_duplicates", [])
		if duplicates:
			duplicate_section = self.tree.insert(
				"",
				"end",
				text=f"Duplicate Trello entries ({len(duplicates)})",
				open=True,
				tags=("rank_header",),
			)
			for kept_rank in APPROVED_RANKS:
				rank_duplicates = [
					duplicate
					for duplicate in duplicates
					if duplicate["kept_rank"] == kept_rank
				]
				if not rank_duplicates:
					continue
				kept_section = self.tree.insert(
					duplicate_section,
					"end",
					text=f"Retained at {kept_rank}",
					open=True,
					tags=("side_header",),
				)
				duplicates_by_listed_ranks = {}
				for duplicate in rank_duplicates:
					rank_key = tuple(duplicate["listed_ranks"])
					duplicates_by_listed_ranks.setdefault(
						rank_key, []
					).append(duplicate)
				for listed_ranks, rank_group in duplicates_by_listed_ranks.items():
					listed_label = ", ".join(listed_ranks)
					subsection = self.tree.insert(
						kept_section,
						"end",
						text=f"Listed in {listed_label} ({len(rank_group)})",
						open=True,
					)
					for duplicate in rank_group:
						card_names = ", ".join(
							duplicate["card_usernames"]
						)
						item = self.tree.insert(
							subsection,
							"end",
							text="",
							values=(
								duplicate["username"],
								f"{duplicate['duplicate_count']} cards; "
								f"kept at {duplicate['kept_rank']}",
								card_names,
							),
						)
						self.entry_metadata[item] = {
							"username": duplicate["username"],
							"detail": (
								f"Card names: {card_names}; listed in "
								f"{listed_label}; retained at "
								f"{duplicate['kept_rank']}."
							),
						}
		for rank in result["ranks"]:
			section = self.tree.insert(
				"",
				"end",
				text=(
					f"{rank['role_name']} (rank {rank['role_rank']}) - "
					f"Trello: {rank['trello_count']}, "
					f"Roblox: {rank['roblox_count']}"
				),
				open=True,
				tags=("rank_header",),
			)
			if not rank["trello_only"] and not rank["roblox_only"]:
				self.tree.insert(
					section,
					"end",
					text="No differences",
					values=("", "", ""),
				)
				continue

			for differences, other_side, label in (
				(
					rank["trello_only"],
					"Roblox",
					"In Trello, missing from matching Roblox rank",
				),
				(
					rank["roblox_only"],
					"Trello",
					"In Roblox, missing from matching Trello list",
				),
			):
				if not differences:
					continue
				side = self.tree.insert(
					section,
					"end",
					text=f"{label} ({len(differences)})",
					open=True,
					tags=("side_header",),
				)
				for difference in differences:
					other_rank = difference["found_in_rank"]
					location = (
						f"{other_side}: {other_rank}"
						if other_rank
						else f"No other {other_side} rank/list"
					)
					item = self.tree.insert(
						side,
						"end",
						text="",
						values=(
							difference["username"],
							location,
							difference.get("trello_username") or "",
						),
					)
					detail = location
					if difference.get("trello_username"):
						detail += (
							"; Trello card name: "
							f"{difference['trello_username']}"
						)
					self.entry_metadata[item] = {
						"username": difference["username"],
						"detail": detail,
					}
		if (
			result.get("comparison_type") == "duplicates_only"
			and not duplicates
		):
			self.tree.insert(
				"",
				"end",
				text="No duplicate Trello entries found.",
				tags=("rank_header",),
			)

	def _collect_entries(self, item, path, entries, seen):
		label = self.tree.item(item, "text")
		item_path = path + ([label] if label else [])
		children = self.tree.get_children(item)
		if children:
			for child in children:
				self._collect_entries(child, item_path, entries, seen)
			return
		if item in seen or item not in self.entry_metadata:
			return
		seen.add(item)
		entries.append((item_path, self.entry_metadata[item]))

	def _selected_entries(self):
		selected = self.tree.selection()
		if not selected:
			messagebox.showinfo(
				"No results selected",
				"Select a section, subsection, or one or more entries.",
				parent=self,
			)
			return None

		entries = []
		seen = set()
		for item in selected:
			ancestors = []
			parent = self.tree.parent(item)
			while parent:
				label = self.tree.item(parent, "text")
				if label:
					ancestors.append(label)
				parent = self.tree.parent(parent)
			self._collect_entries(
				item, list(reversed(ancestors)), entries, seen
			)
		if not entries:
			messagebox.showinfo(
				"No exportable entries",
				"The selected rows do not contain any result entries.",
				parent=self,
			)
			return None
		lines = []
		current_path = None
		for path, entry in entries:
			path_label = " > ".join(path)
			if path_label != current_path:
				if lines:
					lines.append("")
				lines.append(path_label)
				current_path = path_label
			lines.append(f"{entry['username']} - {entry['detail']}")
		return "\n".join(lines), len(entries)

	def _copy_selected(self):
		selection = self._selected_entries()
		if selection is None:
			return
		content, entry_count = selection
		try:
			self.clipboard_clear()
			self.clipboard_append(content)
			self.update_idletasks()
		except tk.TclError as error:
			messagebox.showerror(
				"Could not copy results", str(error), parent=self
			)
			return
		messagebox.showinfo(
			"Results copied",
			f"Copied {entry_count} result entries, grouped by section.",
			parent=self,
		)

	def _export_selected(self):
		selection = self._selected_entries()
		if selection is None:
			return
		content, entry_count = selection
		path = filedialog.asksaveasfilename(
			parent=self,
			title="Export selected citizenship results",
			defaultextension=".txt",
			filetypes=(("Text files", "*.txt"), ("All files", "*.*")),
		)
		if not path:
			return
		try:
			with open(path, "w", encoding="utf-8") as output_file:
				output_file.write(content + "\n")
		except OSError as error:
			messagebox.showerror(
				"Could not export results", str(error), parent=self
			)
			return
		messagebox.showinfo(
			"Export complete",
			f"Exported {entry_count} result entries to the text file.",
			parent=self,
		)


class RosterComparisonWindow:
	def __init__(self, app, window):
		self.app = app
		self.window = window
		self.database_root = PROJECT_ROOT / "Databases"
		self.events = queue.Queue()
		self.is_running = False
		self.selected_ranks = APPROVED_RANKS
		self.result = None
		self.duplicates_only = False
		self.is_archiving = False
		self.duplicates_action_attempted = False
		self.trello_api_token = None
		self.saved_comparison = None
		self.pending_error = None
		self.save_error = None
		self.progress = None
		self.status = None
		self.latest_status = (
			"Connecting to Trello; ETA will appear after the first response..."
		)
		self.check_started_at = None
		self.detail_started_at = None
		self.progress_stages = set()
		self._show_form()
		self.window.after(100, self._process_events)

	def show(self):
		if self.is_running:
			self._show_progress()
		elif self.result is not None:
			self._show_results()
		elif self.pending_error:
			self._show_form(error=self.pending_error)
		else:
			self._show_form()

	def _new_layout(self):
		self.window.title("Roblox Group Checker - Citizenship Comparison")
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
		ttk.Button(
			footer, text="Main menu", command=self.app.show_main_menu
		).pack(side="left")
		ttk.Button(footer, text="Exit", command=self.app.exit_all).pack(
			side="right"
		)
		return content

	def _show_form(self, error=None):
		screen = self._new_layout()
		screen.columnconfigure(0, weight=1)
		ttk.Label(
			screen,
			text="Compare citizenship rosters",
			font=("Segoe UI", 18, "bold"),
		).grid(row=0, column=0, sticky="w")
		ttk.Label(
			screen,
			text=(
				"Run a full comparison for selected ranks, or check for "
				"duplicate entries across all three approved Trello "
				"sections without scanning Roblox member rosters."
			),
			wraplength=850,
		).grid(row=1, column=0, sticky="w", pady=(4, 16))
		self.rank_inputs = {}
		for row, rank_name in enumerate(APPROVED_RANKS, start=2):
			selected = rank_name in self.selected_ranks
			self.rank_inputs[rank_name] = tk.BooleanVar(value=selected)
			ttk.Checkbutton(
				screen,
				text=rank_name,
				variable=self.rank_inputs[rank_name],
			).grid(row=row, column=0, sticky="w", pady=3)
		self.status = tk.StringVar(
			value=str(error) if error else "Choose at least one rank."
		)
		status_label = ttk.Label(screen, textvariable=self.status)
		status_label.grid(row=5, column=0, sticky="w", pady=(12, 8))
		if error:
			status_label.configure(foreground="#b00020")
		actions = ttk.Frame(screen)
		actions.grid(row=6, column=0, sticky="ew", pady=(12, 0))
		ttk.Button(
			actions,
			text="Check duplicates only",
			command=self._start_duplicates_only,
		).pack(side="left")
		ttk.Button(
			actions,
			text="Run comparison",
			command=self._start_selected,
		).pack(side="right")

	def _start_selected(self):
		selected_ranks = tuple(
			rank_name
			for rank_name in APPROVED_RANKS
			if self.rank_inputs[rank_name].get()
		)
		if not selected_ranks:
			messagebox.showerror(
				"No rank selected",
				"Select at least one citizenship rank to compare.",
				parent=self.window,
			)
			return
		self._start(selected_ranks)

	def _start_duplicates_only(self):
		self._start(self.selected_ranks, duplicates_only=True)

	def _start(self, selected_ranks, duplicates_only=False):
		if not self.trello_api_token:
			if not is_trello_configured():
				messagebox.showerror(
					"Trello API key required",
					"Set the TRELLO_API_KEY environment variable before "
					"using the Trello comparison.",
					parent=self.window,
				)
				return
			try:
				browser_opened = webbrowser.open(
					get_trello_authorization_url(),
					new=1,
					autoraise=True,
				)
			except webbrowser.Error as error:
				messagebox.showerror(
					"Could not open Trello authorization",
					str(error),
					parent=self.window,
				)
				return
			if not browser_opened:
				messagebox.showerror(
					"Could not open Trello authorization",
					"Open the Trello authorization page in a browser and "
					"try again.",
					parent=self.window,
				)
				return
			api_token = simpledialog.askstring(
				"Trello API token",
				"Approve access in the browser, then paste the token shown "
				"there. It grants read/write access, is kept only in memory, "
				"and is not saved.",
				show="*",
				parent=self.window,
			)
			if api_token is None:
				return
			api_token = api_token.strip()
			if not api_token:
				messagebox.showerror(
					"Trello API token required",
					"Paste the token returned by Trello to continue.",
					parent=self.window,
				)
				return
			self.trello_api_token = api_token

		self.is_running = True
		self.is_archiving = False
		self.selected_ranks = selected_ranks
		self.result = None
		self.duplicates_only = duplicates_only
		self.duplicates_action_attempted = False
		self.pending_error = None
		self.saved_comparison = None
		self.save_error = None
		self.check_started_at = time.monotonic()
		self.detail_started_at = None
		self.progress_stages = set()
		self.latest_status = (
			"Connecting to Trello; ETA will appear after the first response..."
		)
		self._show_progress()
		threading.Thread(
			target=self._run_comparison,
			args=(selected_ranks, duplicates_only, self.trello_api_token),
			daemon=True,
		).start()

	def _show_progress(self):
		screen = self._new_layout()
		screen.columnconfigure(0, weight=1)
		ttk.Label(
			screen,
			text=(
				"Applying confirmed Trello duplicate actions"
				if self.is_archiving
				else (
					"Checking approved Trello lists for duplicates"
					if self.duplicates_only
					else "Comparing approved Trello lists with Roblox ranks"
				)
			),
			font=("Segoe UI", 18, "bold"),
		).grid(row=0, column=0, sticky="w")
		self.status = tk.StringVar(value=self.latest_status)
		ttk.Label(screen, textvariable=self.status).grid(
			row=1, column=0, sticky="w", pady=(12, 8)
		)
		self.progress = ttk.Progressbar(
			screen, mode="indeterminate", length=320
		)
		self.progress.grid(row=2, column=0, sticky="w")
		self.progress.start(12)

	def _run_comparison(self, selected_ranks, duplicates_only, api_token):
		try:
			progress_callback = lambda message: self.events.put(
				("progress", message)
			)
			if duplicates_only:
				result = check_citizenship_duplicates(
					progress_callback, api_token
				)
			else:
				result = compare_citizenship_rosters(
					progress_callback,
					selected_ranks,
					api_token,
				)
		except (
			HTTPError,
			URLError,
			OSError,
			TimeoutError,
			json.JSONDecodeError,
			ValueError,
			RuntimeError,
		) as error:
			self.events.put(("error", error))
			return

		try:
			saved_comparison = save_comparison(
				self.database_root, result
			)
		except (OSError, sqlite3.Error) as error:
			self.events.put(("result", (result, None, error)))
		else:
			self.events.put(("result", (result, saved_comparison, None)))

	def _format_remaining_time(self, seconds):
		seconds = max(1, math.ceil(seconds))
		if seconds < 60:
			return "less than a minute"
		minutes = math.ceil(seconds / 60)
		if minutes < 60:
			return f"about {minutes} min"
		hours, minutes = divmod(minutes, 60)
		return f"about {hours} hr" + (
			f" {minutes} min" if minutes else ""
		)

	def _progress_status(self, message):
		now = time.monotonic()
		detail_match = re.match(
			r"(?:Checked|Checking) (\d+) of (\d+) linked Trello profiles",
			message,
		)
		if detail_match:
			checked, total = map(int, detail_match.groups())
			if self.detail_started_at is None:
				self.detail_started_at = now
			if 3 <= checked < total:
				elapsed = now - self.detail_started_at
				remaining = elapsed / checked * (total - checked)
				return (
					f"{message} - about "
					f"{self._format_remaining_time(remaining)} remaining."
				)
			return f"{message} - estimating remaining time..."

		stage = None
		card_match = re.match(r"Loaded \d+ cards from (.+)\.", message)
		member_match = re.match(
			r"Loaded \d+ Roblox members in (.+)\.", message
		)
		if message == "Loaded Trello board lists.":
			stage = "trello:lists"
		elif card_match:
			stage = f"trello:{card_match.group(1)}"
		elif message == "Loaded Roman Empire group ranks.":
			stage = "roblox:roles"
		elif member_match:
			stage = f"roblox:members:{member_match.group(1)}"

		if stage is None:
			if message.startswith("Loaded page ") and self.progress_stages:
				total_stages = 4 if self.duplicates_only else 8
				completed_stages = len(self.progress_stages)
				remaining = (
					(now - self.check_started_at)
					/ completed_stages
					* (total_stages - completed_stages + 1)
				)
				return (
					f"{message} - "
					f"{self._format_remaining_time(remaining)} "
					"remaining."
				)
			return message
		self.progress_stages.add(stage)
		total_stages = 4 if self.duplicates_only else 8
		completed_stages = len(self.progress_stages)
		if completed_stages >= total_stages:
			return f"{message} Finalizing..."
		elapsed = now - self.check_started_at
		remaining = elapsed / completed_stages * (
			total_stages - completed_stages
		)
		return (
			f"{message} - "
			f"{self._format_remaining_time(remaining)} remaining."
		)

	def _process_events(self):
		while True:
			try:
				event, data = self.events.get_nowait()
			except queue.Empty:
				break

			if event == "progress":
				self.latest_status = self._progress_status(data)
				if (
					self.app.current_page == "citizenship"
					and self.status is not None
				):
					self.status.set(self.latest_status)
			elif event == "archive_progress":
				self.latest_status = data
				if (
					self.app.current_page == "citizenship"
					and self.status is not None
				):
					self.status.set(data)
			elif event == "archive_done":
				self.is_running = False
				self.is_archiving = False
				if self.app.current_page == "citizenship":
					self._show_results()
					messagebox.showinfo(
						"Duplicate cards processed",
						f"Processed {data} duplicate Trello cards.",
						parent=self.window,
					)
			elif event == "archive_error":
				self.is_running = False
				self.is_archiving = False
				self.trello_api_token = None
				if self.app.current_page == "citizenship":
					self._show_results()
					error_message = str(data)
					if "No cards were modified" in error_message:
						error_message += (
							"\n\nRun a fresh duplicate check before "
							"retrying."
						)
					else:
						error_message += (
							"\n\nSome earlier actions may already have "
							"completed. Run a fresh duplicate check before "
							"trying again."
						)
					messagebox.showerror(
						"Duplicate processing stopped",
						error_message,
						parent=self.window,
					)
			elif event == "error":
				self.is_running = False
				self.trello_api_token = None
				self.pending_error = data
				if self.app.current_page == "citizenship":
					self._show_form(error=data)
			else:
				self.result, self.saved_comparison, self.save_error = data
				self.is_running = False
				if self.app.current_page == "citizenship":
					self._show_results()
					if self.save_error:
						messagebox.showerror(
							"History could not be saved",
							str(self.save_error),
							parent=self.window,
						)

		self.window.after(100, self._process_events)

	def _show_results(self):
		screen = self._new_layout()
		screen.columnconfigure(0, weight=1)
		screen.rowconfigure(2, weight=1)
		ttk.Label(
			screen,
			text=(
				"Citizenship duplicate check"
				if self.result.get("comparison_type") == "duplicates_only"
				else "Citizenship roster comparison"
			),
			font=("Segoe UI", 18, "bold"),
		).grid(row=0, column=0, sticky="w")
		if self.saved_comparison:
			checked_at = datetime.fromisoformat(
				self.saved_comparison["checked_at"]
			).astimezone().strftime("%Y-%m-%d %H:%M:%S")
			status_text = f"Saved to history at {checked_at}."
		else:
			status_text = "The comparison completed but could not be saved."
		ttk.Label(screen, text=status_text).grid(
			row=1, column=0, sticky="w", pady=(4, 12)
		)
		results = CitizenshipComparisonView(screen)
		results.grid(row=2, column=0, sticky="nsew")
		results.show_result(self.result)
		missing_from_roblox = sum(
			len(rank["trello_only"]) for rank in self.result["ranks"]
		)
		missing_from_trello = sum(
			len(rank["roblox_only"]) for rank in self.result["ranks"]
		)
		if self.result.get("comparison_type") == "duplicates_only":
			summary = (
				f"{len(self.result.get('trello_duplicates', []))} duplicate "
				"Trello entries found. Duplicates are grouped under the "
				"highest rank."
			)
		else:
			summary = (
				f"Trello-only: {missing_from_roblox}; "
				f"Roblox-only: {missing_from_trello}; "
				f"duplicate Trello entries: "
				f"{len(self.result.get('trello_duplicates', []))} "
				"(kept at highest rank)."
			)
		ttk.Label(screen, text=summary).grid(
			row=3, column=0, sticky="w", pady=(8, 0)
		)
		actions = ttk.Frame(screen)
		actions.grid(row=4, column=0, sticky="e", pady=(12, 0))
		ttk.Button(
			actions,
			text="Run another comparison",
			command=self._show_form,
		).pack(side="left", padx=(0, 8))
		ttk.Button(
			actions,
			text="Review saved history",
			command=self.app.open_history_window,
		).pack(side="left")
		if (
			self.result.get("comparison_type") == "duplicates_only"
			and self.result.get("trello_duplicates")
			and not self.duplicates_action_attempted
		):
			ttk.Button(
				actions,
				text="Process duplicates...",
				command=self._process_duplicates,
			).pack(side="left", padx=(0, 8))

	def _process_duplicates(self):
		try:
			plan = build_duplicate_action_plan(
				self.result.get("trello_duplicates", [])
			)
		except (KeyError, TypeError, ValueError) as error:
			messagebox.showerror(
				"Could not prepare duplicate actions",
				str(error),
				parent=self.window,
			)
			return
		if not plan:
			messagebox.showinfo(
				"No duplicate cards to archive",
				"The duplicate check did not produce any cards to archive.",
				parent=self.window,
			)
			return

		preview_items = [
			f"Archive {item['duplicate']['name']} "
			f"({item['duplicate']['rank_name']}, "
			f"{item['duplicate']['short_url']}); retain "
			f"{item['keeper']['name']} ({item['keeper']['rank_name']}, "
			f"{item['keeper']['short_url']})."
			for item in plan[:12]
		]
		if len(plan) > len(preview_items):
			preview_items.append(
				f"...and {len(plan) - len(preview_items)} more."
			)
		preview = (
			f"{len(plan)} card(s) will be processed:\n\n"
			+ "\n".join(preview_items)
			+ "\n\nEach archived card will receive the comment "
			'"duplicate", be marked complete, and be archived. The retained '
			"card will receive a comment linking to each archived card."
		)
		if not messagebox.askyesno(
			"Confirm Trello changes",
			preview,
			parent=self.window,
		):
			return

		self.duplicates_action_attempted = True
		self.is_running = True
		self.is_archiving = True
		self.latest_status = "Preparing to verify Trello cards..."
		self._show_progress()
		threading.Thread(
			target=self._run_duplicate_actions,
			args=(plan, self.trello_api_token),
			daemon=True,
		).start()

	def _run_duplicate_actions(self, plan, api_token):
		try:
			progress_callback = lambda message: self.events.put(
				("archive_progress", message)
			)
			count = process_duplicate_cards(
				plan,
				api_token,
				progress_callback,
			)
		except (
			HTTPError,
			URLError,
			OSError,
			TimeoutError,
			json.JSONDecodeError,
			RuntimeError,
			ValueError,
		) as error:
			self.events.put(("archive_error", error))
		else:
			self.events.put(("archive_done", count))

