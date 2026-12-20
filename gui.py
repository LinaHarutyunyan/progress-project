"""A simple window: enter data and read summaries without typing commands.

Open it with:   python app.py gui

This file only draws the window. What the buttons do is in ui_controller.py, which uses the
same rules and prints the same text as the command line.
"""
from __future__ import annotations

import tkinter as tk
from datetime import date, timedelta
from tkinter import messagebox, ttk

from common import AppError, parse_date
from ui_controller import Controller

STATUS_CHOICES = ("completed", "in_progress", "skipped")


class ItemsTab(ttk.Frame):
    """The list of items, with the boxes and buttons to change them."""

    def __init__(self, parent, window):
        super().__init__(parent, padding=8)
        self.window = window
        self.name_var, self.min_var = tk.StringVar(), tk.StringVar()
        self.max_var, self.unit_var, self.target_var = tk.StringVar(), tk.StringVar(), tk.StringVar()

        columns = (("id", "ID", 40), ("name", "Item", 200), ("state", "State", 80),
                   ("range", "Amount range", 150), ("target", "Daily target", 110))
        self.tree = ttk.Treeview(self, columns=[c[0] for c in columns], show="headings",
                                 height=9, selectmode="browse")
        for key, title, width in columns:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, anchor="w")
        self.tree.grid(row=0, column=0, columnspan=8, sticky="nsew")
        scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.grid(row=0, column=8, sticky="ns")
        self.tree.bind("<<TreeviewSelect>>", lambda event: self.fill_form())

        form = ttk.LabelFrame(self, text="Selected item / new item", padding=8)
        form.grid(row=1, column=0, columnspan=9, sticky="ew", pady=(8, 0))
        for column, (label, var, width) in enumerate((
                ("Name", self.name_var, 22), ("Min amount", self.min_var, 8), ("Max amount", self.max_var, 8),
                ("Unit", self.unit_var, 10), ("Daily target", self.target_var, 8))):
            ttk.Label(form, text=label).grid(row=0, column=column, sticky="w", padx=4)
            ttk.Entry(form, textvariable=var, width=width).grid(row=1, column=column, padx=4, pady=(0, 4))

        buttons = ttk.Frame(self)
        buttons.grid(row=2, column=0, columnspan=9, sticky="w", pady=(8, 0))
        for text, command in (("Add new item", self.add), ("Rename selected", self.rename),
                              ("Enable / disable selected", self.toggle), ("Set amount range", self.set_range),
                              ("Set target", self.set_target), ("Remove selected", self.remove)):
            ttk.Button(buttons, text=text, command=command).pack(side="left", padx=(0, 6))
        ttk.Label(self, wraplength=760, foreground="gray30", text=(
            "Select an item to edit it. Amount range: fill both boxes (leave both empty to stop recording an amount). "
            "Daily target: an amount if the item has a range, otherwise a percent (1-100); empty removes it.")
        ).grid(row=3, column=0, columnspan=9, sticky="w", pady=(8, 0))
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

    def refresh(self):
        selected = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for row in self.window.controller.item_rows():
            self.tree.insert("", "end", iid=str(row[0]), values=row)
        if selected and self.tree.exists(selected[0]):
            self.tree.selection_set(selected[0])

    def selected_id(self) -> int:
        selection = self.tree.selection()
        if not selection:
            raise AppError("Select an item in the list first.")
        return int(selection[0])

    def fill_form(self):
        try:
            details = self.window.controller.item_details(self.selected_id())
        except AppError:
            return
        self.name_var.set(details["name"])
        self.min_var.set(details["min"])
        self.max_var.set(details["max"])
        self.unit_var.set(details["unit"])
        self.target_var.set(details["target"])

    def _change(self, action):
        """Run an action that changes items, then show the new state everywhere."""
        if self.window.attempt(action):
            self.refresh()
            self.window.record_tab.load_day(quiet=True)

    def add(self):
        def action():
            message = self.window.controller.add_item(self.name_var.get(), self.min_var.get(), self.max_var.get(),
                                                      self.unit_var.get(), self.target_var.get())
            for var in (self.name_var, self.min_var, self.max_var, self.unit_var, self.target_var):
                var.set("")
            return message
        self._change(action)

    def rename(self):
        self._change(lambda: self.window.controller.rename_item(self.selected_id(), self.name_var.get()))

    def toggle(self):
        self._change(lambda: self.window.controller.toggle_item(self.selected_id()))

    def set_range(self):
        self._change(lambda: self.window.controller.set_range(
            self.selected_id(), self.min_var.get(), self.max_var.get(), self.unit_var.get()))

    def set_target(self):
        self._change(lambda: self.window.controller.set_target(self.selected_id(), self.target_var.get()))

    def remove(self):
        def action():
            item_id = self.selected_id()
            name = self.window.controller.item_details(item_id)["name"]
            if not self.window.confirm(f"Remove '{name}'? Its history is kept."):
                return "Nothing was removed."
            return self.window.controller.remove_item(item_id)
        self._change(action)


