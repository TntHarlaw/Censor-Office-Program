from tkinter import ttk


class ResultsView(ttk.Frame):
	def __init__(self, parent):
		super().__init__(parent)
		self.rowconfigure(0, weight=1)
		self.columnconfigure(0, weight=1)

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
		self.tree.tag_configure("not_in_group", foreground="#b00020")
		self.tree.grid(row=0, column=0, sticky="nsew")

		vertical_scroll = ttk.Scrollbar(
			self, orient="vertical", command=self.tree.yview
		)
		vertical_scroll.grid(row=0, column=1, sticky="ns")
		horizontal_scroll = ttk.Scrollbar(
			self, orient="horizontal", command=self.tree.xview
		)
		horizontal_scroll.grid(row=1, column=0, sticky="ew")
		self.tree.configure(
			yscrollcommand=vertical_scroll.set,
			xscrollcommand=horizontal_scroll.set,
		)

	def show_result(self, result):
		self.tree.delete(*self.tree.get_children())
		for group in result["groups"]:
			section = self.tree.insert(
				"",
				"end",
				text=f"{group['role_name']} (group rank {group['role_rank']})",
				open=True,
				tags=("role_header",),
			)
			for member in group["members"]:
				tags = ("not_in_group",) if member["not_in_reference_group"] else ()
				self.tree.insert(
					section,
					"end",
					text="",
					values=(member["username"], member["reference_roles"]),
					tags=tags,
				)
