"""Simple Tkinter front-end over the same engine the CLI uses.

Compression runs on a background thread; results flow back through a
queue polled with ``after()`` so the window never freezes.
"""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from ..batch import collect_jobs, run_batch
from ..config import make_settings, parse_size
from ..results import CompressionResult, RunSummary, format_size

POLL_MS = 100


class CompressorApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        root.title("Generic Compressor")
        root.geometry("780x560")
        self.inputs: list[Path] = []
        self.queue: queue.Queue = queue.Queue()
        self.worker: threading.Thread | None = None
        self._build_widgets()

    # ------------------------------------------------------------ layout
    def _build_widgets(self) -> None:
        pad = {"padx": 8, "pady": 4}

        files_frame = ttk.LabelFrame(self.root, text="Files")
        files_frame.pack(fill="x", **pad)
        button_row = ttk.Frame(files_frame)
        button_row.pack(fill="x", padx=4, pady=4)
        ttk.Button(button_row, text="Add Files...", command=self.add_files).pack(side="left", padx=2)
        ttk.Button(button_row, text="Add Folder...", command=self.add_folder).pack(side="left", padx=2)
        ttk.Button(button_row, text="Clear", command=self.clear_files).pack(side="left", padx=2)
        self.recursive_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(button_row, text="Include subfolders",
                        variable=self.recursive_var).pack(side="left", padx=12)
        self.file_list = tk.Listbox(files_frame, height=5)
        self.file_list.pack(fill="x", padx=4, pady=(0, 4))

        mode_frame = ttk.LabelFrame(self.root, text="Compression mode")
        mode_frame.pack(fill="x", **pad)
        self.mode_var = tk.StringVar(value="quality")

        quality_row = ttk.Frame(mode_frame)
        quality_row.pack(fill="x", padx=4, pady=2)
        ttk.Radiobutton(quality_row, text="Quality", value="quality",
                        variable=self.mode_var).pack(side="left")
        self.quality_var = tk.IntVar(value=80)
        self.quality_label = ttk.Label(quality_row, text="80", width=4)
        scale = ttk.Scale(quality_row, from_=1, to=100, variable=self.quality_var,
                          command=lambda _v: self.quality_label.config(
                              text=str(self.quality_var.get())))
        scale.pack(side="left", fill="x", expand=True, padx=8)
        self.quality_label.pack(side="left")

        target_row = ttk.Frame(mode_frame)
        target_row.pack(fill="x", padx=4, pady=2)
        ttk.Radiobutton(target_row, text="Target size", value="target",
                        variable=self.mode_var).pack(side="left")
        self.target_var = tk.StringVar(value="500")
        ttk.Entry(target_row, textvariable=self.target_var, width=8).pack(side="left", padx=(14, 2))
        self.target_unit = tk.StringVar(value="KB")
        ttk.Combobox(target_row, textvariable=self.target_unit, width=4,
                     values=("KB", "MB"), state="readonly").pack(side="left")

        percent_row = ttk.Frame(mode_frame)
        percent_row.pack(fill="x", padx=4, pady=2)
        ttk.Radiobutton(percent_row, text="Reduce by", value="percent",
                        variable=self.mode_var).pack(side="left")
        self.percent_var = tk.IntVar(value=50)
        ttk.Spinbox(percent_row, from_=1, to=99, textvariable=self.percent_var,
                    width=6).pack(side="left", padx=(22, 2))
        ttk.Label(percent_row, text="%").pack(side="left")

        options_frame = ttk.LabelFrame(self.root, text="Options")
        options_frame.pack(fill="x", **pad)
        options_row = ttk.Frame(options_frame)
        options_row.pack(fill="x", padx=4, pady=2)
        self.keep_metadata_var = tk.BooleanVar(value=False)
        self.downscale_var = tk.BooleanVar(value=False)
        self.overwrite_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(options_row, text="Keep metadata",
                        variable=self.keep_metadata_var).pack(side="left", padx=4)
        ttk.Checkbutton(options_row, text="Allow downscaling",
                        variable=self.downscale_var).pack(side="left", padx=4)
        ttk.Checkbutton(options_row, text="Overwrite existing",
                        variable=self.overwrite_var).pack(side="left", padx=4)

        out_row = ttk.Frame(options_frame)
        out_row.pack(fill="x", padx=4, pady=(2, 6))
        ttk.Label(out_row, text="Output folder:").pack(side="left")
        self.output_var = tk.StringVar(value=str(Path.cwd() / "compressed"))
        ttk.Entry(out_row, textvariable=self.output_var).pack(
            side="left", fill="x", expand=True, padx=4)
        ttk.Button(out_row, text="Browse...", command=self.pick_output).pack(side="left")

        action_row = ttk.Frame(self.root)
        action_row.pack(fill="x", **pad)
        self.start_button = ttk.Button(action_row, text="Compress",
                                       command=self.start)
        self.start_button.pack(side="left")
        self.progress = ttk.Progressbar(action_row, mode="determinate")
        self.progress.pack(side="left", fill="x", expand=True, padx=8)
        self.status_label = ttk.Label(action_row, text="Ready")
        self.status_label.pack(side="left")

        columns = ("file", "before", "after", "saved", "status")
        self.tree = ttk.Treeview(self.root, columns=columns, show="headings", height=10)
        for col, title, width in (
            ("file", "File", 260), ("before", "Original", 90),
            ("after", "Compressed", 90), ("saved", "Saved", 70),
            ("status", "Status", 180),
        ):
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, anchor="w")
        self.tree.pack(fill="both", expand=True, padx=8, pady=(0, 8))

    # ----------------------------------------------------------- actions
    def add_files(self) -> None:
        picked = filedialog.askopenfilenames(title="Choose files", filetypes=[
            ("Supported", "*.jpg *.jpeg *.png *.webp *.bmp *.tif *.tiff *.gif *.pdf"),
            ("All files", "*.*"),
        ])
        for name in picked:
            self._add_input(Path(name))

    def add_folder(self) -> None:
        picked = filedialog.askdirectory(title="Choose folder")
        if picked:
            self._add_input(Path(picked))

    def _add_input(self, path: Path) -> None:
        if path not in self.inputs:
            self.inputs.append(path)
            self.file_list.insert("end", str(path))

    def clear_files(self) -> None:
        self.inputs.clear()
        self.file_list.delete(0, "end")

    def pick_output(self) -> None:
        picked = filedialog.askdirectory(title="Output folder")
        if picked:
            self.output_var.set(picked)

    def _build_settings(self):
        mode = self.mode_var.get()
        kwargs = {
            "keep_metadata": self.keep_metadata_var.get(),
            "allow_downscale": self.downscale_var.get(),
            "overwrite": self.overwrite_var.get(),
        }
        if mode == "quality":
            kwargs["quality"] = int(self.quality_var.get())
        elif mode == "target":
            kwargs["target_size_bytes"] = parse_size(
                f"{self.target_var.get()}{self.target_unit.get()}")
        else:
            kwargs["reduce_percent"] = float(self.percent_var.get())
        return make_settings(**kwargs)

    def start(self) -> None:
        if self.worker and self.worker.is_alive():
            return
        if not self.inputs:
            messagebox.showwarning("Nothing to do", "Add files or a folder first.")
            return
        try:
            settings = self._build_settings()
        except ValueError as exc:
            messagebox.showerror("Invalid settings", str(exc))
            return

        output_dir = Path(self.output_var.get())
        jobs, pre_skipped = collect_jobs(self.inputs, output_dir,
                                         self.recursive_var.get())
        if not jobs and not pre_skipped:
            messagebox.showinfo("Nothing to do", "No supported files were found.")
            return

        self.tree.delete(*self.tree.get_children())
        self.summary = RunSummary()
        for result in pre_skipped:
            self._show_result(result)
        self.progress.configure(maximum=max(len(jobs), 1), value=0)
        self.start_button.state(["disabled"])
        self.status_label.config(text=f"0 / {len(jobs)}")

        self.worker = threading.Thread(
            target=self._run_worker, args=(jobs, settings), daemon=True)
        self.worker.start()
        self.root.after(POLL_MS, self._poll_queue)

    def _run_worker(self, jobs, settings) -> None:
        # workers=1: keep it in-thread; ProcessPool from a GUI thread on
        # Windows adds spawn overhead without a UI benefit here.
        try:
            for result in run_batch(jobs, settings, workers=1):
                self.queue.put(("result", result))
        except Exception as exc:  # surface anything unexpected in the UI
            self.queue.put(("fatal", str(exc)))
        self.queue.put(("done", None))

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self.queue.get_nowait()
                if kind == "result":
                    self._show_result(payload)
                    self.progress.step(1)
                    self.status_label.config(
                        text=f"{len(self.summary.results)} done")
                elif kind == "fatal":
                    messagebox.showerror("Error", payload)
                elif kind == "done":
                    self.start_button.state(["!disabled"])
                    self.status_label.config(text="Finished")
                    return
        except queue.Empty:
            pass
        self.root.after(POLL_MS, self._poll_queue)

    def _show_result(self, result: CompressionResult) -> None:
        self.summary.add(result)
        saved = (f"{result.percent_saved:.1f}%"
                 if result.compressed_size is not None else "-")
        self.tree.insert("", "end", values=(
            result.source.name,
            format_size(result.original_size),
            format_size(result.compressed_size),
            saved,
            result.status.value + (f" ({result.message})" if result.message else ""),
        ))


def run_gui() -> None:
    root = tk.Tk()
    try:
        ttk.Style().theme_use("vista")
    except tk.TclError:
        pass
    CompressorApp(root)
    root.mainloop()


def main() -> int:
    run_gui()
    return 0


if __name__ == "__main__":
    main()
