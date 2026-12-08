# Maximise the Explainer Studio app window once it appears (run by Explainer Studio.bat).
# Chrome ignores --start-maximized when it is already running and reopens an app window at the
# size it remembered, so the launcher maximises the window itself.
param([int]$Seconds = 20)

Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public static class StudioWin {
    delegate bool EnumProc(IntPtr h, IntPtr l);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc f, IntPtr l);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll")] static extern bool IsZoomed(IntPtr h);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr h, int cmd);
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
    // Maximise every visible Chrome/Edge window showing the Studio; returns how many it found.
    public static int Maximize() {
        int found = 0;
        EnumWindows((h, l) => {
            if (!IsWindowVisible(h)) return true;
            var c = new StringBuilder(64); GetClassName(h, c, 64);
            if (c.ToString() != "Chrome_WidgetWin_1") return true;
            var t = new StringBuilder(256); GetWindowText(h, t, 256);
            var s = t.ToString();
            if (s == "Explainer Studio" || s.StartsWith("127.0.0.1:8797")) {
                found++;
                if (!IsZoomed(h)) { ShowWindow(h, 3); SetForegroundWindow(h); }
            }
            return true;
        }, IntPtr.Zero);
        return found;
    }
}
"@

$end = (Get-Date).AddSeconds($Seconds)
while ((Get-Date) -lt $end) {
    if ([StudioWin]::Maximize() -gt 0) { break }
    Start-Sleep -Milliseconds 250
}
