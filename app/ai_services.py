from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any

from app.pdf_services import MIME_TYPES, ensure_pdf_files, extract_text_from_pdf, make_download
from app.utils import UserFacingError, safe_base_name


STOPWORDS = {
    "the",
    "and",
    "for",
    "with",
    "that",
    "this",
    "from",
    "are",
    "was",
    "were",
    "has",
    "have",
    "will",
    "shall",
    "your",
    "you",
    "our",
    "their",
    "into",
    "within",
    "about",
}


def _sentences(text: str) -> list[str]:
    normalized = re.sub(r"\s+", " ", text).strip()
    return [item.strip() for item in re.split(r"(?<=[.!?])\s+", normalized) if item.strip()]


def _keywords(text: str, limit: int = 12) -> list[str]:
    words = re.findall(r"[A-Za-z][A-Za-z0-9+-]{2,}", text.lower())
    counts = Counter(word for word in words if word not in STOPWORDS)
    return [word for word, _ in counts.most_common(limit)]


def summarize_text(text: str, mode: str) -> str:
    sentences = _sentences(text)
    if not sentences:
        raise UserFacingError("No selectable text was found. Run OCR before using AI features.")
    keywords = set(_keywords(text, 16))
    scored = []
    for index, sentence in enumerate(sentences):
        score = sum(1 for word in re.findall(r"[A-Za-z][A-Za-z0-9+-]{2,}", sentence.lower()) if word in keywords)
        score += max(0, 3 - index) * 0.3
        scored.append((score, index, sentence))
    if mode == "Short Summary":
        count = min(3, len(sentences))
    elif mode == "Executive Summary":
        count = min(5, len(sentences))
    else:
        count = min(9, len(sentences))
    selected = sorted(scored, reverse=True)[:count]
    selected = [sentence for _, _, sentence in sorted(selected, key=lambda item: item[1])]
    heading = mode
    key_terms = ", ".join(_keywords(text, 8))
    return f"{heading}\n\n" + "\n".join(f"- {sentence}" for sentence in selected) + f"\n\nKey terms: {key_terms}"


def classify_document(text: str) -> dict[str, Any]:
    lowered = text.lower()
    signals = {
        "Invoice": ["invoice", "amount due", "subtotal", "tax", "gst", "payment terms", "invoice number"],
        "Resume": ["resume", "curriculum vitae", "skills", "experience", "education", "linkedin"],
        "Contract": ["agreement", "whereas", "party", "termination", "governing law", "clause"],
        "Report": ["executive summary", "findings", "recommendations", "methodology", "analysis"],
        "Receipt": ["receipt", "paid", "transaction", "cashier", "total"],
        "Bank Statement": ["statement period", "account number", "balance", "debit", "credit"],
    }
    scores = {
        label: sum(1 for phrase in phrases if phrase in lowered)
        for label, phrases in signals.items()
    }
    label, score = max(scores.items(), key=lambda item: item[1])
    confidence = min(0.95, 0.35 + (score * 0.12)) if score else 0.2
    return {
        "document_type": label if score else "Unknown",
        "confidence": round(confidence, 2),
        "signals": {key: value for key, value in scores.items() if value},
        "keywords": _keywords(text, 12),
    }


def extract_metadata(text: str, document_type: str) -> dict[str, Any]:
    metadata: dict[str, Any] = {"document_type": document_type}
    patterns = {
        "invoice_number": r"(?:invoice\s*(?:number|no\.?|#)\s*[:\-]?\s*)([A-Z0-9\-\/]+)",
        "gst": r"(?:gst(?:in)?\s*[:\-]?\s*)([A-Z0-9]{10,20})",
        "amount": r"(?:total|amount due|balance due)\s*[:\-]?\s*(?:rs\.?|inr|\$)?\s*([0-9,]+(?:\.[0-9]{2})?)",
        "due_date": r"(?:due date|payment due)\s*[:\-]?\s*([A-Za-z0-9,\-/ ]{6,24})",
        "email": r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
        "phone": r"(?:\+?\d[\d\s().-]{7,}\d)",
        "date": r"\b(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}-\d{2}-\d{2})\b",
    }
    for key, pattern in patterns.items():
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            metadata[key] = match.group(1) if match.groups() else match.group(0)

    lowered = text.lower()
    if document_type == "Resume":
        skills = []
        for skill in ["python", "java", "sql", "excel", "machine learning", "streamlit", "fastapi", "leadership"]:
            if skill in lowered:
                skills.append(skill.title())
        metadata["skills"] = skills
        metadata["education"] = re.findall(r"\b(?:B\.?Tech|M\.?Tech|MBA|Bachelor|Master|PhD)[^\n,.]*", text, flags=re.IGNORECASE)[:5]
    elif document_type == "Contract":
        metadata["parties"] = re.findall(r"(?:between|by and between)\s+(.{5,100})", text, flags=re.IGNORECASE)[:3]
        metadata["clauses"] = re.findall(r"(?:termination|confidentiality|governing law|indemnity|liability)[^\n.]*", text, flags=re.IGNORECASE)[:8]
    elif document_type == "Invoice":
        vendor = next((line.strip() for line in text.splitlines() if line.strip()), "")
        metadata["vendor"] = vendor[:120]

    return metadata


