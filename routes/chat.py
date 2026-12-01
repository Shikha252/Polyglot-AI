import json
import os
import uuid

from flask import (
    Blueprint,
    Response,
    current_app,
    jsonify,
    render_template,
    request,
    stream_with_context,
)
from flask_login import current_user, login_required
from langdetect import detect
from sqlalchemy import func
from werkzeug.utils import secure_filename

from config import ALLOWED_EXT, LANGUAGE_NAMES
from extensions import db, limiter
from models import ChatMessage, Conversation, ConversationDocument, format_iso, utcnow
from services.chat_service import build_chat_prompt, maybe_update_conversation_summary
from services.documents import chunk_text, extract_text_from_file, summarize_document
from services.llm import (
    generate_with_gemini,
    stream_with_gemini,
    transcribe_audio_with_gemini,
)

chat_bp = Blueprint("chat", __name__)


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXT


def _serialize_conversation(conv, msg_count=0, doc_count=0):
    return {
        "id": conv.id,
        "title": conv.title,
        "created_at": format_iso(conv.created_at),
        "updated_at": format_iso(conv.updated_at),
        "message_count": msg_count,
        "document_count": doc_count,
    }


def _get_user_conversation(user_id, conv_id):
    if conv_id is None:
        return None
    try:
        cid = int(conv_id)
    except (TypeError, ValueError):
        return None
    return Conversation.query.filter_by(id=cid, user_id=user_id).first()


def _get_or_create_conversation(user_id, conv_id=None):
    if conv_id is not None:
        return _get_user_conversation(user_id, conv_id)
    conv = (
        Conversation.query.filter_by(user_id=user_id)
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
        .first()
    )
    if not conv:
        conv = Conversation(user_id=user_id, title="New Chat")
        db.session.add(conv)
        db.session.flush()
    return conv


def _auto_title_from_text(text_value):
    clean = " ".join((text_value or "").split())
    if not clean:
        return "New Chat"
    return (clean[:45] + "...") if len(clean) > 48 else clean


def _sse_event(event_name, payload):
    return f"event: {event_name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


@chat_bp.route("/")
@login_required
def home():
    return render_template("index.html")


@chat_bp.route("/conversations", methods=["GET"])
@login_required
def list_conversations():
    msg_subq = (
        db.session.query(
            ChatMessage.conversation_id,
            func.count(ChatMessage.id).label("msg_count"),
        )
        .filter(ChatMessage.user_id == current_user.id)
        .group_by(ChatMessage.conversation_id)
        .subquery()
    )
    doc_subq = (
        db.session.query(
            ConversationDocument.conversation_id,
            func.count(ConversationDocument.id).label("doc_count"),
        )
        .filter(ConversationDocument.user_id == current_user.id)
        .group_by(ConversationDocument.conversation_id)
        .subquery()
    )
    rows = (
        db.session.query(
            Conversation,
            func.coalesce(msg_subq.c.msg_count, 0),
            func.coalesce(doc_subq.c.doc_count, 0),
        )
        .outerjoin(msg_subq, msg_subq.c.conversation_id == Conversation.id)
        .outerjoin(doc_subq, doc_subq.c.conversation_id == Conversation.id)
        .filter(Conversation.user_id == current_user.id)
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
        .all()
    )
    return jsonify(
        [_serialize_conversation(conv, mc, dc) for conv, mc, dc in rows]
    )


@chat_bp.route("/conversations", methods=["POST"])
@login_required
def create_conversation():
    data = request.get_json(silent=True) or {}
    title = " ".join((data.get("title") or "").split())[:120] or "New Chat"
    conv = Conversation(user_id=current_user.id, title=title)
    db.session.add(conv)
    db.session.commit()
    return jsonify(_serialize_conversation(conv, 0, 0)), 201


