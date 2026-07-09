# Building HistoView for Ubuntu

This guide walks you through cloning the repository, building a native `.deb` package, installing it, and running HistoView on Ubuntu.

---

## Table of Contents

- [Prerequisites](#prerequisites)
- [Step 1: Clone the Repository](#step-1-clone-the-repository)
- [Step 2: Install System Dependencies](#step-2-install-system-dependencies)
- [Step 3: Set Up Python Virtual Environment](#step-3-set-up-python-virtual-environment)
- [Step 4: Install Python Dependencies](#step-4-install-python-dependencies)
- [Step 5: Build the Binary (PyInstaller)](#step-5-build-the-binary-pyinstaller)
- [Step 6: Build the .deb Package](#step-6-build-the-deb-package)
- [Step 7: Install the .deb Package](#step-7-install-the-deb-package)
- [Step 8: Run HistoView](#step-8-run-histoview)
- [Using HistoView](#using-histoview)
- [Uninstalling](#uninstalling)
- [Troubleshooting](#troubleshooting)

---

## Prerequisites

- **Ubuntu 22.04 or 24.04** (other Debian-based distros may work too)
- **Administrator access** (for installing system packages)
- **Internet connection** (for downloading dependencies)

---

## Step 1: Clone the Repository

Open a terminal and run:

```bash
git clone <repository-url> histoview
cd histoview
```

Replace `<repository-url>` with the actual Git clone URL.

---

## Step 2: Install System Dependencies

These packages are required for building the binary and for the native desktop window at runtime:

```bash
sudo apt update
sudo apt install -y \
    python3 \
    python3-pip \
    python3-venv \
    python3-gi \
    gcc \
    libpq-dev \
    libffi-dev \
    libgirepository1.0-dev \
    libgtk-3-dev \
    libwebkit2gtk-4.1-dev \
    gir1.2-webkit2-4.1
```

These are all needed:

| Package | Purpose |
|---------|---------|
| `python3`, `python3-pip`, `python3-venv` | Python environment |
| `gcc`, `libffi-dev` | For compiling C extensions (pandas, numpy) |
| `libpq-dev` | PostgreSQL client headers (needed for psycopg2) |
| `python3-gi`, `libgirepository1.0-dev` | PyGObject (GTK bindings for native window) |
| `libgtk-3-dev` | GTK3 development headers |
| `libwebkit2gtk-4.1-dev`, `gir1.2-webkit2-4.1` | WebKit engine for the native window |

---

## Step 3: Set Up Python Virtual Environment

```bash
python3 -m venv venv
source venv/bin/activate
```

Your terminal prompt should now show `(venv)` at the beginning.

---

## Step 4: Install Python Dependencies

```bash
pip install --upgrade pip
pip install -r requirements.txt
pip install pyinstaller
```

This installs all Python libraries including:

- `nicegui` — UI framework
- `pywebview` — Native desktop window engine
- `psycopg2` — PostgreSQL database driver
- `pandas`, `numpy` — Data processing
- `pyinstaller` — For building the standalone binary
- Various async web libraries (uvicorn, fastapi, socketio, etc.)

---

## Step 5: Build the Binary (PyInstaller)

Run PyInstaller using the provided spec file:

```bash
pyinstaller --clean histoview.spec
```

This will:

1. Analyze the Python source code and all imported modules
2. Bundle everything into a standalone directory at `dist/histoview/`
3. The binary itself is at `dist/histoview/histoview`

**Build time:** 1–5 minutes depending on your system.

**Expected output:**
```
$ ls -lh dist/histoview/histoview
-rwxr-xr-x 1 user user  XXXM ... dist/histoview/histoview
```

(The binary will be several hundred megabytes due to bundled pandas/numpy.)

---

## Step 6: Build the .deb Package

```bash
chmod +x build-deb.sh
./build-deb.sh
```

This script:

1. Makes sure the PyInstaller binary exists
2. Copies it into the `packaging/` directory structure
3. Sets correct file permissions
4. Runs `dpkg-deb` to produce `dist/histoview_1.0.0_amd64.deb`

**If you get a "dpkg-deb: command not found" error**, install it:

```bash
sudo apt install dpkg-dev
```

Then re-run `./build-deb.sh`.

**Expected output:**
```
$ ls -lh dist/histoview_1.0.0_amd64.deb
-rw-r--r-- 1 user user  XXM ... dist/histoview_1.0.0_amd64.deb
```

---

## Step 7: Install the .deb Package

```bash
sudo dpkg -i dist/histoview_1.0.0_amd64.deb
```

If there are missing dependency warnings, fix them with:

```bash
sudo apt-get install -f
```

This installs any missing runtime libraries automatically.

**What gets installed:**

| Path | Purpose |
|------|---------|
| `/opt/histoview/histoview` | The main binary |
| `/opt/histoview/histoview-wrapper.sh` | Launcher script |
| `/usr/share/applications/histoview.desktop` | App menu entry |
| `/usr/share/icons/hicolor/scalable/apps/histoview.svg` | App icon |
| `/etc/systemd/system/histoview.service` | Systemd service (optional) |

---

## Step 8: Run HistoView

### Option A: Desktop App (Recommended)

1. Open the Ubuntu **Applications menu** (press the Super/Windows key)
2. Search for **"HistoView"**
3. Click the icon to launch

The native desktop window will open. It looks and behaves like any other Ubuntu application.

### Option B: Command Line

```bash
/opt/histoview/histoview-wrapper.sh
```

### Option C: Background Service (Advanced)

To run HistoView as a system service that starts automatically on boot:

```bash
sudo systemctl enable histoview
sudo systemctl start histoview
```

Check its status with:

```bash
sudo systemctl status histoview
```

---

## Using HistoView

Once the native window opens, you will see:

1. **Connect to PostgreSQL** — Click the "Connect to PostgreSQL" button, enter your database credentials (host, port, database name, user, password), and click "Connect"
2. **Select Channels** — After connecting, choose one or more channels from the dropdown
3. **Set Date Range** — Pick the start and end date/time for the data you want to view
4. **Plot Mode** — Choose between overlaying all channels on one plot or separate subplots
5. **Load Data & Plot** — Click to fetch data and display the interactive time-series chart
6. **Export** — Export data as CSV (combined or separate files per channel)

### Database Connection Fields

| Field | Example |
|-------|---------|
| Host | `192.168.1.100` or `localhost` |
| Port | `5432` (default PostgreSQL port) |
| Database | `mydatabase` |
| User | `myuser` |
| Password | `mypassword` |

---

## Uninstalling

To remove HistoView from your system:

```bash
sudo dpkg -r histoview
```

This stops and removes the service (if running), and deletes all installed files.

---

## Troubleshooting

### "Failed to connect to database" error

- Verify PostgreSQL is running: `sudo systemctl status postgresql`
- Check host/port/user/password are correct
- Ensure the user has access to the database
- Try connecting with `psql` directly to isolate the issue

### "libwebkit2gtk-4.1-0: cannot open shared object file" error

The WebKit runtime library is missing. Install it:

```bash
sudo apt install libwebkit2gtk-4.1-0 gir1.2-webkit2-4.1 python3-gi
```

### Native window doesn't open

Make sure you are running on a desktop environment (not an SSH session without X forwarding). The app needs a display server (X11 or Wayland).

If running over SSH, use:

```bash
export DISPLAY=:0
/opt/histoview/histoview-wrapper.sh
```

### PyInstaller build fails with "Unable to find ...

### Permission errors during `dpkg -i`

Run with `sudo`:

```bash
sudo dpkg -i dist/histoview_1.0.0_amd64.deb
```

### "dpkg-deb: command not found"

Install the packaging tools:

```bash
sudo apt install dpkg-dev
```
