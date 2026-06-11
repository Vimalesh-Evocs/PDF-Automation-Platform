from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TemplateSpec:
    name: str
    description: str
    title: str
    body: str
    fields: tuple[str, ...]


TEMPLATE_GALLERY: list[TemplateSpec] = [
    TemplateSpec(
        "Invoice",
        "Billing document with totals, due date, and notes.",
        "Invoice",
        "Invoice Number: INV-1001\nIssue Date: 2026-06-10\nDue Date: 2026-06-24\n\nServices\nStrategy workshop - 1,250\nImplementation support - 3,500\n\nSubtotal: 4,750\nTax: 855\nTotal: 5,605",
        ("Invoice number", "Due date", "Payment terms"),
    ),
    TemplateSpec(
        "Report",
        "Structured business report with sections and recommendations.",
        "Quarterly Operations Report",
        "Executive Summary\nSummarize the business context, results, and recommendations.\n\nFindings\nList the most important findings.\n\nRecommendations\nDescribe recommended next steps.",
        ("Prepared for", "Reporting period", "Author"),
    ),
    TemplateSpec(
        "Certificate",
        "Formal recognition certificate.",
        "Certificate of Completion",
        "This certifies that\n\nRecipient Name\n\nhas successfully completed the program.\n\nAwarded on: 2026-06-10",
        ("Recipient", "Achievement", "Award date"),
    ),
    TemplateSpec(
        "Resume",
        "Clean resume with summary, skills, experience, and education.",
        "Resume",
        "Name\nProfessional Title\n\nSummary\nA concise professional summary.\n\nSkills\nPython, Automation, Document AI\n\nExperience\nRole, Company, Dates\nKey achievements.\n\nEducation\nDegree, Institution",
        ("Full name", "Role", "Contact"),
    ),
    TemplateSpec(
        "Letter",
        "Business letter with header, body, and closing.",
        "Business Letter",
        "Dear Recipient,\n\nWrite the letter body here.\n\nSincerely,\nSender Name",
        ("Recipient", "Sender", "Subject"),
    ),
    TemplateSpec(
        "Proposal",
        "Client proposal with scope, timeline, and budget.",
        "Project Proposal",
        "Overview\nDescribe the opportunity.\n\nScope\nList deliverables.\n\nTimeline\nOutline phases.\n\nBudget\nAdd commercial details.",
        ("Client", "Project", "Validity"),
    ),
    TemplateSpec(
        "Meeting Minutes",
        "Meeting record with attendees, decisions, and action items.",
        "Meeting Minutes",
        "Meeting Date: 2026-06-10\nAttendees: Name, Name\n\nAgenda\n1. Topic\n\nDecisions\n- Decision\n\nAction Items\n- Owner: Task by date",
        ("Meeting date", "Attendees", "Facilitator"),
    ),
    TemplateSpec(
        "Project Summary",
        "Project status summary with milestones and risks.",
        "Project Summary",
        "Status: On Track\n\nMilestones\n- Milestone 1\n\nRisks\n- Risk and mitigation\n\nNext Steps\n- Next action",
        ("Project name", "Owner", "Status"),
    ),
    TemplateSpec(
        "Blank Document",
        "Start with an empty professional document.",
        "Untitled Document",
        "",
        ("Document owner",),
    ),
    TemplateSpec(
        "Custom Template",
        "Paste custom structured content.",
        "Custom Document",
        "Section Title\nWrite custom content here.",
        ("Custom field",),
    ),
]

THEMES = {
    "Corporate": {"accent": "#b4232a", "background": "#ffffff", "muted": "#f5f6f8"},
    "Professional": {"accent": "#0d5c4b", "background": "#ffffff", "muted": "#eef4f2"},
    "Modern": {"accent": "#3057a6", "background": "#ffffff", "muted": "#eef2fb"},
    "Minimal": {"accent": "#17130f", "background": "#ffffff", "muted": "#f2f2f2"},
    "Custom": {"accent": "#6b4eff", "background": "#ffffff", "muted": "#f4f2ff"},
}


def get_template(name: str) -> TemplateSpec:
    for template in TEMPLATE_GALLERY:
        if template.name == name:
            return template
    return TEMPLATE_GALLERY[0]