@chat_bp.route("/conversations/<int:conv_id>", methods=["PATCH", "PUT"])
@login_required
def rename_conversation(conv_id):
    conv = Conversation.query.filter_by(id=conv_id, user_id=current_user.id).first()
    if not conv:
        return jsonify({"error": "Conversation not found"}), 404
    data = request.get_json(silent=True) or {}
    title = " ".join((data.get("title") or "").split())[:120]
    if not title:
        return jsonify({"error": "Conversation title cannot be empty"}), 400
    conv.title = title
    conv.updated_at = utcnow()
    db.session.commit()
    return jsonify(_serialize_conversation(conv))


@chat_bp.route("/conversations/<int:conv_id>", methods=["DELETE"])
@login_required
def delete_conversation(conv_id):
    conv = Conversation.query.filter_by(id=conv_id, user_id=current_user.id).first()
    if not conv:
        return jsonify({"error": "Conversation not found"}), 404

    ConversationDocument.query.filter_by(
        conversation_id=conv.id, user_id=current_user.id
    ).delete()
    ChatMessage.query.filter_by(
        conversation_id=conv.id, user_id=current_user.id
    ).delete()
    db.session.delete(conv)
    db.session.commit()
    return jsonify({"status": "deleted", "id": conv_id})


@chat_bp.route("/conversations/<int:conv_id>/documents", methods=["GET"])
@login_required
def list_documents(conv_id):
    conv = Conversation.query.filter_by(id=conv_id, user_id=current_user.id).first()
    if not conv:
        return jsonify({"error": "Conversation not found"}), 404
    docs = (
        ConversationDocument.query.filter_by(
            conversation_id=conv.id, user_id=current_user.id
        )
        .order_by(ConversationDocument.id.desc())
        .all()
    )
    return jsonify(
        [
            {
                "id": d.id,
                "filename": d.filename,
                "char_count": len(d.content or ""),
                "created_at": format_iso(d.created_at),
            }
            for d in docs
        ]
    )


@chat_bp.route("/messages/<int:msg_id>", methods=["DELETE"])
@login_required
def delete_message(msg_id):
    msg = ChatMessage.query.filter_by(id=msg_id, user_id=current_user.id).first()
    if not msg:
        return jsonify({"error": "Message not found"}), 404
    db.session.delete(msg)
    db.session.commit()
    return jsonify({"status": "deleted", "id": msg_id})


