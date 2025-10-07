# pt_slack_monitor
Tool for monitoring PT session state and notifying on Slack

## Build Instructions

### Prerequisites

- Python 3.8 or higher
- PyInstaller
- Optional dependencies for system tray functionality:
  - `pystray` - for system tray integration
  - `Pillow` - for tray icon rendering
  - `tkinter` - for GUI dialogs (usually included with Python)

### Installing Dependencies

```bash
# Install PyInstaller
pip install pyinstaller

# Optional: Install system tray dependencies
pip install pystray pillow
```

### Building for macOS

1. **Install dependencies:**
   ```bash
   pip install pyinstaller pystray pillow
   ```

2. **Build the application:**
   ```bash
   pyinstaller PTSlackMonitor.spec
   ```

3. **The built application will be located at:**
   ```
   dist/PTSlackMonitor.app
   ```

4. **To run the application:**
   ```bash
   # From the dist directory
   open PTSlackMonitor.app
   
   # Or from command line
   ./dist/PTSlackMonitor.app/Contents/MacOS/PTSlackMonitor
   ```

### Building for Windows

1. **Install dependencies:**
   ```cmd
   pip install pyinstaller pystray pillow
   ```

2. **Build the application:**
   ```cmd
   pyinstaller PTSlackMonitor.spec
   ```

3. **The built application will be located at:**
   ```
   dist/PTSlackMonitor/
   ```

4. **To run the application:**
   ```cmd
   # Navigate to the dist directory
   cd dist\PTSlackMonitor
   
   # Run the executable
   PTSlackMonitor.exe
   ```

### Configuration

Before running the application, ensure you have a `config.json` file in the same directory as the executable. See the example configuration in the repository root.

### Development Mode

To run the application in development mode without building:

```bash
# Install dependencies
pip install pystray pillow

# Run the application
python -m pt_slack
```

### Notes

- The application requires a valid Slack user token in the configuration
- System tray functionality is optional and requires the additional dependencies
- The application will work without the system tray, but with limited functionality
- Make sure Pro Tools is running for the application to detect sessions
