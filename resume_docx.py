"""Render the approved resume as an editable, single-column Word document."""
from io import BytesIO
from re import finditer

from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


def add_link(paragraph, url, label):
    relationship = paragraph.part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), relationship)
    run = paragraph.add_run(label)
    run.underline = True
    hyperlink.append(run._element)
    paragraph._p.append(hyperlink)


def add_bullet(document, wording, safe_link):
    paragraph = document.add_paragraph(style="List Bullet")
    last = 0
    for match in finditer(r"https?://[^\s<>()]+", wording):
        url = match[0].rstrip(".,;")
        if safe_link(url):
            paragraph.add_run(wording[last:match.start()])
            add_link(paragraph, url, url)
            last = match.start() + len(url)
    paragraph.add_run(wording[last:])


def render_docx(profile, groups, safe_link, layout=None):
    document = Document()
    page = document.sections[0]
    page.page_width, page.page_height = Inches(8.5), Inches(11)
    page.top_margin = page.bottom_margin = Inches(0.65)
    page.left_margin = page.right_margin = Inches(0.65)
    compact = layout and layout["compact"]
    if layout:
        footer = page.footer.paragraphs[0]
        footer.alignment = 2
        footer.add_run("Page ")
        field = OxmlElement("w:fldSimple")
        field.set(qn("w:instr"), "PAGE")
        footer._p.append(field)
    for name, size, before, after in (
        ("Normal", 11, 0, 3), ("Title", 22, 0, 3), ("Heading 1", 13, 8, 2),
        ("Heading 2", 11, 4, 1), ("List Bullet", 11, 0, 3),
    ):
        style = document.styles[name]
        if layout and size == 11:
            size = 10 if compact else 10.5
        style.font.name, style.font.size = "Arial", Pt(size)
        style.font.color.rgb = RGBColor.from_string("111111")
        form = style.paragraph_format
        form.space_before, form.space_after = Pt(before), Pt(after)
        form.line_spacing = 1.13
        if layout:
            style.font.color.rgb = RGBColor.from_string("155889" if name == "Heading 1" else "152942")
            form.line_spacing = Pt(size * (1.19 if compact else 1.24))
            form.space_after = Pt(min(after, 2) if compact else after)
        form.keep_together = True
        form.keep_with_next = name in ("Title", "Heading 1", "Heading 2")
    document.styles["Title"].font.bold = True
    for border in document.styles["Title"].element.xpath("./w:pPr/w:pBdr/w:bottom"):
        border.set(qn("w:val"), "nil")
    document.styles["Heading 1"].font.bold = True
    document.styles["Heading 2"].font.bold = True
    document.core_properties.title = profile["name"]
    document.add_paragraph(profile["name"], "Title")
    contact = document.add_paragraph(profile["contact"])
    has_contact = bool(profile["contact"])
    for field, label in (("linkedin", "LinkedIn"), ("portfolio", "Portfolio"), ("github", "GitHub")):
        if url := safe_link(profile.get(field, "")):
            if has_contact:
                contact.add_run("  ·  ")
            add_link(contact, url, label)
            has_contact = True
    for section, entries in groups.items():
        section_heading = document.add_heading(section, level=1)
        if layout and section == layout["break_before"]:
            section_heading.paragraph_format.page_break_before = True
        for heading, bullets in entries.items():
            title = (bullets[0].get("display_title") or heading).replace(" — ", " · ")
            links = bullets[0].get("project_links", [])
            website = next((link["url"] for link in links if link["label"] == "Website"), None)
            if title:
                paragraph = document.add_heading(level=2)
                if website and safe_link(website):
                    add_link(paragraph, website, title)
                else:
                    paragraph.add_run(title)
            repositories = [link for link in links if link["url"] != website and safe_link(link["url"])]
            if repositories and layout and title:
                for link in repositories:
                    paragraph.add_run("  ·  ")
                    add_link(paragraph, link["url"], link["label"])
            elif repositories:
                paragraph = document.add_paragraph()
                paragraph.paragraph_format.keep_with_next = True
                for i, link in enumerate(repositories):
                    if i:
                        paragraph.add_run("  ·  ")
                    add_link(paragraph, link["url"], link["url"])
            for bullet in bullets:
                add_bullet(document, bullet["text"], safe_link)
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()