@chat_bp.route("/chat", methods=["POST"])
@login_required
@limiter.limit("30 per minute")
def chat():
    data = request.get_json(silent=True) or {}
    user_message = (data.get("message") or "").strip()
    preferred_lang = (data.get("lang") or current_user.preferred_lang or "auto").strip()
    conv_id_raw = data.get("conversation_id")
    wants_stream = bool(data.get("stream")) or (
        "text/event-stream" in (request.headers.get("Accept") or "")
    )

    if not user_message:
        return jsonify({"error": "No message provided"}), 400

    conv = _get_or_create_conversation(current_user.id, conv_id_raw)
    if conv is None:
        return jsonify({"error": "Conversation not found"}), 404

    if conv.title == "New Chat":
        conv.title = _auto_title_from_text(user_message)
    conv.updated_at = utcnow()
    db.session.commit()

    try:
        detected_lang = detect(user_message)
    except Exception:
        detected_lang = "en"

    target_lang = preferred_lang if preferred_lang in LANGUAGE_NAMES else "auto"
    prompt = build_chat_prompt(current_user.id, conv, user_message, target_lang)

    if not wants_stream:
        try:
            final_reply = generate_with_gemini(prompt)
            user_cm = ChatMessage(
                user_id=current_user.id,
                conversation_id=conv.id,
                sender="user",
                text=user_message,
            )
            bot_cm = ChatMessage(
                user_id=current_user.id,
                conversation_id=conv.id,
                sender="bot",
                text=final_reply,
            )
            conv.updated_at = utcnow()
            db.session.add_all([user_cm, bot_cm])
            db.session.commit()
            maybe_update_conversation_summary(conv)

            return jsonify(
                {
                    "reply": final_reply,
                    "reply_in_english": final_reply,
                    "detected_language": detected_lang,
                    "conversation_id": conv.id,
                    "conversation_title": conv.title,
                    "user_message_id": user_cm.id,
                    "bot_message_id": bot_cm.id,
                }
            )
        except Exception as err:
            db.session.rollback()
            return jsonify({"error": f"LLM call failed: {str(err)}"}), 500

    user_id = current_user.id
    conv_id = conv.id
    conv_title = conv.title

    def event_stream():
        yield _sse_event(
            "meta",
            {
                "conversation_id": conv_id,
                "conversation_title": conv_title,
                "detected_language": detected_lang,
            },
        )
        chunks = []
        try:
            for piece in stream_with_gemini(prompt):
                if piece:
                    chunks.append(piece)
                    yield _sse_event("chunk", {"text": piece})

            final_reply = "".join(chunks).strip()
            if not final_reply:
                final_reply = "I'm sorry, I couldn't generate a response."
                yield _sse_event("chunk", {"text": final_reply})

            active_conv = db.session.get(Conversation, conv_id)
            user_cm = ChatMessage(
                user_id=user_id,
                conversation_id=conv_id,
                sender="user",
                text=user_message,
            )
            bot_cm = ChatMessage(
                user_id=user_id,
                conversation_id=conv_id,
                sender="bot",
                text=final_reply,
            )
            if active_conv:
                active_conv.updated_at = utcnow()
            db.session.add_all([user_cm, bot_cm])
            db.session.commit()
            if active_conv:
                maybe_update_conversation_summary(active_conv)

            yield _sse_event(
                "done",
                {
                    "reply": final_reply,
                    "detected_language": detected_lang,
                    "conversation_id": conv_id,
                    "conversation_title": conv_title,
                    "user_message_id": user_cm.id,
                    "bot_message_id": bot_cm.id,
                },
            )
        except Exception as err:
            db.session.rollback()
            yield _sse_event("error", {"error": f"LLM call failed: {str(err)}"})

    return Response(
        stream_with_context(event_stream()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@chat_bp.route("/upload", methods=["POST"])
@login_required
@limiter.limit("15 per minute")
def upload():
    if "file" not in request.files:
        return jsonify({"error": "No file part"}), 400
    f = request.files["file"]
    if not f.filename:
        return jsonify({"error": "No file selected"}), 400
    if not allowed_file(f.filename):
        return (
            jsonify({"error": "Unsupported file type. Only PDF and TXT are allowed."}),
            400,
        )

    safe_name = secure_filename(f.filename)
    if not safe_name:
        return jsonify({"error": "Invalid filename"}), 400

    conv_id_raw = request.form.get("conversation_id")
    conv = _get_or_create_conversation(current_user.id, conv_id_raw)
    if conv is None:
        return jsonify({"error": "Conversation not found"}), 404

    upload_dir = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(upload_dir, exist_ok=True)
    unique_name = f"{current_user.id}_{uuid.uuid4().hex[:8]}_{safe_name}"
    path = os.path.join(upload_dir, unique_name)

    extracted_text = ""
    ext = safe_name.rsplit(".", 1)[1].lower()
    try:
        f.save(path)
        try:
            extracted_text = extract_text_from_file(path, ext)
        except Exception as err:
            return jsonify({"error": f"Failed to read {ext.upper()}: {str(err)}"}), 500
    finally:
        if os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass

    if not extracted_text.strip():
        return jsonify({"error": "No readable text found in the uploaded file."}), 400

    try:
        summary = summarize_document(
            safe_name, extracted_text, current_user.preferred_lang or "auto"
        )
    except Exception as err:
        return jsonify({"error": f"Summarization failed: {str(err)}"}), 500

    chunks = chunk_text(extracted_text)
    doc = ConversationDocument(
        user_id=current_user.id,
        conversation_id=conv.id,
        filename=safe_name,
        content=extracted_text[:200000],
        chunks_json=json.dumps(chunks, ensure_ascii=False),
    )

    if conv.title == "New Chat":
        conv.title = f"Doc: {safe_name[:40]}"
    conv.updated_at = utcnow()

    user_cm = ChatMessage(
        user_id=current_user.id,
        conversation_id=conv.id,
        sender="user",
        text=f"Uploaded file: {safe_name}",
    )
    bot_cm = ChatMessage(
        user_id=current_user.id,
        conversation_id=conv.id,
        sender="bot",
        text=f"Summary:\n{summary}",
    )
    db.session.add_all([doc, user_cm, bot_cm])
    db.session.commit()

    return jsonify(
        {
            "summary": summary,
            "filename": safe_name,
            "conversation_id": conv.id,
            "conversation_title": conv.title,
            "document_id": doc.id,
            "user_message_id": user_cm.id,
            "bot_message_id": bot_cm.id,
        }
    )


@chat_bp.route("/transcribe", methods=["POST"])
@login_required
@limiter.limit("60 per minute")
def transcribe_audio():
    if "audio" not in request.files:
        return jsonify({"error": "No audio recording provided."}), 400
    audio_file = request.files["audio"]
    audio_bytes = audio_file.read()
    if not audio_bytes:
        return jsonify({"error": "Recorded audio is empty."}), 400
    if len(audio_bytes) > 8 * 1024 * 1024:
        return jsonify({"error": "Audio recording exceeds 8 MB limit."}), 413

    mime_type = audio_file.mimetype or "audio/webm"
    lang_code = (request.form.get("lang") or current_user.preferred_lang or "auto").strip()
    lang_hint = LANGUAGE_NAMES.get(lang_code, "auto")

    try:
        transcript = transcribe_audio_with_gemini(
            audio_bytes, mime_type=mime_type, lang_hint=lang_hint
        )
    except Exception as err:
        return jsonify({"error": f"Voice transcription failed: {str(err)}"}), 500

    return jsonify({"text": transcript})


@chat_bp.route("/history", methods=["GET"])
@login_required
def history():
    conv_id_raw = request.args.get("conversation_id")
    if conv_id_raw is not None:
        conv = _get_user_conversation(current_user.id, conv_id_raw)
        if conv is None:
            return jsonify({"error": "Conversation not found"}), 404
    else:
        conv = (
            Conversation.query.filter_by(user_id=current_user.id)
            .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
            .first()
        )
        if not conv:
            return jsonify([])

    msgs = (
        ChatMessage.query.filter_by(
            user_id=current_user.id, conversation_id=conv.id
        )
        .order_by(ChatMessage.id.asc())
        .all()
    )
    return jsonify(
        [
            {
                "id": m.id,
                "conversation_id": m.conversation_id,
                "sender": m.sender,
                "text": m.text,
                "timestamp": format_iso(m.timestamp),
            }
            for m in msgs
        ]
    )


@chat_bp.route("/history/clear", methods=["POST"])
@login_required
def clear_history():
    data = request.get_json(silent=True) or {}
    conv_id_raw = data.get("conversation_id")
    if conv_id_raw is not None:
        conv = _get_user_conversation(current_user.id, conv_id_raw)
        if conv is None:
            return jsonify({"error": "Conversation not found"}), 404
        ChatMessage.query.filter_by(
            user_id=current_user.id, conversation_id=conv.id
        ).delete()
        ConversationDocument.query.filter_by(
            user_id=current_user.id, conversation_id=conv.id
        ).delete()
        conv.summary = ""
        conv.updated_at = utcnow()
    else:
        ConversationDocument.query.filter_by(user_id=current_user.id).delete()
        ChatMessage.query.filter_by(user_id=current_user.id).delete()
        Conversation.query.filter_by(user_id=current_user.id).delete()

    db.session.commit()
    return jsonify({"status": "cleared"})


@chat_bp.route("/prefs", methods=["POST"])
@login_required
def prefs():
    data = request.get_json(silent=True) or {}
    theme = data.get("theme")
    pref_lang = data.get("preferred_lang")
    if theme in {"light", "dark"}:
        current_user.theme = theme
    if pref_lang in LANGUAGE_NAMES:
        current_user.preferred_lang = pref_lang
    db.session.commit()
    return jsonify({"status": "ok"})
