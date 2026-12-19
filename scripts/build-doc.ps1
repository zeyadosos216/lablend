<#
.SYNOPSIS
  Builds a Word document (and PDF) from an HTML source using Microsoft Word.

.DESCRIPTION
  Opens the HTML in Word, embeds linked images, tidies table spacing, adds a
  footer "<FooterText> | <page>" in the style of the course documents, then
  saves .docx and .pdf. Requires Microsoft Word on Windows.
  -Academic applies the course-assignment format: 1.5 line spacing for body text
  (single inside tables, captions and figures) and a centred Times New Roman footer
  "<FooterText> | Page <n>".

.EXAMPLE
  .\scripts\build-doc.ps1 -Source docs\source\proposal.html `
      -Output docs\LabLend_Proposal_MilestoneA -FooterText "CSE363 · LabLend · Milestone A Proposal"
#>
param(
    [Parameter(Mandatory)] [string] $Source,       # HTML file
    [Parameter(Mandatory)] [string] $Output,       # output path without extension
    [string] $FooterText = "CSE363 · Cloud Computing Project",
    [switch] $Academic                             # Times New Roman 12 / 1.5 spacing assignment format
)
$ErrorActionPreference = "Stop"

$src  = (Resolve-Path $Source).Path
$base = [IO.Path]::GetFullPath($Output)
$docx = "$base.docx"
$pdf  = "$base.pdf"

$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
try {
    $doc = $word.Documents.Open($src, $false, $true)

    # Embed images so the .docx does not depend on files next to it.
    foreach ($shape in @($doc.InlineShapes)) {
        if ($null -ne $shape.LinkFormat) {
            $shape.LinkFormat.SavePictureWithDocument = $true
            $shape.LinkFormat.BreakLink()
        }
        $shape.Range.Paragraphs(1).KeepWithNext = $true    # keep figure with its caption
    }

    # Word adds paragraph spacing inside table cells when importing HTML; remove it.
    foreach ($table in @($doc.Tables)) {
        $table.Range.ParagraphFormat.SpaceBefore = 0
        $table.Range.ParagraphFormat.SpaceAfter = 0
        $table.Rows.AllowBreakAcrossPages = $false
        $table.Rows(1).HeadingFormat = $true                 # repeat header row on a new page
    }

    if ($Academic) {
        # 1.5 lines for body text; single for table cells, figures and captions.
        foreach ($para in @($doc.Paragraphs)) {
            $single = $para.Range.Information(12) -or $para.Range.InlineShapes.Count -gt 0 -or $para.Range.Font.Size -lt 11
            if ($single) { $para.LineSpacingRule = 0 } else { $para.LineSpacingRule = 1 }   # wdLineSpaceSingle / wdLineSpace1pt5
            # A caption "Table X1. ..." placed above its table stays on the same page as the table.
            if (-not $para.Range.Information(12) -and $para.Range.Text -match '^Table [A-Z]?\d+\.') { $para.KeepWithNext = $true }
        }
        # Footer: "<text> | Page <n>", centred, Times New Roman 10.
        $footer = $doc.Sections(1).Footers(1).Range
        $footer.Text = "$FooterText  |  Page "
        $footer.Font.Name = "Times New Roman"
        $footer.Font.Size = 10
        $footer.Font.Color = 0
        $footer.ParagraphFormat.Alignment = 1  # centre
        $footer.Collapse(0)
        $null = $footer.Fields.Add($footer, 33) # wdFieldPage
    } else {
        # Footer: "<text> | <page number>", right-aligned, small grey text.
        $footer = $doc.Sections(1).Footers(1).Range
        $footer.Text = "$FooterText  |  "
        $footer.Font.Name = "Aptos"
        $footer.Font.Size = 8
        $footer.Font.Color = 0x806C5A          # BGR for #5A6C80
        $footer.ParagraphFormat.Alignment = 2  # right
        $footer.Collapse(0)                    # move to end
        $null = $footer.Fields.Add($footer, 33) # wdFieldPage
    }

    $word.ActiveWindow.View.Type = 3       # print layout
    $doc.SaveAs2([ref]$docx, [ref]16)      # .docx
    $pages = $doc.ComputeStatistics(2)
    $doc.SaveAs2([ref]$pdf, [ref]17)       # .pdf
    $doc.Close([ref]0)
    Write-Output "Built $docx and $pdf ($pages pages)"
}
finally {
    $word.Quit()
}