def answer_question(text: str, question: str) -> str:
    if not question.strip():
        raise UserFacingError("Enter a question for the PDF.")
    lowered_question = question.lower()
    if "summary" in lowered_question or "summarize" in lowered_question:
        return summarize_text(text, "Short Summary")
    if "action" in lowered_question:
        lines = [line.strip() for line in text.splitlines() if re.search(r"\b(action|todo|owner|by|deadline|next step)\b", line, re.I)]
        return "Action items\n\n" + ("\n".join(f"- {line}" for line in lines[:12]) if lines else "No explicit action items were detected.")
    if "deadline" in lowered_question or "due" in lowered_question:
        lines = [line.strip() for line in text.splitlines() if re.search(r"\b(due|deadline|by|before|date)\b", line, re.I)]
        return "Deadlines and dates\n\n" + ("\n".join(f"- {line}" for line in lines[:12]) if lines else "No explicit deadlines were detected.")
    if "key finding" in lowered_question or "findings" in lowered_question:
        lines = [line.strip() for line in text.splitlines() if re.search(r"\b(finding|result|insight|recommendation)\b", line, re.I)]
        return "Key findings\n\n" + ("\n".join(f"- {line}" for line in lines[:12]) if lines else summarize_text(text, "Executive Summary"))

    question_terms = set(_keywords(question, 8))
    candidates = []
    for sentence in _sentences(text):
        terms = set(_keywords(sentence, 12))
        score = len(question_terms & terms)
        if score:
            candidates.append((score, sentence))
    candidates.sort(reverse=True, key=lambda item: item[0])
    if candidates:
        return "Relevant passages\n\n" + "\n".join(f"- {sentence}" for _, sentence in candidates[:6])
    return "I could not find a clear answer in the selectable PDF text."


def process_ai_operation(operation: str, files: list[Any], fields: dict[str, Any]) -> dict[str, Any]:
    ensure_pdf_files(files)
    text = extract_text_from_pdf(files[0], fields.get("password", ""))
    if not text.strip():
        raise UserFacingError("No selectable text was found. Run OCR before using AI features.")

    base_name = safe_base_name(files[0].name)
    if operation in {"AI PDF Summary", "AI Summarizer"}:
        content = summarize_text(text, fields.get("summary_mode", "Short Summary"))
        result = make_download(f"{base_name}-summary.txt", content.encode("utf-8"), MIME_TYPES["txt"])
        result["result_text"] = content
        return result

    if operation == "Translate PDF":
        target_language = fields.get("target_language", "English")
        glossary_text = fields.get("translation_glossary", "").strip()
        translated = text
        replacements = 0
        for line in glossary_text.splitlines():
            if "=" not in line:
                continue
            source_term, target_term = [part.strip() for part in line.split("=", 1)]
            if source_term:
                translated, count = re.subn(re.escape(source_term), target_term, translated, flags=re.IGNORECASE)
                replacements += count
        content = (
            f"Target language: {target_language}\n"
            f"Glossary replacements applied: {replacements}\n\n"
            f"{translated}"
        )
        result = make_download(f"{base_name}-translation-draft.txt", content.encode("utf-8"), MIME_TYPES["txt"])
        result["result_text"] = content[:5000]
        return result

    if operation == "Chat with PDF":
        content = answer_question(text, fields.get("chat_question", ""))
        result = make_download(f"{base_name}-answer.txt", content.encode("utf-8"), MIME_TYPES["txt"])
        result["result_text"] = content
        return result

    classification = classify_document(text)
    if operation == "Document Classification":
        content = json.dumps(classification, indent=2)
        result = make_download(f"{base_name}-classification.json", content.encode("utf-8"), MIME_TYPES["json"])
        result["result_text"] = content
        return result

    if operation == "Smart Metadata Extraction":
        document_type = fields.get("metadata_document_type")
        if document_type == "Auto detect":
            document_type = classification["document_type"]
        metadata = extract_metadata(text, document_type)
        content = json.dumps(metadata, indent=2)
        result = make_download(f"{base_name}-metadata.json", content.encode("utf-8"), MIME_TYPES["json"])
        result["result_text"] = content
        return result

    raise UserFacingError("Choose a supported AI document operation.")
