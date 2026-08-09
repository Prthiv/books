import os
import zipfile
import uuid
import re
from typing import List, Dict, Any

class EpubExporter:
    """
    Compiles manuscript chapters into a standard EPUB container file.
    Does not require external dependencies.
    """
    def __init__(self, book_title: str, author: str = "Atlas Publisher"):
        self.book_title = book_title
        self.author = author
        self.uuid = uuid.uuid4()

    def _clean_id(self, text: str) -> str:
        return re.sub(r'[^a-zA-Z0-9]', '_', text)

    def export(self, chapters: List[Dict[str, Any]], output_path: str) -> str:
        """
        Builds a valid EPUB zip container with mimetype, container.xml, content.opf, and content.
        """
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        
        with zipfile.ZipFile(output_path, 'w', zipfile.ZIP_DEFLATED) as epub:
            # 1. mimetype (MUST be first and uncompressed)
            epub.writestr('mimetype', 'application/epub+zip', compress_type=zipfile.ZIP_STORED)

            # 2. META-INF/container.xml
            container_xml = """<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>"""
            epub.writestr('META-INF/container.xml', container_xml)

            # 3. OEBPS/content.opf (Manifest and Spine)
            opf_manifest = []
            opf_spine = []
            
            # Add stylesheet
            stylesheet_content = """body { font-family: sans-serif; margin: 10px; line-height: 1.5; }
h1 { color: #333333; border-bottom: 1px solid #cccccc; padding-bottom: 5px; }
h2 { color: #666666; }
p { margin-bottom: 1em; text-align: justify; }
ul, ol { margin-bottom: 1em; }
.glossary-term { font-weight: bold; }"""
            epub.writestr('OEBPS/stylesheet.css', stylesheet_content)
            opf_manifest.append('<item id="stylesheet" href="stylesheet.css" media-type="text/css"/>')

            # Write Chapters
            for idx, ch in enumerate(chapters):
                ch_id = f"chapter_{idx + 1}"
                ch_title = ch.get("title", f"Chapter {idx + 1}")
                ch_content = ch.get("content", "").strip()
                
                # Simple markdown parsing (paragraphs, bold, list, subheadings)
                html_body = []
                for para in ch_content.split("\n\n"):
                    if not para.strip():
                        continue
                    if para.startswith("## "):
                        html_body.append(f"<h2>{para[3:]}</h2>")
                    elif para.startswith("### "):
                        html_body.append(f"<h3>{para[4:]}</h3>")
                    elif para.startswith("- ") or para.startswith("* "):
                        items = para.split("\n")
                        html_body.append("<ul>")
                        for item in items:
                            if item.strip().startswith(("-", "*")):
                                html_body.append(f"  <li>{item.strip()[2:]}</li>")
                        html_body.append("</ul>")
                    else:
                        # simple regex bold parsing
                        para = re.sub(r'\*\*(.*?)\*\*', r'<strong>\1</strong>', para)
                        html_body.append(f"<p>{para}</p>")
                
                ch_html = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" "http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">
<html xmlns="http://www.w3.org/1999/xhtml">
<head>
  <title>{ch_title}</title>
  <link rel="stylesheet" href="stylesheet.css" type="text/css"/>
</head>
<body>
  <h1>{ch_title}</h1>
  {"".join(html_body)}
</body>
</html>"""
                
                filename = f"{ch_id}.xhtml"
                epub.writestr(f'OEBPS/{filename}', ch_html)
                opf_manifest.append(f'<item id="{ch_id}" href="{filename}" media-type="application/xhtml+xml"/>')
                opf_spine.append(f'<itemref idref="{ch_id}"/>')

            # 4. TOC NCX
            toc_ncx_entries = []
            for idx, ch in enumerate(chapters):
                ch_title = ch.get("title", f"Chapter {idx + 1}")
                toc_ncx_entries.append(f"""    <navPoint id="navPoint-{idx+1}" playOrder="{idx+1}">
      <navLabel><text>{ch_title}</text></navLabel>
      <content src="chapter_{idx+1}.xhtml"/>
    </navPoint>""")

            toc_ncx = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE ncx PUBLIC "-//NISO//DTD Z39.86-2005//EN" "http://www.daisy.org/z3986/2005/ncx-2005-1.dtd">
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
  <head>
    <meta name="dtb:uid" content="urn:uuid:{self.uuid}"/>
    <meta name="dtb:depth" content="1"/>
    <meta name="dtb:totalPageCount" content="0"/>
    <meta name="dtb:maxPageNumber" content="0"/>
  </head>
  <docTitle><text>{self.book_title}</text></docTitle>
  <navMap>
{"".join(toc_ncx_entries)}
  </navMap>
</ncx>"""
            epub.writestr('OEBPS/toc.ncx', toc_ncx)
            opf_manifest.append('<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>')

            # Finish content.opf XML structure
            content_opf = f"""<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="BookID" version="2.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf">
    <dc:title>{self.book_title}</dc:title>
    <dc:creator opf:role="aut">{self.author}</dc:creator>
    <dc:language>en</dc:language>
    <dc:identifier id="BookID" opf:scheme="UUID">urn:uuid:{self.uuid}</dc:identifier>
  </metadata>
  <manifest>
    {"".join(opf_manifest)}
  </manifest>
  <spine toc="ncx">
    {"".join(opf_spine)}
  </spine>
</package>"""
            epub.writestr('OEBPS/content.opf', content_opf)

        return output_path
