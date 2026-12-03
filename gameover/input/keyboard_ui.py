import sys
import subprocess
from textual.app import App, ComposeResult
from textual.widgets import Static, Button, Label, RichLog, Pretty, TextArea
from textual.containers import Grid, Horizontal, Vertical
from textual.reactive import reactive
from gameover.input.ergodox_tony import large
from gameover.input.windows_constants import *


from gameover.input.hotkeys import KeyState, InputState, TriggerInfo


class StdoutRedirector:
    def __init__(self, log: RichLog):
        self.log = log

    def write(self, msg):
        if msg.strip():
            self.log.write(msg)  # send to RichLog

    def flush(self):  # needed for compatibility
        pass


class KeyboardUI(App):
    CSS_PATH = "keyboard_styles.tcss"

    def compose(self) -> ComposeResult:
        self.buttons = {}
        self.logger = None
        self.pretty_box = None
        self.pretty_data = {}
        self.text_area = None
        self.derp_status = None
        key_type_and_content = parse_keyboard_layout(large)
        with Vertical(id="main-container"):
            with Horizontal(id="controls"):
                self.derp_button = Button("Toggle Force DERP", id="derp-toggle", variant="primary")
                yield self.derp_button
                self.derp_status = Static("DERP: checking...", id="derp-status")
                yield self.derp_status
            with Grid(id="keyboard-grid"):
                for key_type, key_content in key_type_and_content:
                    if key_type == "long-bottom":
                        continue
                    if key_type == "mid-line":
                        continue
                    is_disabled = key_type == "placeholder"
                    button = Static(
                        key_content, classes=f"key {key_type}", disabled=is_disabled
                    )
                    if not is_disabled:
                        key_vk = keystr_to_vk(key_content)
                        self.buttons[key_vk] = button
                    yield button
            self.pretty_box = Pretty(self.pretty_data, id="pretty-box")
            yield self.pretty_box
            self.text_area = TextArea(id="text-area", text="test")
            yield self.text_area
            self.logger = RichLog(id="log")
            yield self.logger

    def on_mount(self):
        assert self.logger
        sys.stdout = StdoutRedirector(self.logger)
        sys.stderr = StdoutRedirector(self.logger)
        self.update_derp_status()
        self.set_interval(5, self.update_derp_status)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "derp-toggle":
            self.toggle_force_derp()

    def get_force_derp_status(self) -> bool:
        try:
            result = subprocess.run(
                ["powershell", "-Command", 
                 "if (Get-ItemProperty -Path 'HKLM:\\SYSTEM\\CurrentControlSet\\Services\\Tailscale' -Name Environment -ErrorAction SilentlyContinue) { "
                 "$env = Get-ItemPropertyValue -Path 'HKLM:\\SYSTEM\\CurrentControlSet\\Services\\Tailscale' -Name Environment; "
                 "if ($env -contains 'TS_DEBUG_ALWAYS_USE_DERP=true') { 'ON' } else { 'OFF' } } else { 'OFF' }"],
                capture_output=True, text=True, timeout=10
            )
            return "ON" in result.stdout
        except Exception as e:
            print(f"Error checking DERP status: {e}")
            return False

    def update_derp_status(self):
        is_on = self.get_force_derp_status()
        status_text = "Force DERP: ON" if is_on else "Force DERP: OFF"
        if self.derp_status:
            self.derp_status.update(status_text)
        # Also update pretty box with tailscale info
        self.update_tailscale_info()

    def update_tailscale_info(self):
        try:
            result = subprocess.run(
                ["tailscale", "status"],
                capture_output=True, text=True, timeout=5
            )
            # Extract key lines
            lines = result.stdout.splitlines()
            desktop_line = next((l for l in lines if "desktop" in l and "100.81.187.123" in l), "desktop: unknown")
            bwg_line = next((l for l in lines if "bwg" in l), "bwg: unknown")
            self.set_pretty_data("desktop", desktop_line.strip())
            self.set_pretty_data("bwg", bwg_line.strip())
        except Exception as e:
            self.set_pretty_data("tailscale", f"error: {e}")

    def toggle_force_derp(self):
        is_on = self.get_force_derp_status()
        try:
            if is_on:
                # Turn off
                ps = '''
$reg = "HKLM:\\SYSTEM\\CurrentControlSet\\Services\\Tailscale"
$cur = @(Get-ItemPropertyValue -Path $reg -Name Environment -ErrorAction SilentlyContinue)
$new = $cur | Where-Object { $_ -ne "TS_DEBUG_ALWAYS_USE_DERP=true" }
Set-ItemProperty -Path $reg -Name Environment -Value $new
Get-Process -Name "tailscaled","tailscale-ipn" -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 2
Start-Service Tailscale
'''
            else:
                # Turn on
                ps = '''
$reg = "HKLM:\\SYSTEM\\CurrentControlSet\\Services\\Tailscale"
$val = "TS_DEBUG_ALWAYS_USE_DERP=true"
if (Get-ItemProperty -Path $reg -Name Environment -ErrorAction SilentlyContinue) {
  $cur = @(Get-ItemPropertyValue -Path $reg -Name Environment)
  if ($cur -notcontains $val) {
    Set-ItemProperty -Path $reg -Name Environment -Value ($cur + $val)
  }
} else {
  New-ItemProperty -Path $reg -Name Environment -Value $val -PropertyType MultiString
}
Get-Process -Name "tailscaled","tailscale-ipn" -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 2
Start-Service Tailscale
'''
            subprocess.run(["powershell", "-Command", ps], timeout=30)
            self.update_derp_status()
            print("Force DERP toggled")
        except Exception as e:
            print(f"Error toggling DERP: {e}")

    def set_pretty_data(self, key, value):
        self.pretty_data[key] = value
        self.pretty_box.update(self.pretty_data)

    def process_key_change(
        self,
        trigger_info: TriggerInfo,
    ):
        vk_code = trigger_info.vk_code
        is_pressed = trigger_info.is_pressed
        is_software_triggered = trigger_info.is_software_triggered
        button = self.buttons.get(vk_code, None)
        classes = ""
        if is_software_triggered:
            classes = "software-triggered"
        else:
            classes = "hardware-triggered"

        if button is not None:
            if is_pressed:
                button.add_class(classes)
            else:
                button.remove_class(classes)
            button.refresh()


