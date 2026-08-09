import os
from typing import List, Dict, Any

try:
    import docx
    from docx.shared import Inches, Pt
    DOCX_AVAILABLE = True
except ImportError:
    DOCX_AVAILABLE = False
    docx = None  # type: ignore

class DocxExporter:
    """
    Compiles chapters into Word DOCX format.
    Gracefully falls back to HTML-Word format if `python-docx` is not installed.
    """
    def __init__(self, book_title: str, author: str = "Atlas Publisher"):
        self.book_title = book_title
        self.author = author

    def export(self, chapters: List[Dict[str, Any]], output_path: str) -> str:
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        
        if DOCX_AVAILABLE:
            try:
                self._export_native(chapters, output_path)
                return output_path
            except Exception as e:
                print(f"Error in native docx generation: {e}. Falling back to HTML format.")
        
        self._export_html_fallback(chapters, output_path)
        return output_path

    def _export_native(self, chapters: List[Dict[str, Any]], output_path: str) -> None:
        doc = docx.Document()
        
        # Style Title
        title_p = doc.add_paragraph()
        title_run = title_p.add_run(self.book_title)
        title_run.font.size = Pt(28)
        title_run.bold = True
        
        # Style Author
        author_p = doc.add_paragraph()
        author_run = author_p.add_run(f"By {self.author}")
        author_run.font.size = Pt(14)
        author_run.italic = True
        
        doc.add_page_break()

        for ch in chapters:
            doc.add_heading(ch.get("title", "Chapter"), level=1)
            content = ch.get("content", "").strip()
            
            # Simple line parsing
            for block in content.split("\n\n"):
                if not block.strip():
                    continue
                if block.startswith("## "):
                    doc.add_heading(block[3:], level=2)
                elif block.startswith("### "):
                    doc.add_heading(block[4:], level=3)
                elif block.startswith("- ") or block.startswith("* "):
                    for line in block.split("\n"):
                        if line.strip().startswith(("-", "*")):
                            doc.add_paragraph(line.strip()[2:], style='List Bullet')
                else:
                    doc.add_paragraph(block)
                    
            doc.add_page_break()
            
        doc.save(output_path)

    def _export_html_fallback(self, chapters: List[Dict[str, Any]], output_path: str) -> None:
        """
        Creates an HTML file that MS Word can open natively.
        Uses .doc extension so double clicking opens Word.
        """
        html = [
            "<html>",
            "<head>",
            "<meta charset='utf-8'>",
            f"<title>{self.book_title}</title>",
            "<style>",
            "body { font-family: Calibri, Arial, sans-serif; margin: 1in; line-height: 1.5; }",
            "h1 { font-size: 24pt; font-weight: bold; margin-top: 18pt; margin-bottom: 6pt; }",
            "h2 { font-size: 18pt; font-weight: bold; margin-top: 14pt; margin-bottom: 4pt; }",
            "h3 { font-size: 14pt; font-weight: bold; margin-top: 12pt; margin-bottom: 4pt; }",
            "p { font-size: 11pt; text-align: justify; margin-bottom: 10pt; }",
            "ul { margin-bottom: 10pt; }",
            ".page-break { page-break-after: always; }",
            "</style>",
            "</head>",
            "<body>",
            f"<h1 style='font-size: 36pt; text-align: center; margin-top: 2in;'>{self.book_title}</h1>",
            f"<p style='font-size: 18pt; text-align: center; font-style: italic;'>By {self.author}</p>",
            "<div class='page-break'></div>"
        ]

        for ch in chapters:
            title = ch.get("title", "Chapter")
            html.append(f"<h1>{title}</h1>")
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
        
        # Write to file
        with open(output_path, "w", encoding="utf-8") as f:
            f.write("\n".join(html))
