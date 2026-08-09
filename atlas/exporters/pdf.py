import os
from typing import List, Dict, Any

try:
    from reportlab.lib.pagesizes import letter
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.enums import TA_JUSTIFY, TA_CENTER
    PDF_AVAILABLE = True
except ImportError:
    PDF_AVAILABLE = False

class PdfExporter:
    """
    Compiles chapters into PDF format.
    Falls back to print-optimized HTML if reportlab is not installed.
    """
    def __init__(self, book_title: str, author: str = "Atlas Publisher"):
        self.book_title = book_title
        self.author = author

    def export(self, chapters: List[Dict[str, Any]], output_path: str) -> str:
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        
        if PDF_AVAILABLE:
            try:
                self._export_native(chapters, output_path)
                return output_path
            except Exception as e:
                print(f"Native PDF export failed ({e}). Falling back to HTML PDF document.")
        
        self._export_html_fallback(chapters, output_path)
        return output_path

    def _export_native(self, chapters: List[Dict[str, Any]], output_path: str) -> None:
        doc = SimpleDocTemplate(output_path, pagesize=letter, rightMargin=72, leftMargin=72, topMargin=72, bottomMargin=72)
        styles = getSampleStyleSheet()
        
        story = []
        
        # Title Page
        title_style = ParagraphStyle(
            'CoverTitle',
            parent=styles['Normal'],
            fontName='Helvetica-Bold',
            fontSize=32,
            leading=38,
            alignment=TA_CENTER,
            spaceAfter=20
        )
        author_style = ParagraphStyle(
            'CoverAuthor',
            parent=styles['Normal'],
            fontName='Helvetica-Oblique',
            fontSize=16,
            leading=20,
            alignment=TA_CENTER,
            spaceAfter=200
        )
        
        story.append(Spacer(1, 150))
        story.append(Paragraph(self.book_title, title_style))
        story.append(Paragraph(f"By {self.author}", author_style))
        story.append(PageBreak())
        
        # Content Styles
        body_style = ParagraphStyle(
            'PdfBody',
            parent=styles['Normal'],
            fontName='Helvetica',
            fontSize=10,
            leading=14,
            alignment=TA_JUSTIFY,
            spaceAfter=8
        )
        h1_style = ParagraphStyle(
            'PdfH1',
            parent=styles['Heading1'],
            fontName='Helvetica-Bold',
            fontSize=20,
            leading=24,
            spaceBefore=18,
            spaceAfter=10,
            keepWithNext=True
        )
        h2_style = ParagraphStyle(
            'PdfH2',
            parent=styles['Heading2'],
            fontName='Helvetica-Bold',
            fontSize=14,
            leading=18,
            spaceBefore=14,
            spaceAfter=8,
            keepWithNext=True
        )

        for ch in chapters:
            story.append(Paragraph(ch.get("title", "Chapter"), h1_style))
            story.append(Spacer(1, 10))
            
            content = ch.get("content", "").strip()
            for block in content.split("\n\n"):
                if not block.strip():
                    continue
                if block.startswith("## "):
                    story.append(Paragraph(block[3:], h2_style))
                elif block.startswith("### "):
                    story.append(Paragraph(block[4:], h2_style))
                else:
                    # Quick escaping for XML safety
                    escaped_block = block.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
                    story.append(Paragraph(escaped_block, body_style))
                    
            story.append(PageBreak())

        doc.build(story)

    def _export_html_fallback(self, chapters: List[Dict[str, Any]], output_path: str) -> None:
        """
        Builds a print-optimized HTML page that users can print to PDF.
        """
        html_path = output_path
        if not html_path.endswith(".html"):
            html_path = os.path.splitext(output_path)[0] + ".html"
            
        html = [
            "<html>",
            "<head>",
            "<meta charset='utf-8'>",
            f"<title>{self.book_title}</title>",
            "<style>",
            "body { font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif; margin: 1.5in; line-height: 1.6; color: #111; }",
            "h1 { font-size: 26pt; font-weight: 700; text-align: left; border-bottom: 2px solid #222; padding-bottom: 10px; margin-top: 40pt; }",
            "h2 { font-size: 18pt; font-weight: 600; margin-top: 30pt; margin-bottom: 12pt; }",
            "p { font-size: 11pt; text-align: justify; margin-bottom: 12pt; }",
            "ul, ol { font-size: 11pt; margin-bottom: 12pt; padding-left: 20px; }",
            "li { margin-bottom: 6pt; }",
            "@media print {",
            "  body { margin: 1in; }",
            "  .page-break { page-break-after: always; }",
            "}",
            "</style>",
            "</head>",
            "<body>",
            f"<div style='text-align: center; margin-top: 3in; page-break-after: always;'>",
            f"  <h1 style='font-size: 38pt; text-align: center; border: none;'>{self.book_title}</h1>",
            f"  <p style='font-size: 18pt; font-style: italic; margin-top: 20px;'>By {self.author}</p>",
            f"</div>"
        ]

        for ch in chapters:
            html.append(f"<h1>{ch.get('title', 'Chapter')}</h1>")
            content = ch.get("content", "").strip()
            
            for block in content.split("\n\n"):
                if not block.strip():
                    continue
                if block.startswith("## "):
                    html.append(f"<h2>{block[3:]}</h2>")
                elif block.startswith("### "):
                    html.append(f"<h3>{block[4:]}</h3>")
                elif block.startswith("- ") or block.startswith("* "):
                    html.append("<ul>")
                    for line in block.split("\n"):
                        if line.strip().startswith(("-", "*")):
                            html.append(f"<li>{line.strip()[2:]}</li>")
                    html.append("</ul>")
                else:
                    html.append(f"<p>{block}</p>")
            
            html.append("<div class='page-break'></div>")

        html.append("</body>")
        html.append("</html>")
        
        with open(html_path, "w", encoding="utf-8") as f:
            f.write("\n".join(html))