class RecordTab(ttk.Frame):
    """Enter the status of every enabled item for one day."""

    def __init__(self, parent, window):
        super().__init__(parent, padding=8)
        self.window = window
        self.date_var = tk.StringVar(value=date.today().isoformat())
        self.note_var = tk.StringVar()
        self.info_var = tk.StringVar()
        self.rows = []

        top = ttk.Frame(self)
        top.pack(fill="x")
        ttk.Label(top, text="Date (YYYY-MM-DD):").pack(side="left")
        ttk.Button(top, text="<", width=3, command=lambda: self.shift(-1)).pack(side="left", padx=(6, 0))
        entry = ttk.Entry(top, textvariable=self.date_var, width=12)
        entry.pack(side="left", padx=4)
        entry.bind("<Return>", lambda event: self.load_day())
        ttk.Button(top, text=">", width=3, command=lambda: self.shift(1)).pack(side="left")
        ttk.Button(top, text="Load this day", command=self.load_day).pack(side="left", padx=8)
        ttk.Label(top, textvariable=self.info_var, foreground="gray30").pack(side="left", padx=8)

        self.rows_frame = ttk.Frame(self)
        self.rows_frame.pack(fill="both", expand=True, pady=10)

        bottom = ttk.Frame(self)
        bottom.pack(fill="x")
        ttk.Label(bottom, text="Note for the day (optional):").pack(side="left")
        ttk.Entry(bottom, textvariable=self.note_var, width=60).pack(side="left", padx=6)
        ttk.Button(bottom, text="Save this day", command=self.save).pack(side="left", padx=6)

    def shift(self, days: int):
        try:
            day = date.fromisoformat(parse_date(self.date_var.get()))
        except AppError as exc:
            self.window.show_error(str(exc))
            return
        self.date_var.set((day + timedelta(days=days)).isoformat())
        self.load_day()

    def load_day(self, quiet: bool = False):
        """Show the rows for the date. quiet=True: do not pop up an error for a bad date."""
        try:
            form = self.window.controller.record_form(self.date_var.get())
        except AppError as exc:
            if not quiet:
                self.window.show_error(str(exc))
            return
        for child in self.rows_frame.winfo_children():
            child.destroy()
        self.rows = []
        if not form["rows"]:
            ttk.Label(self.rows_frame, text="There are no enabled items. Add some on the Items tab.").grid(row=0, column=0)
        else:
            for column, title in enumerate(("Item", "Status", "Percent (if in progress)", "Amount", "Allowed amount")):
                ttk.Label(self.rows_frame, text=title, font=("TkDefaultFont", 9, "bold")).grid(
                    row=0, column=column, sticky="w", padx=6, pady=(0, 4))
        for index, data in enumerate(form["rows"], start=1):
            row = {"item_id": data["item_id"], "tracks_amount": data["tracks_amount"],
                   "status": tk.StringVar(value=data["status"]), "percent": tk.StringVar(value=data["percent"]),
                   "amount": tk.StringVar(value=data["amount"])}
            ttk.Label(self.rows_frame, text=data["name"]).grid(row=index, column=0, sticky="w", padx=6, pady=2)
            ttk.Combobox(self.rows_frame, textvariable=row["status"], values=STATUS_CHOICES,
                         state="readonly", width=12).grid(row=index, column=1, padx=6)
            row["percent_entry"] = ttk.Entry(self.rows_frame, textvariable=row["percent"], width=8)
            row["percent_entry"].grid(row=index, column=2, padx=6)
            row["amount_entry"] = ttk.Entry(self.rows_frame, textvariable=row["amount"], width=10)
            row["amount_entry"].grid(row=index, column=3, padx=6)
            ttk.Label(self.rows_frame, text=data["hint"], foreground="gray30").grid(row=index, column=4, sticky="w")
            row["status"].trace_add("write", lambda *args, r=row: self.update_row(r))
            self.update_row(row)
            self.rows.append(row)
        self.note_var.set(form["note"])
        self.info_var.set(f"Editing the existing record for {form['day']}" if form["exists"]
                          else f"New record for {form['day']}")

    @staticmethod
    def update_row(row):
        """The percent box is only for 'in_progress'; the amount box only for items with a range."""
        status = row["status"].get()
        row["percent_entry"].configure(state="normal" if status == "in_progress" else "disabled")
        row["amount_entry"].configure(state="normal" if row["tracks_amount"] and status != "skipped" else "disabled")

    def save(self):
        rows = [{"item_id": r["item_id"], "status": r["status"].get(),
                 "percent": r["percent"].get(), "amount": r["amount"].get()} for r in self.rows]
        if self.window.attempt(lambda: self.window.controller.save_record(self.date_var.get(), rows, self.note_var.get())):
            self.load_day(quiet=True)


