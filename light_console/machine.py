"""Shield machine bindings. Not show content. No secrets."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

DEFAULT_MACHINE_PROFILE = (
    Path(__file__).resolve().parent.parent / "config" / "machine-profile.yaml"
)


class MachineProfileError(ValueError):
    """machine-profile.yaml is missing or incomplete."""


@dataclass(frozen=True)
class LaunchpadBinding:
    name: str
    uid: str
    profile: str
    usb_id: str = "1235:0036"
    line_fallback: str = "1"


@dataclass(frozen=True)
class LaunchControlXlBinding:
    name: str
    uid: str
    profile: str
    usb_id: str = "1235:0061"
    line_fallback: str = "1"
    # QLC Feedback goes to the LED-bridge virtual port, not the hardware.
    feedback_name: str = ""
    feedback_uid: str = ""
    feedback_line: str = ""


@dataclass(frozen=True)
class ShieldMachineProfile:
    launchpad: LaunchpadBinding
    launch_control_xl: LaunchControlXlBinding | None = None


def default_machine_profile_path() -> Path:
    return DEFAULT_MACHINE_PROFILE


def load_machine_profile(path: Path | None = None) -> ShieldMachineProfile:
    path = default_machine_profile_path() if path is None else path
    if not path.is_file():
        raise MachineProfileError(f"missing Shield machine profile: {path}")
    text = path.read_text(encoding="utf-8")
    launchpad = _parse_yaml_block(text, "launchpad")
    if not launchpad.get("name") or not launchpad.get("uid"):
        raise MachineProfileError("machine profile launchpad.name and launchpad.uid are required")
    profile = launchpad.get("profile") or "Novation Launchpad Mini"
    lcxl = _parse_yaml_block(text, "launch_control_xl")
    lcxl_binding = None
    if lcxl:
        if not lcxl.get("name") or not lcxl.get("uid"):
            raise MachineProfileError(
                "machine profile launch_control_xl.name and launch_control_xl.uid are required"
            )
        lcxl_binding = LaunchControlXlBinding(
            name=lcxl["name"],
            uid=lcxl["uid"],
            profile=lcxl.get("profile") or "Novation Launch Control XL",
            usb_id=lcxl.get("usb_id") or "1235:0061",
            line_fallback=lcxl.get("line_fallback") or "1",
            feedback_name=lcxl.get("feedback_name") or "",
            feedback_uid=lcxl.get("feedback_uid") or "",
            feedback_line=lcxl.get("feedback_line") or "",
        )
    return ShieldMachineProfile(
        launchpad=LaunchpadBinding(
            name=launchpad["name"],
            uid=launchpad["uid"],
            profile=profile,
            usb_id=launchpad.get("usb_id") or "1235:0036",
            line_fallback=launchpad.get("line_fallback") or "1",
        ),
        launch_control_xl=lcxl_binding,
    )


def _parse_yaml_block(text: str, heading: str) -> dict[str, str]:
    """Minimal YAML subset: <heading>: then indented key: value pairs."""
    in_block = False
    out: dict[str, str] = {}
    prefix = f"{heading}:"
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        if line.startswith(prefix):
            in_block = True
            continue
        if in_block and line and not line[0].isspace():
            break
        if not in_block:
            continue
        if ":" not in line:
            continue
        key, value = line.strip().split(":", 1)
        out[key.strip()] = value.strip().strip("'\"")
    return out
