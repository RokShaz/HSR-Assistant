"""Compile our MFAAvalonia desktop entry point against the bundled Windows runtime."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "desktop/dashboard"


def build(folder):
    folder = Path(folder).resolve()
    ui = folder / "mfa"
    libs = ui / "libs"
    runtime, = (folder / "dotnet/shared/Microsoft.NETCore.App").iterdir()
    sdk = subprocess.check_output(["dotnet", "--list-sdks"], text=True).strip().splitlines()[-1]
    version, path = sdk.split(" [", 1)
    compiler = Path(path.rstrip("]")) / version / "Roslyn/bincore/csc.dll"
    references = [p for p in runtime.glob("*.dll") if p.name.startswith("System.") and not p.name.endswith(".Native.dll") or p.name in
                  ("netstandard.dll", "mscorlib.dll", "Microsoft.CSharp.dll")]
    references += [libs / (name + ".dll") for name in ("Avalonia.Base", "Avalonia.Controls", "Avalonia.Desktop",
                   "Avalonia.Fonts.Inter", "Avalonia.Markup.Xaml", "MFAAvalonia.Core", "MaaFramework.Binding",
                   "MaaFramework.Binding.Native", "Newtonsoft.Json", "SkiaSharp", "SukiUI")]
    with tempfile.TemporaryDirectory() as tmp:
        options = Path(tmp) / "compile.rsp"
        options.write_text("".join(f'-r:"{item}"\n' for item in references), "utf8")
        subprocess.run(["dotnet", str(compiler), "-nologo", "-noconfig", "-nostdlib", "-target:winexe",
                        "-optimize+", "-deterministic", "-langversion:latest", f"-out:{ui / 'MFAAvalonia.dll'}",
                        "@" + str(options), *map(str, sorted(SOURCE.glob("*.cs")))], check=True)


if __name__ == "__main__":
    import sys
    build(sys.argv[1])
