import tkinter as tk
from tkinter import filedialog, messagebox, ttk


ALL_FLAGGED = "Provincial + Not in The Roman Empire"
PROVINCIAL_ONLY = "Provincial only"
NOT_IN_EMPIRE_ONLY = "Not in The Roman Empire only"
FLAG_FILTERS = (ALL_FLAGGED, PROVINCIAL_ONLY, NOT_IN_EMPIRE_ONLY)


def _flagged_groups(result, flag_filter=ALL_FLAGGED):
	if flag_filter not in FLAG_FILTERS:
		raise ValueError(f"Unknown flag filter: {flag_filter}")
	flagged_groups = []
	for group in result["groups"]:
		members = []
		for member in group["members"]:
			reference_roles = {
				role.strip().casefold()
				for role in member["reference_roles"].split(",")
			}
			if member["not_in_reference_group"]:
				flag = "Not in The Roman Empire"
			elif "provincial" in reference_roles:
				flag = "Provincial"
			else:
				continue
			if flag_filter == PROVINCIAL_ONLY and flag != "Provincial":
				continue
			if (
				flag_filter == NOT_IN_EMPIRE_ONLY
				and flag != "Not in The Roman Empire"
			):
				continue
			members.append(
				{
					"username": member["username"],
					"flag": flag,
				}
			)
		if members:
			flagged_groups.append(
				{
					"role_name": group["role_name"],
					"role_rank": group["role_rank"],
					"members": members,
				}
			)
	return flagged_groups


def format_flagged_report(result, flag_filter=ALL_FLAGGED):
	lines = ["Flagged members"]
	for group in _flagged_groups(result, flag_filter):
		lines.append(
			f"\n=== {group['role_name']} "
			f"(group rank {group['role_rank']}) ==="
		)
		for member in group["members"]:
			lines.append(f"{member['username']} - {member['flag']}")
	return "\n".join(lines)


def format_flagged_usernames(result, flag_filter=ALL_FLAGGED):
	lines = []
	for group in _flagged_groups(result, flag_filter):
		lines.append(
			f"=== {group['role_name']} "
			f"(group rank {group['role_rank']}) ==="
		)
		lines.extend(
			f"{member['username']} - {member['flag']}"
			for member in group["members"]
		)
	return "\n".join(lines)


class ResultsView(ttk.Frame):
	def __init__(self, parent):
		super().__init__(parent)
		self.rowconfigure(1, weight=1)
		self.columnconfigure(0, weight=1)
		actions = ttk.Frame(self)
		actions.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
		ttk.Label(actions, text="Include:").pack(side="left", padx=(0, 6))
		self.export_filter_input = tk.StringVar(value=ALL_FLAGGED)
		self.export_filter = ttk.Combobox(
			actions,
			textvariable=self.export_filter_input,
			values=FLAG_FILTERS,
			state="readonly",
			width=40,
		)
		self.export_filter.pack(side="left")
		self.export_filter.bind(
			"<<ComboboxSelected>>", self._update_action_state
		)
		self.export_button = ttk.Button(
			actions,
			text="Export flagged to text file",
			command=self._export_flagged,
		)
		self.export_button.pack(side="right")
		self.copy_button = ttk.Button(
			actions,
			text="Copy flagged usernames",
			command=self._copy_flagged_usernames,
		)
		self.copy_button.pack(side="right", padx=(0, 8))

		self.tree = ttk.Treeview(
			self,
			columns=("username", "reference_roles"),
			show="tree headings",
		)
		self.tree.heading("#0", text="Checked group role")
		self.tree.heading("username", text="Username")
		self.tree.heading("reference_roles", text="Reference group role(s)")
		self.tree.column("#0", width=360, minwidth=200)
		self.tree.column("username", width=180, minwidth=120)
		self.tree.column("reference_roles", width=380, minwidth=200)
		self.tree.tag_configure("role_header", font=("Segoe UI", 9, "bold"))
		self.tree.tag_configure("criminal_role", foreground="#b00020")
		self.tree.tag_configure("not_in_group", foreground="#b00020")
		self.tree.tag_configure("provincial_role", foreground="#e87500")
		self.tree.grid(row=1, column=0, sticky="nsew")

		vertical_scroll = ttk.Scrollbar(
			self, orient="vertical", command=self.tree.yview
		)
		vertical_scroll.grid(row=1, column=1, sticky="ns")
		horizontal_scroll = ttk.Scrollbar(
			self, orient="horizontal", command=self.tree.xview
		)
		horizontal_scroll.grid(row=2, column=0, sticky="ew")
		self.tree.configure(
			yscrollcommand=vertical_scroll.set,
			xscrollcommand=horizontal_scroll.set,
		)

	def show_result(self, result):
		self.tree.delete(*self.tree.get_children())
		self.result = result
		self._update_action_state()
		for group in result["groups"]:
			tags = ["role_header"]
			role_is_criminal = (
				group["role_name"].strip().casefold() == "criminal"
			)
			if role_is_criminal:
				tags.append("criminal_role")
			section = self.tree.insert(
				"",
				"end",
				text=f"{group['role_name']} (group rank {group['role_rank']})",
				open=True,
				tags=tuple(tags),
			)
			for member in group["members"]:
				reference_roles = {
					role.strip().casefold()
					for role in member["reference_roles"].split(",")
				}
				if member["not_in_reference_group"]:
					tags = ("not_in_group",)
				elif "provincial" in reference_roles:
					tags = ("provincial_role",)
				else:
					tags = ()
				self.tree.insert(
					section,
					"end",
					text="",
					values=(member["username"], member["reference_roles"]),
					tags=tags,
				)

	def _update_action_state(self, _event=None):
		has_flagged_members = bool(
			_flagged_groups(self.result, self.export_filter_input.get())
		)
		button_state = "normal" if has_flagged_members else "disabled"
		self.export_button.configure(state=button_state)
		self.copy_button.configure(state=button_state)

	def _export_flagged(self):
		path = filedialog.asksaveasfilename(
			parent=self,
			title="Export flagged members",
			defaultextension=".txt",
			filetypes=(("Text files", "*.txt"), ("All files", "*.*")),
		)
		if not path:
			return
		try:
			with open(path, "w", encoding="utf-8") as output_file:
				output_file.write(
					format_flagged_report(
						self.result, self.export_filter_input.get()
					)
				)
				output_file.write("\n")
		except OSError as error:
			messagebox.showerror(
				"Could not export flagged members",
				str(error),
				parent=self,
			)
			return
		messagebox.showinfo(
			"Export complete",
			"Flagged members were exported to the text file.",
			parent=self,
		)

	def _copy_flagged_usernames(self):
		try:
			self.clipboard_clear()
			self.clipboard_append(
				format_flagged_usernames(
					self.result, self.export_filter_input.get()
				)
			)
			self.update_idletasks()
		except tk.TclError as error:
			messagebox.showerror(
				"Could not copy flagged usernames",
				str(error),
				parent=self,
			)
			return
		messagebox.showinfo(
			"Usernames copied",
			"Flagged usernames were copied, grouped by checked group rank.",
			parent=self,
		)
