import os
import sys
import stat
import queue
import threading
import subprocess
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from datetime import datetime


APP_TITLE = "Disk Space Analyzer"
PAGE_SIZE = 500


def get_windows_drives():
    """Return available Windows drive roots such as C:\\ and D:\\."""
    if os.name != "nt":
        return []
    drives = []
    for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        drive = f"{letter}:\\"
        if os.path.exists(drive):
            drives.append(drive)
    return drives


def format_size(size):
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB", "PB"):
        if value < 1024 or unit == "PB":
            if unit == "B":
                return f"{int(value):,} {unit}"
            return f"{value:,.2f} {unit}"
        value /= 1024
    return f"{size:,} B"


def format_modified(timestamp):
    try:
        return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M")
    except (OSError, OverflowError, ValueError):
        return "Unknown"


def scan_disk(start_path, stop_event, result_queue):
    """Walk a directory tree without following symlinks or Windows reparse points."""
    files = []
    directories_scanned = 0
    entries_checked = 0
    inaccessible = 0
    stack = [start_path]

    while stack and not stop_event.is_set():
        current_dir = stack.pop()
        try:
            with os.scandir(current_dir) as iterator:
                directories_scanned += 1
                for entry in iterator:
                    if stop_event.is_set():
                        break
                    entries_checked += 1
                    try:
                        # Avoid symbolic links and Windows junctions/reparse points,
                        # which can lead outside the selected disk or create loops.
                        if entry.is_symlink():
                            continue

                        info = entry.stat(follow_symlinks=False)
                        attributes = getattr(info, "st_file_attributes", 0)
                        is_reparse_point = bool(attributes & 0x400)
                        if is_reparse_point:
                            continue

                        if stat.S_ISDIR(info.st_mode):
                            stack.append(entry.path)
                        elif stat.S_ISREG(info.st_mode):
                            files.append((info.st_size, entry.name, entry.path, info.st_mtime))

                    except (PermissionError, FileNotFoundError, OSError):
                        inaccessible += 1

                    if entries_checked % 500 == 0:
                        result_queue.put(("progress", len(files), directories_scanned, inaccessible))

        except (PermissionError, FileNotFoundError, NotADirectoryError, OSError):
            inaccessible += 1

        if entries_checked % 500 == 0:
            result_queue.put(("progress", len(files), directories_scanned, inaccessible))

    # Keep partial results when the user cancels.
    files.sort(key=lambda item: item[0], reverse=True)
    result_queue.put(("done", files, directories_scanned, inaccessible, stop_event.is_set()))


