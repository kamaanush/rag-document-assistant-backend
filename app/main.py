from fastapi import FastAPI, UploadFile, File, Depends
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
import os
import shutil

from app.db.database import engine, get_db, Base
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.chat import Chat
from app.models.chat_message import ChatMessage
from app.services.text_extractor import extract_text_from_file
from app.services.chunking import split_text_into_chunks
from app.services.embedding_service import generate_embedding
from app.services.similarity_service import get_top_k_chunks
from app.services.llm_service import generate_rag_answer
from app.schemas import QueryRequest

Base.metadata.create_all(bind=engine)

app = FastAPI(title="RAG Document Assistant API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:4200"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_DIR = "uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)


@app.get("/")
def root():
    return {"message": "RAG Document Assistant Backend is running"}


@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.post("/documents/upload")
async def upload_document(
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    allowed_extensions = [".pdf", ".txt", ".docx"]

    file_extension = os.path.splitext(file.filename)[1].lower()

    if file_extension not in allowed_extensions:
        return {
            "status": "error",
            "message": "Only PDF, TXT, and DOCX files are allowed"
        }

    file_path = os.path.join(UPLOAD_DIR, file.filename)

    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    document = Document(
        file_name=file.filename,
        file_type=file_extension,
        file_path=file_path,
        status="uploaded"
    )

    db.add(document)
    db.commit()
    db.refresh(document)

    try:
        extracted_text = extract_text_from_file(file_path)
        chunks = split_text_into_chunks(extracted_text)

        for index, chunk in enumerate(chunks):
            embedding = generate_embedding(chunk)

            document_chunk = DocumentChunk(
                document_id=document.id,
                chunk_text=chunk,
                chunk_index=index,
                embedding=embedding
            )
            db.add(document_chunk)

        document.status = "embedded"
        db.commit()

        return {
            "status": "success",
            "message": "File uploaded, text extracted, chunks created, and embeddings saved successfully",
            "document_id": document.id,
            "filename": document.file_name,
            "file_type": document.file_type,
            "file_path": document.file_path,
            "total_chunks": len(chunks)
        }

    except Exception as e:
        document.status = "extraction_failed"
        db.commit()

        return {
            "status": "error",
            "message": "File uploaded, but text extraction or embedding failed",
            "document_id": document.id,
            "error": str(e)
        }


@app.get("/documents")
def get_documents(db: Session = Depends(get_db)):
    documents = db.query(Document).order_by(Document.created_at.desc()).all()

    return {
        "status": "success",
        "documents": documents
    }


@app.get("/documents/{document_id}/chunks")
def get_document_chunks(document_id: int, db: Session = Depends(get_db)):
    chunks = (
        db.query(DocumentChunk)
        .filter(DocumentChunk.document_id == document_id)
        .order_by(DocumentChunk.chunk_index.asc())
        .all()
    )

    return {
        "status": "success",
        "document_id": document_id,
        "total_chunks": len(chunks),
        "chunks": chunks
    }


@app.post("/rag/query")
def rag_query(request: QueryRequest, db: Session = Depends(get_db)):
    question = request.question.strip()
    document_id = request.document_id

    if not question:
        return {
            "status": "error",
            "message": "Question cannot be empty"
        }

    if document_id:
        all_chunks = (
            db.query(DocumentChunk)
            .filter(DocumentChunk.document_id == document_id)
            .all()
        )
    else:
        all_chunks = db.query(DocumentChunk).all()

    if not all_chunks:
        return {
            "status": "error",
            "message": "No document chunks found for the selected document. Please upload documents first."
        }

    query_embedding = generate_embedding(question)
    matched_chunks = get_top_k_chunks(query_embedding, all_chunks, top_k=3)

    for chunk in matched_chunks:
        document = db.query(Document).filter(Document.id == chunk["document_id"]).first()
        chunk["document_name"] = document.file_name if document else "Unknown Document"

    if not matched_chunks:
        return {
            "status": "error",
            "message": "No relevant chunks found."
        }

    context_chunks = [chunk["chunk_text"] for chunk in matched_chunks]
    answer = generate_rag_answer(question, context_chunks)

    chat = Chat()
    db.add(chat)
    db.commit()
    db.refresh(chat)

    chat_message = ChatMessage(
        chat_id=chat.id,
        question=question,
        answer=answer,
        document_id=document_id
    )
    db.add(chat_message)
    db.commit()
    db.refresh(chat_message)

    document_name = "All Documents"

    if document_id:
        document = db.query(Document).filter(Document.id == document_id).first()
        if document:
            document_name = document.file_name

    return {
        "status": "success",
        "chat_id": chat.id,
        "message_id": chat_message.id,
        "question": question,
        "document_id": document_id,
        "document_name": document_name,
        "answer": answer,
        "matched_chunks": matched_chunks
    }


@app.get("/chat-history")
def get_chat_history(db: Session = Depends(get_db)):
    messages = db.query(ChatMessage).order_by(ChatMessage.created_at.desc()).all()

    history = []

    for item in messages:
        document_name = "All Documents"

        if item.document_id:
            document = db.query(Document).filter(Document.id == item.document_id).first()
            if document:
                document_name = document.file_name

        history.append({
            "id": item.id,
            "chat_id": item.chat_id,
            "document_id": item.document_id,
            "document_name": document_name,
            "question": item.question,
            "answer": item.answer,
            "created_at": item.created_at
        })

    return {
        "status": "success",
        "history": history
    }


@app.get("/chat-history/{chat_id}")
def get_chat_by_id(chat_id: int, db: Session = Depends(get_db)):
    messages = (
        db.query(ChatMessage)
        .filter(ChatMessage.chat_id == chat_id)
        .order_by(ChatMessage.created_at.asc())
        .all()
    )

    return {
        "status": "success",
        "chat_id": chat_id,
        "messages": messages
    }

@app.get("/dashboard/stats")
def get_dashboard_stats(db: Session = Depends(get_db)):
    total_documents = db.query(Document).count()
    total_chunks = db.query(DocumentChunk).count()
    total_chat_messages = db.query(ChatMessage).count()

    return {
        "status": "success",
        "stats": {
            "total_documents": total_documents,
            "total_chunks": total_chunks,
            "total_chat_messages": total_chat_messages
        }
    }