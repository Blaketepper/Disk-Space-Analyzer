# Disk Space Analyzer

A lightweight Python desktop application that scans disks and folders to find the files taking up the most storage space.

## Features

- **Disk Scanning:** Scan entire drives, including C:, D:, USB drives, and external disks.
- **Folder Scanning:** Choose a specific folder to analyze.
- **Largest Files First:** Automatically sorts files from largest to smallest.
- **File Information:** Displays file name, size, location, and last modified date.
- **Progress Tracking:** Shows scan progress and status.
- **Cancel Scanning:** Stop a scan while keeping the results collected so far.
- **Open File Location:** Quickly open the folder containing a selected file.
- **Copy File Path:** Copy a file's full path to the clipboard.
- **Sortable Columns:** Sort by size, name, location, or modification date.
- **Pagination:** Displays up to 500 files per page.

## Screenshots

Add screenshots of the application here.

## Requirements

- Windows 10 or Windows 11
- Python 3.10 or newer
- Tkinter (included with most standard Python installations)

No additional Python packages are required.

## Installation

You can just download the precompiled version or follow the instruction below.

1. Download or clone this repository.

```bash
git clone https://github.com/blaketepper/disk-space-analyzer.git
```

2. Navigate into the project folder.

```bash
cd disk-space-analyzer
```

3. Run the program.

```bash
python disk_space_analyzer.py
```

## Building an EXE

You can compile the program into a standalone Windows executable using PyInstaller.

Install PyInstaller:

```bash
python -m pip install pyinstaller
```

Compile:

```bash
python -m PyInstaller --onefile --windowed disk_space_analyzer.py
```

The executable will be located in:

```text
dist/disk_space_analyzer.exe
```

## How to Use

1. Launch Disk Space Analyzer.
2. Select a drive or browse to a folder.
3. Click **Scan**.
4. Wait for the scan to finish.
5. Browse the results to identify large files.
6. Double-click a file or select it and click **Open file location**.
7. Use **Copy full path** if you want to save its location.

## Notes

- Files are sorted by size in descending order by default.
- Inaccessible folders and files may be skipped because of Windows permissions.
- Symbolic links and Windows reparse points are skipped to avoid duplicate scanning and directory loops.
- File sizes represent logical file sizes, not necessarily the exact physical disk space occupied.
- Canceling a scan preserves the results collected up to that point.

## License

This project is open source. Add your preferred license (such as MIT) to the repository before distributing it.
