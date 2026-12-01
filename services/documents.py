import json
import re

import PyPDF2
from langdetect import detect

from config import DETECTED_LANGUAGE_NAMES, LANGUAGE_NAMES
from models import ConversationDocument
from services.llm import generate_with_gemini

SINGLE_PASS_LIMIT = 6000
CHUNK_SIZE = 4500
CHUNK_OVERLAP = 300
MAX_SUMMARY_CHUNKS = 12


def extract_text_from_file(filepath, ext):
    ext = ext.lower().lstrip(".")
    if ext == "txt":
        with open(filepath, "r", encoding="utf-8", errors="ignore") as fh:
            return fh.read()
    if ext == "pdf":
        with open(filepath, "rb") as fh:
            reader = PyPDF2.PdfReader(fh)
            if getattr(reader, "is_encrypted", False):
                try:
                    res = reader.decrypt("")
                    if not res:
                        raise ValueError("This PDF is password-protected and cannot be read.")
                except Exception as err:
                    raise ValueError("This PDF is password-protected and cannot be read.") from err
            pages = [page.extract_text() or "" for page in reader.pages]
            return "\n".join(pages)
    raise ValueError(f"Unsupported file extension: {ext}")


def chunk_text(text, chunk_size=CHUNK_SIZE, overlap=CHUNK_OVERLAP):
    """Split text into overlapping chunks along natural boundaries."""
    cleaned = (text or "").strip()
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks = []
    start = 0
    length = len(cleaned)
    while start < length:
        end = min(length, start + chunk_size)
        if end < length:
            split_at = cleaned.rfind("\n\n", start + chunk_size // 2, end)
            if split_at == -1:
                split_at = cleaned.rfind("\n", start + chunk_size // 2, end)
            if split_at == -1:
                split_at = cleaned.rfind(". ", start + chunk_size // 2, end)
                if split_at != -1:
                    split_at += 1
            if split_at != -1 and split_at > start:
                end = split_at

        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)

        if end >= length:
            break
        next_start = max(start + 1, end - overlap)
        start = next_start
    return chunks


def resolve_document_target_language(preferred_lang, sample_text):
    """Resolve summary language, fixing the 'auto' edge case when no user message exists."""
    lang = (preferred_lang or "auto").strip()
    if lang != "auto" and lang in LANGUAGE_NAMES:
        return LANGUAGE_NAMES[lang]

    snippet = (sample_text or "")[:2000].strip()
    if snippet:
        try:
            detected = detect(snippet).lower()
            if detected in DETECTED_LANGUAGE_NAMES:
                return DETECTED_LANGUAGE_NAMES[detected]
        except Exception:
            pass
    return "the same language as the document (or English if unclear)"


def summarize_document(filename, extracted_text, preferred_lang="auto"):
    """Summarize short or long (>6000 chars) documents via chunked map-reduce."""
    text = (extracted_text or "").strip()
    if not text:
        raise ValueError("Document has no readable text.")

    target_lang = resolve_document_target_language(preferred_lang, text)

    if len(text) <= SINGLE_PASS_LIMIT:
        prompt = (
            f"Summarize the following document ({filename}) in clear, concise bullet points "
            f"in {target_lang}. Highlight key facts, figures, and takeaways:\n\n{text}"
        )
        return generate_with_gemini(prompt)

    chunks = chunk_text(text, chunk_size=CHUNK_SIZE, overlap=CHUNK_OVERLAP)
    selected_chunks = chunks[:MAX_SUMMARY_CHUNKS]
    partial_summaries = []
    total_parts = len(selected_chunks)

    for idx, chunk in enumerate(selected_chunks, start=1):
        part_prompt = (
            f"You are summarizing part {idx} of {total_parts} of document '{filename}'. "
            f"Extract the main points, facts, and entities concisely in {target_lang}:\n\n{chunk}"
        )
        part_summary = generate_with_gemini(part_prompt)
        partial_summaries.append(f"[Section {idx}]\n{part_summary}")

    combined_notes = "\n\n".join(partial_summaries)
    truncated_note = ""
    if len(chunks) > MAX_SUMMARY_CHUNKS:
        truncated_note = (
            f"\n(Note: Document was very large; summarized first {MAX_SUMMARY_CHUNKS} of "
            f"{len(chunks)} sections. All sections remain searchable in follow-up Q&A.)"
        )

    final_prompt = (
        f"Combine these section summaries of '{filename}' into one cohesive, well-structured "
        f"bullet-point summary in {target_lang}. Avoid repetition and preserve important details:\n\n"
        f"{combined_notes}"
    )
    final_summary = generate_with_gemini(final_prompt)
    return f"{final_summary}{truncated_note}"


_STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "in", "on", "at", "to", "for",
    "of", "and", "or", "with", "about", "what", "which", "who", "how", "when",
    "where", "why", "this", "that", "these", "those", "from", "by", "as", "it",
    "me", "my", "please", "tell", "explain", "give", "can", "you", "file", "pdf",
    "document", "txt", "doc",
}


def retrieve_relevant_chunks(conversation_id, query, max_chunks=4):
    """Retrieve the most relevant document chunks stored for a conversation."""
    if not conversation_id:
        return []

    docs = (
        ConversationDocument.query.filter_by(conversation_id=conversation_id)
        .order_by(ConversationDocument.id.desc())
        .all()
    )
    if not docs:
        return []

    query_terms = [
        t
        for t in re.findall(r"[a-zA-Z0-9\u0900-\u097F\u0B80-\u0BFF]+", (query or "").lower())
        if len(t) > 1 and t not in _STOPWORDS
    ]

    scored = []
    for doc in docs:
        try:
            chunks = json.loads(doc.chunks_json or "[]")
        except Exception:
            chunks = []
        if not chunks and doc.content:
            chunks = chunk_text(doc.content)

        for idx, chunk in enumerate(chunks):
            chunk_lower = chunk.lower()
            score = 0
            for term in query_terms:
                if term in chunk_lower:
                    score += 1 + min(3, chunk_lower.count(term))
            if doc.filename.lower() in (query or "").lower():
                score += 2
            scored.append((score, doc.id, idx, doc.filename, chunk))

    scored.sort(key=lambda item: (item[0], item[1], -item[2]), reverse=True)

    # If no keyword matched (e.g. "summarize the uploaded file" / "what is in the pdf"),
    # fall back to the leading chunks of the most recently uploaded document(s).
    if scored and scored[0][0] == 0:
        fallback = []
        for doc in docs[:2]:
            try:
                chunks = json.loads(doc.chunks_json or "[]")
            except Exception:
                chunks = chunk_text(doc.content)
            for idx, chunk in enumerate(chunks[:2]):
                fallback.append((doc.filename, idx + 1, chunk))
                if len(fallback) >= max_chunks:
                    return fallback
        return fallback

    return [(item[3], item[2] + 1, item[4]) for item in scored[:max_chunks]]