class SummaryTab(ttk.Frame):
    """Buttons that show the same summaries as the command line."""

    VIEWS = (("Daily summary", "summary"), ("Daily recap", "recap"), ("Week", "week"), ("Progress table", "table"),
             ("Trends", "trend"), ("Missing dates", "missing"), ("Compare periods", "compare"))

    def __init__(self, parent, window):
        super().__init__(parent, padding=8)
        self.window = window
        self.date_var = tk.StringVar(value=date.today().isoformat())
        self.days_var = tk.StringVar(value="7")
        self.enabled_var = tk.BooleanVar(value=False)
        self.explain_var = tk.BooleanVar(value=False)

        options = ttk.Frame(self)
        options.pack(fill="x")
        ttk.Label(options, text="Date:").pack(side="left")
        ttk.Entry(options, textvariable=self.date_var, width=12).pack(side="left", padx=(4, 12))
        ttk.Label(options, text="Days (table, missing, compare):").pack(side="left")
        ttk.Entry(options, textvariable=self.days_var, width=5).pack(side="left", padx=(4, 12))
        ttk.Checkbutton(options, text="Enabled items only", variable=self.enabled_var).pack(side="left", padx=6)
        ttk.Checkbutton(options, text="Explain trends", variable=self.explain_var).pack(side="left", padx=6)

        buttons = ttk.Frame(self)
        buttons.pack(fill="x", pady=8)
        for text, kind in self.VIEWS:
            ttk.Button(buttons, text=text, command=lambda k=kind: self.show(k)).pack(side="left", padx=(0, 6))

        holder = ttk.Frame(self)
        holder.pack(fill="both", expand=True)
        self.text = tk.Text(holder, wrap="none", font="TkFixedFont", height=20, state="disabled")
        y_scroll = ttk.Scrollbar(holder, orient="vertical", command=self.text.yview)
        x_scroll = ttk.Scrollbar(holder, orient="horizontal", command=self.text.xview)
        self.text.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)
        self.text.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")
        x_scroll.grid(row=1, column=0, sticky="ew")
        holder.columnconfigure(0, weight=1)
        holder.rowconfigure(0, weight=1)

    def set_text(self, text: str):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", text)
        self.text.configure(state="disabled")

    def show(self, kind: str):
        try:
            text = self.window.controller.view(kind, self.date_var.get(), self.days_var.get(),
                                               self.enabled_var.get(), self.explain_var.get())
        except AppError as exc:
            self.set_text(f"Problem: {exc}")
            self.window.set_status(f"Problem: {exc}")
            return
        self.set_text(text)
        self.window.set_status(f"Showing: {kind}")


class TrackerWindow(tk.Tk):
    def __init__(self, controller: Controller):
        super().__init__()
        self.controller = controller
        self.title("Progress tracker")
        self.minsize(860, 560)
        self.status = tk.StringVar(value="Ready")
        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=6, pady=(6, 0))
        self.items_tab = ItemsTab(notebook, self)
        self.record_tab = RecordTab(notebook, self)
        self.summary_tab = SummaryTab(notebook, self)
        notebook.add(self.items_tab, text="Items")
        notebook.add(self.record_tab, text="Record a day")
        notebook.add(self.summary_tab, text="Summaries")
        ttk.Label(self, textvariable=self.status, anchor="w", relief="sunken").pack(
            fill="x", side="bottom", padx=6, pady=6)
        notebook.bind("<<NotebookTabChanged>>", lambda event: self.items_tab.refresh())
        self.items_tab.refresh()
        self.record_tab.load_day(quiet=True)

    # these three are separate methods so tests can replace the pop-ups
    def show_error(self, text: str):
        self.set_status(f"Problem: {text.splitlines()[0]}")
        messagebox.showerror("Problem", text, parent=self)

    def confirm(self, question: str) -> bool:
        return messagebox.askyesno("Please confirm", question, parent=self)

    def set_status(self, text: str):
        self.status.set(text)

    def attempt(self, action) -> bool:
        """Run an action. Its message goes to the status bar; an error goes to a pop-up."""
        try:
            message = action()
        except AppError as exc:
            self.show_error(str(exc))
            return False
        if message:
            self.set_status(message)
        return True


def launch(data_file, config_file=None, snapshot_dir=None):
    try:
        window = TrackerWindow(Controller(data_file, config_file, snapshot_dir))
    except tk.TclError as exc:
        raise AppError(f"The window could not be opened ({exc}). Is a screen available?") from exc
    window.mainloop()