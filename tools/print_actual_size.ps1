# Imprime une image a l'ECHELLE 1:1 (taille physique reelle), sans "ajuster a la page".
#
# Pourquoi ce script : les visionneuses (Photos, Acrobat, mspaint /pt) appliquent un
# fit-to-page silencieux de quelques pourcents. Pour une mire metrologique, cela detruit
# ce qu'on cherche a mesurer : l'etalon n'a plus la cote qu'il annonce, et toute mesure
# faite dessus est fausse sans que rien ne le signale.
#
# L'image est dessinee a ses dimensions physiques deduites de sa resolution (DPI), en
# ramenant l'origine au coin PHYSIQUE de la feuille (et non au coin de la zone
# imprimable) pour que la position corresponde a ce qui a ete concu.
#
#   .\print_actual_size.ps1 -Path C:\dev\bootstrap\data\mire_alignement.png
#   .\print_actual_size.ps1 -Path x.png -Printer "Canon TS7450i series (Copie 2)"
#   .\print_actual_size.ps1 -Path x.png -WhatIf     # calcule et affiche, n'imprime pas

[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [Parameter(Mandatory = $true)][string]$Path,
    [string]$Printer = ''
)

Add-Type -AssemblyName System.Drawing

if (-not (Test-Path $Path)) { Write-Error "fichier introuvable : $Path"; exit 1 }
$full = (Resolve-Path $Path).Path

$img = [System.Drawing.Image]::FromFile($full)
try {
    # Les DPI portes par le fichier font foi : ce sont eux qui disent la taille physique voulue.
    $dpiX = $img.HorizontalResolution
    $dpiY = $img.VerticalResolution
    if ($dpiX -le 0 -or $dpiY -le 0) { Write-Error "image sans resolution DPI : echelle indeterminable"; exit 1 }

    # System.Drawing.Printing raisonne en centiemes de pouce.
    $wHund = [int][Math]::Round($img.Width / $dpiX * 100)
    $hHund = [int][Math]::Round($img.Height / $dpiY * 100)
    $wMm = [Math]::Round($img.Width / $dpiX * 25.4, 1)
    $hMm = [Math]::Round($img.Height / $dpiY * 25.4, 1)

    "image   : {0} x {1} px a {2}x{3} dpi" -f $img.Width, $img.Height, $dpiX, $dpiY
    "physique: {0} x {1} mm" -f $wMm, $hMm

    $doc = New-Object System.Drawing.Printing.PrintDocument
    if ($Printer) { $doc.PrinterSettings.PrinterName = $Printer }
    if (-not $doc.PrinterSettings.IsValid) { Write-Error "imprimante invalide : $($doc.PrinterSettings.PrinterName)"; exit 1 }
    "cible   : $($doc.PrinterSettings.PrinterName)"

    $doc.DocumentName = [System.IO.Path]::GetFileName($full)
    $doc.OriginAtMargins = $false

    $script:imgRef = $img
    $script:wH = $wHund
    $script:hH = $hHund

    $doc.add_PrintPage({
        param($s, $e)
        # Origine ramenee au coin physique : sans cela le dessin part du bord de la zone
        # imprimable et tout glisse de la valeur des marges materielles (~3 mm).
        $e.Graphics.TranslateTransform(-$e.PageSettings.HardMarginX, -$e.PageSettings.HardMarginY)
        $e.Graphics.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
        $rect = New-Object System.Drawing.Rectangle(0, 0, $script:wH, $script:hH)
        $e.Graphics.DrawImage($script:imgRef, $rect)
        $e.HasMorePages = $false
    })

    if ($PSCmdlet.ShouldProcess($doc.PrinterSettings.PrinterName, "imprimer $full a 1:1")) {
        $doc.Print()
        "envoye a l'impression"
    } else {
        "simulation : rien envoye"
    }
}
finally {
    $img.Dispose()
}
