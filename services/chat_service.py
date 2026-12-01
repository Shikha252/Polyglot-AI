from config import LANGUAGE_NAMES
from extensions import db
from models import ChatMessage, Conversation
from services.documents import retrieve_relevant_chunks
from services.llm import generate_with_gemini
from services.realtime import fetch_live_context, get_current_time_string

HISTORY_WINDOW = 20
SUMMARY_TRIGGER_COUNT = 24


def build_chat_prompt(user_id, conversation, user_message, target_lang):
    """Build prompt with rolling summary, recent conversation messages, uploaded docs, clock, and live context."""
    conv_id = conversation.id if conversation else None
    query = ChatMessage.query.filter_by(user_id=user_id)
    if conv_id is not None:
        query = query.filter_by(conversation_id=conv_id)

    recent_msgs = query.order_by(ChatMessage.id.desc()).limit(HISTORY_WINDOW).all()
    recent_msgs.reverse()

    history_lines = []
    for msg in recent_msgs:
        role = "User" if msg.sender == "user" else "Assistant"
        history_lines.append(f"{role}: {msg.text}")

    now_str = get_current_time_string()
    live_context = fetch_live_context(user_message)
    doc_chunks = retrieve_relevant_chunks(conv_id, user_message, max_chunks=4)

    lang_instruction = LANGUAGE_NAMES.get(target_lang, target_lang)
    system_prompt = (
        "You are Polyglot AI, a helpful multilingual assistant with access to the current server clock, "
        "live web/weather/news lookup context, and uploaded PDF/TXT document excerpts provided below. "
        f"Current real-time date and time: {now_str}. "
        "When live context, current time, or uploaded document excerpts are provided, use them directly and accurately. "
        "Do not claim you lack real-time clock, internet lookup, or document access when context is provided. "
        "Use clean Markdown formatting when helpful (headings, bullet lists, tables, and fenced code blocks with language names). "
        f"Respond in {lang_instruction}."
    )

    sections = [system_prompt]
    if conversation and conversation.summary:
        sections.append(f"Earlier conversation summary:\n{conversation.summary}")
    if doc_chunks:
        doc_blocks = [
            f"[{fname} — excerpt {part_num}]\n{chunk[:2200]}"
            for fname, part_num, chunk in doc_chunks
        ]
        sections.append("Uploaded document context for Q&A:\n" + "\n\n".join(doc_blocks))
    if live_context:
        sections.append(f"Live real-time context:\n{live_context}")
    if history_lines:
        sections.append("Recent conversation history:\n" + "\n".join(history_lines))
    sections.append(f"User: {user_message}\nAssistant:")
    return "\n\n".join(sections)


def maybe_update_conversation_summary(conversation):
    """Best-effort rolling memory summary when a thread grows beyond HISTORY_WINDOW."""
    if not conversation:
        return
    total_msgs = ChatMessage.query.filter_by(conversation_id=conversation.id).count()
    if total_msgs < SUMMARY_TRIGGER_COUNT:
        return
    older_count = total_msgs - HISTORY_WINDOW
    # Trigger once as soon as threshold is reached, then refresh roughly every 8 messages
    if conversation.summary and older_count % 8 >= 2:
        return

    older_msgs = (
        ChatMessage.query.filter_by(conversation_id=conversation.id)
        .order_by(ChatMessage.id.asc())
        .limit(max(0, total_msgs - HISTORY_WINDOW))
        .all()
    )
    if not older_msgs:
        return

    transcript = "\n".join(
        f"{'User' if m.sender == 'user' else 'Assistant'}: {m.text[:400]}"
        for m in older_msgs[-16:]
    )
    prompt = (
        "Condense the key facts, user preferences, and topics from this conversation into a brief "
        "rolling memory summary (max 150 words). Preserve existing important facts:\n\n"
        + (f"Previous summary:\n{conversation.summary}\n\n" if conversation.summary else "")
        + f"Messages:\n{transcript}"
    )
    try:
        new_summary = generate_with_gemini(prompt, timeout=15)
        if new_summary:
            conversation.summary = new_summary[:2000]
            db.session.commit()
    except Exception:
        db.session.rollback()
