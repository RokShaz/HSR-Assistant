"""PC-hosted LDPlayer transport. Accept only local emulator endpoints."""
import re
import subprocess


def emulator_serial(value):
    if not isinstance(value, str):
        raise ValueError("無效的雷電裝置序號")
    match = re.fullmatch(r"(?:emulator-|127\.0\.0\.1:|localhost:)([1-9][0-9]{0,4})", value)
    if not match or int(match.group(1)) > 65535:
        raise ValueError("請指定本機雷電模擬器序號，例如 emulator-5554 或 127.0.0.1:5555")
    return value


def run_adb(adb, args):
    """One bounded attempt only: an uncertain input may already have arrived."""
    return subprocess.check_output([*adb, *map(str, args)], timeout=9,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