class DiskSpaceAnalyzer:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("1100x700")
        self.root.minsize(760, 480)

        self.messages = queue.Queue()
        self.stop_event = threading.Event()
        self.scan_thread = None
        self.all_files = []
        self.current_page = 0
        self.page_size = PAGE_SIZE
        self.displayed_items = []
        self.sort_column = "size"
        self.sort_descending = True
        self.scanning = False

        self.path_var = tk.StringVar(value=self._default_path())
        self.drive_var = tk.StringVar()
        self.status_var = tk.StringVar(value="Choose a disk or folder, then click Scan.")
        self.summary_var = tk.StringVar(value="No scan results yet.")
        self.page_var = tk.StringVar(value="")

        self._build_ui()
        self._refresh_drives()
        self.root.after(100, self._process_messages)

    def _default_path(self):
        drives = get_windows_drives()
        if drives:
            return drives[0]
        return os.path.abspath(os.sep)

    def _build_ui(self):
        style = ttk.Style()
        try:
            style.theme_use("vista" if os.name == "nt" else "clam")
        except tk.TclError:
            pass

        main = ttk.Frame(self.root, padding=12)
        main.pack(fill="both", expand=True)

        title = ttk.Label(main, text="Disk Space Analyzer", font=("Segoe UI", 19, "bold"))
        title.pack(anchor="w")
        subtitle = ttk.Label(
            main,
            text="Find the largest files on any selected drive or folder.",
            foreground="#666666",
        )
        subtitle.pack(anchor="w", pady=(0, 12))

        choose_frame = ttk.LabelFrame(main, text="Scan location", padding=10)
        choose_frame.pack(fill="x", pady=(0, 10))

        path_row = ttk.Frame(choose_frame)
        path_row.pack(fill="x")
        self.path_entry = ttk.Entry(path_row, textvariable=self.path_var)
        self.path_entry.pack(side="left", fill="x", expand=True)
        ttk.Button(path_row, text="Browse…", command=self._browse_folder).pack(side="left", padx=(8, 0))

        drive_row = ttk.Frame(choose_frame)
        drive_row.pack(fill="x", pady=(8, 0))
        ttk.Label(drive_row, text="Available drives:").pack(side="left")
        self.drive_combo = ttk.Combobox(
            drive_row, textvariable=self.drive_var, state="readonly", width=12
        )
        self.drive_combo.pack(side="left", padx=(8, 8))
        self.drive_combo.bind("<<ComboboxSelected>>", self._drive_selected)
        ttk.Button(drive_row, text="Refresh drives", command=self._refresh_drives).pack(side="left")

        action_row = ttk.Frame(main)
        action_row.pack(fill="x", pady=(0, 10))
        self.scan_button = ttk.Button(action_row, text="Scan", command=self.start_scan)
        self.scan_button.pack(side="left")
        self.cancel_button = ttk.Button(action_row, text="Cancel scan", command=self.cancel_scan, state="disabled")
        self.cancel_button.pack(side="left", padx=(8, 0))
        self.progress = ttk.Progressbar(action_row, mode="indeterminate")
        self.progress.pack(side="left", fill="x", expand=True, padx=(14, 0))

        summary_frame = ttk.Frame(main)
        summary_frame.pack(fill="x", pady=(0, 8))
        ttk.Label(summary_frame, textvariable=self.summary_var).pack(side="left")
        ttk.Label(summary_frame, textvariable=self.status_var, foreground="#555555").pack(side="right")

        table_frame = ttk.Frame(main)
        table_frame.pack(fill="both", expand=True)

        columns = ("size", "name", "folder", "modified")
        self.table = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="browse")
        self.table.heading("size", text="Size", command=lambda: self._sort_by("size"))
        self.table.heading("name", text="File name", command=lambda: self._sort_by("name"))
        self.table.heading("folder", text="Location", command=lambda: self._sort_by("folder"))
        self.table.heading("modified", text="Modified", command=lambda: self._sort_by("modified"))
        self.table.column("size", width=125, minwidth=100, anchor="e", stretch=False)
        self.table.column("name", width=250, minwidth=130)
        self.table.column("folder", width=560, minwidth=180)
        self.table.column("modified", width=145, minwidth=125, stretch=False)

        vertical = ttk.Scrollbar(table_frame, orient="vertical", command=self.table.yview)
        horizontal = ttk.Scrollbar(table_frame, orient="horizontal", command=self.table.xview)
        self.table.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.table.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)
        self.table.bind("<Double-1>", lambda _event: self.open_selected_location())

        bottom = ttk.Frame(main)
        bottom.pack(fill="x", pady=(8, 0))
        ttk.Button(bottom, text="Open file location", command=self.open_selected_location).pack(side="left")
        ttk.Button(bottom, text="Copy full path", command=self.copy_selected_path).pack(side="left", padx=(8, 0))

        page_controls = ttk.Frame(bottom)
        page_controls.pack(side="right")
        self.previous_button = ttk.Button(page_controls, text="← Previous", command=self.previous_page, state="disabled")
        self.previous_button.pack(side="left")
        ttk.Label(page_controls, textvariable=self.page_var, width=23, anchor="center").pack(side="left", padx=8)
        self.next_button = ttk.Button(page_controls, text="Next →", command=self.next_page, state="disabled")
        self.next_button.pack(side="left")

        note = ttk.Label(
            main,
            text="File sizes are logical file sizes. Protected folders may be skipped when Windows denies access.",
            foreground="#777777",
        )
        note.pack(anchor="w", pady=(8, 0))

    def _refresh_drives(self):
        drives = get_windows_drives()
        self.drive_combo["values"] = drives
        if drives:
            if self.drive_var.get() not in drives:
                self.drive_var.set(drives[0])
        else:
            self.drive_var.set("Not available")

    def _drive_selected(self, _event=None):
        selected = self.drive_var.get()
        if selected and selected != "Not available":
            self.path_var.set(selected)

    def _browse_folder(self):
        selected = filedialog.askdirectory(initialdir=self.path_var.get() or os.getcwd())
        if selected:
            self.path_var.set(selected)

    def start_scan(self):
        if self.scanning:
            return
        selected_path = os.path.abspath(os.path.expanduser(self.path_var.get().strip().strip('"')))
        if not os.path.isdir(selected_path):
            messagebox.showerror("Invalid location", "Please select an existing disk or folder.")
            return

        self.path_var.set(selected_path)
        self.all_files = []
        self.current_page = 0
        self._clear_table()
        self.summary_var.set("Scanning…")
        self.status_var.set("Starting scan")
        self.scanning = True
        self.stop_event.clear()
        self.scan_button.configure(state="disabled")
        self.cancel_button.configure(state="normal")
        self.progress.start(12)

        self.scan_thread = threading.Thread(
            target=scan_disk,
            args=(selected_path, self.stop_event, self.messages),
            daemon=True,
        )
        self.scan_thread.start()

    def cancel_scan(self):
        if self.scanning:
            self.stop_event.set()
            self.status_var.set("Cancelling…")
            self.cancel_button.configure(state="disabled")

    def _process_messages(self):
        try:
            while True:
                message = self.messages.get_nowait()
                kind = message[0]
                if kind == "progress":
                    _, file_count, directory_count, inaccessible = message
                    self.status_var.set(
                        f"Found {file_count:,} files · Scanned {directory_count:,} folders · Skipped {inaccessible:,} inaccessible entries"
                    )
                elif kind == "done":
                    _, files, directory_count, inaccessible, cancelled = message
                    self._finish_scan(files, directory_count, inaccessible, cancelled)
        except queue.Empty:
            pass
        self.root.after(100, self._process_messages)

    def _finish_scan(self, files, directory_count, inaccessible, cancelled):
        self.scanning = False
        self.progress.stop()
        self.scan_button.configure(state="normal")
        self.cancel_button.configure(state="disabled")
        self.all_files = files
        self.current_page = 0
        total_bytes = sum(item[0] for item in files)
        self.summary_var.set(
            f"{len(files):,} files · {format_size(total_bytes)} total · {directory_count:,} folders scanned"
        )
        ending = "Scan cancelled" if cancelled else "Scan complete"
        self.status_var.set(f"{ending} · {inaccessible:,} inaccessible entries skipped")
        self._show_page()

    def _clear_table(self):
        for item in self.table.get_children():
            self.table.delete(item)
        self.page_var.set("")
        self.previous_button.configure(state="disabled")
        self.next_button.configure(state="disabled")

    def _sort_by(self, column):
        if not self.all_files:
            return
        if self.sort_column == column:
            self.sort_descending = not self.sort_descending
        else:
            self.sort_column = column
            self.sort_descending = column == "size"

        key_functions = {
            "size": lambda item: item[0],
            "name": lambda item: item[1].casefold(),
            "folder": lambda item: item[2].casefold(),
            "modified": lambda item: item[3],
        }
        self.all_files.sort(key=key_functions[column], reverse=self.sort_descending)
        self.current_page = 0
        self._show_page()

    def _show_page(self):
        self._clear_table()
        total = len(self.all_files)
        if total == 0:
            self.page_var.set("No files found")
            return

        page_count = (total + self.page_size - 1) // self.page_size
        self.current_page = max(0, min(self.current_page, page_count - 1))
        start = self.current_page * self.page_size
        end = min(start + self.page_size, total)
        self.displayed_items = self.all_files[start:end]

        for global_index, item in enumerate(self.displayed_items, start=start):
            size, name, full_path, modified = item
            folder = os.path.dirname(full_path)
            self.table.insert(
                "", "end", iid=str(global_index),
                values=(format_size(size), name, folder, format_modified(modified)),
            )

        self.page_var.set(f"Page {self.current_page + 1} of {page_count} · {total:,} files")
        self.previous_button.configure(state="normal" if self.current_page > 0 else "disabled")
        self.next_button.configure(state="normal" if self.current_page < page_count - 1 else "disabled")

    def previous_page(self):
        if self.current_page > 0:
            self.current_page -= 1
            self._show_page()

    def next_page(self):
        if (self.current_page + 1) * self.page_size < len(self.all_files):
            self.current_page += 1
            self._show_page()

    def _selected_path(self):
        selection = self.table.selection()
        if not selection:
            messagebox.showinfo("Select a file", "Please select a file in the list first.")
            return None
        try:
            index = int(selection[0])
            return self.all_files[index][2]
        except (ValueError, IndexError):
            return None

    def open_selected_location(self):
        path = self._selected_path()
        if not path:
            return
        folder = os.path.dirname(path)
        try:
            if os.name == "nt":
                os.startfile(folder)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", folder])
            else:
                subprocess.Popen(["xdg-open", folder])
        except Exception as error:
            messagebox.showerror("Could not open location", str(error))

    def copy_selected_path(self):
        path = self._selected_path()
        if path:
            self.root.clipboard_clear()
            self.root.clipboard_append(path)
            self.status_var.set("File path copied to clipboard")


def main():
    root = tk.Tk()
    DiskSpaceAnalyzer(root)
    root.mainloop()


if __name__ == "__main__":
    main()
