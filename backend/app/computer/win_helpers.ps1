param(
    [Parameter(Mandatory=$true)]
    [ValidateSet('InspectUI')]
    [string]$Action,
    [string]$WindowTitle = '',
    [long]$Hwnd = 0,
    [int]$MaxElements = 60
)

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = 'Stop'

function Emit-Json($obj) {
    $obj | ConvertTo-Json -Depth 6 -Compress
}

try {
    if ($Action -eq 'InspectUI') {
        Add-Type -AssemblyName UIAutomationClient
        Add-Type -AssemblyName UIAutomationTypes

        $root = [System.Windows.Automation.AutomationElement]::RootElement
        $targetWin = $null

        if ($Hwnd -gt 0) {
            try {
                $targetWin = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$Hwnd)
            } catch {
                $targetWin = $null
            }
        }

        if (-not $targetWin -and $WindowTitle) {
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
}
catch {
    Emit-Json ([PSCustomObject]@{
        success = $false
        error = $_.Exception.Message
    })
}
