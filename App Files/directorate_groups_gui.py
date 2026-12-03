import importlib
import json
import queue
import sys
import threading
import tkinter as tk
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

Directorate_Groups = importlib.import_module("Directorate_Groups")


class DirectorateGroupsWindow:
	def __init__(self, app, window):
		self.app = app
		self.window = window
		self.events = queue.Queue()
		self.is_loading = False
		self.result = None
		self.error = None
		self.status_message = "Connecting to Trello..."
		self._show_loading()
		self._start_fetch()
		self.window.after(100, self._process_events)

	def show(self):
		if self.is_loading:
			self._show_loading()
		elif self.result is not None:
			self._show_results()
		elif self.error is not None:
			self._show_error()
		else:
			self._start_fetch()

	def _new_layout(self):
		self.window.title("Roblox Group Checker - Directorate Civilis")
		self.window.geometry("1100x720")
		self.window.minsize(800, 500)
		progress = getattr(self, "progress", None)
		if progress is not None and progress.winfo_exists():
			progress.stop()
		self.progress = None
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

	def _show_loading(self):
		screen = self._new_layout()
		screen.columnconfigure(0, weight=1)
		ttk.Label(
			screen,
			text="Loading approved Directorate groups",
			font=("Segoe UI", 18, "bold"),
		).grid(row=0, column=0, sticky="w")
		self.status = tk.StringVar(value=self.status_message)
		ttk.Label(
			screen, textvariable=self.status, wraplength=900
		).grid(row=1, column=0, sticky="w", pady=(12, 8))
		self.progress = ttk.Progressbar(
			screen, mode="indeterminate", length=360
		)
		self.progress.grid(row=2, column=0, sticky="w")
		self.progress.start(12)

	def _show_error(self):
		screen = self._new_layout()
		screen.columnconfigure(0, weight=1)
		ttk.Label(
			screen,
			text="Could not load approved groups",
			font=("Segoe UI", 18, "bold"),
		).grid(row=0, column=0, sticky="w")
		ttk.Label(
			screen,
			text=str(self.error),
			wraplength=900,
			foreground="#b00020",
		).grid(row=1, column=0, sticky="w", pady=(12, 16))
		ttk.Button(
			screen, text="Try again", command=self._start_fetch
		).grid(row=2, column=0, sticky="e")

	def _start_fetch(self):
		if self.is_loading:
			return
		self.is_loading = True
		self.result = None
		self.error = None
		self.status_message = "Connecting to Trello..."
		self._show_loading()
		threading.Thread(
			target=self._fetch_groups, daemon=True
		).start()

	def _fetch_groups(self):
		try:
			result = Directorate_Groups.load_directorate_groups(
				lambda message: self.events.put(("progress", message))
			)
		except (
			HTTPError,
			URLError,
			TimeoutError,
			json.JSONDecodeError,
			ValueError,
			RuntimeError,
		) as error:
			self.events.put(("error", error))
		else:
			self.events.put(("result", result))

	def _process_events(self):
		while True:
			try:
				event, data = self.events.get_nowait()
			except queue.Empty:
				break

			if event == "progress":
				self.status_message = data
				if (
					self.app.current_page == "directorate_groups"
					and hasattr(self, "status")
				):
					self.status.set(data)
			elif event == "error":
				self.is_loading = False
				self.error = data
				if self.app.current_page == "directorate_groups":
					self._show_error()
			else:
				self.is_loading = False
				self.result = data
				if self.app.current_page == "directorate_groups":
					self._show_results()

		self.window.after(100, self._process_events)

	def _show_results(self):
		screen = self._new_layout()
		screen.columnconfigure(0, weight=1)
		screen.rowconfigure(2, weight=1)
		ttk.Label(
			screen,
			text="Approved Directorate groups",
			font=("Segoe UI", 18, "bold"),
		).grid(row=0, column=0, sticky="w")
		ttk.Label(
			screen,
			text=self.result["board_url"],
		).grid(row=1, column=0, sticky="w", pady=(4, 12))

		table = ttk.Treeview(
			screen,
			columns=("category", "group_name", "runners", "discord", "roblox"),
			show="headings",
			selectmode="browse",
		)
		table.heading("category", text="Type")
		table.heading("group_name", text="Group name")
		table.heading("runners", text="Run by")
		table.heading("discord", text="Discord")
		table.heading("roblox", text="Roblox group")
		table.column("category", width=120, minwidth=100)
		table.column("group_name", width=250, minwidth=180)
		table.column("runners", width=410, minwidth=260)
		table.column("discord", width=100, minwidth=90, anchor="center")
		table.column("roblox", width=120, minwidth=110, anchor="center")
		for group in self.result["groups"]:
			table.insert(
				"",
				"end",
				values=(
					group["category"],
					group["group_name"],
					group["runners"],
					"☑" if group["has_discord"] else "☐",
					"☑" if group["has_roblox_group"] else "☐",
				),
			)
		table.grid(row=2, column=0, sticky="nsew")
		vertical_scroll = ttk.Scrollbar(
			screen, orient="vertical", command=table.yview
		)
		vertical_scroll.grid(row=2, column=1, sticky="ns")
		horizontal_scroll = ttk.Scrollbar(
			screen, orient="horizontal", command=table.xview
		)
		horizontal_scroll.grid(row=3, column=0, sticky="ew")
		table.configure(
			yscrollcommand=vertical_scroll.set,
			xscrollcommand=horizontal_scroll.set,
		)

		linked_count = sum(
			group["has_roblox_group"] for group in self.result["groups"]
		)
		self.status = tk.StringVar(
			value=(
				f"{len(self.result['groups'])} groups listed; "
				f"{linked_count} have Roblox group links."
			)
		)
		ttk.Label(screen, textvariable=self.status).grid(
			row=4, column=0, sticky="w", pady=(8, 0)
		)
		actions = ttk.Frame(screen)
		actions.grid(row=5, column=0, sticky="e", pady=(12, 0))
		ttk.Button(
			actions, text="Refresh", command=self._start_fetch
		).pack(side="left", padx=(0, 8))
		ttk.Button(
			actions,
			text="Copy Roblox-linked group names",
			command=self._copy_roblox_linked_names,
		).pack(side="left")

	def _copy_roblox_linked_names(self):
		names = [
			group["group_name"]
			for group in self.result["groups"]
			if group["has_roblox_group"]
		]
		if not names:
			messagebox.showinfo(
				"No Roblox groups",
				"No listed groups have Roblox group links.",
				parent=self.window,
			)
			return
		try:
			self.window.clipboard_clear()
			self.window.clipboard_append("\n".join(names))
			self.window.update_idletasks()
		except tk.TclError as error:
			messagebox.showerror(
				"Could not copy names", str(error), parent=self.window
			)
			return
		self.status.set(f"Copied {len(names)} group names to the clipboard.")
