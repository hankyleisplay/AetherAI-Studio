param(
    [Parameter(Mandatory=$true)]
    [ValidateSet('CaptureScreen', 'InspectUI', 'GetVolume', 'SetVolume', 'Notify')]
    [string]$Action,
    [string]$OutPath = '',
    [int]$MonitorIndex = 0,
    [int]$RegionX = 0,
    [int]$RegionY = 0,
    [int]$RegionW = 0,
    [int]$RegionH = 0,
    [int]$MaxWidth = 1280,
    [switch]$Grid,
    [string]$WindowTitle = '',
    [int]$MaxElements = 60,
    [int]$Level = 50,
    [string]$Title = 'Aether AI Studio',
    [string]$Message = ''
)

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = 'Stop'

function Emit-Json($obj) {
    $obj | ConvertTo-Json -Depth 6 -Compress
}

try {
    if ($Action -eq 'CaptureScreen') {
        Add-Type -AssemblyName System.Drawing
        Add-Type -AssemblyName System.Windows.Forms

        Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class AetherDpiHelper {
    [DllImport("user32.dll")]
    public static extern bool SetProcessDPIAware();
}
"@ -ErrorAction SilentlyContinue
        try { [AetherDpiHelper]::SetProcessDPIAware() | Out-Null } catch {}

        if ($RegionW -gt 0 -and $RegionH -gt 0) {
            $bounds = [System.Drawing.Rectangle]::new($RegionX, $RegionY, $RegionW, $RegionH)
        } elseif ($MonitorIndex -eq -1) {
            $bounds = [System.Windows.Forms.SystemInformation]::VirtualScreen
        } else {
            $screens = [System.Windows.Forms.Screen]::AllScreens
            if ($screens.Length -eq 0) {
                throw "No screens detected"
            }
            $idx = [Math]::Max(0, [Math]::Min($MonitorIndex, $screens.Length - 1))
            $bounds = $screens[$idx].Bounds
        }

        if ($bounds.Width -le 0 -or $bounds.Height -le 0) {
            throw "Invalid capture bounds"
        }

        $srcBmp = New-Object System.Drawing.Bitmap($bounds.Width, $bounds.Height)
        $srcGfx = [System.Drawing.Graphics]::FromImage($srcBmp)
        $srcGfx.CopyFromScreen($bounds.Location, [System.Drawing.Point]::Empty, $bounds.Size)
        $srcGfx.Dispose()

        $outW = $bounds.Width
        $outH = $bounds.Height
        if ($MaxWidth -gt 0 -and $outW -gt $MaxWidth) {
            $scale = $MaxWidth / [double]$outW
            $outW = [int][Math]::Round($outW * $scale)
            $outH = [int][Math]::Max(1, [Math]::Round($outH * $scale))
        }

        $outBmp = New-Object System.Drawing.Bitmap($outW, $outH)
        $gfx = [System.Drawing.Graphics]::FromImage($outBmp)
        $gfx.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
        $gfx.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
        $gfx.DrawImage($srcBmp, 0, 0, $outW, $outH)
        $srcBmp.Dispose()

        $cursorPos = [System.Windows.Forms.Cursor]::Position
        $curImgX = [int][Math]::Round((($cursorPos.X - $bounds.Left) / [double]$bounds.Width) * $outW)
        $curImgY = [int][Math]::Round((($cursorPos.Y - $bounds.Top) / [double]$bounds.Height) * $outH)

        if ($Grid) {
            $pen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(75, 0, 220, 255), 1)
            $font = New-Object System.Drawing.Font('Consolas', 9)
            $bgBrush = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(145, 10, 10, 14))
            $txtBrush = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(230, 120, 240, 255))

            for ($x = 200; $x -lt $outW; $x += 200) {
                $gfx.DrawLine($pen, $x, 0, $x, $outH)
                $gfx.FillRectangle($bgBrush, $x + 2, 2, 36, 14)
                $gfx.DrawString("$x", $font, $txtBrush, $x + 3, 2)
            }
            for ($y = 200; $y -lt $outH; $y += 200) {
                $gfx.DrawLine($pen, 0, $y, $outW, $y)
                $gfx.FillRectangle($bgBrush, 2, $y + 2, 36, 14)
                $gfx.DrawString("$y", $font, $txtBrush, 3, $y + 2)
            }

            if ($curImgX -ge 0 -and $curImgX -le $outW -and $curImgY -ge 0 -and $curImgY -le $outH) {
                $curPen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(220, 255, 75, 95), 2)
                $gfx.DrawEllipse($curPen, $curImgX - 7, $curImgY - 7, 14, 14)
                $gfx.DrawLine($curPen, $curImgX - 11, $curImgY, $curImgX + 11, $curImgY)
                $gfx.DrawLine($curPen, $curImgX, $curImgY - 11, $curImgX, $curImgY + 11)
                $curPen.Dispose()
            }

            $pen.Dispose()
            $font.Dispose()
            $bgBrush.Dispose()
            $txtBrush.Dispose()
        }

        $gfx.Dispose()

        $jpegCodec = [System.Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() | Where-Object { $_.MimeType -eq 'image/jpeg' } | Select-Object -First 1
        if ($jpegCodec) {
            $encParams = New-Object System.Drawing.Imaging.EncoderParameters(1)
            $encParams.Param[0] = New-Object System.Drawing.Imaging.EncoderParameter([System.Drawing.Imaging.Encoder]::Quality, [long]80)
            $outBmp.Save($OutPath, $jpegCodec, $encParams)
        } else {
            $outBmp.Save($OutPath, [System.Drawing.Imaging.ImageFormat]::Jpeg)
        }
        $outBmp.Dispose()

        Emit-Json ([PSCustomObject]@{
            success = $true
            screen_left = $bounds.Left
            screen_top = $bounds.Top
            screen_width = $bounds.Width
            screen_height = $bounds.Height
            image_width = $outW
            image_height = $outH
            cursor_x = $cursorPos.X
            cursor_y = $cursorPos.Y
        })
    }
    elseif ($Action -eq 'InspectUI') {
        Add-Type -AssemblyName UIAutomationClient
        Add-Type -AssemblyName UIAutomationTypes

        Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class AetherFgWin {
    [DllImport("user32.dll")]
    public static extern IntPtr GetForegroundWindow();
}
"@ -ErrorAction SilentlyContinue

        $root = [System.Windows.Automation.AutomationElement]::RootElement
        $targetWin = $null

        if ($WindowTitle) {
            $winCond = New-Object System.Windows.Automation.PropertyCondition(
                [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
                [System.Windows.Automation.ControlType]::Window
            )
            $wins = $root.FindAll([System.Windows.Automation.TreeScope]::Children, $winCond)
            foreach ($w in $wins) {
                $wName = $w.Current.Name
                if ($wName -and $wName.ToLower().Contains($WindowTitle.ToLower())) {
                    $targetWin = $w
                    break
                }
            }
        }

        if (-not $targetWin) {
            $hwnd = [AetherFgWin]::GetForegroundWindow()
            if ($hwnd -ne [IntPtr]::Zero) {
                $targetWin = [System.Windows.Automation.AutomationElement]::FromHandle($hwnd)
            }
        }
        if (-not $targetWin) {
            $targetWin = $root
        }

        $allowedTypes = @(
            'ControlType.Button', 'ControlType.Edit', 'ControlType.Document',
            'ControlType.MenuItem', 'ControlType.TabItem', 'ControlType.CheckBox',
            'ControlType.RadioButton', 'ControlType.ComboBox', 'ControlType.Hyperlink',
            'ControlType.ListItem', 'ControlType.TreeItem', 'ControlType.Slider'
        )

        $elements = New-Object System.Collections.ArrayList
        $queue = New-Object System.Collections.Queue
        $queue.Enqueue(@($targetWin, 0))
        $visited = 0

        while ($queue.Count -gt 0 -and $elements.Count -lt $MaxElements -and $visited -lt 800) {
            $item = $queue.Dequeue()
            $el = $item[0]
            $depth = $item[1]
            $visited++

            try {
                $cur = $el.Current
                $ct = $cur.ControlType.ProgrammaticName
                $rect = $cur.BoundingRectangle
                if ($depth -gt 0 -and ($allowedTypes -contains $ct) -and -not $cur.IsOffscreen -and $rect.Width -ge 2 -and $rect.Height -ge 2 -and -not [double]::IsInfinity($rect.Left) -and -not [double]::IsInfinity($rect.Top)) {
                    $cx = [int][Math]::Round($rect.Left + $rect.Width / 2.0)
                    $cy = [int][Math]::Round($rect.Top + $rect.Height / 2.0)
                    [void]$elements.Add([PSCustomObject]@{
                        name = ($cur.Name -replace '\s+', ' ').Trim()
                        type = $ct.Replace('ControlType.', '')
                        left = [int][Math]::Round($rect.Left)
                        top = [int][Math]::Round($rect.Top)
                        width = [int][Math]::Round($rect.Width)
                        height = [int][Math]::Round($rect.Height)
                        center_x = $cx
                        center_y = $cy
                    })
                }
                if ($depth -lt 6) {
                    $children = $el.FindAll([System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition)
                    $childCount = 0
                    foreach ($c in $children) {
                        $queue.Enqueue(@($c, $depth + 1))
                        $childCount++
                        if ($childCount -ge 80) { break }
                    }
                }
            } catch {}
        }

        $winTitle = ''
        try { $winTitle = $targetWin.Current.Name } catch {}

        Emit-Json ([PSCustomObject]@{
            success = $true
            window_title = $winTitle
            elements = $elements
        })
    }
    elseif ($Action -eq 'Notify') {
        Add-Type -AssemblyName System.Windows.Forms
        Add-Type -AssemblyName System.Drawing
        $notify = New-Object System.Windows.Forms.NotifyIcon
        $notify.Icon = [System.Drawing.SystemIcons]::Information
        $notify.BalloonTipTitle = if ($Title) { $Title } else { 'Aether AI Studio' }
        $notify.BalloonTipText = if ($Message) { $Message } else { 'Notification' }
        $notify.Visible = $true
        $notify.ShowBalloonTip(3000)
        Start-Sleep -Milliseconds 300
        $notify.Dispose()
        Emit-Json ([PSCustomObject]@{ success = $true })
    }
    elseif ($Action -eq 'GetVolume' -or $Action -eq 'SetVolume') {
        Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;

[Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioEndpointVolume {
    int RegisterControlChangeNotify(IntPtr pNotify);
    int UnregisterControlChangeNotify(IntPtr pNotify);
    int GetChannelCount(out uint pnChannelCount);
    int SetMasterVolumeLevel(float fLevelDB, Guid pguidEventContext);
    int SetMasterVolumeLevelScalar(float fLevel, Guid pguidEventContext);
    int GetMasterVolumeLevel(out float pfLevelDB);
    int GetMasterVolumeLevelScalar(out float pfLevel);
    int SetChannelVolumeLevel(uint nChannel, float fLevelDB, Guid pguidEventContext);
    int SetChannelVolumeLevelScalar(uint nChannel, float fLevel, Guid pguidEventContext);
    int GetChannelVolumeLevel(uint nChannel, out float pfLevelDB);
    int GetChannelVolumeLevelScalar(uint nChannel, out float pfLevel);
    int SetMute([MarshalAs(UnmanagedType.Bool)] bool bMute, Guid pguidEventContext);
    int GetMute([MarshalAs(UnmanagedType.Bool)] out bool pbMute);
}

[Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDevice {
    int Activate(ref Guid iid, int dwClsCtx, IntPtr pActivationParams, [MarshalAs(UnmanagedType.IUnknown)] out object ppInterface);
}

[Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceEnumerator {
    int EnumAudioEndpoints(int dataFlow, int dwStateMask, out IntPtr ppDevices);
    int GetDefaultAudioEndpoint(int dataFlow, int role, out IMMDevice ppEndpoint);
}

[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")]
class MMDeviceEnumeratorCom {}

public static class AetherAudio {
    private static IAudioEndpointVolume GetVolInterface() {
        var enumerator = (IMMDeviceEnumerator)(new MMDeviceEnumeratorCom());
        IMMDevice dev;
        enumerator.GetDefaultAudioEndpoint(0, 1, out dev);
        var iid = typeof(IAudioEndpointVolume).GUID;
        object volObj;
        dev.Activate(ref iid, 23, IntPtr.Zero, out volObj);
        return (IAudioEndpointVolume)volObj;
    }

    public static int GetVolume() {
        float level = 0;
        GetVolInterface().GetMasterVolumeLevelScalar(out level);
        return (int)Math.Round(level * 100.0f);
    }

    public static int SetVolume(int pct) {
        int clamped = Math.Max(0, Math.Min(100, pct));
        GetVolInterface().SetMasterVolumeLevelScalar(clamped / 100.0f, Guid.Empty);
        return clamped;
    }
}
"@ -ErrorAction SilentlyContinue

        if ($Action -eq 'GetVolume') {
            $cur = [AetherAudio]::GetVolume()
            Emit-Json ([PSCustomObject]@{ success = $true; level = $cur })
        } else {
            $res = [AetherAudio]::SetVolume($Level)
            Emit-Json ([PSCustomObject]@{ success = $true; level = $res })
        }
    }
} catch {
    Emit-Json ([PSCustomObject]@{
        success = $false
        error = "$($_.InvocationInfo.ScriptLineNumber): $($_.Exception.Message)"
    })
}
