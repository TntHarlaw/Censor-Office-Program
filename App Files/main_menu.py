import sys
sys.dont_write_bytecode = True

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
import tkinter as tk
from tkinter import ttk

from gens_check_gui import GensCheckWindow
from history_gui import HistoryWindow


class MainMenuApp:
	def __init__(self, root):
		self.root = root
		self.root.protocol("WM_DELETE_WINDOW", self.exit_all)
		self.gens_window = None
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
			text="Review saved checks",
			command=self.open_history_window,
		).pack(fill="x", pady=(0, 8))
		ttk.Button(
			choices,
			text="Other checker programs (planned)",
			state="disabled",
		).pack(fill="x")
		ttk.Label(
			container,
			text="Additional checker programs can be added here later.",
		).pack(anchor="w", pady=(8, 0))
		ttk.Button(container, text="Exit", command=self.exit_all).pack(
			anchor="e", side="bottom"
		)

	def open_gens_window(self):
		self.current_page = "gens"
		if self.gens_window is None:
			self.gens_window = GensCheckWindow(self, self.root)
		else:
			self.gens_window.show()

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
