# Capture the actual frameless Windows application, including its WebView2 content.
param([Parameter(Mandatory)][string]$Executable, [Parameter(Mandatory)][string]$OutputPath)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
Add-Type @'
using System;
using System.Runtime.InteropServices;
public class WindowCapture {
    [StructLayout(LayoutKind.Sequential)]
    public struct Rect { public int Left, Top, Right, Bottom; }
    [DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr hwnd, out Rect rect);
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr hwnd, IntPtr dc, uint flags);
    [DllImport("user32.dll")] public static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context);
}
'@
$null = [WindowCapture]::SetThreadDpiAwarenessContext([IntPtr](-4))
$app = Start-Process -FilePath $Executable -PassThru
try {
    $deadline = [datetime]::UtcNow.AddSeconds(30)
    do {
        Start-Sleep -Milliseconds 250
        $app.Refresh()
        $handle = $app.MainWindowHandle
    } while ($handle -eq 0 -and !$app.HasExited -and [datetime]::UtcNow -lt $deadline)
    if ($handle -eq 0) { throw 'DSNative did not open a window.' }
    Start-Sleep -Seconds 5
    $rect = New-Object WindowCapture+Rect
    if (![WindowCapture]::GetClientRect($handle, [ref]$rect)) { throw 'Could not measure window.' }
    $bitmap = [Drawing.Bitmap]::new($rect.Right, $rect.Bottom)
    $graphics = [Drawing.Graphics]::FromImage($bitmap)
    $dc = $graphics.GetHdc()
    try {
        if (![WindowCapture]::PrintWindow($handle, $dc, 3)) { throw 'Window capture failed.' }
    } finally {
        $graphics.ReleaseHdc($dc)
        $graphics.Dispose()
    }
    $bitmap.Save($OutputPath, [Drawing.Imaging.ImageFormat]::Png)
    $bitmap.Dispose()
} finally {
    if (!$app.HasExited) { $app.Kill() }
}