def parse_keyboard_layout(layout_string) -> list[tuple[str, str]]:

    content_rows_only = []
    for line_num, line in enumerate(layout_string.split("\n")):
        if line.strip() == "":
            continue
        if line_num % 2 == 1:
            continue
        content_rows_only.append(line)

    def get_key_content(
        row, col, content_rows_only, do_not_recurse=False
    ) -> tuple[str, str]:
        key_type = "placeholder"
        key_content = ""

        line = content_rows_only[row]
        range_start = 1 + col * 6
        range_end = range_start + 5
        key_content = line[range_start:range_end]
        key_content = key_content.strip()

        if key_content != "":
            key_type = "normal"

        if key_content == "·":
            key_type = "mid-line"
            key_content = ""

        if key_content == "^":
            key_type = "long"
            # look below to get the content of the long key
            _, key_content = get_key_content(
                row + 1, col, content_rows_only, do_not_recurse=True
            )

        # look above to check if the key is bottom of a long key
        if row > 0 and key_type == "normal" and not do_not_recurse:
            above_key_type, _ = get_key_content(
                row - 1, col, content_rows_only)
            if above_key_type == "long":
                key_type = "long-bottom"

        return key_type, key_content

    key_type_and_content = []

    for row in range(len(content_rows_only)):
        for col in range(15):
            key_type, key_content = get_key_content(
                row, col, content_rows_only)
            key_type_and_content.append((key_type, key_content))

    return key_type_and_content


if __name__ == "__main__":
    app = KeyboardUI()
    app.run()
    # print(large)
    # key_type_and_content = parse_keyboard_layout(large)
    # print(key_type_and_content)
